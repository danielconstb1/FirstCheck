"""Alarms raised by the NC programs (SETAL) of a SINUMERIK machine, with the block number and the conditions around it.

Folder NC of the machine: *.ARC / *.SPF / *.MPF / *.DEF copied from the backup. Texts: oem_alarms_sve / _eng / _deu.ts.
Files are only read.
"""
import html, re
from pathlib import Path

LANGUAGES = (('SWE', 'sve'), ('ENG', 'eng'), ('GER', 'deu'))
HEAD = re.compile(r'^%_N_(\w+)_(SPF|MPF|DEF)\s*$', re.M)
SETAL = re.compile(r'\bSETAL\s*\(\s*(\d+)', re.I)
DEFINE = re.compile(r'^\s*(?:N\d+\s*)?DEFINE\s+(\w+)\s+AS\s+(.+)$', re.I)
PLC_DATA = re.compile(r"(?:ITOR\s*)?\(*\s*\$A_DB([BWDR])\[(\d+)\]\s*(?:B_AND\s*'B([01]+)'\s*\)*\s*(?:/\s*\d+)?)?[\s)]*", re.I)      # read from the PLC
SIZE = {'B': 1, 'W': 2, 'D': 4, 'R': 4}
OLD_COPY = re.compile(r'_(?:OLD|\d{6})$', re.I)      # TOOL_LOADER_C3_OLD next to TOOL_LOADER_C3
MAX_PLACES = 200

def split_comment(line):
    """(code, comment): ';' inside a string is not a comment."""
    quoted = False
    for i, c in enumerate(line):
        if c == '"': quoted = not quoted
        elif c == ';' and not quoted: return line[:i].strip(), line[i:].strip('; >=#-\t\r')
    return line.strip(), ''

def programs(folder):
    """{name: lines}; an old copy is left out when the program itself is there."""
    out = {}
    for p in sorted(Path(folder).rglob('*')) if Path(folder).is_dir() else ():
        if p.suffix.upper() not in ('.ARC', '.SPF', '.MPF', '.DEF'): continue
        text = p.read_bytes().decode('cp1252', 'replace').replace('\r', ''); heads = list(HEAD.finditer(text))
        for m, following in zip(heads, heads[1:] + [None]):
            name = m[1] if m[1] not in out else f'{m[1]}.{m[2]}'
            out[name] = text[m.end():following.start() if following else None].split('\n')
    return {n: v for n, v in out.items() if not (OLD_COPY.search(n) and OLD_COPY.sub('', n) in out)}

def places(lines):
    """[(alarm number, place)] of one program. 'if' = conditions of the IF / WHILE blocks around the line, outermost first."""
    out, stack, note, last = [], [], '', ''
    for raw in lines:
        code, comment = split_comment(raw)
        if re.match(r'N\d+\b|.*\b(?:SETAL|WHEN|GOTO[FB]?|ENDIF)\b', comment): comment = ''      # a line of code that was switched off
        m = re.match(r'N(\d+)\s*', code, re.I)
        if m: last = 'N' + m[1]; code = code[m.end():]
        if not code: note = comment or note; continue
        word = re.match(r'\w*', code)[0].upper(); rest = ' '.join(code[len(word):].split())
        if word == 'IF' and not re.search(r'\bGOTO[FBCS]?\b', code, re.I): stack.append(['IF', rest])
        elif word == 'ELSE' and stack and stack[-1][0] == 'IF': stack[-1][1] = f'NOT ({stack[-1][1]})'
        elif word == 'WHILE': stack.append(['WHILE', rest])
        elif word in ('FOR', 'LOOP', 'REPEAT'): stack.append([word, ''])
        elif word in ('ENDIF', 'ENDWHILE', 'ENDFOR', 'ENDLOOP', 'UNTIL'):
            if stack: stack.pop()
        for a in SETAL.finditer(code):
            when = re.search(r'\bWHEN(?:EVER)?\b(.*?)\bDO\b', code, re.I); when = ' '.join(when[1].split()) if when else ''
            out.append((a[1], {'n': last, 'if': [c for _, c in stack if c], 'when': '' if when.upper() in ('TRUE', '(TRUE)') else when, 'note': comment or note}))
        note = ''
    return out

def texts(folder):
    out = {}
    for lang, end in LANGUAGES:
        for p in Path(folder).glob(f'oem_alarms_{end}.ts') if Path(folder).is_dir() else ():
            found = re.findall(r'<source>(\d+)/NCK</source>\s*<translation>(.*?)</translation>', p.read_text('utf-8', 'replace'), re.S)
            out[lang] = {n: ' '.join(re.sub(r'\s*(?:=+>+\s*)?\b(?:kanal|channel)\s*%1.*$', '', html.unescape(t), flags=re.S | re.I).split()) for n, t in found if t.strip()}
        out.get(lang, {}).update({n: '' for n, t in out.get(lang, {}).items() if not re.search(r'\w', t)})
    return out

def values(lines):
    """{NAME: number} of the program's own definitions (DEF REAL eTol=0.2); a name that the program writes again is left out."""
    out, again = {}, set()
    for line in lines:
        code = split_comment(line)[0]; m = re.match(r'(?:N\d+\s*)?DEF\s+(?:REAL|INT)\s+(.+)$', code, re.I)
        if m: out.update({n.upper(): v for n, v in re.findall(r'(\w+)\s*=\s*([-+]?\d+(?:\.\d+)?)\s*(?=,|$)', m[1])})
        else: again.update(n.upper() for n in re.findall(r'(?<![\w$\]])(\w+)\s*=(?!=)', code))
    return {n: v for n, v in out.items() if n not in again}

