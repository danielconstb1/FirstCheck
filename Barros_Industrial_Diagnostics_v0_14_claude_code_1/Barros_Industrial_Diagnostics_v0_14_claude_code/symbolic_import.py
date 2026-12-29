"""FANUC LADDER-III *symbolic* mnemonic (e.g. MAG, 31i PMC MEM-C with function blocks).

Converts the symbolic export into the instruction stream understood by compile_project,
keeping the ORIGINAL export line numbers. Read-only, deterministic, no guessing:
  * operands are resolved from the address in the export comment  ;<R100.0 >
  * local symbols without a fixed address (;<R >) get a virtual address VL<n>.<b>
  * function blocks whose exported body (section 3-0) proves "output = EN [AND inputs]" (MAG
    FC712/713/714 message blocks) are opened: the call becomes an ordinary rung
  * outputs of all other function blocks are recorded as partial writes depending on the inputs
  * edge contacts (RDPT/RDNT...) are treated as level contacts and reported
"""
import re

SYM_LINE = re.compile(r'^(\S+)\s+([A-Z]{1,2})(\d+)?(?:\.([0-7]))?:(\w+)\s*$')
COMMENT_ADDR = re.compile(r';<\s*([A-Z]{1,2})\s*(\d+)?(?:\.([0-7]))?\s*>')
SECTION = re.compile(r'^%\s*@\s*([A-Z0-9]+(?:-[A-Z0-9]+)?)', re.I)
# FANUC functional instruction numbers (PMC programming manual B-63983EN); others keep their name.
SUB_CODE = {'TMRB':'24','NUME':'23','NUMEB':'40','MOVB':'43','MOVW':'44','MOVN':'45','MOVD':'47',
            'TMRC':'54','CALL':'65','CALLU':'66','JMPB':'68','LBL':'69','COMPB':'32','XMOVB':'35',
            'ADDB':'36','SUBB':'37','MULB':'38','DIVB':'39'}
EDGE = {'RDPT':'RD','RDNT':'RD.NOT','ANDPT':'AND','ANDNT':'AND.NOT','ORPT':'OR','ORNT':'OR.NOT',
        'RDPT.STK':'RD.STK','RDNT.STK':'RD.STK.NOT'}
CONTACT = {'RD','RD.NOT','RD.STK','RD.STK.NOT','AND','AND.NOT','OR','OR.NOT','WRT','WRT.NOT','SET','RST'}
STACK = {'PUSH','POP','AND.STK','OR.STK'}

# Library block whose body is missing in some exports. Body identical in SV39021-24 and SV90427.
KNOWN_BODIES = {'FC714_DIASETSTATUS': (['EN', 'MSG_Enable', 'StatusBit', 'ErrorReaction1', 'ErrorReaction2', 'ErrorReaction3', 'ErrorReaction4', 'ENO'],
    {'StatusBit': ('SET', [('MSG_Enable', False)]), 'ErrorReaction1': ('SET', []), 'ErrorReaction2': ('SET', []),
     'ErrorReaction3': ('SET', []), 'ErrorReaction4': ('SET', [])}, 2)}
FB_SECTION = {'$FB_IN': 'in', '$FB_INOUT': 'inout', '$FB_OUT': 'out', '$FB_EXTERN': 'extern', '$FB_PRG': 'prg'}

def _body_outputs(body, inputs, outputs, constants):
    """{output parameter: (SET|WRT, [(input parameter, negated)])}, only where the body proves it."""
    expr = None; stack = []; found = {}; bad = set()
    for tok in body:
        op = tok[0].upper(); arg = tok[1] if len(tok) > 1 else ''
        if op.startswith(('JMP', 'LBL', 'CALL', 'COM')) or op == 'LBL' or len(tok) > 1 and arg.upper() == 'LBL': return {}
        neg = op.endswith('.NOT')
        if op in ('RD', 'RD.NOT', 'AND', 'AND.NOT'):
            term = [] if arg in constants and not neg else [(arg, neg)] if arg in inputs else None
            base = [] if op.startswith('RD') else expr
            expr = None if term is None or base is None else base + term
        elif op == 'PUSH': stack.append(expr)
        elif op == 'POP': expr = stack.pop() if stack else None
        elif op in ('SET', 'WRT', 'RST', 'WRT.NOT'):
            if arg in outputs:
                if expr is None or op in ('RST', 'WRT.NOT') or arg in found: bad.add(arg)
                found[arg] = (op, expr)
        else: expr = None
    return {k: v for k, v in found.items() if k not in bad}

