"""Follows a TIA Portal program (LAD, FBD, GRAPH, SCL) from the OBs and writes the condition of every bit output, in the record format of s7_logic.

A block is evaluated once for each call, with the real signals of that call. What cannot be resolved statically is marked partial; nothing is guessed.
"""
import re
from collections import defaultdict
from s7_logic import TRUE, FALSE, join, negate, size, text, unknown
from tia_project import access, child, clean, local

COMPARE = {'Eq': '==', 'Ne': '<>', 'Gt': '>', 'Lt': '<', 'Ge': '>=', 'Le': '<='}
TIMER = {'TON': 'on delay', 'TOF': 'off delay', 'TP': 'pulse', 'TONR': 'on delay (adds up)'}
S5TIMER = {'Sd': 'on delay', 'Sf': 'off delay', 'Sp': 'pulse', 'Se': 'extended pulse', 'Ss': 'latching on delay'}
SIGNAL = re.compile(r'DB\d+\.\S+|[IQM][BWDL]?\d+(?:\.[0-7])?|[TC]\d+|(?:OB|FB|FC)\d+(?:/\w+)?#\S+')
INLINE = 8          # contacts: a temporary bit with a longer condition keeps its own name
MAX_SIZE = 160
MAX_LOOP, MAX_WORK = 64, 4000
ELEMENTARY = {'Bool', 'Byte', 'Word', 'DWord', 'LWord', 'SInt', 'USInt', 'Int', 'UInt', 'DInt', 'UDInt', 'LInt', 'ULInt', 'Real', 'LReal', 'Time', 'LTime', 'S5Time', 'Date', 'Char', 'WChar', 'String', 'WString', 'DTL', 'Variant', 'Any'}

def signals(e):
    if e[0] == 'contact': return [e[1]]
    if e[0] == 'func': return [p for p in e[2] if SIGNAL.fullmatch(p)]
    return [a for x in e[1] for a in signals(x)] if e[0] in ('series', 'parallel') else []

class Wiring:
    """One ladder or function block network: what feeds each pin."""
    def __init__(self, flg):
        self.access, self.parts, self.source, self.sinks, self.order = {}, {}, {}, defaultdict(list), []
        for x in child(flg, 'Parts') if child(flg, 'Parts') is not None else ():
            k, uid = local(x), x.get('UId')
            if k == 'Access': self.access[uid] = access(x)
            elif k == 'Part':
                inst = child(x, 'Instance'); self.order.append(uid)
                self.parts[uid] = (x.get('Name'), {n.get('Name') for n in x if local(n) == 'Negated'}, instance(inst) if inst is not None else None, None)
            elif k == 'Call':
                info = child(x, 'CallInfo'); inst = child(info, 'Instance'); self.order.append(uid)
                self.parts[uid] = ('', {n.get('Name') for n in x if local(n) == 'Negated'}, instance(inst) if inst is not None else None, (info.get('Name'), [(p.get('Name'), p.get('Section'), p.get('Type', '')) for p in info if local(p) == 'Parameter']))
        for w in child(flg, 'Wires') if child(flg, 'Wires') is not None else ():
            ends = [(local(c), c.get('UId'), c.get('Name')) for c in w]
            if len(ends) < 2: continue
            first, rest = ends[0], ends[1:]
            for k, uid, pin in rest:
                if k == 'NameCon': self.source[uid, pin] = first
                elif k == 'IdentCon' and first[0] == 'NameCon': self.sinks[first[1], first[2]].append(uid)

def instance(x):
    """<Instance>: the same components as a symbol."""
    from tia_project import Access, component
    return Access(x.get('Scope', ''), [component(c) for c in x if local(c) == 'Component'])

