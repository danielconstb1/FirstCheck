"""Reads the electrical drawings of the Siemens machines of CH2: Bayer and Lehnert (EPLAN, with text) and Viverk (pictures only).

Bayer / Lehnert: every input / output sheet has the channels in its title ('Ingångar E50.0-E50.7'), the addresses in one row and the text of each channel under it.
Viverk: the PDF has no text. Schematic/sheets.csv (PDF page; sheet; title) was made once from the title blocks; the names of the channels come from the program.
All positions are changed to the frame of the A4 pages (10 columns of 85.17 points). The PDF is only read.
"""
import csv, re
from collections import defaultdict
import grob_drawing

ORIGIN, COLUMN, LARGE = 36.7, 85.17, 113.4      # left edge of the header number '0', width of a column, width of a column in the pages of 1132 points
ADDRESS = re.compile(r'([EA])(\d{1,3}\.[0-7])')
RANGE = re.compile(r'\b[EA]\d{1,3}\.[0-7] ?- ?[EA]?\d{1,3}[.-][0-7]')
SHEET = re.compile(r'\d+(?:\.\d+)?[a-z]?')
RESERVE = re.compile(r'^\W*reserv', re.I)
TEXT_BAND, FOOT = (436, 507), 512
NOT_TEXT = re.compile(r'^(?:[-+/&=(]?[\d.,/]+\)?$|[-+/=][A-Z\d]|DIGITAL|INPUT-BYTE|\w*/\d|SIEMENS|6ES7|SIE\.|3RH|3RT|\d+ \d|Elektronikmodul|Anslutningsmodul)')
LIST_COLUMNS = (('tag', 0), ('qty', 112), ('name', 160), ('type', 400), ('supplier', 555), ('article', 672))
DEVICE = re.compile(r'(\+\w+(?:\.\d\w?)?)?-(\d*[A-Z]+\d*[A-Z]*\d+(?:\.\d+)?)')
BARE = re.compile(r'\d?[A-Z]{1,3}\d+(?:\.\d+)?')      # Lehnert prints the contacts without the '-'
CABLE = re.compile(r'(?:W|X|A[EA]?\d|[EA]\d|PE)')

def frame(reader, i):
    """[(across, down, text)] of page i (from 0) in the A4 frame."""
    cache = reader.__dict__.setdefault('_barros_eplan', {})
    if i in cache: return cache[i]
    out = grob_drawing.pieces(reader, i)
    if reader.pages[i].get('/Rotate') != 90:
        k = COLUMN / LARGE; zero = next((v for u, v, t in out if t == '0' and 755 < u < 767), ORIGIN)
        out = [((v - zero) * k + ORIGIN, (761.1 - u) * k, t.replace('ł', '\xf8').replace('’', '\x92').encode('latin1', 'replace').decode('cp437').replace('φ', 'ø')) for u, v, t in out]
    else:
        head = {t: u for u, v, t in out if v < 3 and t in ('0', '1')}; zero = head.get('0', ORIGIN); k = COLUMN / (head['1'] - zero) if len(head) == 2 else 1      # some sheets are printed a little smaller
        out = [((u - zero) * k + ORIGIN, v * k, t) for u, v, t in out]
    cache[i] = sorted((round(u, 1), round(v, 1), ' '.join(t.split())) for u, v, t in out); return cache[i]

def _letter(reader, i): return 3.75 if reader.pages[i].get('/Rotate') != 90 else 3.0      # mean width of a letter of the channel texts

def title(frags): return ' '.join(t for u, v, t in sorted(frags, key=lambda f: (f[1], f[0])) if v > 535 and 415 < u < 590 and t != 'page')

def place(frags):
    """'+ST02A': the place in the title block of the sheet."""
    return next(('+' + t for u, v, t in frags if u > 735 and 538 < v < 551 and re.fullmatch(r'[A-Z]\w*(?:\.\d\w*)?', t)), '')

def sheet(frags):
    n = [t for u, v, t in frags if u > 770 and 552 < v < 562] + [t[2:] for u, v, t in frags if 510 < v < 526 and t.startswith('9 ')]      # in some drawings it is joined to the '9' of the foot
    return next((x for x in n if SHEET.fullmatch(x)), '')

def machines(reader, pages=3):
    return {m for i in range(min(pages, len(reader.pages))) for _, _, t in frame(reader, i) for m in re.findall(r'SV-?(\d{5})', t)}

def is_list(frags): return any(u < 30 and v < 40 and t.casefold() == 'stycklista' for u, v, t in frags)

