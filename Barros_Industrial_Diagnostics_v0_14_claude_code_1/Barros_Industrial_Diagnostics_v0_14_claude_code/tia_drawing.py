"""Reads the electrical drawings of the TIA Portal machines (Ecoclean, Jenoptik, Zeiss, Marposs): inputs/outputs with text and sheet, and the parts list.
The PDF is only read. Positions are fractions of the page, so the same rules fit pages of different sizes."""
import re
from collections import defaultdict

ADDRESS = re.compile(r'%?([IQEA]) ?(\d{1,4}\.[0-7])')
SHEET = re.compile(r'\d+(?:\.?[a-z]+)?')
WIRE = re.compile(r'[+\w]*-?W[A-Z]*\d|.*-X[A-Z]*\d|^X\d')
NOT_TEXT = re.compile(r'^(n\.c\.$|[A-Z]$|[-+/&=#]|[\d.,/]+$|(?:NO|NC|PE|FE|L\+|M|Lock|\d?[DA][IQO] ?\w?|\d+/D[IQ]\d+|[A-Z]\d+|SIEMENS.*|6ES7.*|DI \d.*|DO \d.*|(?:BU|BK|BN|WH|GN|YE|RD|GY|PK|VT|BR|OG|PUR|EGE)|.*mm²|[\d,]+ m)$)')
RESERVE = re.compile(r'^\W*(?:reserve?d?|reserv|spare)\b', re.I)

# where the columns of each parts list begin
FORMS = {
    'Ecoclean': ('Postbeteckning', 'Artikelnummer', (('tag', 0), ('qty', .20), ('name', .232), ('type', .478), ('supplier', .645), ('article', .765))),
    'Jenoptik': ('POSTBETECKNING', 'PLACERING', (('tag', 0), ('qty', .155), ('name', .205), ('type', .47), ('supplier', .612), ('article', .755), ('ref', .895))),
    'Zeiss': ('Device tag', 'SAP-Nummer', (('tag', .06), ('qty', .235), ('name', .268), ('article', .515), ('supplier', .685), ('type', .805))),
    'Marposs 2': ('DEVICE TAG', 'SPI', (('tag', .03), ('qty', .18), ('name', .235), ('type', .54), ('supplier', .685), ('article', .835))),
    'Marposs': ('Device tag', 'SPI', (('tag', .03), ('qty', .18), ('name', .235), ('type', .54), ('supplier', .685), ('article', .835))),
}

def pieces(reader, i):
    """[(x, y, text, size)] of page i (from 0); x and y are 0..1, y grows upwards."""
    cache = reader.__dict__.setdefault('_barros_tia', {})
    if i not in cache:
        page = reader.pages[i]; w, h = float(page.mediabox.width), float(page.mediabox.height); out = []
        def visit(text, cm, tm, font, size):
            t = ' '.join(text.replace('\x00', ' ').split())
            if t: out.append(((tm[4] * cm[0] + tm[5] * cm[2] + cm[4]) / w, (tm[4] * cm[1] + tm[5] * cm[3] + cm[5]) / h, t, size * abs(tm[0] or tm[1]) * abs(cm[0] or 1) / w))
        page.extract_text(visitor_text=visit); cache[i] = list(dict.fromkeys(out))
    return cache[i]

def machines(reader, pages=3): return {m for i in range(min(pages, len(reader.pages))) for _, _, t, _ in pieces(reader, i) for m in re.findall(r'SV[- ]?(\d{5})', t)}

def operation(reader):
    found = [m for i in range(min(12, len(reader.pages))) for _, _, t, _ in pieces(reader, i) for m in re.findall(r'(?<![A-Z])OP ?(\d{2,4}(?:[./]\d)?)(?:CH)?\b', t)]
    return 'OP' + max(dict.fromkeys(found), key=found.count) if found else ''

def sheet(frags):
    """(document, place, sheet number) from the title block; '' for what it does not have."""
    foot = [f for f in frags if f[1] < .12]
    def after(mark):      # '&' and its value are two texts on the same line
        for x, y, t, _ in foot:
            if t == mark and x > .6: return next((u for a, b, u, _ in sorted(foot) if 0 < a - x < .045 and abs(b - y) < .006 and re.fullmatch(r'[\w.]+', u)), '')
        return ''
    number = ''
    for x0, x1, y0, y1 in ((.978, 1, .017, .026), (.922, .945, .032, .04), (.955, .975, .061, .07), (.94, .985, .019, .034)):      # Jenoptik, Ecoclean, Zeiss, Marposs
        number = next((t for x, y, t, _ in foot if x0 <= x <= x1 and y0 <= y <= y1 and SHEET.fullmatch(t)), '')
        if number: break
    return after('&'), after('+'), number