class Program:
    def __init__(self, project):
        self.p = project; self.refs, self.records, self.copies, self.made_by = [], [], [], {}; self.seen_blocks = set(); self.calls = defaultdict(int); self.compiled = {}; self.optional = set()
        self.count = defaultdict(int); self.active = []; self.fixed = {}; self.loose = []        # loose: started without knowing its call

    def build(self):
        called = set()
        for b in self.p.blocks.values():
            for n in b.nets:
                if n.root is not None:
                    for x in n.root.iter():
                        if local(x) == 'CallInfo': called.add(x.get('Name')); self.count[x.get('Name')] += 1
        self.fixed = self.fixed_numbers()
        for b in sorted((b for b in self.p.blocks.values() if b.kind == 'OB'), key=lambda b: b.number): Run(self, b, b.short, '', {}, '').go()
        for b in sorted((b for b in self.p.blocks.values() if b.kind in ('FB', 'FC') and b.language.startswith('F_') and b.name not in called), key=lambda b: b.number):      # the safety program is started by a protected OB
            inst = next((d.short for d in self.p.dbs.values() if d.instance_of == b.name), ''); Run(self, b, b.short, inst, {}, 'the safety program runs').go()
        if any(b.missing and b.kind == 'OB' and b.number == 1 for b in self.p.blocks.values()):      # the block that calls the rest was not exported: start where no exported block calls
            for b in sorted((b for b in self.p.blocks.values() if b.kind in ('FB', 'FC') and b.nets and b.name not in called and b.name not in self.seen_blocks), key=lambda b: b.number):
                if b.name in self.seen_blocks: continue
                inst = next((d.short for d in self.p.dbs.values() if d.instance_of == b.name), ''); self.loose.append(b.name); Run(self, b, b.short, inst, {}, 'a block that was not exported calls it').go()
        self.drop_unused(); self.drop_repeated()
        return self

    def drop_repeated(self):
        """A block called several times with the same result is shown once."""
        def first(rows, key):
            seen = set(); return [r for r in rows if (k := key(r)) is None or not (k in seen or seen.add(k))]
        block = lambda r: (r['file'].split('/')[0], r['block'].split(' (called')[0], r['net'])
        self.refs = first(self.refs, lambda r: block(r) + (r['instruction'], r['condition']) if r['kind'] == 'write' else None)
        self.records = first(self.records, lambda r: block(r) + (str(r['graph']['expr']), str([(c['op'], c['address']) for c in r['graph']['coils']])))

    def fixed_numbers(self):
        """Start values of data blocks that no block of the program writes, used only as index of an array."""
        written = set()
        for b in self.p.blocks.values():
            for n in b.nets:
                if n.root is None: continue
                if local(n.root) != 'FlgNet': written |= {x.get('Name') for x in n.root.iter() if local(x) == 'Component'}; continue
                w = self.compiled.get(id(n.root)) or self.compiled.setdefault(id(n.root), Wiring(n.root)); out = [k for v in w.sinks.values() for k in v]
                for uid, (_, _, _, call) in w.parts.items():
                    if call: out += [s[1] for name, section, _ in call[1] if section != 'Input' for s in [w.source.get((uid, name))] if s]
                written |= {w.access[k].parts[0][0] for k in out if k in w.access and w.access[k].scope == 'GlobalVariable' and w.access[k].parts}
        return {f'{b.short}.{k}': v for b in self.p.dbs.values() if not b.instance_of and b.name not in written for k, v in b.members.values.items() if re.fullmatch(r'\d+', v)}

    def drop_unused(self):
        """Parameters and timers that nobody reads are left out, they only make the data larger."""
        writers = defaultdict(list)
        for i, r in enumerate(self.refs):
            if r['kind'] == 'write': writers[r['address']].append(r)
        need = set(); todo = [a for a in writers if a not in self.optional]
        todo += [s for c in self.copies for s in signals(c['when'])]
        while todo:
            a = todo.pop()
            if a in need: continue
            need.add(a); todo += [d for r in writers.get(a, ()) for d in r['dependencies']]
        prefixes = {c['src'] for c in self.copies}
        drop = {a for a in self.optional if a not in need and not any(a == p or a.startswith((p + '.', p + '[')) for p in prefixes)}
        self.refs = [r for r in self.refs if r['address'] not in drop]
        for r in self.records: r['graph']['coils'] = [c for c in r['graph']['coils'] if c['address'] not in drop]; r['commands'] = [c for c in r['commands'] if c['address'] not in drop]
        self.records = [r for r in self.records if r['commands']]