def _channels(frags):
    """{address: middle of its column}: the lowest row that has the addresses alone."""
    rows = defaultdict(dict)
    for alone in (True, False):
        for u, v, t in frags:
            m = ADDRESS.fullmatch(t) if alone else re.search(r'-?([EA])(\d{1,3}\.[0-7])$', t)
            if m and v < 420 and (alone or not re.match(r'\S*-A[EA]|[WmF]', t)): rows[({'E': 'I', 'A': 'Q'}[m[1]] + m[2])].setdefault(round(v), u + 1.5 * len(t) if alone else u + 2.6 * len(t))
        if len(rows) > 1: break
    return {a: p[max(p)] for a, p in rows.items()}

def read_io(reader, name):
    """{address: entry}, one for each channel of the input / output sheets."""
    out = {}
    for i in range(len(reader.pages)):
        frags = frame(reader, i); head = title(frags)
        if not RANGE.search(head) or is_list(frags): continue
        at = _channels(frags); w = _letter(reader, i) / 2
        if not at: continue
        step = min((abs(p - q) for p in at.values() for q in at.values() if abs(p - q) > 5), default=COLUMN); here = place(frags); own = re.findall(r'-(A[EA]\d+(?:\.\d)?)', ' '.join(t for u, v, t in frags if u < 60))
        below = [(v, u + w * len(t), t) for u, v, t in frags if TEXT_BAND[0] < v < TEXT_BAND[1] and not NOT_TEXT.match(t)]
        for a, x in at.items():
            text = ' '.join(t for v, c, t in sorted(below) if min(at, key=lambda b: abs(at[b] - c)) == a and abs(c - x) < step * .55); tags = set(); number = a[1:]
            for u, v, t in frags:
                m = DEVICE.fullmatch(t)
                if m and v < 420 and re.search(rf'[A-Z]0?{re.escape(number)}$', t) and not CABLE.match(m[2]) and (m[2][0] in 'BS') == (a[0] == 'I'): tags.add((m[1] or here) + '-' + m[2])
            for u, v, t in frags:      # '-Y' (valve) or '-BE' (sensor) and the number under it
                if t == number: tags |= {f'{here}{p}{number}' for q, r, p in frags if (re.fullmatch(r'-[BS][A-Z]{0,2}', p) if a[0] == 'I' else p == '-Y') and abs(u - q) < 20 and 0 < v - r < 12}
            reserve = bool(RESERVE.match(text) or re.search(r'\breserv$', text, re.I))
            e = {'address': a, 'drawing_address': a, 'module': '-' + own[0] if own else '', 'device': tags.pop() if len(tags) == 1 else '', 'sheet': sheet(frags), 'text': 'Reserv' if reserve else text, 'pdf_page': i + 1, 'list_page': None,
                 'reserve': reserve, 'source': name, 'direction': 'input' if a[0] == 'I' else 'output'}
            if a not in out or bool(text) > bool(out[a]['text']): out[a] = e
    return out

def complete(entries, reader, symbols, used, name):
    """The drawing prints no text on some output cards: the name of the program is used, and marked. Channels of the program that have no sheet of their own
    (motor starters) get the page that prints most of their module."""
    missing = {a for a in used if re.fullmatch(r'[IQ]\d+\.[0-7]', a)} - set(entries); pages = defaultdict(set)
    for i in range(len(reader.pages)):
        frags = frame(reader, i)
        if is_list(frags) or not place(frags): continue
        for u, v, t in frags:
            m = ADDRESS.fullmatch(t.lstrip('-'))
            if m and v < FOOT: pages[{'E': 'I', 'A': 'Q'}[m[1]] + m[2]].add(i)
    for a in sorted(missing):
        near = {p: sum(p in pages[f"{a.split('.')[0]}.{b}"] for b in range(8)) for p in sorted(pages[a])}; i = max(near, key=near.get, default=None)
        if i is None or near[i] < 2: continue      # alone it can be the name of a module, not a channel
        entries[a] = {'address': a, 'drawing_address': a, 'module': '', 'device': '', 'sheet': sheet(frame(reader, i)), 'text': '', 'pdf_page': i + 1, 'list_page': None, 'reserve': False, 'source': name, 'direction': 'input' if a[0] == 'I' else 'output'}
    for a, e in entries.items():
        if e['text']: continue
        sym, note, _ = symbols.get(a, ('', '', '')); e['reserve'] = bool(re.search(r'reserv', sym + ' ' + note, re.I)); e['text'] = 'Reserv' if e['reserve'] else note or sym
        if e['text']: e['text_from'] = 'program'
    return entries

