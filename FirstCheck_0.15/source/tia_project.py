"""Reads the XML export of a TIA Portal project (made by CH3/_tia_export from a copy). The files are only read.

Addresses are written with the number of the data block and the names inside it: DB126.Groups[2].Level_1.Motion[154].
Inputs, outputs and flags keep their absolute address: I37.0, Q4.1, M1.2, T5.
"""
import re, zipfile
from collections import namedtuple
from pathlib import Path
import xml.etree.ElementTree as ET

KIND = {'OB': 'OB', 'FB': 'FB', 'FC': 'FC', 'GlobalDB': 'DB', 'InstanceDB': 'DB', 'ArrayDB': 'DB'}
LANGUAGE = {'sv': 'SWE', 'en': 'ENG', 'de': 'GER'}
Row = namedtuple('Row', 'path kind number name language file')
Tag = namedtuple('Tag', 'address type comment')
Access = namedtuple('Access', 'scope parts')        # parts: (name, [index], slice); for a constant one text
Net = namedtuple('Net', 'number title language root')

# bits of the elementary data types in a block with standard (not optimized) access
SIZES = {'Bool': 1, **dict.fromkeys(('Byte', 'Char', 'SInt', 'USInt'), 8), **dict.fromkeys(('Word', 'Int', 'UInt', 'WChar', 'Date', 'S5Time'), 16), **dict.fromkeys(('DWord', 'DInt', 'UDInt', 'Real', 'Time', 'Time_Of_Day'), 32), **dict.fromkeys(('LWord', 'LInt', 'ULInt', 'LReal', 'LTime', 'Date_And_Time'), 64), 'DTL': 96}

def local(e): return e.tag.rpartition('}')[2]
def child(e, name): return next((x for x in e if local(x) == name), None)
def clean(name): return re.sub(r'\W+', '_', name.strip()) or '_'

def texts(e):
    """{'SWE': .., 'ENG': .., 'GER': ..} of a comment or title; empty texts and '<No value>' are left out."""
    out = {}
    for x in e.iter() if e is not None else ():
        if local(x) == 'MultiLanguageText': lang, text = x.get('Lang', ''), x.text
        elif local(x) == 'AttributeList' and child(x, 'Culture') is not None: lang, text = child(x, 'Culture').text or '', (child(x, 'Text').text if child(x, 'Text') is not None else '')
        else: continue
        text = ' '.join((text or '').split()); key = LANGUAGE.get(lang[:2])
        if key and text and text != '<No value>': out.setdefault(key, text)
    return out

def best(t, order=('ENG', 'SWE', 'GER')): return next((t[k] for k in order if t.get(k)), '')

