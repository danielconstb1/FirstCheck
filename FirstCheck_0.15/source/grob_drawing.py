"""Reads the GROB electrical drawings (EPLAN PDF): inputs/outputs with text and sheet, and the parts list. The PDF is only read."""
import re
import schematic_import as s

ADDRESS = re.compile(r'(?<![\w.])([IQ]\d{1,4}\.[0-7])(?![\w.])')
NOT_TEXT = re.compile(r'^(6ES7|\d+ ?(DI|DO|AI|AO)|ET ?200|\d+/\d+ ?DO|0DI|[-+/&]|[\d.,]+$|\d\d+\.\d|(BU|BK|BN|WH|GN|YE|RD|GY|PK|VT)\b)|mm²|^Skärm|^Monterat|^Schirm|^Montiert|^\(\*')
LIST_TITLE, IO_TITLE = re.compile(r'Artikelst(?:yck|ück)list'), re.compile(r'ingång|utgång|eingäng|ausgäng', re.I)      # some drawings are in German
LIST_FOOT = re.compile(r'Stycklista|Stückliste')
KINDS = (('bansystem|bahnsystem|förderanlage', 'Conveyor'), ('transportsystem', 'Gantry'), ('robot', 'Robot station'), ('magasin|magazin', 'Part buffer'))
HALF_LETTER = 1.21
COLUMNS = (('tag', 0), ('ref', 150), ('qty', 268), ('name', 300), ('type', 445), ('article', 540), ('supplier', 655), ('grob', 720))

def pieces(reader, i):
    """[(along the row, down the page, text)] of page i (from 0) as seen on screen."""
    cache = reader.__dict__.setdefault('_barros_pieces', {})
    if i not in cache:
        from pypdf._text_extraction import _layout_mode as layout
        from pypdf.generic import ContentStream
        import logging
        page = reader.pages[i]; log = logging.getLogger('pypdf'); level = log.level; log.setLevel(logging.CRITICAL)      # it warns about turned pages, which are normal here
        try:
            ops = iter(ContentStream(page['/Contents'].get_object(), page.pdf, 'bytes').operations) if '/Contents' in page else iter(())
            cache[i] = [(round(t['ty'], 1), round(t['tx'], 1), t['text'].strip()) for t in layout.text_show_operations(ops, page._layout_mode_fonts(), False) if t['text'].strip()]
        finally: log.setLevel(level)
    return cache[i]

def title(frags): return ' '.join(t for u, v, t in sorted(frags) if 541 < v < 546 and 560 < u < 700)

def is_list(frags):
    """Page of the parts list; in some drawings the page has no title, only the foot of the form."""
    return bool(LIST_TITLE.search(title(frags))) or any(v < 40 and u < 60 and LIST_FOOT.fullmatch(t) for u, v, t in frags)

def sheet(frags):
    n = [t for u, v, t in frags if 551 < v < 556 and 780 < u < 815 and re.fullmatch(r'\d+[a-z]?', t)]
    return n[0] if n else ''

def machines(reader, pages=3): return {m for i in range(min(pages, len(reader.pages))) for _, _, t in pieces(reader, i) for m in re.findall(r'SV-?(\d{5})', t)}

def operation(reader):
    found = [m for i in range(min(12, len(reader.pages))) for _, _, t in pieces(reader, i) for m in re.findall(r'\bOP ?(\d{2,4}[A-Z]?(?:[./]\d)?)\b', t)]
    if found: return 'OP' + re.sub(r'^0(?=\d{3})', '', max(set(found), key=found.count))      # OP0110 -> OP110
    text = ''.join(t for _, v, t in sorted(pieces(reader, 0)) if 549 < v < 550).lower() if reader.pages else ''
    return next((name for word, name in KINDS if re.search(word, text)), '')      # no operation in the drawing: what the title block calls the machine

def sheet_pages(reader):
    out = {}
    for i in range(len(reader.pages)):
        n = sheet(pieces(reader, i))
        if n: out.setdefault(n, i + 1)
    return out

