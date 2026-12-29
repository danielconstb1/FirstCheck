"""Alarm texts of a WinCC flexible project (HmiEs/PROJECT_n/PROJECT_n.hmi). The file is a SQL Server database file; it is only read, page by page, without SQL Server."""
import re, struct
from collections import defaultdict
from pathlib import Path

PAGE = 8192
TEMPLATE = 2147483647      # trigger bit of the message that is only a pattern for new ones
INT, BIGINT, SMALLINT, TINYINT, BIT, GUID = 56, 127, 52, 48, 104, 36
SIZE = {INT: 4, BIGINT: 8, SMALLINT: 2, TINYINT: 1, BIT: 1, GUID: 16}
TEXT = (231, 239, 99)
NEWER = 655                # file version from which the place of a column is in sysrscols (SQL Server 2008); before that sysrowsetcolumns and syshobtcolumns
LANGUAGES = {'sv': 'SWE', 'en': 'ENG', 'de': 'GER'}
COMMON = {'sv': r'\b(?:och|ej|är|på|för|fel|nivå|säkring|skydd\w*|motorskydd|utlöst|nödstopp|låg|hög|lucka|dörr\w*|transportör|tvätt)\b',
          'en': r'\b(?:the|not|is|of|on|for|door|fault|error|fuse|emergency|stop|missing|pressed|monitoring|cylinder|pressure)\b',
          'de': r'\b(?:der|die|das|nicht|ist|und|Fehler|Störung|Sicherung|Not-?Halt|Tür\w*|fehlt|Überwachung|Druck|Zylinder|Laufzeit\w*|Endlage\w*)\b'}