def block_bodies(lines):
    """{TYPE: ([parameter names in call order], proven outputs, number of inputs)} from the FB definitions (section 3-0)."""
    out = {}; sec = None; name = None; part = None; p = body = last = None
    for raw in lines:
        s = raw.strip(); m = SECTION.match(s)
        if m: sec = m.group(1).upper(); continue
        if sec != '3-0': continue
        s = s.split(';', 1)[0].strip()
        if not s: continue
        tok = s.split()
        if tok[0] == '$FB_NAME' and len(tok) > 1:
            name = tok[1]; p = {'in': [], 'inout': [], 'out': [], 'extern': []}; const = set(); body = []; part = None
        elif name is None: continue
        elif tok[0] in FB_SECTION: part = FB_SECTION[tok[0]]
        elif tok[0] == '$END_FB_DEF':
            if 'EN' in p['in']:
                proven = _body_outputs(body, set(p['in']) - {'EN'}, set(p['inout'] + p['out']) - {'ENO'}, const)
                out[name.upper()] = (p['in'] + p['inout'] + p['out'], proven, len(p['in']))
            name = None
        elif tok[0].startswith('$END_FB'): part = None
        elif part == 'prg':
            if not tok[0].startswith('$'): body.append(tok)
        elif part and tok[0].startswith('$'):
            if part == 'extern' and re.search(r'always logical 1|immer logisch 1', s, re.I): const.add(last)
        elif part and len(tok) > 1: last = tok[0]; p[part].append(last)
    return out

def is_symbolic(text):
    head = text[:400000]
    return bool(re.search(r'^%@2-D', head, re.M)) and bool(re.search(r'^\S+\s+[A-Z]{1,2}\d*(?:\.[0-7])?:BOOL\s*$', head, re.M))

def _addr(area, num, bit):
    return area + str(int(num)) + ('' if bit is None else '.' + bit)

MERGED = re.compile(r'^(.*;<[^>]*>\s*"[^"]*?)\s{6,}((?:RD|AND|OR|WRT|SET|RST|PUSH|POP|RDPT|ANDPT|ORPT|RDNT|ANDNT|ORNT)(?:\.[A-Z]+)*(?:\s{2,}.*)?\s*)$')

def _split_merged(lines):
    """ANSI export can cut a comment at a non-ANSI character and glue the next instruction
    onto the same line. Split it back; both parts keep the original line number."""
    out, merged = [], 0
    for i, raw in enumerate(lines, 1):
        parts = []
        m = MERGED.match(raw)
        while m:
            parts.append(m.group(1)); raw = '               ' + m.group(2); merged += 1
            m = MERGED.match(raw)
        out.extend((i, x) for x in parts + [raw])
    return out, merged