def tag_places(reader, wanted=()):
    """{'+Z1-1F1': ({PDF pages that show it}, {sheet of its main symbol, printed under its contacts})}"""
    out = defaultdict(lambda: (set(), set()))
    for i in range(len(reader.pages)):
        frags = frame(reader, i)
        if is_list(frags) or not (here := place(frags)): continue
        for u, v, t in frags:
            m = DEVICE.fullmatch(t); tag = (m[1] or here) + '-' + m[2] if m else f'{here}-{t}' if BARE.fullmatch(t) else ''
            if not tag or v > FOOT or not m and tag not in wanted: continue
            pages, main = out[tag]; pages.add(i + 1)
            for q, r, x in frags:
                if 5 < r - v < 11 and -6 < q - u < 40 and (k := re.fullmatch(r'/?(\d+(?:\.\d)?[a-z]?)\.\d', x)): main.add(k[1])
    return out

def read_parts(reader):
    """(rows in the format of parts_import, number of printed quantities). The list has no sheet: it is given when only one sheet has the device, or its contacts print it."""
    out, printed = [], 0; pages = {}; twice = set(); number = {}
    for i in range(len(reader.pages)):
        n = sheet(frame(reader, i)); number[i + 1] = n
        if n: (twice.add(n) if n in pages else pages.setdefault(n, i + 1))
    lists = [i for i in range(len(reader.pages)) if is_list(frame(reader, i))]; where = tag_places(reader, {re.sub(r'^=\w*(?=\+)', '', t) for i in lists for u, _, t in frame(reader, i) if u < 100 and '-' in t})
    for i in lists:
        frags = frame(reader, i)
        body = [f for f in dict.fromkeys(frags) if 60 < f[1] < FOOT]; lines = [[v, {}] for u, v, t in sorted(body, key=lambda f: f[1]) if LIST_COLUMNS[1][1] <= u < LIST_COLUMNS[2][1] and re.fullmatch(r'\d+(?:[.,]\d+)?', t)]; printed += len(lines)
        for u, v, t in body:
            near = min(lines, key=lambda r: abs(r[0] - v), default=None)
            if near is None or abs(near[0] - v) > 4: continue
            col = [n for n, x in LIST_COLUMNS if u >= x][-1]; near[1][col] = (near[1].get(col, '') + ' ' + t).strip()
        for _, r in lines:
            tag = r.get('tag', ''); short = re.sub(r'^=\w*(?=\+)', '', tag); shown, main = where.get(short, (set(), set())) if short in where else (set(), set()); at = ''; page = None
            if len(main) == 1 and next(iter(main)) in pages and not main & twice: at = next(iter(main)); page = pages[at]
            elif len(shown) == 1: page = next(iter(shown)); at = number[page]
            article = r.get('article', ''); code = r.get('type', '')
            out.append({'tag': tag, 'qty': r.get('qty', ''), 'name': r.get('name', ''), 'text1': '', 'text2': '', 'type': code, 'supplier': r.get('supplier', ''), 'article': '' if re.sub(r'\W', '', article).endswith(re.sub(r'\W', '', code) or '?') else article,
                        'ref': '', 'list_page': i + 1, 'sheet': at, 'pdf_page': page})
    return out, printed

def read_sheets(path):
    """Viverk: ({machine digits}, [(PDF page, sheet, title)])."""
    with open(path, encoding='utf-8-sig', newline='') as f: rows = [r for r in csv.reader(f, delimiter=';') if len(r) == 3]
    return set(re.findall(r'SV(\d{5})', ' '.join(rows[0]))), [(int(p), n, t) for p, n, t in rows[1:]]

def sheet_io(sheets, symbols, name):
    """{address: entry}: page from the title of the sheet, text and device from the symbol of the program ('=F021', 'Säkring F021 +16 till')."""
    out = {}
    for page, n, head in sheets:
        m = re.search(r'\b(Input|Output) (\d+)\.(\d)-\2\.(\d)$', head)
        for bit in range(int(m[3]), int(m[4]) + 1) if m else ():
            a = ('I' if m[1] == 'Input' else 'Q') + f'{m[2]}.{bit}'; sym, note, _ = symbols.get(a, ('', '', '')); dev = re.fullmatch(r'=?(\d*[A-Z]{1,3}\d+[\w.]*)', sym.strip()); reserve = bool(re.search(r'\breserv', sym + ' ' + note, re.I)) or not (sym or note)
            if dev and re.fullmatch(r'[IQ]\d+\.\d', dev[1]): dev = None
            module = re.match(r'[A-Z]+\d+', head); text = note or sym.lstrip('=').strip()
            out[a] = {'address': a, 'drawing_address': a, 'module': module[0] if module and not head.startswith(('Input', 'Output')) else '', 'device': dev[1] if dev else '', 'sheet': n, 'text': text or 'Reserv', 'pdf_page': page, 'list_page': None,
                      'reserve': reserve, 'source': name, 'direction': 'input' if a[0] == 'I' else 'output', 'text_from': 'program'}
    return out