class Tables:
    """The user tables of the file: rows(name) -> [{column: value}]."""
    def __init__(self, path):
        self.d = d = Path(path).read_bytes(); self.pages = defaultdict(list)
        for o in range(0, len(d) - PAGE + 1, PAGE):
            if d[o] == 1 and d[o + 1] == 1: self.pages[(struct.unpack_from('<H', d, o + 6)[0] << 48) | (struct.unpack_from('<I', d, o + 24)[0] << 16)].append(o)
        def u(f, o, t): return struct.unpack_from(t, f, o)[0]
        def system(obj): return [(f, v) for k in self.pages if (k >> 16) & 0xffffffff == obj and k >> 48 in (0, 1) for f, _, _, v in self._records(k)]
        self.rowsets = {u(f, 0, '<q'): (u(f, 9, '<i'), u(f, 13, '<i')) for f, _ in system(5)}
        self.units = defaultdict(list); self.names = {}; self.columns = defaultdict(dict); self.places = defaultdict(list)
        for f, _ in system(7):
            if f[8] == 1: self.units[u(f, 9, '<q')].append(u(f, 0, '<q'))
        for f, v in system(34):
            if v and f[13:15] == b'U ': self.names[v[0].decode('utf-16-le', 'replace')] = u(f, 0, '<i')
        for f, v in system(41):
            if v and u(f, 4, '<h') == 0: self.columns[u(f, 0, '<i')][u(f, 6, '<i')] = v[0].decode('utf-16-le', 'replace')
        if u(d, 9 * PAGE + 100, '<H') >= NEWER:
            for f, _ in system(3): self.places[u(f, 0, '<q')].append((u(f, 8, '<i'), u(f, 24, '<I') & 255, u(f, 40, '<i') & 0xffff, u(f, 44, '<i') & 0xffff, u(f, 48, '<h') if len(f) >= 50 else 0))
        else:
            number = {(u(f, 0, '<q'), u(f, 12, '<i')): u(f, 8, '<i') for f, _ in system(4) if len(f) >= 30}
            for f, _ in system(13):
                if len(f) >= 37: h, c = u(f, 0, '<q'), u(f, 8, '<i'); self.places[h].append((number.get((h, c), c), f[18], u(f, 27, '<H'), u(f, 33, '<i') & 0xffff, 0))
            for h, cols in self.places.items():      # the bits of one byte follow each other
                n = defaultdict(int); out = []
                for c, t, off, null, bit in sorted(cols):
                    if t == BIT: bit = n[off]; n[off] += 1
                    out.append((c, t, off, null, bit))
                self.places[h] = out

    def _records(self, key):
        """(fixed part, number of columns, null bits, variable parts) of every row of one table."""
        for o in self.pages.get(key, ()):
            for i in range(struct.unpack_from('<H', self.d, o + 22)[0]):
                p = struct.unpack_from('<H', self.d, o + PAGE - 2 - 2 * i)[0]
                if not p: continue
                r = self.d[o + p:o + PAGE]
                if (r[0] >> 1) & 7 not in (0, 1): continue
                end = struct.unpack_from('<H', r, 2)[0]; n = struct.unpack_from('<H', r, end)[0]; nulls = r[end + 2:end + 2 + (n + 7) // 8]; q = end + 2 + len(nulls); var = []
                if r[0] & 0x20:
                    count = struct.unpack_from('<H', r, q)[0]; a = q + 2 + 2 * count
                    for e in struct.unpack_from(f'<{count}H', r, q + 2): var.append(r[a:e & 0x7fff]); a = e & 0x7fff
                yield r[4:end], n, nulls, var

    def rows(self, table):
        if table not in self.names: return []
        obj = self.names[table]; out = []
        for h, (major, index) in self.rowsets.items():
            if major != obj or index not in (0, 1): continue
            for unit in self.units.get(h, ()):
                for f, n, nulls, var in self._records(unit):
                    x = {}
                    for c, t, off, null, bit in self.places[h]:
                        if null > n or null and nulls[(null - 1) // 8] >> ((null - 1) % 8) & 1: continue
                        name = self.columns[obj].get(c, f'?{c}')
                        if off >= 0x8000:
                            k = 0x10000 - off - 1; b = var[k] if k < len(var) else b''; x[name] = b.decode('utf-16-le', 'replace') if t in TEXT else b; continue
                        b = f[off - 4:off - 4 + SIZE.get(t, 8)]
                        if len(b) < SIZE.get(t, 0): continue
                        x[name] = b[0] >> bit & 1 if t == BIT else b[0] if t == TINYINT else b.hex() if t == GUID or t not in SIZE else int.from_bytes(b, 'little', signed=True)
                    out.append(x)
        return out

def language(texts):
    """Code of the language most of these texts are written in; '' when it is not clear."""
    text = ' '.join(texts); n = {k: len(re.findall(rule, text, re.I)) for k, rule in COMMON.items()}
    best = max(n, key=n.get); return LANGUAGES[best] if n[best] > 5 and n[best] > 1.5 * sorted(n.values())[-2] else ''

def bit_address(db, word, bit):
    """Bit number of the message -> PLC address: bits 0-7 are the second byte of the word."""
    return f'DB{db}.DBX{word + 2 * (bit // 16) + (1 if bit % 16 < 8 else 0)}.{bit % 8}'

def read(path):
    """([{number, address, texts {language: text}}] for every message with a trigger bit, number of messages with an analog limit)."""
    t = Tables(path); basic = {r['ObjId']: r for r in t.rows('HmiBasicTable') if 'ObjId' in r}; texts = defaultdict(dict); places = {}
    dead = lambda i: i not in basic or basic[i].get('Deleted') or basic[i].get('Destroyed')
    for r in t.rows('HmiTextTable'):
        if r.get('TextType') == 'MessageDefaultText' and not dead(r.get('Id')):
            for k, v in r.items():
                if re.fullmatch(r'Language\d+', k) and v and v.strip(): texts[basic[r['Id']].get('ParentId')][k] = ' '.join(v.split())
    for r in t.rows('HmiAddressTable'):
        m = re.fullmatch(r'DB (\d+) DBW (\d+)', r.get('Address') or '')
        if m and not dead(r.get('Id')): places[basic[r['Id']].get('ParentId')] = int(m[1]), int(m[2])
    columns = defaultdict(list)
    for x in texts.values():
        for k, v in x.items(): columns[k].append(v)
    code = {k: language(v) for k, v in columns.items()}; out = []
    for m in t.rows('HmiBitMessageTable'):
        i, bit, tag = m.get('Id'), m.get('TriggerBitNumber'), m.get('TriggerTagId')
        if dead(i) or bit in (None, TEMPLATE) or tag not in places: continue
        out.append({'number': str(m['MessageNumber']), 'address': bit_address(*places[tag], bit), 'texts': {code[k]: v for k, v in sorted(texts[i].items()) if code[k]}})
    return sorted(out, key=lambda r: int(r['number'])), sum(not dead(r.get('Id')) for r in t.rows('HmiAnalogMessageTable'))