def sheet_index(reader):
    out = defaultdict(list)
    for i in range(len(reader.pages)):
        doc, place, n = sheet(pieces(reader, i))
        if n: out[n].append((doc, place, i + 1))
    return out

def find_sheet(index, ref, place=''):
    """'&EFS+S03/253.7' -> ('253.7', PDF page); no page when the drawing has two sheets of that name."""
    ref = next((x for x in (ref or '').split(';') if '&EFS' in x), (ref or '').split(';')[0]); ref = (re.match(r'.*?/\w+(?:\.[a-z]+)?\.\d+', ref) or [ref])[0]      # several places: the wiring sheet
    m = re.search(r'/(\w+(?:\.[a-z]+)?)\.(\d+)$', ref) if ref else None
    if not m: return '', None
    doc = re.search(r'&(\w+)', ref); at = re.search(r'\+(\w+)', ref); at = at[1] if at else place
    found = [p for p in index.get(m[1], ()) if not doc or p[0] in ('', doc[1])]
    if len(found) > 1: found = [p for p in found if p[1] == at] or found
    return f'{m[1]}.{m[2]}', found[0][2] if len(found) == 1 else None

def normal(a): m = ADDRESS.fullmatch(a); return {'E': 'I', 'A': 'Q'}.get(m[1], m[1]) + m[2] if m else ''

def form(frags):
    words = {t for x, y, t, _ in frags if y > .85}
    return next((k for k, (a, b, _) in FORMS.items() if a in words and b in words), '')

def maker(reader):
    text = ' '.join(t for _, _, t, _ in pieces(reader, 0)).upper() if reader.pages else ''
    return next((n for n in FORMS if n.upper() in text and n[-1] != '2'), '')

def once(text):
    """'A B A B' -> 'A B': some texts are printed twice."""
    w = text.split(); n = len(w) // 2
    return ' '.join(w[:n]) if n and w[:n] == w[n:] else text

def device_for(address, frags):
    """The device that carries the number of the channel ('-BG70_6', '-BG310.4:4'), never a cable or a plug."""
    byte, bit = address[1:].split('.'); rule = re.compile(rf'(?:\+*[\w]+)?-[A-Z]+0*{byte}[._]{bit}(?::\w+)?')
    found = {t.split(':')[0] for _, _, t, _ in frags if rule.fullmatch(t) and not WIRE.match(t) and not re.match(r'\S*-[IQEA]\d', t)}
    return found.pop() if len(found) == 1 else ''

def read_io(reader, name, wanted=()):
    """{address: entry}, one for each channel on the sheets that show at least four of them, and for each wanted address anywhere."""
    best, index, wanted, who = {}, sheet_index(reader), set(wanted), maker(reader)
    for i in range(len(reader.pages)):
        frags = pieces(reader, i); marks = [(normal(t), x, y, sz * len(t) / 4) for x, y, t, sz in frags if ADDRESS.fullmatch(t) and y > .12]
        if not marks or form(frags): continue
        many = len({m[0] for m in marks}) >= 4; doc, place, number = sheet(frags); rows = defaultdict(set)
        for a, x, y, _ in marks: rows[round(x, 2)].add(a)
        listed = many and len({round(m[2], 2) for m in marks}) >= 4 and max(map(len, rows.values())) >= 4      # one address under the other
        for a, x, y, half in marks:
            if not many and a not in wanted: continue
            ref = ''; dev = ''; text = ''
            if listed:
                line = [f for f in frags if abs(f[1] - y) < .0035]; others = [m[1] for m in marks if abs(m[2] - y) < .0035 and m[0] != a]
                left = bool(others) and x < min(others); side = sorted(f for f in line if (f[0] < x if left else f[0] > x))
                text = ' '.join(re.sub(r'^-(?=[A-Z]_)', '', t) for _, _, t, _ in side if re.match(r'-[A-Z]_', t) or not re.match(r'[&/+-]', t) and not ADDRESS.fullmatch(t) and not NOT_TEXT.match(t))
                dev = next((t.split(':')[0] for _, _, t, _ in side if re.match(r'-\w', t) and not re.match(r'-[A-Z]_', t) and not WIRE.match(t) and not ADDRESS.fullmatch(t[1:])), ''); ref = next((t for _, _, t, _ in side if re.match(r'[&/].*\d$', t)), '')
            elif who != 'Zeiss':      # Zeiss prints no text on its other sheets
                lead = {m[0]: m[1] + m[3] for m in marks if abs(m[2] - y) < .01}; band = (.108, .19) if reader.pages[i].mediabox.width / reader.pages[i].mediabox.height > 1.4 else (.062, .13)
                step = min((abs(p - q) for p in lead.values() for q in lead.values() if p != q), default=.09)
                near = [(-b, u, t) for u, b, t, sz in frags if band[0] < b < band[1] and not NOT_TEXT.match(t) and min(lead, key=lambda c: abs(lead[c] - u - sz * len(t) / 4)) == a and abs(lead[a] - u - sz * len(t) / 4) < step * .75]
                text = ' '.join(t for _, _, t in sorted(near))
            dev = device_for(a, frags) or dev
            at, page = find_sheet(index, ref, place); text = once(text); text = '' if ADDRESS.fullmatch(text.lstrip('-')) else text
            if who == 'Zeiss' and not text and a not in wanted: continue      # not connected
            e = {'address': a, 'drawing_address': a, 'module': '', 'device': dev, 'sheet': at or number, 'text': 'Reserve' if RESERVE.match(text) or re.search(r'\bRESERVE$', text) else text, 'pdf_page': page or i + 1, 'list_page': i + 1 if page else None,
                 'reserve': bool(RESERVE.match(text) or re.search(r'\bRESERVE$', text)), 'source': name, 'direction': 'input' if a[0] == 'I' else 'output'}
            score = (bool(e['text']), bool(dev), many)
            if a not in best or score > best[a][0]: best[a] = (score, e)
    return {a: e for a, (_, e) in best.items()}