def convert(text):
    """Return (lines, extra) where lines = [(line_no, section, text, raw)] and extra holds
    symbols, FB output writes and warnings."""
    numbered, merged = _split_merged(text.splitlines())
    lines = [r for _, r in numbered]
    sec = None
    symbols = {}       # address -> "NAME 'english' 'german'"
    by_name = {}       # NAME -> address (real or virtual)
    local_kind = {}
    virtual = [0, 0]   # next VL byte, next bit
    out, fb_writes, warnings = [], [], []
    # ---------- pass 1: symbol table ----------
    cur = None
    for i, raw in numbered:
        s = raw.strip()
        m = SECTION.match(s)
        if m: sec = m.group(1).upper(); cur = None; continue
        if s == '%': sec = None; cur = None; continue
        if not sec or not sec.startswith('2'): continue
        m = SYM_LINE.match(raw.rstrip())
        if m:
            name, area, num, bit, typ = m.groups()
            if num is None:  # local symbol without fixed address
                if typ.upper() == 'BOOL':
                    a = f'VL{virtual[0]}.{virtual[1]}'
                    virtual[1] += 1
                    if virtual[1] == 8: virtual = [virtual[0] + 1, 0]
                else:
                    if virtual[1]: virtual = [virtual[0] + 1, 0]
                    a = f'VL{virtual[0]}'; virtual[0] += 1
                local_kind[name.upper()] = area
            else:
                a = _addr(area, num, bit)
            by_name[name.upper()] = a
            symbols[a] = name
            cur = a
            continue
        c = re.match(r"^\$(\d)\s+'(.*)'\s*$", s)
        if c and cur and c.group(1) in ('1', '2'):
            symbols[cur] += f" '{c.group(2)}'"
    for a, v in list(symbols.items()):
        if a.startswith('VL'): symbols[a] = v + " '[local, no fixed address]'"
    # ---------- pass 2: ladder ----------
    sec = None; in_comment = False; fb = None; arg_state = None; pending_params = 0
    def operand(tok, raw):
        m = COMMENT_ADDR.search(raw)
        if m and m.group(2) is not None:
            return _addr(m.group(1), m.group(2), m.group(3))
        if tok.upper() in by_name: return by_name[tok.upper()]
        t = tok.upper().lstrip('%')   # direct address parameter, e.g. %R6446
        if re.fullmatch(r'[A-Z]{1,2}\d+(?:\.[0-7])?', t): return _addr(*re.fullmatch(r'([A-Z]{1,2})(\d+)(?:\.([0-7]))?', t).groups())
        return None
    depth = 0
    bodies = {**KNOWN_BODIES, **{k: v for k, v in block_bodies(lines).items() if v[1]}}
    calls = {}; begin = None; logic = []; blocks = {}    # index of $FB_ARGIN -> (type, instance) when the block can be opened
    for n, (i, raw) in enumerate(numbered):
        t = raw.split(';', 1)[0].split()
        if not t: continue
        if t[0] == '$FB_ARGIN': begin = n; logic = []
        elif begin is not None and re.fullmatch(r'\$ARG\d+_BEGIN', t[0]): logic.append(int(t[0][4:-6]))
        elif begin is not None and t[0] == '$FB_CALL':
            b = bodies.get(t[2].upper()) if len(t) > 2 else None
            if b and all(k <= len(b[0]) and b[0][k - 1] == 'EN' for k in logic): calls[begin] = (b, t[2], t[1])
            begin = None
    for n, (i, raw) in enumerate(numbered):
        s = raw.strip()
        m = SECTION.match(s)
        if m: sec = m.group(1).upper(); fb = None; depth = 0; continue
        if s == '%': sec = None; continue
        if not sec or not sec.startswith('3') or sec == '3-0': continue
        if in_comment:
            if '*)' in s: in_comment = False
            continue
        if s.startswith('(*'):
            if '*)' not in s: in_comment = True
            continue
        if not s or s.startswith(';') or s.startswith('*'): continue
        # A net comment can start at the end of an instruction line: '... "text (*'
        if '(*' in s and s.rfind('*)') < s.rfind('(*'): in_comment = True
        code = s.split(';', 1)[0].strip()
        if not code: continue
        tok = code.split()
        # ----- function block call structure -----
        if tok[0] == '$FB_ARGIN':
            fb = {'line': i, 'deps': [], 'instance': '', 'type': '', 'open': calls.get(n), 'args': {}, 'outs': [], 'virtual': {}}; arg_state = 'in'; continue
        if tok[0] == '$END_FB_ARGIN': arg_state = None; continue
        if tok[0] == '$FB_CALL':
            if fb is None: fb = {'line': i, 'deps': [], 'instance': '', 'type': '', 'open': None, 'args': {}, 'outs': [], 'virtual': {}}
            fb['instance'] = tok[1] if len(tok) > 1 else ''; fb['type'] = tok[2] if len(tok) > 2 else ''
            fb['call_line'] = i
            continue
        if tok[0] == '$FB_DEF': arg_state = 'def'; continue
        if tok[0] == '$END_FB_DEF': arg_state = None; continue
        if tok[0] == '$FB_ARGOUT': arg_state = 'out'; continue
        if tok[0] == '$END_FB_ARGOUT':
            if fb and fb['outs']:      # opened block: the proven outputs, those with an extra input first
                for extra, op, a, k, r in sorted(fb['outs'], key=lambda o: not o[0]):
                    if extra: out.append((k, '3', 'PUSH', r)); out.extend((k, '3', f"AND{'.NOT' if neg else ''} {x}", r) for x, neg in extra)
                    out.append((k, '3', f'{op} {a}', r))
                    if extra: out.append((k, '3', 'POP', r))
            arg_state = None; fb = None; depth = 0; continue
        if arg_state == 'def': continue
        if tok[0].startswith('$'):
            if arg_state == 'out' and fb is not None and len(tok) > 1:
                a = operand(tok[1], raw)
                proven = None
                if a and fb.get('open') and fb.get('rung'):
                    names, outputs, inputs = fb['open'][0]      # $ARG numbers differ between ARGIN and ARGOUT: match in/out parameters by address
                    same = [outputs.get(names[k - 1]) for k, x in fb['args'].items() if x == a and 0 < k <= len(names) and names[k - 1] != 'EN']
                    k = int(re.sub(r'\D', '', tok[0]) or 0)
                    if not same and k >= 2: same = [outputs.get(x) for x in names[inputs + k - 2:inputs + k - 1]]   # ARGOUT: ENO, then in/out in order
                    proven = same[0] if same and all(x == same[0] for x in same) else None
                    if proven:
                        extra = [(fb['args'].get(names.index(x) + 1), neg) for x, neg in proven[1]]
                        if all(x and '.' in x for x, _ in extra) and '.' in a: fb['outs'].append((extra, proven[0], a, i, raw)); continue
                if a and not re.fullmatch(r'[-+]?\d+', tok[1]):
                    fb_writes.append({'address': a, 'line': i, 'instance': fb['instance'], 'type': fb['type'],
                                      'param': tok[0][1:], 'deps': list(dict.fromkeys(fb['deps'])), 'raw': raw})
            elif arg_state == 'in' and fb is not None and len(tok) > 1:
                a = operand(tok[1], raw)
                if a and not re.fullmatch(r'[-+]?\d+', tok[1]):
                    fb['deps'].append(a); k = int(re.sub(r'\D', '', tok[0]) or 0); fb['args'][k] = a
                    if fb['open'] and k and fb['open'][0][0][k - 1:k] == ['EN'] and '.' in a:
                        out.append((i, '3', f'@{i}:', raw)); out.append((i, '3', f'RD {a}', raw)); fb['rung'] = i; blocks[i] = fb['open'][1:]
            elif arg_state == 'in' and fb is not None and fb['open'] and tok[0].endswith('_BEGIN'): depth = 0
            continue
        if arg_state == 'in':
            # Logic that feeds an FB input: keep only the signals read; the FB itself is opaque.
            op = EDGE.get(tok[0].upper(), tok[0].upper())
            if op.startswith(('RD', 'AND', 'OR')) and len(tok) > 1:
                a = operand(tok[1], raw)
                if a: fb['deps'].append(a)
            if not (fb and fb['open']): continue
            if op == 'WRT' and len(tok) > 1 and tok[1].upper() == 'EN': continue
            if op in ('RD', 'RD.NOT') and depth == 0 and not fb.get('rung'): fb['rung'] = i; blocks[i] = fb['open'][1:]
        # ----- subprogram boundaries -----
        if len(tok) >= 2 and tok[1].upper() == 'SP':
            m = COMMENT_ADDR.search(raw)
            p = _addr(m.group(1), m.group(2), None) if m and m.group(2) else 'P0'
            out.append((i, '3', 'SUB 71', raw)); out.append((i, '3', p, f'{p} ; ({tok[0]})'))
            continue
        if tok[0].upper() == 'SPE': out.append((i, '3', 'SUB 72', raw)); depth = 0; continue
        if re.fullmatch(r'%?L\d+', tok[0], re.I) and len(tok) > 1 and tok[1].upper() == 'LBL':
            out.append((i, '3', 'SUB 69', raw)); continue
        if tok[0].upper() in ('END', 'END1', 'END2', 'END3'):
            out.append((i, '3', tok[0].upper(), raw)); continue
        op = tok[0].upper()
        if op in EDGE:
            warnings.append(f'line {i}: {op} edge contact treated as level contact ({EDGE[op]})')
            op = EDGE[op]
        if op in CONTACT:
            a = operand(tok[1], raw) if len(tok) > 1 else None
            if a is None and arg_state == 'out' and fb is not None and len(tok) > 1 and op.startswith('RD'):
                a = fb['virtual'].get(tok[1])      # output of the block just called, used as a contact
                if a is None:
                    a = fb['virtual'][tok[1]] = f'VL{virtual[0]}.{virtual[1]}'; virtual[1] += 1
                    if virtual[1] == 8: virtual = [virtual[0] + 1, 0]
                    symbols[a] = f"{fb['instance']}.{tok[1]} 'output {tok[1]} of block {fb['type']}'"
            if op in ('RD', 'RD.NOT') and depth == 0:
                out.append((i, '3', f'@{i}:', raw))   # rung start: original line, not a net number
            if op in ('RD.STK', 'RD.STK.NOT'): depth += 1
            out.append((i, '3', f'{op} {a}' if a else code, raw)); continue
        if op in STACK:
            depth = depth + 1 if op == 'PUSH' else max(depth - 1, 0)
            out.append((i, '3', op, raw)); continue
        number = len(tok) == 1 and re.fullmatch(r'[-+]?\d+(?:\.\d+)?', tok[0]) and not COMMENT_ADDR.search(raw)   # a constant, even if a symbol is called "0"
        if len(tok) == 1 and not number and op not in SUB_CODE and (COMMENT_ADDR.search(raw) or op in by_name):
            a = operand(tok[0], raw)          # parameter given as a symbol: DP_INPUT_100 ;<R1300 >
            if a: out.append((i, '3', a, raw)); continue
        if op in SUB_CODE or re.fullmatch(r'[A-Z][A-Z0-9_]*', op) and len(tok) == 1:
            out.append((i, '3', f'SUB {SUB_CODE.get(op, op)}', raw))
            depth = 0  # functional instructions consume their control inputs (incl. RD.STK)
            if len(tok) > 1:  # inline parameter: CALL FC270 ;<P1270>, JMPB label
                a = operand(tok[1], raw)
                if a and not a.startswith(('L', 'VL')) or (a and op in ('CALL', 'CALLU')):
                    out.append((i, '3', a, raw))
            continue
        if len(tok) == 1 and (re.fullmatch(r'[-+]?\d+(?:\.\d+)?', tok[0]) or operand(tok[0], raw)):
            v = tok[0] if re.fullmatch(r'[-+]?\d+(?:\.\d+)?', tok[0]) else operand(tok[0], raw)
            out.append((i, '3', v, raw)); continue
        out.append((i, '3', code, raw))
    sym_lines = [(0, '2', f'{a} {v}', f'{a} {v}') for a, v in symbols.items() if '.' in a]
    if merged: warnings.append(f'{merged} instructions were glued to a cut comment in the export (non-ANSI text) and were split back')
    return sym_lines + out, {'fb_writes': fb_writes, 'warnings': warnings, 'locals': len(local_kind), 'merged': merged, 'blocks': blocks}
