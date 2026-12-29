"""Maximo item number and shelves of the spare parts: data/barros_maximo.sqlite3, for all sectors.

Build:  python maximo_link.py [catalog]
The catalog is the one of the program Maximo Search on this PC. It is only read. It has no quantity in stock.
A part is linked when its order code AND its manufacturer are the same; the same code of another maker is another part.
"""
import json, os, re, sqlite3, sys
from contextlib import closing
from functools import lru_cache
from pathlib import Path
import parts_db

NAME = 'barros_maximo.sqlite3'; DB_PATH = parts_db.DB_PATH.with_name(NAME); SITE = 'S-TÄLJE'
CHECK = 'the drawing does not name the maker: check before ordering'
NOTE = 'quantity in stock is not shown'
# words that many makers share
COMMON = {'GMBH', 'CO', 'KG', 'AG', 'AB', 'LTD', 'INC', 'AND', 'THE', 'AUTOMATION', 'AUTOM', 'ELECTRIC', 'ELECTRONIC', 'ELECTRONICS', 'ELEKTRO', 'ELEKTRONIK', 'ELEKTROTECHNIK', 'INDUSTRIAL', 'INDUSTRIE',
          'INDUSTRI', 'TECHNOLOGY', 'TECHNIK', 'TEKNIK', 'GROUP', 'COMPANY', 'CORPORATION', 'SYSTEMS', 'SYSTEM', 'INTERNATIONAL', 'VERBINDUNGSTECHNIK', 'KONTAKTTECHN', 'COMPONENTS', 'SVENSKA', 'SWEDEN', 'SVERIGE', 'WERKE', 'CONTROL', 'CONTROLS'}
SAME_MAKER = {'PXC': 'PHONIX', 'MOLLER': 'EATON'}      # short name; bought by the other (as parts_db.plain writes them)

def code(text): return parts_db.squeeze(text or '')

def maker(name):
    words = {w for w in re.findall(r'[A-Z0-9&]{2,}', parts_db.plain(name or '')) if w not in COMMON}
    return {SAME_MAKER.get(w, w) for w in words}

def same_maker(a, b):
    """'GE-FANUC AUTOM.' and 'FANUC LTD'; 'WEIDMULLER' and 'Weidmüller Interface'. Short names must be equal."""
    return any(x == y or min(len(x), len(y)) >= 5 and (x.startswith(y) or y.startswith(x)) for x in maker(a) for y in maker(b))

def usable(text): return len(text) >= 5 and bool(re.search(r'\d', text))

def choose(rows):
    """[(item number, [[storeroom, shelf], ...])] of the catalog rows of one part: with a shelf first; without any shelf, the items that are still active."""
    items = {}
    for r in rows:
        if r['item'].upper().endswith('-R') or 'REPARATION' in (r['text'] or '').upper() or r['status'] == 'OBSOLETE': continue      # a repair order or an item that is gone
        i = items.setdefault(r['item'], {'status': r['status'], 'at': []})
        if r['site'] == SITE and r['bin'] and r['place'] == 'ACTIVE' and [r['room'], r['bin']] not in i['at']: i['at'].append([r['room'], r['bin']])
    there = [(n, sorted(i['at'])) for n, i in items.items() if i['at']]
    return sorted(there, key=lambda x: (-len(x[1]), x[0])) or sorted((n, []) for n, i in items.items() if i['status'] == 'ACTIVE')[:2]

def match(part, found):
    """(items, sure) for one part of a drawing; ([], True) when nothing is certain enough to show."""
    if not usable(code(part['type'])): return [], True
    if part['supplier']: return choose([r for r in found if same_maker(part['supplier'], r['maker'])]), True
    makers = [maker(r['maker']) for r in found if r['maker']]
    one = bool(makers) and all(m & makers[0] for m in makers)
    return (choose([r for r in found if r['maker']]) if one and len(code(part['type'])) >= 6 else []), False

def build(catalog, path=DB_PATH, parts=None):
    import sectors
    catalog, path = Path(catalog), Path(path); tmp = path.with_suffix('.tmp'); tmp.unlink(missing_ok=True); wanted = {}
    for p in parts if parts is not None else [r for s in sectors.available() for r in parts_db.load(s.parts)]: wanted.setdefault((code(p['type']), code(p['supplier'])), p)
    codes = {c for c, _ in wanted if usable(c)}; found = {}
    with closing(sqlite3.connect(f'{catalog.resolve().as_uri()}?mode=ro', uri=True)) as db:
        date = dict(db.execute('SELECT key, value FROM meta')).get('exported_at', '')[:10]
        for r in db.execute('SELECT item_number, type_designation, manufacturers_product_number, manufacturer, site, storeroom, bin, status, location_status, description FROM items'):
            for c in {code(r[1]), code(r[2])} & codes: found.setdefault(c, []).append(dict(zip(('item', 'type', 'mpn', 'maker', 'site', 'room', 'bin', 'status', 'place', 'text'), r)))
    if not found: raise SystemExit('No part of the drawings is in this catalog: the old file stays.')
    with closing(sqlite3.connect(tmp)) as db, db:
        db.execute('CREATE TABLE stock(code TEXT, supplier TEXT, items TEXT, sure INTEGER, PRIMARY KEY(code, supplier))'); db.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
        db.execute('INSERT INTO meta VALUES(?,?)', ('date', date)); n = shelf = 0
        for (c, s), p in wanted.items():
            items, sure = match(p, found.get(c, ()))
            if items: db.execute('INSERT INTO stock VALUES(?,?,?,?)', (c, s, json.dumps(items, ensure_ascii=False), int(sure))); n += 1; shelf += any(at for _, at in items)
    os.replace(tmp, path); return len(wanted), n, shelf, date

@lru_cache(maxsize=4)
def _load(path, stamp):
    with parts_db.machine_db._open(path) as db:
        return {(c, s): (json.loads(i), bool(sure)) for c, s, i, sure in db.execute('SELECT code, supplier, items, sure FROM stock')}, dict(db.execute('SELECT key, value FROM meta')).get('date', '')

def load(parts_path=None):
    """({(code, supplier): (items, sure)}, date of the catalog) of the file beside the parts database; empty without it."""
    path = Path(parts_path or parts_db.DB_PATH).with_name(NAME)
    try: return _load(path, path.stat().st_mtime_ns)
    except (OSError, sqlite3.Error, ValueError): return {}, ''

def of(part, stock): return stock[0].get((code(part['type']), code(part['supplier'])), ([], True)) if part['type'] else ([], True)

def shelves(at): return ' | '.join(f'{room}, {shelf}' for room, shelf in at)

def lines(part, stock):
    """Lines of the alarm summary under the part."""
    items, sure = of(part, stock)
    return [f"      Maximo {n}: " + (shelves(at) or 'no shelf in Södertälje') + ('' if sure else f' ({CHECK})') for n, at in items[:2]]

def source_line(stock): return f'  Shelves from Maximo, {stock[1]}; {NOTE}.'

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    source = sys.argv[1] if len(sys.argv) > 1 else Path(os.environ['LOCALAPPDATA']) / 'MaximoSearch' / 'Data' / 'maximo_article_catalog.db'
    print('%d different parts, %d in Maximo, %d with a shelf in Södertälje, catalog of %s' % build(source)); print(f'{DB_PATH} ({DB_PATH.stat().st_size / 1e6:.1f} MB)')