def plc_address(definition, fast_data):
    """"($A_DBB[32] B_AND 'B00001000')/8" -> 'DB209.DBX32.3' with the copies PLC -> NC (FC21) of the PLC program; '' when they do not say it."""
    m = PLC_DATA.fullmatch(definition.strip())
    if not m: return ''
    kind, n, mask = m[1].upper(), int(m[2]), m[3]; found = set()
    if mask and kind != 'B': return ''      # which byte of the word holds the bit is not certain
    for job, source, target, *_ in fast_data:
        if job == 4 and source and source[0] == 'DB' and target is not None and target <= n and n + SIZE[kind] <= target + source[3]: found.add((source[1], source[2] + n - target))
    if len(found) != 1: return ''
    db, byte = found.pop()
    return f"DB{db}.DBX{byte}.{len(mask) - 1 - mask.index('1')}" if mask and mask.count('1') == 1 else f"DB{db}.DB{'D' if kind == 'R' else kind}{byte}"

def read(folder, text_folder, fast_data=()):
    """Alarm rows of the NC programs. The address NC<number> is only a name for this alarm."""
    code = programs(folder); names = {}; found = {}; tx = texts(text_folder)
    for lines in code.values():
        for line in lines:
            m = DEFINE.match(split_comment(line)[0])
            if m: names[m[1].upper()] = ' '.join(m[2].split())
    for program, lines in code.items():
        for number, place in places(lines): found.setdefault(number, []).append({'program': program, **place})
    own = {p: values(lines) for p, lines in code.items()}; rows = []
    machine = {n.upper() for lines in code.values() for line in lines for m in [re.match(r'(?:N\d+\s*)?DEF\s+(?:NCK|CHAN)\s+(?:\w+\s+)*?(?:REAL|INT)\s+(.+)$', split_comment(line)[0], re.I)] if m for n in re.findall(r'(\w+)(?:\[[^\]]*\])?\s*(?=,|=|$)', m[1])}
    for number, where in sorted(found.items(), key=lambda t: int(t[0])):
        tr = {lang: tx[lang][number] for lang, _ in LANGUAGES if tx.get(lang, {}).get(number)}
        used = dict.fromkeys(w for p in where for c in p['if'] + [p['when']] for w in re.findall(r'[A-Za-z_]\w+', c))
        seen = {w: {p['program']: own[p['program']][w.upper()] for p in where if w.upper() in own[p['program']] and any(w in re.findall(r'\w+', c) for c in p['if'] + [p['when']])} for w in used if w.upper() not in names}
        plc = {w: a for w in used if w.upper() in names and (a := plc_address(names[w.upper()], fast_data))}
        rows.append({'address': 'NC' + number, 'number': number, 'message': tr.get('SWE') or tr.get('ENG') or tr.get('GER', ''), 'raw_message': tr.get('ENG', ''), 'file': where[0]['program'], 'line': int(where[0]['n'][1:] or 0),
                     'source_kind': 'NC program', 'nc': where, 'nc_names': {w: names[w.upper()] for w in used if w.upper() in names}, 'nc_plc': plc, 'nc_values': {w: v for w, v in seen.items() if v}, 'nc_machine': [w for w in used if w.upper() in machine and w.upper() not in names and not seen.get(w)], **({'translations': tr} if tr else {})})
    return rows

def signal_text(name, address, symbols):
    """The PLC comment of the signal, else its name."""
    m = re.search(r"'(.*)'\s*$", symbols.get(address, '')); text = m[1].strip(' .:') if m else ''
    return text or name

def summary_lines(row, symbols={}):
    where = row['nc']; n = len(where); plc = row.get('nc_plc') or {}; rest = {k: v for k, v in row.get('nc_names', {}).items() if k not in plc}
    out = ['RAISED BY AN NC PROGRAM (not by the PLC)',
           'The machine shows the NC block after the text (example: sats N15800). Look for the same number below, or the closest one before it.']
    if plc: out += ['', 'SIGNALS FROM THE PLC (see Ladder)'] + [f'  {a}  {signal_text(k, a, symbols)}' + (f'  ({k})' if signal_text(k, a, symbols) != k else '') for k, a in plc.items()]
    if row.get('nc_values') or row.get('nc_machine'):
        out += ['', 'VALUES']; seen = [f'{k} = ' + (next(iter(v.values())) if len(set(v.values())) == 1 else ' / '.join(f'{x} ({p})' for p, x in v.items())) for k, v in row.get('nc_values', {}).items()]
        if seen: out.append('  ' + ',  '.join(seen))
        if row.get('nc_machine'): out.append('  Set on the machine, read them there: ' + ', '.join(row['nc_machine']))
    out += ['', f"PLACES IN THE NC PROGRAMS ({n})"]
    for p in where[:MAX_PLACES]:
        out.append(f"  {p['n']}  |  {p['program']}" + (f"  |  program comment: {p['note']}" if p['note'] else ''))
        conditions = p['if'] + ([p['when']] if p['when'] else [])
        out += [f"      {'when' if i == 0 else 'and '} {c}" for i, c in enumerate(conditions)] or ['      no condition around this line; the program flow leads to it']
    if n > MAX_PLACES: out.append(f'  ... {n - MAX_PLACES} more places.')
    if rest: out += ['', 'OTHER NAMES (definitions of the NC)'] + [f'  {k} = {v}' for k, v in rest.items()]
    if '$A' in ' '.join(c for p in where for c in p['if'] + [p['when']]) + ' '.join(rest.values()): out += ['', '$AA_IM[axis] = actual position of the axis.  $AC_TIME = seconds since the NC block started.  $A_IN / $A_DBB = signal given to the NC.']
    return out
