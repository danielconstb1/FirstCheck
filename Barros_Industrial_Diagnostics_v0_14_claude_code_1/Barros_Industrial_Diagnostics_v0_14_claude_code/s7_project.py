"""Reads a SIMATIC Manager (STEP 7 V5) project folder: symbols, blocks, declarations, network titles. The project is only read."""
import re, struct
from pathlib import Path
from s7_code import decode

KINDS = {'00008': 'OB', '00012': 'FC', '00014': 'FB'}
SIZES = {'BOOL': 0, 'BYTE': 1, 'CHAR': 1, 'WORD': 2, 'INT': 2, 'DATE': 2, 'S5TIME': 2, 'TIMER': 2, 'COUNTER': 2, 'BLOCK_DB': 2, 'BLOCK_FC': 2, 'BLOCK_FB': 2, 'BLOCK_SDB': 2,
         'DWORD': 4, 'DINT': 4, 'REAL': 4, 'TIME': 4, 'TIME_OF_DAY': 4, 'TOD': 4, 'POINTER': 6, 'DATE_AND_TIME': 8, 'DT': 8, 'ANY': 10}

def dbf(path):
    b = Path(path).read_bytes(); n, head, width = struct.unpack('<IHH', b[4:12]); fields = []; o = 32
    while b[o] != 13: fields.append((b[o:o + 11].split(b'\0')[0].decode('latin1'), b[o + 16])); o += 32
    for i in range(n):
        r = b[head + i * width:head + (i + 1) * width]
        if len(r) < width or r[:1] == b'*': continue
        d = {}; q = 1
        for name, size in fields: d[name] = r[q:q + size]; q += size
        yield d

class Memo:
    def __init__(self, path): self.b = Path(path).read_bytes(); self.size = struct.unpack('<H', self.b[20:22])[0] or 512
    def get(self, ref):
        ref = ref.strip(b' \0')
        if not ref: return b''
        o = int(ref) * self.size; h = self.b[o:o + 8]
        return self.b[o + 8:o + struct.unpack('<I', h[4:8])[0]] if h[:4] == b'\xff\xff\x08\x00' else b''

def _text(v): return v.decode('cp1252', 'replace').strip(' \0')