def read_io(reader, name):
    """{address: entry}: one entry for each channel on the input / output sheets."""
    out = {}
    for i in range(len(reader.pages)):
        frags = pieces(reader, i); head = title(frags)
        if not IO_TITLE.search(head) or is_list(frags): continue
        found = {}
        for u, v, t in frags:
            if v > 540: continue      # the title names the first and the last channel
            for m in ADDRESS.finditer(t):
                found.setdefault(m[1], []).append((u, v, ' '.join(t[m.end():].split())))
        if not found or len({a[1:].split('.')[0] for a in found}) > 8: continue
        link = 'IO-l' in head; number = sheet(frags); module = next((t for u, v, t in sorted(frags) if u < 90 and re.fullmatch(r'-\d+KF\d+', t)), '')
        lead = {a: min(p[0] for p in ps if p[1] == max(q[1] for q in ps)) if link else ps[0][0] for a, ps in found.items()}
        for a, places in found.items():
            lines = [x for _, _, x in places if x and not ADDRESS.search(x)]; u = lead[a]
            if link: band = (412, 424) if a.endswith('.0') else (450, 462)      # wire text of pin 4 and of pin 2
            else: band = (463, 531)
            if link: mine = lambda x, t: u - 15 <= x < u + 160
            else: mine = lambda x, t: min(lead, key=lambda c: abs(lead[c] + 3 - x - HALF_LETTER * len(t))) == a      # each text is centred on its channel
            rest = sorted((v, x, t) for x, v, t in frags if band[0] < v < band[1] and not NOT_TEXT.search(t) and mine(x, t))
            text = ' '.join(lines + [t for _, _, t in rest]); reserve = bool(re.match(r'reserv', text, re.I))
            if a in out and out[a]['text']: continue
            out[a] = {'address': a, 'drawing_address': a, 'module': module, 'device': '', 'sheet': number, 'text': 'Reserv' if reserve else text, 'pdf_page': i + 1, 'list_page': None,
                      'reserve': reserve, 'source': name, 'direction': 'input' if a[0] == 'I' else 'output'}
    return out

def read_parts(reader):
    """(rows in the format of parts_import, number of printed lines). The last printed column is the GROB number."""
    out = []; printed = 0; pages = sheet_pages(reader)
    for i in range(len(reader.pages)):
        frags = list(dict.fromkeys(pieces(reader, i)))      # a text can be printed twice at the same place
        if not is_list(frags): continue
        body = [f for f in frags if 74 < f[1] < 530]
        lines = []
        for v in sorted(v for u, v, t in body if 268 <= u < 300 and re.fullmatch(r'\d+(?:[.,]\d+)?', t)): lines.append([v, {}])
        printed += sum(1 for u, v, t in body if u >= 720 and re.fullmatch(r'\d{5,8}', t))
        for u, v, t in sorted(body, key=lambda f: (-f[1], f[0])):
            near = min(lines, key=lambda r: abs(r[0] - 0.5 - v), default=None)
            if near is None or abs(near[0] - 0.5 - v) > 8: continue
            col = [n for n, x in COLUMNS if u >= x][-1]
            if col == 'name' and v > near[0] + 2: col = 'text1'
            near[1][col] = (near[1].get(col, '') + ' ' + t).strip()
        for _, r in lines:
            m = re.search(r'/(\w+)\.(\d+)$', r.get('ref', '')); grob = r.get('grob', '')
            code = r.get('article', '') or r.get('type', ''); series = r.get('type', '')      # the article number is the full order code; the type is often only the series ('3SU1')
            text1 = ', '.join(x for x in (r.get('text1', ''), series if series != code else '') if x)
            out.append({'tag': r.get('tag', ''), 'qty': r.get('qty', ''), 'name': r.get('name', ''), 'text1': text1, 'text2': '', 'type': code,
                        'supplier': r.get('supplier', ''), 'article': grob, 'ref': r.get('ref', ''), 'list_page': i + 1, 'sheet': f'{m[1]}.{m[2]}' if m else '', 'pdf_page': pages.get(m[1]) if m else None})
    return out, printed
