"""Follows the program from the OBs and writes down the exact condition of every bit output, in the record format of the Fanuc reader.

What cannot be resolved statically (indirect address, loop, protected block) is marked partial or left out; nothing is guessed.
Expressions: ('contact', address, negated) | ('series', [..]) | ('parallel', [..]) | ('func', label, [operands]) | ('const', bool)
"""
import re
from collections import defaultdict
from s7_code import constant, pointer, s5time

TRUE, FALSE = ('const', True), ('const', False)
INVERSE = {'==': '<>', '<>': '==', '>': '<=', '<=': '>', '<': '>=', '>=': '<'}
TIMER = {'SD': 'on delay', 'SF': 'off delay', 'SP': 'pulse', 'SE': 'extended pulse', 'SS': 'latching on delay'}
MAX_PATHS = 12
MAX_SIZE = 60       # contacts of one condition; a longer local result keeps its own name
JUMPS = {'JC': 'rlo', 'JCN': 'not', 'JCB': 'rlo', 'JNB': 'not', 'JU': 'always'}
OTHER_JUMPS = {'JOS', 'JO', 'JP', 'JM', 'JUO', 'JN', 'JNBI', 'JZ', 'JPZ', 'JMZ', 'JBI', 'LOOP', 'JL'}
SIGNAL = re.compile(r'(?:DB\d+\.DB[XBWD]\d+(?:\.[0-7])?|P?[IQM][BWD]?\d+(?:\.[0-7])?|[TC]\d+|[SFCBO]+\d+(?:/\d+)?#\S+)')

def negate(e):
    k = e[0]
    if k == 'const': return ('const', not e[1])
    if k == 'contact': return ('contact', e[1], not e[2])
    if k == 'func':
        if e[1] in INVERSE: return ('func', INVERSE[e[1]], e[2])
        return ('func', e[1][4:] if e[1].startswith('NOT ') else 'NOT ' + e[1], e[2])
    return join('parallel' if k == 'series' else 'series', [negate(x) for x in e[1]])

def join(kind, parts):
    """Series / parallel with the simple rules of logic: constants, repeated and opposite contacts."""
    zero, one = (FALSE, TRUE) if kind == 'series' else (TRUE, FALSE); out = []
    for p in parts:
        for x in p[1] if p[0] == kind else [p]:
            if x == zero: return zero
            if x == one or x in out: continue
            if x[0] == 'contact' and ('contact', x[1], not x[2]) in out: return zero
            out.append(x)
    return one if not out else out[0] if len(out) == 1 else (kind, out)

def size(e): return sum(size(x) for x in e[1]) if e[0] in ('series', 'parallel') else 1

def signals(e):
    if e[0] == 'contact': return [e[1]]
    if e[0] == 'func': return [p for p in e[2] if SIGNAL.fullmatch(p)]
    return [a for x in e[1] for a in signals(x)] if e[0] in ('series', 'parallel') else []

def unknown(e): return e[0] == 'func' and e[1].endswith('?') or e[0] in ('series', 'parallel') and any(map(unknown, e[1]))

def text(e, top=True):
    if e[0] == 'const': return 'ALWAYS' if e[1] else 'NEVER'
    if e[0] == 'contact': return ('NOT ' if e[2] else '') + e[1]
    if e[0] == 'func':
        return f'[{e[2][0]} {e[1]} {e[2][1]}]' if e[1] in INVERSE and len(e[2]) == 2 else '[' + ' '.join([e[1], *e[2]]) + ']'
    s = (' AND ' if e[0] == 'series' else ' OR ').join(text(x, False) for x in e[1])
    return s if top else f'({s})'

def address(area, n, bit=None, width='X', db=None):
    """Full English address: I37.0, MW10, DB2.DBX554.0."""
    tail = f'{n}.{bit}' if bit is not None else str(n)
    if area in ('DB', 'DI'): return f'DB{db}.DB{"X" if bit is not None else width}{tail}'
    return f'{area}{"" if bit is not None else width}{tail}'