class Declaration:
    """Variables of a block or data block: [(section, name, type text, comment)] and their addresses."""
    def __init__(self, text):
        self.items = []; stack = [('', self.items)]; section = ''; code = ''; note = ''
        for line in text.replace('\r', '').split('\n'):
            line, _, cm = line.partition('//'); note = note or cm.strip(); code = (code + ' ' + re.sub(r'\{[^}]*\}', '', line).strip()).strip()
            while code:
                m = re.match(r'(VAR(?:_\w+)?)\b(?!\s*:)\s*', code)
                if m: section = m[1]; code = code[m.end():]; note = ''; continue
                m = re.match(r'END_VAR\b\s*;?\s*', code)
                if m: code = code[m.end():]; note = ''; continue
                m = re.match(r'STRUCT\b\s*', code)          # body of a data block or data type
                if m: code = code[m.end():]; note = ''; stack.append(('', stack[-1][1])); continue
                m = re.match(r'END_STRUCT\b\s*;?\s*', code)
                if m:
                    code = code[m.end():]; note = ''
                    if len(stack) > 1: stack.pop()
                    continue
                m = re.match(r'("[^"]*"|\w+)\s*:\s*((?:ARRAY\s*\[[^\]]*\]\s*OF\s+)*)STRUCT\b\s*', code, re.I)
                if m:
                    child = []; stack[-1][1].append((section, m[1].strip('"'), (m[2], child), note)); stack.append(('', child)); code = code[m.end():]; note = ''; continue
                m = re.match(r'("[^"]*"|\w+)\s*:\s*([^;]*);\s*', code)
                if m:
                    stack[-1][1].append((section, m[1].strip('"'), re.sub(r'\s*:=.*', '', m[2]).strip(), note)); code = code[m.end():]; note = ''; continue
                break
            if not code: note = ''

    def layout(self, types=None, temp=False):
        """{(byte, bit or None): (path, comment, type)}; temp: the L stack instead of the instance data."""
        out = {}; pos = [0, 0]; last = None
        for section, name, typ, note in self.items:
            if (section == 'VAR_TEMP') != temp: continue
            if section != last: _even(pos); last = section
            _place(out, pos, name, typ, note, types or {}, section == 'VAR_IN_OUT')
        return out

    def parameters(self): return [(s, n, t if isinstance(t, str) else 'STRUCT', c) for s, n, t, c in self.items if s in ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_RETURN')]

def _byte(pos):
    if pos[1]: pos[0] += 1; pos[1] = 0

def _even(pos):
    _byte(pos); pos[0] += pos[0] & 1

def _place(out, pos, path, typ, note, types, by_reference=False, depth=0):
    if depth > 12 or pos[0] > 0xFFFF: return
    if isinstance(typ, tuple):
        array, child = typ
        if array: return _array(out, pos, path, re.findall(r'\[([^\]]*)\]', array), ('', child), note, types, depth, by_reference)
        if by_reference: _even(pos); pos[0] += 6; return
        _even(pos)
        for _, n, t, c in child: _place(out, pos, f'{path}.{n}' if path else n, t, c or note, types, False, depth + 1)
        return _even(pos)
    m = re.match(r'ARRAY\s*\[([^\]]*)\]\s*OF\s+(.*)', typ, re.I | re.S)
    if m: return _array(out, pos, path, [m[1]], m[2].strip(), note, types, depth, by_reference)
    m = re.match(r'(UDT|FB|SFB)\s*(\d+)$', typ, re.I)
    if m:
        _even(pos)
        if by_reference: pos[0] += 6; return
        d = types.get((m[1].upper(), int(m[2])))
        if d is None: raise ValueError(f'unknown type {typ}')      # the following addresses would be wrong
        last = None
        for s, n, t, c in d.items:
            if s == 'VAR_TEMP': continue
            if s != last: _even(pos); last = s
            _place(out, pos, f'{path}.{n}' if path else n, t, c or note, types, s == 'VAR_IN_OUT', depth + 1)
        return _even(pos)
    m = re.match(r'STRING\s*(?:\[\s*(\d+)\s*\])?', typ, re.I)
    if m:
        _even(pos)
        if by_reference: pos[0] += 6; return
        out[(pos[0], None)] = (path, note, typ); pos[0] += int(m[1] or 254) + 2; return _even(pos)
    size = SIZES.get(typ.upper().split()[0] if typ else '')
    if size is None: raise ValueError(f'unknown type {typ}')
    if by_reference and size > 4: size = 6
    if size == 0:
        out[(pos[0], pos[1])] = (path, note, 'BOOL'); pos[1] += 1
        if pos[1] == 8: pos[0] += 1; pos[1] = 0
        return
    (_byte if size == 1 else _even)(pos); out[(pos[0], None)] = (path, note, typ.upper()); pos[0] += size

def _array(out, pos, path, ranges, typ, note, types, depth, by_reference):
    _even(pos)
    if by_reference: pos[0] += 6; return
    dims = [tuple(int(v) for v in r.split('..')) for x in ranges for r in x.split(',')]
    def walk(k, index):
        if k == len(dims):
            return _place(out, pos, f"{path}[{','.join(map(str, index))}]", typ, note, types, False, depth + 1)
        for i in range(dims[k][0], dims[k][1] + 1): walk(k + 1, index + [i])
        if typ == 'BOOL' or typ in ('BYTE', 'CHAR'): _even(pos)
    walk(0, []); _even(pos)

class Block:
    def __init__(self, kind, number, row, declaration, titles):
        self.name = f'{kind}{number}'; self.kind = kind; self.number = number; self.protected = row['PASSWORD'].strip(b' \0') == b'3'
        self.code = decode(row['code']); self.declaration = declaration; self.title, self.network_titles, *notes = titles; self.network_notes = notes[0] if notes else []
        self.lengths = row['lengths']

    def networks(self):
        """[(first index, last index + 1, title)]"""
        ends = []; e = 0
        for n in self.lengths: e += n; ends.append(e)
        out = []; start = 0; k = 0
        for i, ins in enumerate(self.code):
            if k < len(ends) - 1 and ins.at >= ends[k]:
                out.append((start, i)); start = i; k += 1
                while k < len(ends) - 1 and ins.at >= ends[k]: out.append((i, i)); k += 1
        out.append((start, len(self.code)))
        return [(a, b, self.network_titles[j] if j < len(self.network_titles) else '') for j, (a, b) in enumerate(out)]

def _lengths(info):
    n = struct.unpack('<H', info[:2])[0] if len(info) > 1 else 0
    return list(struct.unpack(f'<{n}H', info[2:2 + 2 * n])) if len(info) >= 2 + 2 * n else []

def _titles(text, title, info):
    """Block title, the title of each network and its comment."""
    head = title[3:].split(b'\0')[0].decode('cp1252', 'replace').strip() if title[:1] == b'\x03' else ''; out = []; notes = []; o = 0
    for n in _lengths(info):
        t = text[o:o + n]; o += n; v = t[6:].split(b'\0') if t[:1] == b'\x06' else [b'']
        out.append(v[0].decode('cp1252', 'replace').strip()); notes.append(v[1].decode('cp1252', 'replace').strip() if len(v) > 1 else '')
    return head, out, notes

class Project:
    def __init__(self, root):
        root = Path(root); found = []
        for p in root.glob('ombstx/offline/*/SUBBLK.DBF'): found.append((sum(1 for _ in dbf(p)), p))
        if not found: raise ValueError(f'No SIMATIC blocks in {root}')
        self.folder = max(found)[1]; memo = Memo(self.folder.with_suffix('.DBT')); parts = {}
        for r in dbf(self.folder): parts[(_text(r['SUBBLKTYP']), int(_text(r['BLKNUMBER']) or 0))] = r
        def raw(t, n, col='MC5CODE'): return memo.get(parts[(t, n)][col]) if (t, n) in parts else b''
        self.symbols = {}; lists = []
        for p in root.glob('YDBs/*/SYMLIST.DBF'): lists.append((sum(1 for _ in dbf(p)), p))
        for r in dbf(max(lists)[1]) if lists else ():
            a = ' '.join(_text(r['_OPIEC']).split())
            if a: self.symbols[a.replace(' ', '')] = (_text(r['_SKZ']), _text(r['_COMMENT']), ' '.join(_text(r['_DATATYP']).split()))
        timer = Declaration('VAR_INPUT IN : BOOL ; PT : TIME ; END_VAR VAR_OUTPUT Q : BOOL ; ET : TIME ; END_VAR VAR STATE : BYTE ; STIME : TIME ; ATIME : TIME ; END_VAR')
        self.types = {('SFB', n): timer for n in (3, 4, 5)}; self.udt_text = {}; self.db_text = {}; self.db_data = {}; self.warnings = []
        for (t, n) in parts:
            if t == '00001': self.udt_text[n] = raw(t, n).decode('cp1252', 'replace'); self.types[('UDT', n)] = Declaration(self.udt_text[n])
            elif t == '00004': self.types[('FB', n)] = Declaration(raw(t, n).decode('cp1252', 'replace'))
            elif t == '00010': self.db_data[n] = raw(t, n) or b''      # current values of a data block
            elif t == '00006': self.db_text[n] = raw(t, n).decode('cp1252', 'replace')
        self.instance = {}
        for (t, n) in parts:
            m = re.match(rb'(S?FB)(\d+),', raw(t, n)) if t == '00066' else None
            if m: self.instance[n] = m[1].decode() + m[2].decode()
        self.blocks = {}
        for (t, n), r in parts.items():
            if t not in KINDS: continue
            kind = KINDS[t]; code = raw(t, n)
            if not code: continue
            interface = self.types.get(('FB', n)) if kind == 'FB' else Declaration(raw({'FC': '00005', 'OB': '00003'}[kind], n).decode('cp1252', 'replace'))
            tt = {'FB': '00018', 'FC': '00019', 'OB': '00017'}[kind]
            self.blocks[f'{kind}{n}'] = Block(kind, n, {'PASSWORD': r['PASSWORD'], 'code': code, 'lengths': _lengths(memo.get(r['ADDINFO']))},
                                              interface or Declaration(''), _titles(raw(tt, n), raw(tt, n, 'SSBPART'), raw(tt, n, 'ADDINFO')))
        self._db = {}

    def db_layout(self, n):
        if n not in self._db:
            text = self.db_text.get(n, ''); d = Declaration(text) if text.strip() else None
            if d is None or not d.items:
                kind = re.match(r'(UDT|FB)\s*(\d+)', re.sub(r'\s+', '', text) or self.symbols.get(f'DB{n}', ('', '', ''))[2])
                d = self.types.get((kind[1], int(kind[2]))) if kind else None
            try: self._db[n] = d.layout(self.types) if d else {}
            except (ValueError, KeyError) as e: self._db[n] = {}; self.warnings.append(f'DB{n}: names not available ({e})')
        return self._db[n]
