"""Schematic import: links PMC addresses to devices, drawing sheets and PDF pages.

Read-only. Supported:
  * FIBRO GSA / EPLAN address list ("ADRESSLISTA") inside the machine PDF (needs pypdf).
  * Manual CSV for any manufacturer: address,module,device,sheet,text,pdf_page
"""
import csv, io, re, sys
from pathlib import Path

_VENDOR = Path(__file__).with_name('vendor')
if _VENDOR.is_dir() and str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))   # bundled pypdf: no pip install needed

BIT = re.compile(r'^([XYRGFADK])(\d{1,5})\.([0-7])$')
CONT = re.compile(r'^\.([0-7])$')
SHEET = re.compile(r'^\+?[A-Z0-9]*/(\d+)\.(\d+)$')
MODULE = re.compile(r'^-A[A-Z]*\d+(?:\.\d+)?$')
PAGE_NO = re.compile(r'^(\d{1,4})/$')

def _cp437(text):
    # EPLAN fonts without ToUnicode store DOS code page 437 bytes (0x8E = Ä ...).
    # Ghostscript copies show the same bytes as cp1252 signs (0x86 = dagger = å) or glyph names ("/c142" = Ä).
    text = GLYPH.sub(lambda m: chr(int(m.group(1))) if 128 <= int(m.group(1)) <= 255 else m.group(0), text)
    return ''.join(CP1252_AS_437.get(c) or (bytes([ord(c)]).decode('cp437') if 0x80 <= ord(c) <= 0xFF else c) for c in text)

GLYPH = re.compile(r'/c(\d{3})')
CP1252_AS_437 = {bytes([b]).decode('cp1252'): bytes([b]).decode('cp437') for b in range(0x80, 0xA0) if b not in (0x81, 0x8D, 0x8F, 0x90, 0x9D)}

def _repair_space(page):
    """Some Ghostscript fonts have no Unicode entry for the space, which then reads as another letter.
    Adds the entry in memory only; the PDF file is never written."""
    try: fonts = page['/Resources']['/Font']
    except KeyError: return
    for f in fonts.values():
        f = f.get_object(); enc = f.get('/Encoding'); enc = enc.get_object() if enc is not None else None
        if '/ToUnicode' not in f or not hasattr(enc, 'get') or '/Differences' not in enc: continue
        code = None
        for d in enc['/Differences']:
            if isinstance(d, int): code = d; continue
            if d == '/space': break
            code += 1
        else: continue
        stream = f['/ToUnicode'].get_object(); cmap = stream.get_data()
        if re.search(rb'<%02x>\s*<[0-9a-f]+>' % code, cmap, re.I) or b'endcmap' not in cmap: continue
        from pypdf.generic import DecodedStreamObject, NameObject
        new = DecodedStreamObject()
        new.set_data(cmap.replace(b'endcmap', b'1 beginbfchar\n<%02x> <0020>\nendbfchar\nendcmap' % code, 1))
        f[NameObject('/ToUnicode')] = new

def _fragments(page):
    _repair_space(page)
    frags = []
    def visit(text, cm, tm, font, size):
        t = text.strip()
        if not t: return
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        frags.append((round(y, 1), x, _cp437(t)))
    page.extract_text(visitor_text=visit)
    return frags

def _cached(reader, i):
    """Fragments of page i (from 0). Text extraction is slow, so each page is read once per reader."""
    cache = reader.__dict__.setdefault('_barros_fragments', {})
    if i not in cache: cache[i] = _fragments(reader.pages[i])
    return cache[i]

def _landscape(page, frags):
    """Coordinates as seen on screen, in the scale of the original drawings (width 1132)."""
    if (page.get('/Rotate') or 0) % 360 != 90: return frags
    w, h = float(page.mediabox.width), float(page.mediabox.height); k = 1131.94 / h
    return [(round((w - x) * k, 1), y * k, t) for y, x, t in frags]

def drawing_machines(reader, pages=3):
    """Machine numbers (SV-nnnnn) printed in the first title blocks."""
    out = set()
    for i in range(min(pages, len(reader.pages))):
        for _, _, t in _cached(reader, i): out.update(re.findall(r'SV-?(\d{5})', t))
    return out