class Run:
    """One call of one block. env: parameter -> real address, ('const', text) or None (not known)."""
    def __init__(self, program, block, tag, inst, env, when, depth=0):
        self.g, self.p, self.b, self.tag, self.inst, self.env, self.depth = program, program.p, block, tag, inst, env, depth
        self.label = f'{block.short} {block.name}' + (f' [{inst}]' if inst else '') + (f' (called when {when})' if when else '')
        self.temp, self.numbers, self.path, self.net, self.shown, self.work, self.loop = {}, {}, TRUE, None, [None, None, None], 0, 0
        self.result = None        # condition of the result bit (ENO), when the block writes it with SAVE

    def go(self):
        b = self.b
        if self.depth > 25 or (b.name, self.inst) in self.g.active: return
        self.g.seen_blocks.add(b.name); self.g.active.append((b.name, self.inst)); waiting = {}
        try:
            for n in b.nets:
                self.net = (n.number, f'Network {n.number}' + (f': {n.title}' if n.title else ''))
                if n.root is None: continue
                kind = local(n.root)
                if kind == 'FlgNet':
                    for x in n.root.iter():
                        if local(x) == 'Label' and x.get('Name') in waiting and x is not None: pass
                    self.ladder(n.root, waiting)
                elif kind == 'StructuredText': Scl(self, n.root).run()
                elif kind == 'Graph': self.graph(n.root)
                elif kind == 'StatementList': self.stl(n.root)
        finally: self.g.active.pop()

    # --- addresses -------------------------------------------------------------------------------------------------
    def index(self, words):
        """Constant value of an index, or None."""
        out = []
        for w in words:
            if isinstance(w, str): out.append(w); continue
            v = self.value(w); out.append(v[1] if isinstance(v, tuple) else self.numbers.get(v) or self.g.fixed.get(v) if v else None)
        if any(x is None for x in out): return None
        t = ''.join(out)
        if not re.fullmatch(r'[-\d+*() ]+', t): return None
        try: return int(eval(t, {'__builtins__': {}}))        # digits and + - * ( ) only
        except Exception: return None

    def value(self, a):
        """Address (text), ('const', text), or None when it depends on a value that is not known here."""
        if a.scope == 'Constant': return 'const', a.parts[0]
        if a.scope == 'NamedConstant':
            n = a.parts[0]; v = self.p.constants.get(n) or self.b.members.values.get(clean(n)); return 'const', v if v not in (None, '') else n
        if a.scope == 'Absolute':
            area, typ, db, off = a.parts[0]; return f"{'DB%d.%s' % (db, 'DB') if area == 'DB' else {'Input': 'I', 'Output': 'Q', 'Memory': 'M'}.get(area, area or '?')}" + ({'Bool': 'X' if area == 'DB' else '', 'Byte': 'B', 'Word': 'W', 'Int': 'W'}.get(typ, 'D')) + f'{off // 8}' + (f'.{off % 8}' if typ == 'Bool' else '')
        if not a.parts: return None
        (name, index, cut), rest = a.parts[0], a.parts[1:]
        if a.scope in ('LocalVariable', 'LocalConstant'):
            n = clean(name)
            if n in self.env: base = self.env[n]
            elif self.b.members.sections.get(n) == 'Constant': base = ('const', self.b.members.values.get(n, name))
            elif self.b.kind == 'FB' and self.inst and self.b.members.sections.get(n) not in ('Temp', None): base = f'{self.inst}.{n}'
            else: base = f'{self.tag}#{n}'
        elif name in self.p.tags:
            t = self.p.tags[name]
            if rest: return None if not cut else None
            base = t.address
        elif name in self.p.blocks: base = self.p.blocks[name].short
        else: return None
        if base is None or isinstance(base, tuple): return base if not rest and not index else None
        out = base
        for i, (n, index, cut) in enumerate([(None, index, cut)] + rest):
            if n is not None: out += '.' + clean(n)
            if index:
                k = [self.index(w) for w in index]
                if None in k: return None
                out += '[' + ','.join(map(str, k)) + ']'
            if cut: out = self.slice(out, cut)
        return out

    @staticmethod
    def slice(a, cut):
        """Bit x3 of MW10 is M11.3; of a word in a data block it keeps the word name."""
        m, c = re.fullmatch(r'([IQM])([BWD])(\d+)', a), re.fullmatch(r'%?[xX](\d+)', cut)
        if m and c: n = int(c[1]); return f"{m[1]}{int(m[3]) + {'B': 1, 'W': 2, 'D': 4}[m[2]] - 1 - n // 8}.{n % 8}"
        return f"{a}.{cut.strip('%').upper()}"

    def type(self, a):
        if not isinstance(a, str): return ''
        if '#' in a: return self.b.members.type(a.split('#', 1)[1]) if a.split('#')[0] == self.tag else ''
        if a.startswith('DB'): return self.p.type(a)
        return 'Bool' if re.fullmatch(r'[IQM]\d+\.[0-7]', a) else 'Word'

    def contact(self, a):
        """Condition 'this signal is 1'."""
        v = self.value(a)
        if v is None: return ('func', self.spell(a) + '?', [])
        if isinstance(v, tuple): return TRUE if v[1].casefold() in ('true', '1') else FALSE if v[1].casefold() in ('false', '0') else ('func', v[1] + '?', [])
        return self.temp.get(v) or ('contact', v, False)

    def spell(self, a):
        """The names of an address that is not known, e.g. Groups[i].Fault."""
        if a.scope in ('Constant', 'NamedConstant'): return a.parts[0]
        return '.'.join(n + (f"[{','.join(''.join(w if isinstance(w, str) else self.spell(w) for w in k) for k in i)}]" if i else '') for n, i, _ in a.parts).replace(' ', '_') if a.scope != 'Absolute' else 'address'

    def shown_value(self, a):
        v = self.value(a); return (self.numbers.get(v) or v) if isinstance(v, str) else v[1] if v else self.spell(a)

    # --- output ----------------------------------------------------------------------------------------------------
    def write(self, op, a, e, optional=False, partial=False):
        """One output. Neighbours with the same condition stay on one rung."""
        cond = join('series', [self.path, e])
        if size(cond) > MAX_SIZE: cond = ('func', 'condition too long?', [])
        if '#' in a and not optional and self.b.members.sections.get(a.split('#')[1]) == 'Temp':
            if op == 'WRT' and self.path == TRUE and size(cond) <= INLINE and not self.loop: self.temp[a] = cond; return
            self.temp.pop(a, None); optional = True
        if optional: self.g.optional.add(a)
        else: self.g.optional.discard(a)
        line, net = self.net; t = f'{op} {a}'; partial = partial or bool(self.loop) or unknown(cond); deps = list(dict.fromkeys(signals(cond)))
        self.g.refs.append({'address': a, 'kind': 'write', 'file': self.tag, 'line': line, 'net': net, 'instruction': t, 'condition': text(cond), 'dependencies': deps, 'partial': partial, 'source': '', 'block': self.label})
        coil = {'address': a, 'op': op, 'line': line, 'extra': None}; command = {'line': line, 'text': t, 'address': a}
        if self.shown[0] == net and self.shown[1] == cond: self.shown[2]['commands'].append(command); self.shown[2]['graph']['coils'].append(coil)
        else:
            r = {'file': self.tag, 'net': net, 'start_line': line, 'block': self.label, 'commands': [command], 'graph': {'expr': cond, 'coils': [coil]}}; self.g.records.append(r); self.shown = [net, cond, r]

    def move(self, dst, src, when):
        """Copy of a whole structure: its bits are followed when somebody uses them."""
        if not isinstance(dst, str) or not isinstance(src, str) or dst == src or '.' not in dst + src: return
        t = self.type(dst)
        if t in ELEMENTARY or not t: return
        self.g.copies.append({'dst': dst, 'src': src, 'file': self.tag, 'line': self.net[0], 'net': self.net[1], 'block': self.label, 'when': join('series', [self.path, when]), 'partial': bool(self.loop)})

    def assign(self, dst, e, when=TRUE):
        """dst := e under a condition (SCL and boxes)."""
        if when == TRUE: self.write('WRT', dst, e)
        elif e in (TRUE, FALSE): self.write('SET' if e == TRUE else 'RST', dst, when)
        else: self.write('WRT', dst, join('series', [when, e]))

    # --- ladder and function block diagram -------------------------------------------------------------------------
    def ladder(self, flg, waiting=None, goal=None):
        w = self.g.compiled.get(id(flg)) or self.g.compiled.setdefault(id(flg), Wiring(flg)); memo = {}; waiting = {} if waiting is None else waiting
        def fed(uid, pin, default):
            """Condition that arrives at an input pin."""
            s = w.source.get((uid, pin)); neg = pin in w.parts[uid][1]
            if s is None or s[0] == 'OpenCon': return default
            e = TRUE if s[0] == 'Powerrail' else self.contact(w.access[s[1]]) if s[0] == 'IdentCon' and s[1] in w.access else out(s[1], s[2]) if s[0] == 'NameCon' else default
            return negate(e) if neg and e is not None else e
        def operand(uid, pin):
            """Access on a pin, or None."""
            s = w.source.get((uid, pin)); k = s[1] if s and s[0] == 'IdentCon' else next(iter(w.sinks.get((uid, pin), ())), None)
            return w.access.get(k)
        def shown(uid, pin):
            a = operand(uid, pin); return self.shown_value(a) if a else None
        def inputs(uid): return sorted((p for u, p in w.source if u == uid and re.fullmatch(r'in\d*', p)), key=lambda p: int(p[2:] or 0))
        def out(uid, pin):
            k = (uid, pin)
            if k not in memo: memo[k] = ('func', 'loop?', []); memo[k] = make(uid, pin)
            return memo[k]
        def edge(a, up): return ('func', 'rising edge' if up else 'falling edge', [a] if a else [])
        def make(uid, pin):
            name, neg, inst, call = w.parts[uid]; op = operand(uid, 'operand'); flip = negate if pin in neg else lambda e: e
            if call: return results.get((uid, pin)) or ('func', 'result of the call?' if pin == 'eno' else f'{call[0]} {pin}?', [])
            if name in ('Contact',): c = self.contact(op) if op else FALSE; return join('series', [fed(uid, 'in', TRUE), negate(c) if 'operand' in neg else c])
            if name in ('PContact', 'NContact'): return join('series', [fed(uid, 'pre', TRUE), edge(shown(uid, 'operand'), name[0] == 'P')])
            if name in ('PBox', 'NBox'): e = fed(uid, 'in', FALSE); return join('series', [e if name[0] == 'P' else negate(e), edge(shown(uid, 'bit'), name[0] == 'P')])
            if name in ('O', 'A', 'X'):
                es = [fed(uid, p, None) for p in inputs(uid)]; es = [e for e in es if e is not None]
                if name == 'X': r = es[0] if es else FALSE; [None for e in es[1:] if (r := join('parallel', [join('series', [r, negate(e)]), join('series', [negate(r), e])]))]; return flip(r)
                return flip(join('parallel' if name == 'O' else 'series', es))
            if name == 'Not': return negate(fed(uid, 'in', FALSE))
            if name in COMPARE:
                a, b = shown(uid, 'in1'), shown(uid, 'in2'); pre = fed(uid, 'pre', TRUE)
                return flip(join('series', [pre, compare(COMPARE[name], a, b)]))
            if name in ('InRange', 'OutRange'):
                a, lo, hi = shown(uid, 'in') or 'value?', shown(uid, 'min') or 'min?', shown(uid, 'max') or 'max?'; r = join('series', [('func', '>=', [a, lo]), ('func', '<=', [a, hi])]); return flip(join('series', [fed(uid, 'pre', TRUE), r if name == 'InRange' else negate(r)]))
            if name in TIMER and pin == 'Q': return flip(join('series', [fed(uid, 'IN', FALSE), ('func', TIMER[name], [shown(uid, 'PT') or 'time?'])]))
            if name in S5TIMER and pin == 'q': return flip(self.contact(operand(uid, 'timer'))) if operand(uid, 'timer') else ('func', 'timer?', [])
            if name in ('CTU', 'CTD', 'CTUD') and pin in ('Q', 'QU', 'QD'): i = self.value(inst) if inst else None; return flip(('func', '>=' if pin != 'QD' and name != 'CTD' else '<=', [f'{i}.CV' if isinstance(i, str) else 'count?', shown(uid, 'PV') or 'preset?' if name != 'CTD' and pin != 'QD' else '0']))
            if name in ('Sr', 'Rs') and pin == 'q': return flip(self.contact(op)) if op else ('func', 'latch?', [])
            if name in ('Coil', 'SCoil', 'RCoil', 'PCoil', 'NCoil', 'ResetIECTimerCoil') or name.endswith('Coil'): return fed(uid, 'in', TRUE)
            if pin == 'eno': return fed(uid, 'en', TRUE)
            i = self.value(inst) if inst else None
            return flip(('contact', f'{i}.{clean(pin)}', False)) if isinstance(i, str) and pin[0].isupper() else ('func', f'{name} {pin}?', [])
        results = {}
        for uid in w.order:
            name, neg, inst, call = w.parts[uid]; op = operand(uid, 'operand')
            target = self.value(op) if op else None
            if call: self.call(call, inst, fed, uid, operand, w, results)
            elif name in ('SvCoil', 'IlCoil', 'TrCoil'): return fed(uid, 'in', FALSE)
            elif name in ('Coil', 'SCoil', 'RCoil', 'PCoil', 'NCoil'):
                e = fed(uid, 'in', TRUE)
                if name in ('PCoil', 'NCoil'): e = join('series', [e if name[0] == 'P' else negate(e), edge(shown(uid, 'bit'), name[0] == 'P')])
                if isinstance(target, str): self.write({'SCoil': 'SET', 'RCoil': 'RST'}.get(name, 'WRT'), target, negate(e) if 'operand' in neg else e)
            elif name in ('Sr', 'Rs'):
                if isinstance(target, str): self.write('SET', target, fed(uid, 's' if name == 'Sr' else 's1', FALSE)); self.write('RST', target, fed(uid, 'r1' if name == 'Sr' else 'r', FALSE))
            elif name in S5TIMER:
                a = operand(uid, 'timer'); v = self.value(a) if a else None
                if isinstance(v, str): self.write('WRT', v, join('series', [fed(uid, 's', FALSE), ('func', S5TIMER[name], [shown(uid, 'tv') or 'time?'])]), True)
            elif name in TIMER:
                i = self.value(inst) if inst else None; e = out(uid, 'Q')
                if isinstance(i, str): self.write('WRT', f'{i}.Q', e, True)
                for k in w.sinks.get((uid, 'Q'), ()):
                    v = self.value(w.access[k]) if k in w.access else None
                    if isinstance(v, str): self.write('WRT', v, e)
            elif name in ('Return', 'ReturnTrue', 'ReturnFalse', 'ReturnValue'):
                e = fed(uid, 'in', TRUE)
                if name == 'Return' and self.b.nets[-1].number == self.net[0]: self.result = e
                self.leave(e)
            elif name in ('Jump', 'JumpNot'):
                e = fed(uid, 'in', TRUE); waiting[uid] = e; self.leave(e if name == 'Jump' else negate(e))
            elif name in ('Move', 'S_Move', 'BLKMOV', 'UBLKMOV'):
                src = operand(uid, 'SRCBLK' if 'BLK' in name else 'in'); v = self.value(src) if src else None
                for pin in [p for u, p in w.sinks if u == uid and p not in ('eno', 'RET_VAL')]:
                    for k in w.sinks[uid, pin]:
                        d = self.value(w.access[k]) if k in w.access else None
                        if isinstance(d, str) and self.type(d) == 'Bool' and v is not None: self.assign(d, self.contact(src), fed(uid, 'en', TRUE))
                        else: self.move(d, v, fed(uid, 'en', TRUE))
            elif name.startswith(('FillBlock', 'UFillBlock', 'FILL_BLK', 'UFILL_BLK')) and operand(uid, 'in') and (shown(uid, 'in').upper() in ('0', 'FALSE') or any(clean(x[0]).upper().endswith('FALSE') for x in operand(uid, 'in').parts if not isinstance(x, str))): pass      # clears a list
            else:      # other boxes: a logic output wired to a signal
                for u, pin in [k for k in w.sinks if k[0] == uid]:
                    for k in w.sinks[u, pin]:
                        d = self.value(w.access[k]) if k in w.access else None
                        if not isinstance(d, str): continue
                        if name in COMPARE or name in ('O', 'A', 'X', 'Not', 'InRange', 'OutRange', 'Contact') or name.startswith('CT') and pin[0] == 'Q': self.write('WRT', d, out(uid, pin))
                        elif self.type(d) == 'Bool': self.g.made_by.setdefault(d, f'FB OUTPUT {self.tag} {name}.{pin}')

    def leave(self, e):
        """Conditional end of the block or jump: what follows runs only when the condition was not there."""
        rest = negate(e); self.path = join('series', [self.path, rest if size(rest) <= INLINE else ('func', 'not left before?', [])])

    def call(self, call, inst, fed, uid, operand, w, results):
        name, params = call; b = self.p.blocks.get(name); self.g.calls[name] += 1; en = fed(uid, 'en', TRUE); env = {}; base = ''; given = {}
        if inst: base = self.value(inst); base = base if isinstance(base, str) else ''
        short = b.short if b else name; many = self.g.count[name] > 1
        sub = f'{short}/{base}' if base and '.' not in base and many else f'{short}/{self.g.calls[name]}' if many else short
        line, net = self.net
        self.g.refs.append({'address': short, 'kind': 'read', 'file': self.tag, 'line': line, 'net': net, 'instruction': f'CALL {short}', 'condition': '', 'dependencies': [], 'partial': False, 'source': '', 'block': self.label})
        for n, section, typ in params:
            n = clean(n); a = operand(uid, n) or operand(uid, next((p for p, _, _ in params if clean(p) == n), n)); pin = next(p for p, _, _ in params if clean(p) == n)
            own = f'{base}.{n}' if base else f'{sub}#{n}'; v = self.value(a) if a else None
            if section == 'Output' and base:
                results[uid, pin] = ('contact', own, False)
                if isinstance(v, str) and typ == 'Bool': self.write('WRT', v, ('contact', own, False), partial=not b or b.protected or b.missing)
                elif isinstance(v, str): self.move(v, own, en)
                if not b or b.protected or b.missing: self.g.made_by[own] = f'FB OUTPUT {short} {n}'
                continue
            if section in ('Output', 'InOut'):
                results[uid, pin] = ('contact', v if isinstance(v, str) else own, False); env[n] = v if a else own
                if (not b or b.protected or b.missing) and isinstance(v, str) and (typ == 'Bool' or self.type(v) == 'Bool'): self.g.made_by[v] = f'FB OUTPUT {short} {n}'
                continue
            source = w.source.get((uid, pin)) if w else None
            if a is not None and pin not in w.parts[uid][1]: env[n] = v
            if typ == 'Bool' and source and source[0] != 'OpenCon':
                e = fed(uid, pin, FALSE)
                if a is not None and pin not in w.parts[uid][1] and e not in (TRUE, FALSE) and isinstance(v, str) and v in self.temp: env.pop(n, None)      # a short temporary result: the parameter shows it
                if n not in env or base: self.write('WRT', own, e, True); given[own] = e
                if n not in env and e in (TRUE, FALSE): env[n] = ('const', 'true' if e == TRUE else 'false')
            elif a is None and not base: env[n] = own
        if not b or b.protected or b.missing:
            for row in [env[clean(n)] for n, section, _ in params if section == 'InOut' and isinstance(env.get(clean(n)), str)]:      # library block of the panel: it shows its inputs in the row of the same name
                for n, section, typ in params:
                    own, field = f'{base}.{clean(n)}' if base else f'{sub}#{clean(n)}', f'{row}.runtimeInterface.{clean(n)}'
                    if section == 'Input' and typ == 'Bool' and w.source.get((uid, n)) and self.type(field) == 'Bool':
                        self.net = (line, f'{net} (through {name}, protected)'); self.write('WRT', field, given.get(own) or fed(uid, n, FALSE), True); self.net = (line, net)
            return
        when = '' if en == TRUE else text(en)
        run = Run(self.g, b, sub, base, env, when if len(when) <= 70 else 'its call condition is true', self.depth + 1); run.go()
        if run.result is not None: results[uid, 'eno'] = join('series', [en, put(run.result, given)])

    # --- statement list --------------------------------------------------------------------------------------------
    def stl(self, root):
        """Plain bit logic only. A network with jumps, brackets or arithmetic is left out as a whole."""
        lines = []
        for s in root:
            token = child(s, 'StlToken'); word = token.get('Text', '') if token is not None else ''; a = child(s, 'Access')
            if word in ('', 'COMMENT', 'EMPTY_LINE', 'NOP_0', 'NOP_1'): continue
            if child(s, 'LabelDeclaration') is not None or not (word in ('SAVE', 'SET', 'CLR') or STL_COMPARE.fullmatch(word) or word in ('A', 'AN', 'O', 'ON', 'L', 'Assign', 'S', 'R') and a is not None and a.get('Scope') not in ('Statusword', 'Call', 'Address')): return
            lines.append((word, access(a) if a is not None else None))
        rlo, first, stack = TRUE, True, []
        for word, a in lines:
            m = STL_COMPARE.fullmatch(word)
            if word == 'L': stack = stack[-1:] + [self.shown_value(a)]
            elif m: rlo, first = compare(STL_SIGN[m[1]], *(['value?', 'value?'] + stack)[-2:]), False
            elif word in ('SET', 'CLR'): rlo, first = TRUE if word == 'SET' else FALSE, True
            elif word == 'SAVE': self.result = rlo
            elif word in ('Assign', 'S', 'R'):
                v = self.value(a); first = True
                if isinstance(v, str): self.write({'S': 'SET', 'R': 'RST'}.get(word, 'WRT'), v, rlo)
            else:
                c = self.contact(a); c = negate(c) if word.endswith('N') else c; rlo = c if first else join('series' if word[0] == 'A' else 'parallel', [rlo, c]); first = False

    # --- sequencer -------------------------------------------------------------------------------------------------
    def graph(self, g):
        parts = {local(x): x for x in g}
        for k in ('PreOperations', 'PostOperations'):
            for i, x in enumerate(parts.get(k) if parts.get(k) is not None else (), 1):
                f = next((y for y in x if local(y) == 'FlgNet'), None)
                if k == 'PreOperations' and f is not None: self.net = (i, f'Permanent instruction {i}'); self.ladder(f)
        seq = parts.get('Sequence')
        if seq is None: return
        sec = {local(x): x for x in seq}; steps, trans, back = {}, {}, defaultdict(list); bit = lambda n: f'{self.inst}.{clean(steps[n].get("Name"))}.X' if self.inst else f'{self.tag}#{clean(steps[n].get("Name"))}.X'
        for s in sec.get('Steps', ()): steps[s.get('Number')] = s
        def logic(x, default):
            f = next((y for y in x.iter() if local(y) == 'FlgNet'), None) if x is not None else None
            r = self.ladder(f) if f is not None else None
            return default if r is None else r
        for t in sec.get('Transitions', ()): self.net = (int(t.get('Number')), f"Transition {t.get('Number')}: {t.get('Name')}"); trans[t.get('Number')] = logic(t, FALSE)
        kind = {b.get('Number'): b.get('Type', '') for b in sec.get('Branches', ())}
        for c in sec.get('Connections', ()):
            f, t = (next(iter(child(c, k))) for k in ('NodeFrom', 'NodeTo')); back[local(t), t.get('Number')].append((local(f), f.get('Number')))
        def before(node, want, seen=()):
            """Steps before a transition, or transitions before a step; across the branches."""
            out = []
            for k, n in back.get(node, ()):
                if k == want: out.append(n)
                elif k == 'BranchRef' and (k, n) not in seen: out += before((k, n), want, (*seen, (k, n)))
            return out
        for n, s in steps.items():
            me = bit(n); self.net = (1000 + int(n), f"Step {n}: {s.get('Name')}")
            come = [join('series', [join('series', [('contact', bit(p), False) for p in before(('TransitionRef', t), 'StepRef') if p in steps]), trans.get(t, FALSE)]) for t in dict.fromkeys(before(('StepRef', n), 'TransitionRef'))]
            if come: self.write('SET', me, join('parallel', come), True)
            inter = next((x for x in s if local(x) == 'Interlocks'), None); ilock = logic(inter, TRUE)
            sup = logic(next((x for x in s if local(x) == 'Supervisions'), None), FALSE); has = sup not in (TRUE, FALSE)
            if has: self.write('WRT', me[:-1] + 'V', join('series', [('contact', me, False), sup]), True)
            for a in next((x for x in s if local(x) == 'Actions'), ()):
                q = (a.get('Qualifier') or '').upper(); words = ''.join(t.get('Text', '') for t in a if local(t) == 'Token').strip(); inside = [x for x in a if local(x) == 'Access']
                v = self.value(access(inside[0])) if len(inside) == 1 and not words.strip('"#') else self.named(words)
                if not isinstance(v, str) or q not in ('N', 'S', 'R', ''): continue
                e = ('contact', me, False)
                if a.get('Interlock') == 'true': e = join('series', [e, ilock])
                if q: self.write({'N': 'WRT', 'S': 'SET', 'R': 'RST'}[q], v, e)

    def named(self, t):
        """Address of a signal written as text: "DB1300_X".Movements[149].Request, #local or "tag"."""
        from tia_project import Access
        m = re.fullmatch(r'(#?)("[^"]+"|[A-Za-z_]\w*)((?:\.(?:"[^"]+"|\w+)|\[[^\]]+\])*)', t)
        if not m: return None
        parts = [[m[2].strip('"'), [], '']]
        for name, index in re.findall(r'\.("[^"]+"|\w+)|\[([^\]]+)\]', m[3]):
            if name: parts.append([name.strip('"'), [], ''])
            else: parts[-1][1] = [[Access('Constant', [k.strip()])] if re.fullmatch(r'-?\d+', k.strip()) else [Access('LocalVariable', [(k.strip().strip('#"'), [], '')])] for k in index.split(',')]
        local_name = m[1] or parts[0][0] not in self.p.tags and parts[0][0] not in self.p.blocks
        return self.value(Access('LocalVariable' if local_name else 'GlobalVariable', [tuple(p) for p in parts]))