class Path:
    """Condition of the current position in the code: a set of alternatives, each a set of (condition, wanted value)."""
    def __init__(self, terms=(frozenset(),)): self.terms = set(terms)
    def also(self, e, value=True):
        if e[0] == 'const': return Path(self.terms if e[1] == value else ())
        k = (repr(e), value); no = (k[0], not value); KNOWN[k[0]] = e
        return Path(t | {k} for t in self.terms if no not in t)
    def merge(self, other):
        terms = set(self.terms) | set(other.terms); again = True
        while again and len(terms) <= MAX_PATHS:
            again = False
            for a in list(terms):
                if any(b < a for b in terms): terms.discard(a); again = True; break
                b = next((a - {k} for k in a if a - {k} | {(k[0], not k[1])} in terms), None)
                if b is not None: terms -= {a, *(x for x in terms if b < x)}; terms.add(b); again = True; break
        if len(terms) > MAX_PATHS:
            KNOWN['?'] = ('func', 'many jumps?', []); return Path((frozenset({('?', True)}),))
        return Path(terms)
    def dead(self): return not self.terms
    def free(self): return frozenset() in self.terms
    def expr(self): return join('parallel', [join('series', [KNOWN[k] if v else negate(KNOWN[k]) for k, v in sorted(t)]) for t in sorted(self.terms, key=sorted)]) if self.terms else FALSE

KNOWN = {}      # text of a condition -> condition, during one import