def _rows(frags, tol=2.5):
    rows = []
    for y, x, t in sorted(frags, key=lambda f: (-f[0], f[1])):
        if rows and abs(rows[-1][0] - y) <= tol:
            rows[-1][1].append((x, t))
        else:
            rows.append([y, [(x, t)]])
    out = []
    for y, items in rows:
        words = []
        for x, t in sorted(items):
            for w in t.split():
                words.append((x, w))
                x += 1  # keep order inside a fragment
        out.append((y, words, ' '.join(t for _, t in sorted(items))))
    return out

def _sheet_number(rows):
    # Title block: "... 323/ 435" or "323/435"
    for _, words, text in rows[-8:]:
        m = re.search(r'(\d{1,4})\s*/\s*\d{2,4}\s*$', text)
        if m: return int(m.group(1))
    return None

def parse_fibro_pdf(path, reader=None):
    try:
        import pypdf
    except ImportError as e:
        raise RuntimeError('PDF import needs pypdf (normally bundled in the "vendor" folder). Reinstall the program or import a CSV instead.') from e
    reader = reader or pypdf.PdfReader(str(path))
    page_of_sheet, list_pages = {}, []
    for i in range(1, len(reader.pages) + 1):
        rows = _rows(_cached(reader, i - 1))
        n = _sheet_number(rows)
        if n is not None: page_of_sheet.setdefault(n, i)
        if any('ADRESSLISTA' in text for _, _, text in rows[-8:]):
            list_pages.append((i, rows))
    if not list_pages:
        raise ValueError('No ADRESSLISTA pages found. Use the CSV import for this drawing.')
    entries = {}
    for pdf_page, rows in list_pages:
        xs = sorted(x for _, words, _ in rows for x, w in words if BIT.match(w))
        split = (xs[0] + xs[-1]) / 2 if xs and xs[-1] - xs[0] > 200 else None
        state = {0: {}, 1: {}}
        for _, words, _ in rows:
            cols = {0: [], 1: []}
            for x, w in words:
                cols[1 if split is not None and x > split - 40 and not (len(cols[1]) == 0 and x < split - 150) else 0].append(w)
            for side, ws in cols.items():
                if not ws: continue
                st = state[side]
                if ws[0].startswith('+') and len(ws) == 1:
                    continue
                k = 0
                if MODULE.match(ws[k]):
                    st['module'] = ws[k].split('.')[0] if ws[k].count('.') else ws[k]; k += 1
                if k < len(ws) and BIT.match(ws[k]):
                    m = BIT.match(ws[k]); st['area'], st['byte'] = m.group(1), int(m.group(2)); bit = m.group(3); k += 1
                elif k < len(ws) and CONT.match(ws[k]) and 'byte' in st:
                    bit = CONT.match(ws[k]).group(1); k += 1
                else:
                    if k and k < len(ws) and SHEET.match(ws[k]): pass
                    continue
                if k >= len(ws) or not SHEET.match(ws[k]): continue
                sm = SHEET.match(ws[k]); sheet, column = int(sm.group(1)), int(sm.group(2)); k += 1
                text = ' '.join(ws[k:]).strip()
                addr = f"{st['area']}{st['byte']}.{bit}"
                entries[addr] = {
                    'address': addr, 'module': st.get('module', ''), 'device': '',
                    'sheet': f'{sheet}.{column}', 'text': text,
                    'pdf_page': page_of_sheet.get(sheet), 'list_page': pdf_page,
                    'reserve': text.upper().startswith('RESERV'), 'source': Path(path).name,
                }
    _devices(reader, entries)
    return entries

def _devices(reader, entries):
    """Sensor/valve and cable tags printed in the module column on the sheet (e.g. -B1381.1, -WB1381.1)."""
    by_page = {}
    for e in entries.values():
        if e['pdf_page']: by_page.setdefault(e['pdf_page'], []).append(e)
    for pno, es in by_page.items():
        words = [w for _, ws, _ in _rows(_cached(reader, pno - 1)) for w in ws]
        tags = {w for _, w in words}
        for e in es:
            n = e['address'][1:]
            dev = [t for t in tags if re.fullmatch(r'-[BYSKH][A-Z]?' + re.escape(n), t)]
            cab = [t for t in tags if re.fullmatch(r'-W[A-Z]?' + re.escape(n), t)]
            if dev: e['device'] = dev[0]
            if cab: e['cable'] = cab[0]