def put(e, given):
    """The condition of a called block with the real conditions of its inputs."""
    if e[0] == 'contact' and e[1] in given: return negate(given[e[1]]) if e[2] else given[e[1]]
    return join(e[0], [put(x, given) for x in e[1]]) if e[0] in ('series', 'parallel') else e

STL_COMPARE = re.compile(r'(EQ|NE|GT|LT|GE|LE)_[IDR]'); STL_SIGN = {'EQ': '==', 'NE': '<>', 'GT': '>', 'LT': '<', 'GE': '>=', 'LE': '<='}

def compare(op, a, b):
    a, b = a or 'value?', b or 'value?'
    if b.upper() in ('TRUE', 'FALSE') and op in ('==', '<>') and SIGNAL.fullmatch(a): return ('contact', a, (b.upper() == 'TRUE') != (op == '=='))
    if re.fullmatch(r'-?\d+', a) and re.fullmatch(r'-?\d+', b): x, y = int(a), int(b); return TRUE if {'==': x == y, '<>': x != y, '>': x > y, '<': x < y, '>=': x >= y, '<=': x <= y}[op] else FALSE
    return ('func', op, [a, b])

class Scl:
    """Assignments of an SCL text with the IF / CASE around them. Loops with fixed limits are written out, others are marked partial."""
    def __init__(self, run, root):
        self.r = run; self.t = []
        for x in root:
            k = local(x)
            if k == 'Token': w = x.get('Text', '').strip(); self.t += [w.upper() if re.fullmatch(r'[A-Za-z_]+', w) else w] if w else []
            elif k == 'Access': self.t.append(x if x.get('Scope') == 'Call' else access(x))
        self.i = 0

    def run(self):
        try: self.block(TRUE, ())
        except (IndexError, ValueError, TypeError, AttributeError): self.r.p.warnings.append(f'{self.r.b.short} {self.r.b.name}: part of the SCL text was not read.')

    def peek(self): return self.t[self.i] if self.i < len(self.t) else ''
    def next(self): x = self.peek(); self.i += 1; return x
    def skip(self, *words):
        while self.i < len(self.t) and self.peek() not in words: self.i += 1
        return self.next()

    def block(self, when, end):
        """Statements up to one of the end words; returns that word (not consumed)."""
        while self.i < len(self.t):
            w = self.peek()
            if isinstance(w, str) and w in end: return w
            self.r.work += 1; self.next()
            if self.r.work > MAX_WORK: self.i = len(self.t); return ''
            if w == ';' or not w: continue
            if w == 'IF': self.if_(when)
            elif w == 'CASE': self.case(when)
            elif w == 'FOR': self.for_(when)
            elif w in ('WHILE', 'REPEAT'):
                self.r.loop += 1
                if w == 'WHILE': self.expr(); self.next(); self.block(when, ('END_WHILE',)); self.next()
                else: self.block(when, ('UNTIL',)); self.skip('END_REPEAT')
                self.r.loop -= 1
            elif w == 'RETURN': self.r.leave(when)
            elif w in ('REGION', 'END_REGION', 'EXIT', 'CONTINUE'): self.r.loop += 0
            elif not isinstance(w, str): self.statement(w, when)
        return ''

    def statement(self, target, when):
        if hasattr(target, 'tag'): self.called(target, when); return
        if self.peek() != ':=':
            return
        self.next(); start = self.i; e, plain = self.expr(True); r = self.r; v = r.value(target)
        self.skip(';')
        if not isinstance(v, str): return
        typ = r.type(v)
        if typ == 'Bool' or not typ and plain is None: r.assign(v, e, when)
        elif plain is not None: r.move(v, r.value(plain), when)

    def if_(self, when):
        no = when
        while True:
            c = self.expr(); self.next()        # THEN
            word = self.block(join('series', [no, c]), ('ELSIF', 'ELSE', 'END_IF')); no = join('series', [no, negate(c)])
            if size(no) > MAX_SIZE // 2: no = ('func', 'other branches?', [])
            self.next()
            if word == 'ELSE': self.block(no, ('END_IF',)); self.next(); return
            if word != 'ELSIF': return

    def case(self, when):
        value = self.operand(); self.next(); used = []        # OF
        while self.i < len(self.t):
            w = self.peek()
            if w == 'END_CASE': self.next(); return
            if w == 'ELSE': self.next(); self.block(join('series', [when, *[negate(c) for c in used[:4]], *([('func', 'other cases?', [])] if len(used) > 4 else [])]), ('END_CASE',)); continue
            labels = []
            while self.peek() != ':':
                x = self.next()
                if not isinstance(x, str): labels.append(self.r.shown_value(x))
                elif x == '..': labels.append('..')
                if self.i >= len(self.t): return
            self.next(); c = join('parallel', [compare('==', value, l) for l in labels]) if '..' not in labels else ('func', 'case?', [value, *labels]); used.append(c); depth = self.i
            self.until_label(join('series', [when, c]))

    def until_label(self, when):
        """One branch of CASE: ends at the next 'value :' or at ELSE / END_CASE."""
        while self.i < len(self.t):
            w = self.peek()
            if w in ('ELSE', 'END_CASE'): return
            k = self.i
            while k < len(self.t) and (not isinstance(self.t[k], str) and not hasattr(self.t[k], 'tag') or self.t[k] in (',', '..')): k += 1
            if k > self.i and k < len(self.t) and self.t[k] == ':': return
            start = self.i; stop = self.t; end = self.statement_end(start); self.t = stop[:end]; self.block(when, ()); self.t = stop; self.i = end

    def statement_end(self, k):
        depth = 0
        while k < len(self.t):
            w = self.t[k]; k += 1
            if w in ('IF', 'CASE', 'FOR', 'WHILE', 'REPEAT'): depth += 1
            elif isinstance(w, str) and w.startswith('END_') and w != 'END_REGION': depth -= 1
            elif w == ';' and not depth: break
        return k

    def for_(self, when):
        r = self.r; var = self.next(); self.next(); a = self.number(); self.next(); b = self.number(); step = 1
        if self.peek() == 'BY': self.next(); step = self.number()
        while self.peek() != 'DO': self.next()
        self.next(); start = self.i; name = r.value(var); values = range(a, b + (1 if step > 0 else -1), step) if None not in (a, b, step) and step else None
        if values is None or len(values) > MAX_LOOP or not isinstance(name, str):
            r.loop += 1; self.block(when, ('END_FOR',)); r.loop -= 1; self.next(); return
        end = start; keep = r.numbers.get(name)
        for v in values:
            r.numbers[name] = str(v); self.i = start; self.block(when, ('END_FOR',)); end = self.i
            if self.i >= len(self.t): break
        if not len(values): self.block(FALSE, ('END_FOR',)); end = self.i
        r.numbers.pop(name, None); self.i = end + 1
        if keep: r.numbers[name] = keep

    def number(self):
        v = self.operand(); m = re.fullmatch(r'(-?\d+)', v or ''); return int(m[1]) if m else None

    def called(self, x, when):
        """Call of a block or of a timer inside SCL."""
        info = next((y for y in x if local(y) in ('CallInfo', 'Instruction')), None)
        if info is None: return
        r = self.r; name = info.get('Name'); inst = child(info, 'Instance'); given = {}
        for q in info:
            if local(q) != 'Parameter': continue
            sub = Scl(r, q); arrow = next((k for k, w in enumerate(sub.t) if w in (':=', '=>')), None)
            if arrow is not None: sub.i = arrow + 1; given[q.get('Name')] = (sub.t[arrow], sub)
        i = r.value(instance(inst)) if inst is not None else None
        if name in ('TON', 'TOF', 'TP') and isinstance(i, str) and 'IN' in given:
            e, _ = given['IN'][1].expr(True); pt = given['PT'][1].operand() if 'PT' in given else 'time?'; q = join('series', [e, ('func', TIMER[name], [pt or 'time?'])]); r.write('WRT', f'{i}.Q', q, True)
            if 'Q' in given: r.assign(r.value(given['Q'][1].peek()), q, when)
            return
        b = r.p.blocks.get(name)
        if not b or local(info) != 'CallInfo': return
        sections = {k: v for k, v in b.members.sections.items()}
        class W: source, parts, access = {}, {'c': ('', set(), None, None)}, {}
        conds, acc = {}, {}
        for n, (arrow, sub) in given.items():
            e, plain = sub.expr(True); conds[n] = e; W.source['c', n] = ('expr', '', '')
            if plain is not None: acc[n] = plain
        params = [(n, sections.get(clean(n), 'Output' if given[n][0] == '=>' else 'Input'), b.members.type(clean(n))) for n in given]
        keep, r.path = r.path, join('series', [r.path, when])
        try: r.call((name, params), instance(inst) if inst is not None else None, lambda u, pin, d: when if pin == 'en' else conds.get(pin, d), 'c', lambda u, pin: acc.get(pin), W, {})
        finally: r.path = keep

    # expressions: logic -> condition; numbers -> text
    def expr(self, both=False):
        start = self.i; e = self.or_(); plain = self.t[start] if self.i == start + 1 and not isinstance(self.t[start], str) and not hasattr(self.t[start], 'tag') else None
        return (e, plain) if both else e
    def or_(self):
        e = self.xor()
        while self.peek() == 'OR': self.next(); e = join('parallel', [e, self.xor()])
        return e
    def xor(self):
        e = self.and_()
        while self.peek() == 'XOR': self.next(); b = self.and_(); e = join('parallel', [join('series', [e, negate(b)]), join('series', [negate(e), b])])
        return e
    def and_(self):
        e = self.not_()
        while self.peek() in ('AND', '&'): self.next(); e = join('series', [e, self.not_()])
        return e
    def not_(self):
        if self.peek() == 'NOT': self.next(); return negate(self.not_())
        return self.comparison()
    def comparison(self):
        start = self.i
        if self.peek() == '(':
            self.next(); e = self.or_(); close = self.next()
            if close == ')' and self.peek() not in ('+', '-', '*', '/', '=', '<', '>', '<=', '>=', '<>', 'MOD'): return e
            self.i = start
        a = self.operand(); after = self.i; w = self.peek()
        if w in ('=', '<', '>', '<=', '>=', '<>'): self.next(); return compare('==' if w == '=' else w, a, self.operand())
        x = self.t[start] if after == start + 1 else None
        if x is not None and not isinstance(x, str) and not hasattr(x, 'tag'): return self.r.contact(x)
        return ('func', f'{a}?', [])
    def operand(self):
        """Text of a number expression; one signal keeps its address."""
        out = [self.atom()]
        while self.peek() in ('+', '-', '*', '/', 'MOD', 'DIV'): out += [self.next(), self.atom()]
        if len(out) == 1: return out[0]
        t = ''.join(out)
        if re.fullmatch(r'[-\d+*()]+', t):
            try: return str(int(eval(t, {'__builtins__': {}})))      # digits and + - * ( ) only
            except Exception: pass
        return ' '.join(out)
    def atom(self):
        w = self.next()
        if w == '-': return '-' + self.atom()
        if w == '(':
            t = self.operand(); depth = 1
            while depth and self.i < len(self.t): x = self.next(); depth += (x == '(') - (x == ')')
            return f'({t})'
        if isinstance(w, str): return w
        if hasattr(w, 'tag'):
            info = next(iter(w), None); return f"{info.get('Name') if info is not None else 'call'}(..)"
        return self.r.shown_value(w)

def build(project): return Program(project).build()
