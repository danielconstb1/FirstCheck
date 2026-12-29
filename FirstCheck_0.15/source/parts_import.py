"""Reads the parts list (Stycklista) at the end of the MAG electrical drawings. The drawing is only read."""
import re
import schematic_import as s

# left edge of each column in the list; the newer drawings print the same page at 3/4 of the size
COLUMNS = (('tag', 0), ('qty', 115), ('name', 180), ('text1', 310), ('text2', 420), ('type', 650), ('supplier', 808), ('article', 918), ('ref', 1018))
TAG = re.compile(r'^=\w*\+')
REF = re.compile(r'^=\w*\+?\w*/(\d+)\.\s*(\d+)$')

def page_rows(frags):
    """[{tag, qty, name, text1, text2, type, supplier, article, ref}] of one page, top to bottom; [] when it is no parts list."""
    for turned, scale in ((True, 1.0), (False, .7518), (False, 1.0), (True, .7518)):
        cells = [(f[1] / scale, f[0], f[2]) if turned else (f[0] / scale, -f[1], f[2]) for f in frags]      # (along the row, down the page, text)
        if turned: cells = [(u, -v, t) for u, v, t in cells]
        refs = sorted(v for u, v, t in cells if 1005 < u < 1045 and re.match(r'^=\w*\+?\w*[^/]*/', t.strip()))
        starts = sorted({v for u, v, t in cells if 10 < u < 40 and TAG.match(t.strip())} | set(refs))
        if len(refs) < 1: continue
        rows = []
        for v in starts:
            if not rows or v - rows[-1][0] > 3: rows.append((v, {}))
        for u, v, t in sorted(cells):
            near = min(rows, key=lambda r: abs(r[0] - v))
            if abs(near[0] - v) > 3 or not t.strip(): continue
            col = [n for n, x in COLUMNS if u >= x][-1]; near[1][col] = (near[1].get(col, '') + ' ' + t.strip()).strip()
        return [{n: r.get(n, '') for n, _ in COLUMNS} for _, r in rows]
    return []

def is_parts_page(frags):
    texts = {f[2].strip() for f in frags}
    return 'STKL' in texts or '=STKL' in texts

def sheet_pages(reader):
    """{sheet number: PDF page}, from the title blocks."""
    out = {}
    for i, page in enumerate(reader.pages):
        nums = [(y, t) for y, x, t in s._landscape(page, s._cached(reader, i)) if 8 < y < 22 and x > 1050 and t.isdigit()]
        if nums: out.setdefault(int(max(nums)[1]), i + 1)
    return out

def read_parts(reader):
    """(rows with list_page, sheet, pdf_page; number of sheet references printed on the list pages)."""
    out = []; printed = 0; pages = sheet_pages(reader)
    for i in range(len(reader.pages)):
        frags = s._cached(reader, i)
        if not is_parts_page(frags): continue
        printed += sum(bool(REF.search(f[2])) for f in frags)
        for r in page_rows(frags):
            m = REF.search(r['ref'])
            out.append({**r, 'list_page': i + 1, 'sheet': f'{m[1]}.{m[2]}' if m else '', 'pdf_page': pages.get(int(m[1])) if m else None})
    return out, printed