def parse_csv(path):
    raw = Path(path).read_bytes()
    for enc in ('utf-8-sig', 'cp1252'):
        try: text = raw.decode(enc); break
        except UnicodeDecodeError: continue
    reader = csv.DictReader(io.StringIO(text), delimiter=';' if text.split('\n', 1)[0].count(';') > text.split('\n', 1)[0].count(',') else ',')
    if not reader.fieldnames or 'address' not in [f.strip().lower() for f in reader.fieldnames]:
        raise ValueError('CSV needs at least an "address" column (optional: module, device, sheet, text, pdf_page).')
    entries = {}
    for i, row in enumerate(reader, 2):
        row = {k.strip().lower(): (v or '').strip() for k, v in row.items() if k}
        a = row['address'].upper().replace(' ', '')
        if not BIT.match(a): raise ValueError(f'CSV line {i}: "{row["address"]}" is not a PMC bit address like R1381.1')
        page = row.get('pdf_page', '')
        entries[a] = {'address': a, 'module': row.get('module', ''), 'device': row.get('device', ''),
                      'sheet': row.get('sheet', ''), 'text': row.get('text', ''),
                      'pdf_page': int(page) if page.isdigit() else None, 'list_page': None,
                      'reserve': row.get('text', '').upper().startswith('RESERV'), 'source': Path(path).name}
    return entries

IO_ADDR = re.compile(r'^(\d)([XY])(\d{1,4})\.([0-7])$')
IO_TITLE = re.compile(r'^(Ingång|Utgång|Input|Output|Eingang|Ausgang)\s+\d[XY]\d+\.0\s*-', re.I)
NOT_DESC = re.compile(r'VERSAPOINT|VERSAMAX|FSSB|\bPOINT\b|^(INPUT|OUTPUT|US|GND|FE|PE\d*|MPL|\.|[\d.,]+|X\d|\(.*\)|\+\w+)$', re.I)
TAG = re.compile(r'^-[A-Z0-9]*[A-Z][A-Z0-9.]*$')

def _center(x, text):
    return x + 2.15 * len(text)    # 7 pt drawing font, left-aligned fragments

def _description(col, top, pitch=10.2, lines=4):
    """Channel text: up to four lines on a fixed pitch below the address. Other labels are off that grid."""
    out = []
    for k in range(lines):
        row = sorted((x, t) for y, x, t in col if abs(top - k * pitch - y) < 0.9 and t != '.')
        if not row:
            if out or k: break
            continue          # some channels start on the second line
        out.extend(t for _, t in row)
    return ' '.join(out)

def parse_io_sheets_pdf(reader, name):
    """Drawings with one sheet per I/O byte (e.g. MAG: 'Ingång 1X100.0 - 1X100.7')."""
    entries = {}
    for pno, page in enumerate(reader.pages, 1):
        fr = _landscape(page, _cached(reader, pno - 1))
        if not any(IO_TITLE.match(t) for _, _, t in fr): continue
        nums = [(y, t) for y, x, t in fr if 8 < y < 22 and x > 1050 and t.isdigit()]
        sheet = max(nums)[1] if nums else ''   # sheet number in the title block (not the page count)
        addrs = [(y, _center(x, t), t) for y, x, t in fr if IO_ADDR.match(t)]
        if not addrs: continue
        ay = max(set(round(y) for y, _, _ in addrs), key=lambda v: sum(1 for y, _, _ in addrs if round(y) == v))
        cols = sorted((cx, t) for y, cx, t in addrs if abs(y - ay) < 3)
        first = [y for y, x, t in fr if 190 < y < 203 and t != '.']
        top = max(set(first), key=first.count) if first else 197.6   # first text line of the sheet
        for k, (cx, a) in enumerate(cols):
            lo = (cols[k - 1][0] + cx) / 2 if k else cx - 57
            hi = (cols[k + 1][0] + cx) / 2 if k + 1 < len(cols) else cx + 57
            col = [(y, x, t) for y, x, t in fr if lo <= _center(x, t) < hi]
            text = _description(col, top)
            num = a[2:]   # '100.1' from '1X100.1'
            tags = [t for y, x, t in col if TAG.match(t) and not t.startswith(('-XS', '-W', '-D', '-X'))]
            exact = [t for t in tags if t.endswith(num)]
            m = IO_ADDR.match(a)
            entries[a] = {'address': a, 'drawing_address': a, 'module': '', 'device': (exact or tags or [''])[0],
                          'sheet': sheet, 'text': text, 'pdf_page': pno, 'list_page': None,
                          'reserve': text.lower().startswith('reserv'), 'source': name,
                          'direction': 'input' if m.group(2) == 'X' else 'output', 'path': m.group(1)}
    return entries