class Members:
    """The declaration of a block: data type and comment of each name, also of the elements of an array."""
    def __init__(self): self.types, self.comments, self.sections, self.values, self.names = {}, {}, {}, {}, {}
    def read(self, interface):
        for sections in interface:
            for s in sections:
                if s.get('Name') == 'Base': continue
                for m in s:
                    if local(m) == 'Member': self.sections[clean(m.get('Name'))] = s.get('Name'); self.member(m, '')
        return self
    def member(self, m, before):
        path = before + clean(m.get('Name')); self.types[path] = m.get('Datatype', '')
        if clean(m.get('Name')) != m.get('Name'): self.names[path] = m.get('Name')
        for x in m:
            k = local(x)
            if k == 'Comment': t = texts(x); self.comments.update({path: t} if t else {})
            elif k == 'StartValue': self.values[path] = (x.text or '').strip()
            elif k == 'Subelement':
                c = child(x, 'Comment'); t = texts(c) if c is not None else {}
                if t: self.comments[path, x.get('Path')] = t
            elif k == 'Member': self.member(x, path + '.')
            elif k == 'Sections':
                for s in x:
                    for y in s:
                        if local(y) == 'Member': self.member(y, path + '.')
    def type(self, path):
        """Data type of 'a[2].b[3]': the element type when the last name has an index."""
        t = self.types.get(re.sub(r'\[[^\]]*\]', '', path), '')
        return re.sub(r'^Array\[.*?\] of ', '', t) if path.endswith(']') else t
    def comment(self, path):
        bare = re.sub(r'\[[^\]]*\]', '', path); index = ','.join(re.findall(r'\[([^\]]*)\]', path))
        return self.comments.get((bare, index)) or (self.comments.get(bare) or {})
    def _size(self, path, t):
        """(bits, alignment) of a data type in a block with standard access."""
        t = t.strip(); m = re.fullmatch(r'Array\[(-?\d+)\.\.(-?\d+)\] of (.*)', t)
        if m:
            bits, align = self._size(path, m[3]); step = 1 if m[3] == 'Bool' else -(-bits // align) * align
            return -(-(int(m[2]) - int(m[1]) + 1) * step // 16) * 16, 16
        s = re.fullmatch(r'String(?:\[(\d+)\])?', t)
        if s: return -(-(int(s[1] or 254) + 2) // 2) * 16, 16
        if t in SIZES: return SIZES[t], min(SIZES[t], 16)
        bits = self._layout(path)[1] if any(x.startswith(path + '.') for x in self.types) else None
        if bits is None: raise ValueError(t)
        return bits, 16
    def _layout(self, parent):
        """({name: first bit}, bits) of the members of a structure ('' = the whole block)."""
        before = parent + '.' if parent else ''; at = 0; out = {}
        for path, t in self.types.items():
            if not path.startswith(before) or '.' in path[len(before):]: continue
            try: bits, align = self._size(path, t)
            except ValueError: return out, None        # unknown length: the places after it are not known
            at = -(-at // align) * align; out[path] = at; at += bits
        return out, -(-at // 16) * 16
    def bit(self, path):
        """Place of one Bool in the block ('4.0'), or '' when the declaration does not tell it."""
        x = self.at(path); return x[1:] if x[:1] == 'X' else ''
    def at(self, path):
        """Place with its width: 'X4.0' (Bool), 'B6', 'W8', 'D10'; '' when the declaration does not tell it."""
        at = 0; bare = ''
        try:
            for n in path.split('.'):
                m = re.fullmatch(r'(\w+)(?:\[(-?\d+)\])?', n); at += self._layout(bare)[0][(bare + '.' if bare else '') + m[1]]; bare += ('.' if bare else '') + m[1]; t = self.types[bare]
                a = re.fullmatch(r'Array\[(-?\d+)\.\.(-?\d+)\] of (.*)', t)
                if bool(a) != (m[2] is not None): return ''
                if a: bits, align = self._size(bare, a[3]); at += (int(m[2]) - int(a[1])) * (1 if a[3] == 'Bool' else -(-bits // align) * align); t = a[3]
            return f'X{at // 8}.{at % 8}' if t == 'Bool' else {8: 'B', 16: 'W', 32: 'D'}[SIZES[t]] + str(at // 8)
        except (ValueError, KeyError, TypeError): return ''
    def bits(self, constants={}):
        """Every Bool with its full name, arrays written out."""
        def ranges(t):
            t = re.sub(r'"([^"]+)"', lambda m: constants.get(m[1], m[0]), t.partition(']')[0]) + ']' + t.partition(']')[2]; return [(int(a), int(b)) for a, b in re.findall(r'(-?\d+)\.\.(-?\d+)', t.partition(']')[0])] if t.startswith('Array[') and re.fullmatch(r'Array\[[-\d., ]+\] of .*', t) else []
        out = []
        for path, t in self.types.items():
            if re.sub(r'^Array\[.*?\] of ', '', t) != 'Bool': continue
            found = ['']; names = path.split('.')
            for i, n in enumerate(names):
                r = ranges(self.types.get('.'.join(names[:i + 1]), '')); step = [f'{"." if i else ""}{n}']
                if len(r) > 1: step = []        # a table with two indexes is not used for alarms
                elif r: step = [step[0] + f'[{k}]' for k in range(r[0][0], r[0][1] + 1)]
                found = [a + b for a in found for b in step]
                if len(found) > 40000: found = []; break
            out += found
        return out

def access(e):
    """One <Access> of a ladder network or of SCL."""
    scope = e.get('Scope', ''); s = child(e, 'Symbol'); c = child(e, 'Constant'); a = child(e, 'Address')
    if s is not None: return Access(scope, [component(x) for x in s if local(x) == 'Component'])
    if c is not None:
        v = child(c, 'ConstantValue'); return Access('Constant' if v is not None else 'NamedConstant', [(v.text or '').strip() if v is not None else c.get('Name', '')])
    if a is not None: return Access('Absolute', [(a.get('Area'), a.get('Type'), int(a.get('BlockNumber') or 0), int(a.get('BitOffset') or 0))])
    return Access(scope, [])

def component(x):
    index = []; words = []
    for y in x:
        if local(y) == 'Access': words.append(access(y))
        elif local(y) == 'Token' and y.get('Text') not in ('[', ']', '"'): words.append(y.get('Text'))
    part = []
    for w in words + [',']:
        if w == ',': index += [part] if part else []; part = []
        else: part.append(w)
    return x.get('Name', ''), index, x.get('SliceAccessModifier') or ''

class Block:
    def __init__(self, row, path):
        self.kind, self.number, self.name, self.language, self.path = KIND[row.kind], int(row.number or 0), row.name, row.language, path
        self.group = row.path; self.short = f'{self.kind}{self.number}'; self.protected = path is None and row.file.startswith('PROTECTED'); self.missing = path is None and not self.protected
        self.members = Members(); self.nets = []; self.graph = None; self.instance_of = ''; self.title = {}; self.layout = ''
        if path is None: return
        root = ET.parse(path).getroot(); block = next(x for x in root if local(x).startswith('SW.Blocks.')); attrs = child(block, 'AttributeList')
        for x in attrs:
            if local(x) == 'Interface': self.members.read(x)
            elif local(x) == 'InstanceOfName': self.instance_of = x.text or ''
            elif local(x) == 'MemoryLayout': self.layout = x.text or ''
        for x in child(block, 'ObjectList') if child(block, 'ObjectList') is not None else ():
            if local(x) == 'SW.Blocks.CompileUnit': self.unit(x)
    def unit(self, x):
        a = child(x, 'AttributeList'); source = child(a, 'NetworkSource'); lang = child(a, 'ProgrammingLanguage'); title = {}
        for m in child(x, 'ObjectList') if child(x, 'ObjectList') is not None else ():
            if m.get('CompositionName') == 'Title': title = texts(m)
        body = next(iter(source), None) if source is not None else None
        if body is not None and local(body) == 'Graph': self.graph = body
        self.nets.append(Net(len(self.nets) + 1, best(title), lang.text if lang is not None else '', body))

class TiaProject:
    def __init__(self, folder):
        self.folder = Path(folder); self.rows, self.blocks, self.dbs, self.tags, self.constants, self.warnings = [], {}, {}, {}, {}, []
        for line in (self.folder / 'list.tsv').read_text('utf-8-sig').splitlines():
            f = line.split('\t')
            if f[0] == 'BLOCK' and f[2] in KIND: self.rows.append(Row(*f[1:7]))
        for r in self.rows:
            p = self.folder / r.file.replace('\\', '/') if r.file.endswith('.xml') else None
            b = Block(r, p if p and p.exists() else None); self.blocks[r.name] = b
            if b.kind == 'DB': self.dbs[b.short] = b
            if b.missing: self.warnings.append(f"{b.short} {b.name}: not exported by TIA Portal ({r.file[:60].split(' Error')[0]}).")
        for p in sorted((self.folder / 'tags').rglob('*.xml')): self.read_tags(p)

    def read_tags(self, path):
        for x in ET.parse(path).getroot().iter():
            k = local(x)
            if k not in ('SW.Tags.PlcTag', 'SW.Tags.PlcUserConstant'): continue
            a = {local(y): (y.text or '').strip() for y in child(x, 'AttributeList')}
            if k == 'SW.Tags.PlcUserConstant': self.constants[a['Name']] = a.get('Value', ''); continue
            m = re.fullmatch(r'%?([IQMTC])([BWDL]?)(\d+)(?:\.([0-7]))?', a.get('LogicalAddress', '').replace(':P', ''))
            if m: self.tags[a['Name']] = Tag(f"{m[1]}{m[2]}{m[3]}" + (f'.{m[4]}' if m[4] else ''), a.get('DataTypeName', '').strip('"'), texts(child(x, 'ObjectList')))

    def members_of(self, address):
        """(Members, name) of a data block address."""
        db, _, path = address.partition('.'); b = self.dbs.get(db)
        return (b.members, path) if b and path else (None, '')
    def type(self, address):
        m, path = self.members_of(address); return m.type(path) if m else ''
    def comment(self, address):
        m, path = self.members_of(address); return m.comment(path) if m else {}

    def tia_name(self, address):
        """The name to search in TIA Portal: DB126.Fault[434] -> "LTLL_Alarm".Fault[434]."""
        m, path = self.members_of(address)
        if not m: return ''
        out = f'"{self.dbs[address.partition(".")[0]].name}"'; bare = ''
        for n in path.split('.'):
            k, _, i = n.partition('['); bare += ('.' if bare else '') + k; own = m.names.get(bare)
            out += '.' + (f'"{own}"' if own else k) + (_ + i)
        return out
    def absolute(self, address):
        """DB140.DBX4.0 or DB131.DBW26 for a value in a data block with standard access. An optimized block has no such address."""
        m, path = self.members_of(address); b = self.dbs.get(address.partition('.')[0])
        at = m.at(path) if m and b.layout == 'Standard' and not b.instance_of else ''
        return f'{b.short}.DB{at}' if at else ''
    def place(self, name):
        """Meaning of a list element that is chosen while the program runs, e.g. Recipe.part[j].programNr."""
        index = [x for x in re.findall(r'\[([^\]]*)\]', name) if re.search(r'[A-Za-z]', x)]
        if not index: return ''
        first, _, path = re.sub(r'\[[^\]]*\]', '', name).partition('.'); b = self.blocks.get(first); own = best(b.members.comments.get(path) or {}) if b and path else ''
        return (own + ' | ' if own else '') + f"place [{', '.join(dict.fromkeys(index))}] of a list, chosen while the program runs"

    def hmi_alarms(self):
        """[(panel alarm name, {'SWE','ENG','GER'})] of the alarm texts in the workbooks of the project texts."""
        found = {}
        for p in sorted(self.folder.glob('texts_*.xlsx')):
            for name, langs in _alarm_rows(p): found.setdefault(name, {}).update({k: v for k, v in langs.items() if k not in found.get(name, {})})
        return list(found.items())

def _alarm_rows(path):
    with zipfile.ZipFile(path) as z:
        strings = []
        with z.open('xl/sharedStrings.xml') as f:
            for _, e in ET.iterparse(f):
                if local(e) == 'si': strings.append(''.join(q.text or '' for q in e.iter() if local(q) == 't')); e.clear()
        head = None
        with z.open('xl/worksheets/sheet.xml') as f:
            for _, e in ET.iterparse(f):
                if local(e) != 'row': continue
                r = []
                for c in e:
                    v = next((q.text for q in c.iter() if local(q) == 'v'), ''); r.append(strings[int(v)] if c.get('t') == 's' and v else v or '')
                e.clear()
                if head is None: head = r; langs = [(i, LANGUAGE.get(h[:2])) for i, h in enumerate(r) if re.match(r'[a-z]{2}-[A-Z]{2}\*?$', h)]; continue
                if r[0] != '<Alarm>' or not r[1].endswith('\\Alarm text'): continue
                t = {k: ' '.join(r[i].split()) for i, k in langs if k and i < len(r) and r[i].strip() and r[i].strip() != '<No value>'}
                if t: yield r[1].split('\\')[-2], t