def read_parts(reader):
    """(rows in the format of parts_import, number of printed quantities)."""
    out, printed = [], 0; index = sheet_index(reader); lists = {i: f for i in range(len(reader.pages)) if (f := form(pieces(reader, i)))}
    where = defaultdict(list)      # '-01FC32_2' -> PDF pages that show it
    for i in range(len(reader.pages)):
        if i not in lists:
            for _, y, t, _ in pieces(reader, i):
                if t[0] == '-' and y > .12: where[t].append(i + 1)
    number = {p: n for n, places in index.items() for *_, p in places}
    for i, f in lists.items():
        frags = pieces(reader, i); columns = FORMS[f][2]; start, end = columns[1][1], columns[2][1]; head = min(y for _, y, t, _ in frags if t in FORMS[f][:2] and y > .85) - .008
        if f not in ('Ecoclean', 'Zeiss'): head = min([y for _, y, t, _ in frags if t in ('Placement', 'PLACEMENT', 'MÄNGD (ME)')] + [head]) - .004
        body = [p for p in frags if .1 < p[1] < head and columns[0][1] <= p[0] < .985] if f != 'Ecoclean' else [p for p in frags if .08 < p[1] < head]
        lines = [[y, {}] for x, y, t, _ in sorted(body, key=lambda p: -p[1]) if start <= x < end and re.fullmatch(r'\d+(?:[.,]\d+)?', t)]; printed += len(lines)
        for x, y, t, _ in sorted(body, key=lambda p: (-round(p[1], 3), p[0])):
            r = next((r for r in reversed(lines) if r[0] >= y - .0048), None)
            col = [n for n, c in columns if x >= c][-1]
            if f == 'Marposs 2' and col in ('name', 'article'): r = min(lines, key=lambda q: abs(q[0] - .0065 - y), default=None)      # centred in the row
            if r is None: continue
            same = r[0] - y < .0065
            if f[:7] == 'Marposs' and not same: col = {'tag': 'ref', 'type': 'maker_type', 'supplier': 'shop'}.get(col, col)
            r[1][col] = (r[1].get(col, '') + ' ' + t).strip()
        for _, r in lines:
            tag = r.get('tag', ''); place = re.search(r'\+(\w+)-', tag); at, page = find_sheet(index, r.get('ref', '').replace(' ', ''), place[1] if place else '')
            if not at:      # the number in the tag is the number of its sheet: sure only when that sheet shows the tag
                short = tag[tag.rfind('-'):] if '-' in tag else ''; n = re.match(r'-(?:\d*[A-Z]+(\d+)_\d|(\d+)[A-Z]+\d)', short); n = (n[1] or n[2]) if n else ''
                found = [p for p in where.get(short, ()) if number.get(p) == n] if n else []
                if len(set(found)) == 1: at, page = n, found[0]
            article = r.get('article', ''); other = r.get('maker_type', '')
            out.append({'tag': tag, 'qty': re.sub(r'(?<=\d) .*', '', r.get('qty', '')), 'name': r.get('name', ''), 'text1': other if other != r.get('type') else '', 'text2': '', 'type': r.get('type', ''), 'supplier': r.get('supplier', ''),
                        'article': '' if article.endswith(r.get('type') or '?') else article, 'ref': r.get('ref', ''), 'list_page': i + 1, 'sheet': at, 'pdf_page': page})
    return out, printed