def load_pypdf():
    import pypdf      # bundled in vendor/
    return pypdf

def import_schematic(path, reader=None):
    if reader is not None: return read_drawing(reader, path)
    if str(path).lower().endswith('.csv'): return parse_csv(path)
    try: import pypdf
    except ImportError: reader = None
    else: reader = pypdf.PdfReader(str(path))
    return read_drawing(reader, path)

def read_drawing(reader, path):
    try:
        return parse_fibro_pdf(path, reader)
    except ValueError:
        entries = parse_io_sheets_pdf(reader, Path(path).name)
        if not entries:
            raise ValueError('No address list (ADRESSLISTA) and no I/O sheets ("Ingång 1X100.0 - ...") found. '
                             'Scanned drawings cannot be read: use the digital PDF or a CSV.')
        return entries

def map_to_ladder(entries, data, transfers):
    """Translate drawing addresses to ladder addresses using rules proven by the ladder itself.
    Returns (mapped {ladder address: entry}, unmapped [entry])."""
    used = set(data.get('symbols', {})) | {r['address'] for r in data.get('refs', [])}
    copies = [t for t in transfers(data) if t['src_area'] == 'R' and t['dst_area'] == 'R']
    mapped, unmapped = {}, []
    for e in entries.values():
        a = e['address']; m = IO_ADDR.match(a)
        if not m:                                   # FIBRO address list: already ladder addresses
            e.setdefault('rule', 'drawing address = ladder address'); mapped[a] = e; continue
        path, area, byte, bit = m.group(1), m.group(2), int(m.group(3)), m.group(4)
        target = rule = None
        if path != '1':
            rule = f'path {path} (other PMC or DCS): not in this ladder'
        elif f'{area}{byte}.{bit}' in used:
            target, rule = f'{area}{byte}.{bit}', f'{area} address used directly in the ladder'
        elif area == 'X':
            for t in copies:   # DP input mirror: copy R(raw) -> R(byte) made by the ladder
                if t['dst_base'] <= byte < t['dst_base'] + t['count'] and t['dst_base'] >= 100 and t['src_base'] - t['dst_base'] >= 1000:
                    cand = f'R{byte}.{bit}'
                    if cand in used:
                        target = cand; rule = f"PROFIBUS input: ladder copies R{t['src_base'] + byte - t['dst_base']} -> R{byte} ({t['function'].get('block') or ''})"
                    break
        else:
            cand = f'R{1000 + byte}.{bit}'
            sym = data.get('symbols', {}).get(cand, '')
            if sym.split()[:1] and sym.split()[0].lower().startswith('q'):
                target, rule = cand, f'PROFIBUS output buffer R{1000 + byte} (output symbol {sym.split()[0]})'
        e['rule'] = rule or 'no matching ladder address found'
        if target:
            e['ladder_address'] = target; mapped[target] = e
        else:
            unmapped.append(e)
    return mapped, unmapped

def describe(entry):
    if not entry: return ''
    parts = [entry.get('device') or entry.get('module')]
    if entry.get('drawing_address') and entry.get('drawing_address') != entry.get('ladder_address', entry['drawing_address']):
        parts.append('drawing ' + entry['drawing_address'])
    if entry.get('device') and entry.get('module'): parts.append('module ' + entry['module'])
    if entry.get('cable'): parts.append('cable ' + entry['cable'])
    loc = 'sheet ' + entry['sheet'] if entry.get('sheet') else ''
    if entry.get('pdf_page'): loc += f" (PDF page {entry['pdf_page']})"
    text = entry.get('text', '') + (' (name from the program)' if entry.get('text') and entry.get('text_from') == 'program' else '')
    return ' | '.join(p for p in [text, ', '.join(x for x in parts if x), loc] if p)