class Program:
    def __init__(self, project):
        self.p = project; self.refs = []; self.records = []; self.copies = []; self.names = {}; self.done = set(); self.seen_blocks = set()
        self.calls = defaultdict(int); self.indirect = []; self.made_by = {}; self.word_writes = []; self.fast_data = []; self.number_calls = []; self.missing = set(); KNOWN.clear()
        self.outputs = defaultdict(list); self.from_protected = {}; self.diagram_words = []; self.numbered = []; self.numbers = {}

    def build(self):
        for b in sorted((b for b in self.p.blocks.values() if b.kind == 'OB'), key=lambda b: b.number): self.run(b, b.name, {}, None, 0, '')
        return self

    # --- one block -------------------------------------------------------------------------------------------------
    def run(self, block, tag, actual, instance, base, when, depth=0):
        key = (tag, instance, base)
        if key in self.done or depth > 25: return
        self.done.add(key); self.seen_blocks.add(block.name)
        if block.protected or not block.code: return
        code = block.code; starts = {i.at: k for k, i in enumerate(code)}; symbol = self.p.symbols.get(block.name, ('', '', ''))[0]
        label = f'{block.name} {symbol or block.title}'.strip() + (f' [DB{instance}]' if instance and tag != block.name else '') + (f' (called when {when})' if when else '')
        try: temp = block.declaration.layout(self.p.types, True)
        except ValueError: temp = {}
        params = block.declaration.parameters(); loops = []; incoming = {}
        for i in code:
            if i.target is not None and i.target <= i.at: loops.append((i.target, i.at))
        rlo, fresh, waiting, stack = FALSE, True, None, []; br = ('func', 'block result?', []); path = Path(); db = di = None; di = instance
        ar2 = base; acc = [None, None]; local = {}; words = {}; built = {}; saved = {}; stored = defaultdict(list); ar1 = None; own_di = {}; other_di = None; edge = lambda a, up: ('func', 'rising edge' if up else 'falling edge', [a])

        def whole(): return rlo if waiting is None else join('parallel', [waiting, rlo])
        def where(i):
            """('mem', area, db, byte, bit, width) | ('local', byte, bit, width) | None for an indirect address."""
            area, n, bit = i.area, i.n, i.bit
            if i.reg == 'AR2' and area == 'DI' and base is not None and ar2 is not None and di == instance: n += ar2
            elif i.reg: return None
            if area == 'L': return ('local', n, bit, i.width)
            if area == 'V': return None
            if area in ('DB', 'DI'):
                d = db if area == 'DB' else di
                return ('mem', area, d, n, bit, i.width) if d is not None else None
            return ('mem', area, None, n, bit, i.width)
        def spell(w):
            if w is None: return None
            if w[0] == 'mem': return address(w[1], w[3], w[4], w[5], w[2])
            t = temp.get((w[1], w[2]))
            return f'{tag}#{t[0]}' if t else f'{tag}#L{w[1]}' + (f'.{w[2]}' if w[2] is not None else '')
        def param(k):
            """Actual value of a formal parameter: an address, or None."""
            if k in actual: return actual[k]
            return f'{tag}#{params[k][1]}' if 0 <= k < len(params) else None
        def operand(i):
            if i.area == '#': return param(i.n)
            if i.area in ('T', 'C'): return None if i.reg else f'{i.area}{i.n}'
            return spell(where(i))
        def read(i):
            if i.area == 'flag': return ('func', f'result {i.n}?', []) if i.n != 'BR' else br
            w = where(i) if i.area not in ('#', 'T', 'C') else None
            if w and w[0] == 'local' and (w[1], w[2]) in local: return local[(w[1], w[2])]
            a = operand(i)
            if a is None: self.missing.add(block.name); return ('func', 'indirect address?', [])
            return ('contact', a, False)
        def merge_with(op, e):
            nonlocal rlo, fresh, waiting
            if op[-1] == 'N' and op != 'N': e = negate(e); op = op[:-1]
            if op == 'A': rlo = e if fresh else join('series', [rlo, e])
            elif op == 'O': rlo = e if fresh and waiting is None else join('parallel', [e] if fresh else [whole(), e]) if waiting is None or not fresh else join('parallel', [waiting, e]); waiting = None
            else: old = whole(); rlo = e if fresh else join('parallel', [join('series', [old, negate(e)]), join('series', [negate(old), e])]); waiting = None
            fresh = False
            if size(rlo) > MAX_SIZE * 4: rlo = ('func', 'condition too long?', [])
        def finish():
            nonlocal rlo, waiting
            rlo = whole(); waiting = None
            if size(rlo) > MAX_SIZE * 4: rlo = ('func', 'condition too long?', [])
        looped = lambda at: any(a <= at <= b for a, b in loops)
        shown = [None, None, None]        # last rung: network, condition, record

        def write(op, a, e, i):
            """One output. Outputs with the same condition stay on one rung."""
            cond = join('series', [path.expr(), e]) if not path.free() else e
            partial = unknown(cond) or looped(i.at); net = nets[here][2]
            name = f'Network {here + 1}' + (f': {net}' if net else ''); line = index + 1; text_ = f'{op} {a}'
            deps = list(dict.fromkeys(signals(cond)))
            self.refs.append({'address': a, 'kind': 'write', 'file': tag, 'line': line, 'net': name, 'instruction': text_, 'condition': text(cond), 'dependencies': deps, 'partial': partial, 'source': '', 'block': label})
            if shown[0] == here and shown[1] == cond:
                shown[2]['commands'].append({'line': line, 'text': text_}); shown[2]['graph']['coils'].append({'address': a, 'op': op, 'line': line, 'extra': None})
            else:
                rec = {'file': tag, 'net': name, 'start_line': line, 'block': label, 'commands': [{'line': line, 'text': text_}],
                       'graph': {'expr': cond, 'coils': [{'address': a, 'op': op, 'line': line, 'extra': None}]}}
                self.records.append(rec); shown[:] = [here, cond, rec]
        def assign(op, i, e):
            if path.dead(): return
            if i.area == '#':
                a = param(i.n)
                if a: write(op, a, e, i)
                return
            w = where(i)
            if w is None and ar1 and i.reg == 'AR1' and i.area == 'DB' and db is not None and op == 'SET':      # bit number = value - 1
                self.numbered.append({'db': db, 'at': (i.n, i.bit), 'value': ar1, 'when': join('series', [path.expr() if not path.free() else TRUE, e]), 'file': tag, 'line': index + 1, 'net': f'Network {here + 1}' + (f': {nets[here][2]}' if nets[here][2] else ''), 'block': label})
            if w is None:
                self.indirect.append((tag, i.at, op, db if i.area == 'DB' else di if i.area == 'DI' else None)); return
            if w[0] == 'local':
                k = (w[1], w[2])
                if op == 'WRT' and path.free() and not looped(i.at) and size(e) <= MAX_SIZE: local[k] = e; return
                local.pop(k, None)
            write(op, spell(w), e, i)
        def preset():
            v = acc[0]
            if isinstance(v, tuple) and v[0] == 'const' and isinstance(v[1], tuple) and v[1][0] == 0x0C: return s5time(v[1][1])
            return shown_value(v) or 'time?'
        def shown_value(v):
            if v is None or v[0] in ('minus 1', 'other'): return None
            return constant(v[1]) if v[0] == 'const' else v[1] if v[0] == 'named' else spell(v[1])
        def put_word(i):
            """Transfers: only plain copies are followed (word to word, constants of the L stack for pointers)."""
            w = where(i) if i.area != '#' else None; v = acc[0]; n = {'B': 1, 'W': 2, 'D': 4}.get(i.width, 0); other = v[1] if v and v[0] == 'other' else None
            if v and v[0] in ('minus 1', 'other'): v = None
            if i.area == '#' and i.n not in actual and 0 <= i.n < len(params) and not path.dead(): self.outputs[param(i.n)].append((v, path.expr() if not path.free() else TRUE, looped(i.at)))
            if w and w[0] == 'local':
                for k in list(words):
                    if w[1] - 3 <= k < w[1] + n: words.pop(k)
                for k in list(built):
                    if k < w[1] + n and w[1] < k + {'B': 1, 'W': 2, 'D': 4}.get(built[k][0], 4): built.pop(k)
                for bit in [(b, x) for b in range(w[1], w[1] + n) for x in range(8)]: local.pop(bit, None)
                if v and path.free() and not looped(i.at): words[w[1]] = (i.width, v)
                if not path.dead(): stored[w[1], i.width].append(v)
                if v and v[0] == 'const' and not looped(i.at): built[w[1]] = (i.width, v)
                n = self.numbers.get(v[1], v[1] if v[1].isdigit() else None) if v and v[0] == 'named' else None       # a number that this block got from its own call
                if n is not None and not looped(i.at): built[w[1]] = (i.width, ('const', (0x03, int(n))))
                return
            if w and w[0] == 'mem' and not path.dead(): self.word_writes.append((w[1], w[2], w[3], n or 1))
            if w and w[0] == 'mem' and other and not path.dead(): copy(w, other, n, i, unsure=True)
            if path.dead() or v is None: return
            if w is None:
                self.indirect.append((tag, i.at, 'T', db if i.area == 'DB' else di if i.area == 'DI' else None)); return
            def plain(v): return v is not None and v[0] == 'mem' and v[1][0] == 'mem' and v[1][5] == i.width and w[1] != 'PQ' and v[1][1] != 'PI'
            if plain(v): copy(w, v[1], n, i)
            elif v[0] == 'named' and w[1] in ('DB', 'DI'):       # output of a called block
                if v[1] in self.from_protected: self.diagram_words.append((*self.from_protected[v[1]], (w[2], w[3], n)))
                made = self.outputs.get(v[1], ()); rest = [x for x in made if not plain(x[0]) and not (x[0] and x[0][0] == 'const' and constant(x[0][1]) in ('0', 'B#16#0', 'W#16#0', 'DW#16#0', 'L#0'))]
                for x, when, loop in made:
                    if plain(x): copy(w, x[1], n, i, when, loop or bool(rest))
            elif v[0] == 'mem' and v[1][0] == 'local' and w[1] in ('DB', 'DI') and v[1][3] == i.width:      # local word that was only filled under a condition: used when every transfer to it has the same source
                made = stored.get((v[1][1], i.width), [])
                if made and all(x == made[0] for x in made) and plain(made[0]): copy(w, made[0][1], n, i, unsure=True)
        def copy(dst, src, n, i, when=TRUE, unsure=False):
            a, b = (dst[1], dst[2], dst[3]), (src[1], src[2], src[3])
            if ('DB' if a[0] == 'DI' else a[0], *a[1:]) == ('DB' if b[0] == 'DI' else b[0], *b[1:]): return
            self.copies.append({'dst': a, 'src': b, 'count': n, 'file': tag, 'line': index + 1, 'net': f'Network {here + 1}' + (f': {nets[here][2]}' if nets[here][2] else ''), 'block': label,
                                'when': join('series', [path.expr() if not path.free() else TRUE, when]), 'partial': looped(i.at) or unsure})
        # built: constants written to the L stack for the parameters of a copy call. They are not used in conditions: a loop or a called block can change a local value later.
        def any_pointer(v, at):
            """ANY pointer built in the L stack -> (area, db, byte, length) when it is constant."""
            if pointer(v)[0] not in ('V', 'L') or looped(at): return None
            o = pointer(v)[1]
            try:
                (_, t), (_, c), (_, d), (_, p) = built[o], built[o + 2], built[o + 4], built[o + 6]
                kind, count, d, p = t[1][1] & 0xFF, c[1][1], d[1][1], p[1][1]
            except (KeyError, TypeError, IndexError): return None
            unit = {1: 1, 2: 1, 3: 1, 4: 2, 5: 2, 6: 4, 7: 4, 8: 4}.get(kind); area = {0x81: 'I', 0x82: 'Q', 0x83: 'M', 0x84: 'DB'}.get(p >> 24)
            if not unit or not area or p & 7 or kind == 1: return None
            return area, d if area == 'DB' else None, (p & 0xFFFFFF) >> 3, unit * count
        def called(i):
            nonlocal rlo, fresh, waiting
            if path.dead(): return
            name = f'{i.area}{i.n}'; self.calls[name] += 1; self.refs.append({'address': name, 'kind': 'read', 'file': tag, 'line': index + 1, 'net': f'Network {here + 1}', 'instruction': 'CALL ' + name, 'condition': '', 'dependencies': [], 'partial': False, 'source': '', 'block': label})
            if i.reg: self.missing.add(block.name); return
            if name in ('SFC20', 'SFC81') and len(i.params) == 3:
                src, dst = any_pointer(i.params[0], i.at), any_pointer(i.params[2], i.at)
                if src and dst: copy(('mem', *dst[:3], None, 'B'), ('mem', *src[:3], None, 'B'), min(src[3], dst[3]), i)
                return
            def number(v):
                k = built.get(pointer(v)[1], (0, ('', None)))[1] if pointer(v)[0] in ('V', 'L') and not looped(i.at) else ('', None)
                return None if k[0] != 'const' else k[1][1] if isinstance(k[1], tuple) else k[1]
            if name == 'FC21' and len(i.params) > 4:      # SINUMERIK: fast data between PLC and NC (Funct 4 = PLC to NC, 3 = NC to PLC)
                self.fast_data.append((number(i.params[1]), any_pointer(i.params[2], i.at), number(i.params[3]), tag, f'Network {here + 1}'))
            b = self.p.blocks.get(name); cond = path.expr() if not path.free() else TRUE
            if b and b.protected and b.kind == 'FC':      # the constant numbers that the program gives to a protected block
                numbers = [number(v) for v, (_, _, typ, _) in zip(i.params, b.declaration.parameters()) if typ.upper() in ('INT', 'WORD')]
                self.number_calls.append((name, [n for n in numbers if n is not None], {'file': tag, 'line': index + 1, 'net': f'Network {here + 1}' + (f': {nets[here][2]}' if nets[here][2] else ''), 'block': label}))
            else: numbers = None
            if i.op == 'CC': cond = join('series', [cond, whole()])
            when_ = '' if cond == TRUE else text(cond)
            if len(when_) > 70: when_ = 'its call condition is true'
            if i.area == 'FC' or i.area == 'SFC':
                formal = b.declaration.parameters() if b else []; given = {}
                for k, v in enumerate(i.params):
                    area, n, bit = pointer(v); typ = formal[k][2].upper() if k < len(formal) else ''
                    if area == 'V': area = 'L'
                    w = {'BOOL': 'X', 'BYTE': 'B', 'CHAR': 'B', 'WORD': 'W', 'INT': 'W', 'S5TIME': 'W', 'DATE': 'W', 'DWORD': 'D', 'DINT': 'D', 'REAL': 'D', 'TIME': 'D'}.get(typ)
                    if typ in ('TIMER', 'COUNTER') and v < 0x10000: given[k] = f'{typ[0]}{v}'
                    elif area in ('I', 'Q', 'M') and w: given[k] = address(area, n, bit if w == 'X' else None, w)
                    elif area == 'DB' and w and db is not None: given[k] = address('DB', n, bit if w == 'X' else None, w, db)
                    elif area == 'L' and w: given[k] = ('local', n, bit if w == 'X' else None, w)
                sub = name if not i.params or self.p_calls.get(name, 0) <= 1 else f'{name}/{self.calls[name]}'; known = {}
                for k, g in given.items():
                    inside = f'{sub}#{formal[k][1]}'
                    if isinstance(g, str): known[k] = g; continue
                    section = formal[k][0]
                    if section == 'VAR_INPUT' and formal[k][2].upper() in ('INT', 'WORD') and number(i.params[k]) is not None: self.numbers[inside] = number(i.params[k])
                    if g[3] == 'X' and section != 'VAR_OUTPUT' and (g[1], g[2]) in local: write('WRT', inside, local[(g[1], g[2])], i)      # the parameter gets the condition made before the call
                    if section != 'VAR_INPUT':
                        if g[3] == 'X': local[(g[1], g[2])] = ('contact', inside, False)
                        else:
                            words[g[1]] = (g[3], ('named', inside))
                            if numbers is not None: self.from_protected[inside] = (len(self.number_calls) - 1, formal[k])
                    elif g[3] != 'X' and g[1] in words and shown_value(words[g[1]][1]): known[k] = shown_value(words[g[1]][1])
                if b and b.protected or not b:
                    for k, g in given.items():
                        if isinstance(g, str) and formal[k][0] != 'VAR_INPUT': self.made_by[g] = f'FB OUTPUT {name} {formal[k][1]}'
                if b: self.run(b, sub, known, None, 0, when_, depth + 1)
            elif i.area == 'FB' and b:
                if di is None: return
                off = ar2 if ar2 is not None else None
                if di != instance: off = 0
                if off is None: self.missing.add(block.name); return
                sub = name if self.p_calls.get(name, 0) <= 1 and not off else f'{name}/DB{di}' + (f'.{off}' if off else '')
                self.run(b, sub, {}, di, off, when_, depth + 1)

        nets = block.networks(); here = 0; index = -1; dead_end = None
        for index, i in enumerate(code):
            while here < len(nets) - 1 and index >= nets[here][1]: here += 1
            if i.at in incoming:
                many = incoming.pop(i.at)
                if path.dead(): path = many[0][0]; db, di, ar2 = many[0][1:4]; many = many[1:]
                for q, d, e, r in many:
                    path = path.merge(q); db = db if db == d else None; di = di if di == e else None; ar2 = ar2 if ar2 == r else None
                finish(); rlo = ('func', 'result of jump?', []); fresh = True; acc = [None, None]
            op = i.op
            if op in ('A', 'AN', 'O', 'ON', 'X', 'XN') and i.area:
                if op[0] == 'O': pass
                elif op[0] == 'X': finish()
                e = read(i)
                if op[0] == 'O' and waiting is not None: finish(); fresh = False
                merge_with(op, e)
            elif op == 'O': waiting = whole(); fresh = True; rlo = FALSE
            elif op in ('A(', 'AN(', 'O(', 'ON(', 'X(', 'XN('): stack.append((op[:-1], rlo, fresh, waiting)); rlo, fresh, waiting = FALSE, True, None
            elif op == ')':
                finish(); e = rlo
                if stack:
                    o, rlo, fresh, waiting = stack.pop()
                    if o[0] in 'OX' and waiting is not None: finish(); fresh = False
                    merge_with(o, e)
            elif op == 'NOT': finish(); rlo = negate(rlo); fresh = False
            elif op == 'SET': rlo, waiting, fresh = TRUE, None, True
            elif op == 'CLR': rlo, waiting, fresh = FALSE, None, True
            elif op == 'SAVE': finish(); br = rlo
            elif op in ('FP', 'FN'):
                finish(); a = operand(i) or 'indirect address'; e = edge(a, op == 'FP')
                # flank of the condition: true for one cycle when it changes
                rlo = join('series', [rlo, e]) if op == 'FP' else join('series', [negate(rlo), e]); fresh = False
            elif op in ('S', 'R', '=') and (i.width == 'X' or i.area == '#'):
                finish(); assign({'S': 'SET', 'R': 'RST', '=': 'WRT'}[op], i, rlo); fresh = True
            elif op in TIMER or op in ('CU', 'CD') or op in ('S', 'R') and i.area in ('T', 'C'):
                finish(); a = operand(i); fresh = True
                if a and not path.dead():
                    if op == 'R': write('RST', a, rlo, i)
                    else: write('WRT', a, join('series', [rlo, ('func', TIMER[op], [preset()]) if op in TIMER else ('func', {'CU': 'count up', 'CD': 'count down', 'S': 'set counter'}[op], [])]), i)
            elif re.fullmatch(r'(==|<>|>=|<=|>|<)[IDR]', op):
                left, right = shown_value(acc[1]), shown_value(acc[0])
                rlo = ('func', op[:-1], [left, right]) if left and right else ('func', 'comparison?', [x for x in (left, right) if x]); waiting = None; fresh = False
            elif op == 'L':
                if i.area == 'const': v = ('const', i.n)
                elif i.area in ('#', 'T', 'C'): a = operand(i); v = ('named', a) if a else None
                else:
                    w = where(i)
                    v = None if w is None else words[w[1]][1] if w[0] == 'local' and w[1] in words and words[w[1]][0] == i.width else ('mem', w)
                    if w is None and i.area == 'DI' and i.reg == 'AR2' and di is None and other_di is not None and ar2 is not None: v = ('other', ('mem', 'DI', other_di, i.n + ar2, None, i.width))
                acc = [v, acc[0]]
            elif op == 'T':
                if i.area == 'L' and code[index - 1].op == 'L DINO' and index: own_di[i.n] = di
                put_word(i)
            elif op == '-I':
                k = next((x for x in reversed(code[max(0, index - 8):index]) if x.op == 'L' and x.area != 'const'), None)
                one = acc[0] == ('const', (0x03, 1)) and k is not None and k.area not in ('#', 'T', 'C'); acc = [('minus 1', spell(where(k))) if one and where(k) else None, acc[1]]
            elif op == 'LAR1': ar1 = acc[0][1] if not i.area and acc[0] and acc[0][0] == 'minus 1' else None
            elif op in ('+AR1', 'CAR', 'LAR1 AR2'): ar1 = None
            elif op in ('BLD', 'NOP 0', 'NOP 1'): pass
            elif op == 'OPN':
                n = None
                if i.area in ('DB', 'DI') and not i.reg: n = i.n
                if i.area == 'DI': di = n; other_di = own_di.get(int(i.reg[3:])) if i.reg and i.reg.startswith('LW ') else None      # back to the own data block: only used for the source of a transfer
                else: db = n
            elif op == 'CDB': db, di = di, db
            elif op == 'TAR2' and i.area == 'L': saved[i.n] = ar2
            elif op == 'LAR2': ar2 = saved.get(i.n) if i.area == 'L' else (i.n[1] & 0xFFFFFF) >> 3 if i.area == 'const' else None
            elif op == '+AR2': ar2 = ar2 + (i.n[1] >> 3) if ar2 is not None and i.area == 'const' else None
            elif op in JUMPS or op in OTHER_JUMPS:
                finish(); kind = JUMPS.get(op); e = rlo if kind == 'rlo' else negate(rlo) if kind == 'not' else TRUE if kind == 'always' else ('func', f'{op}?', [])
                if op in ('JCB', 'JNB'): br = rlo
                if op != 'JL' and i.target is not None and i.target > i.at and not path.dead(): incoming.setdefault(i.target, []).append((path.also(e), db, di, ar2))
                if op not in ('JL',) and i.target is not None and i.target > i.at: path = path.also(e, False)
                elif op == 'JU': path = Path(())       # back to the start of a loop
                fresh = True
            elif op == 'BEC': finish(); path = path.also(rlo, False); fresh = True
            elif op in ('BE', 'BEU'): path = Path(()); fresh = True
            elif op in ('UC', 'CC'):
                finish(); called(i); fresh = True; rlo = ('func', 'result of call?', []); br = ('func', f'result of {i.area}{i.n}?', []) if not i.reg else ('func', 'result of call?', [])
            elif op in ('TAK',): acc.reverse()
            elif op == '?' or op.startswith('MCR'): rlo = ('func', 'unknown instruction?', []); fresh = True; self.missing.add(block.name)
            else: acc = [None, acc[1]] if not op.startswith(('L ', 'T ', 'LAR', 'TAR', '+AR', 'CAR')) else acc if not op.startswith('L ') else [None, acc[0]]

    p_calls = {}

def build(project):
    """Program with every reachable block evaluated once for each call that gives it other data."""
    calls = defaultdict(int)
    for b in project.blocks.values():
        for i in b.code:
            if i.op in ('UC', 'CC') and not i.reg: calls[f'{i.area}{i.n}'] += 1
    prog = Program(project); prog.p_calls = dict(calls)
    return prog.build()
