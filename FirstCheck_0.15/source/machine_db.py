"""Ready-made machine database: ladder + HMI alarm texts + electrical drawing of every machine.
The Siemens machines of CH2 (folders _LEHNERT, _VIVERK, _BAYER) are read by s7_import.py and go to the same database.

Build:  python machine_db.py [root folder]      (root holds SVnnnnn_MAG / SVnnnnn_GSA folders)
Source folders are only read. The database is replaced only after every machine was built.
"""
import hashlib, json, os, re, sqlite3, sys, time, zlib
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / 'data' / 'barros_machines.sqlite3'
FOLDER = re.compile(r'^(SV\d{5})_(\w+)$')
NAMES = Path(__file__).resolve().parent / 'machine_names.csv'      # confirmed names: they win over the text in the drawing
ORIGIN = 'Fanuc'      # Siemens readers will write the same tables with another origin

SCHEMA = '''
CREATE TABLE machines(machine TEXT PRIMARY KEY, operation TEXT, kind TEXT, origin TEXT, alarms INTEGER, direct INTEGER,
                      channels INTEGER, channels_linked INTEGER, notes TEXT, built_at TEXT, payload BLOB);
CREATE TABLE sources(machine TEXT, kind TEXT, path TEXT, sha256 TEXT);
CREATE TABLE alarms(machine TEXT, number TEXT, address TEXT, status TEXT, message TEXT, origin TEXT);
CREATE TABLE io(machine TEXT, drawing_address TEXT, ladder_address TEXT, device TEXT, text TEXT, sheet TEXT, pdf_page INTEGER, note TEXT, origin TEXT);
CREATE INDEX alarms_i ON alarms(machine, number);
CREATE INDEX io_i ON io(machine, ladder_address);
'''

def find_machines(root):
    out = []
    for p in sorted(Path(root).iterdir()):
        m = FOLDER.match(p.name)
        if p.is_dir() and m: out.append((m.group(1), m.group(2), p))
    return out

def choose_drawing(machine, drawings):
    """drawings: [(path, {machine digits printed in the title block})]. Only a drawing that names this machine."""
    own = [p for p, nums in drawings if machine[2:] in nums]
    rejected = [(p, nums) for p, nums in drawings if machine[2:] not in nums]
    own.sort(key=lambda p: (p.stem.upper() != machine, p.name))
    return own, rejected

def _operation(texts):
    found = [m for t in texts for m in re.findall(r'\bOP ?(\d+)(?:[./_-](\d))?', t)]
    if not found: return ''
    n, sub = max(found, key=lambda f: bool(f[1]))
    return f'OP{n}.{sub}' if sub else f'OP{n}'

def names(path=None):
    """{machine: name} from machine_names.csv (';' or ',' as separator, so Excel can save it)."""
    path = Path(path or NAMES)
    if not path.exists(): return {}
    raw = path.read_bytes()
    try: text = raw.decode('utf-8-sig')
    except UnicodeDecodeError: text = raw.decode('cp1252', 'replace')
    rows = [re.split('[;,]', line, maxsplit=1) for line in text.splitlines()]
    return {r[0].strip().strip('"').upper(): r[1].strip().strip('"') for r in rows if len(r) == 2 and re.fullmatch(r'"?SV\d{5}"?', r[0].strip(), re.I) and r[1].strip()}

def area_name(kind, operation):
    """GSA machines are the portals: 'OP20.1' in the drawing is Portal 20 on the shop floor."""
    return re.sub(r'^OP(\d+).*', r'Portal \1', operation) if kind == 'GSA' else operation

def build_machine(machine, kind, folder, root):
    import diagnostics as d, schematic_import as s
    from alarm_hints import add_hints
    folder, root = Path(folder), Path(root); notes = []; sources = []
    def source(k, p): sources.append((machine, k, p.relative_to(root).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest()))
    ladder = folder / f'{machine}_PMC1.txt'
    data = d.compile_project([ladder], machine); source('ladder', ladder)
    texts = [p for p in (folder / 'HMI' / 'VtsData' / n for n in ('MachineAlarm.msgxml', 'OPMessage.msgxml')) if p.exists()]
    if texts:
        before = len(data['warnings']); data = d.add_message_texts(data, texts)
        notes += data['warnings'][before:]
        for p in texts: source('hmi', p)
    drawings, readers = [], {}
    pdfs = sorted(p for p in (folder / 'Schematic').glob('*') if p.suffix.lower() == '.pdf') if (folder / 'Schematic').is_dir() else []
    for p in pdfs:
        pypdf = s.load_pypdf(); readers[p] = pypdf.PdfReader(str(p)); drawings.append((p, s.drawing_machines(readers[p])))
    own, rejected = choose_drawing(machine, drawings); operation = ''
    for p, nums in rejected: notes.append(f"{p.name}: title block is for {', '.join('SV' + n for n in sorted(nums)) or 'unidentified machine'}; not used.")
    if own:
        p = own[0]; operation = _operation([t for i in range(min(3, len(readers[p].pages))) for _, _, t in s._cached(readers[p], i)])
        data = d.add_schematic(data, p, readers[p]); data['schematic_source']['rel'] = p.relative_to(root).as_posix(); source('drawing', p)
    else: notes.append('No electrical drawing for this machine.')
    operation = names().get(machine) or area_name(kind, operation)
    data['operation'] = operation; data['prebuilt'] = True
    status = d.StatusIndex(data, d.matching_transfers, d.transfers); add_hints(data, status.status)
    alarms = [(machine, a['number'], a['address'], status.status(a), a['message'], ORIGIN) for a in data['alarms']]
    io = [(machine, r['number'], '' if r.get('unmapped') else r['address'], r['io'].get('device', ''), r['message'], r['io'].get('sheet', ''),
           r['io'].get('pdf_page'), d.io_note(r), ORIGIN) for r in d.io_rows(data)]
    row = (machine, operation, kind, ORIGIN, len(alarms), Counter(a[3] for a in alarms)['Direct'], len(io), sum(bool(r[2]) for r in io),
           '\n'.join(notes), datetime.now().isoformat(timespec='seconds'), _pack(data))
    return row, sources, alarms, io

def add_sister_comments(results):
    from signal_comments import share_comments
    out = []
    for kind in sorted({r[0][2] for r in results}):
        group = [r for r in results if r[0][2] == kind]
        data = {r[0][0]: json.loads(zlib.decompress(r[0][-1])) for r in group}; share_comments(data)
        out += [((*r[0][:-1], _pack(data[r[0][0]])), *r[1:]) for r in group]
    return out

def _pack(data): return zlib.compress(json.dumps(data, ensure_ascii=False).encode('utf-8'), 6)

def write_db(results, path=DB_PATH):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix('.tmp')
    tmp.unlink(missing_ok=True)
    with closing(sqlite3.connect(tmp)) as db, db:
        db.executescript(SCHEMA)
        for row, sources, alarms, io in results:
            for table, rows in (('machines', [row]), ('sources', sources), ('alarms', alarms), ('io', io)):
                if rows: db.executemany(f"INSERT INTO {table} VALUES({','.join('?' * len(rows[0]))})", rows)
    os.replace(tmp, path)

def _open(path): return closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True))

def list_machines(path=DB_PATH):
    if not Path(path).exists(): return []
    cols = 'machine', 'operation', 'kind', 'origin', 'alarms', 'direct', 'channels', 'channels_linked', 'notes', 'built_at'
    with _open(path) as db: rows = [dict(zip(cols, r)) for r in db.execute(f"SELECT {','.join(cols)} FROM machines ORDER BY machine")]
    known = names()
    for m in rows: m['operation'] = known.get(m['machine']) or m['operation']
    return rows

def alarm_index(path=DB_PATH):
    """Every alarm of every machine, for the search in all machines."""
    from summary_view import alarm_text
    name = {m['machine']: m['operation'] for m in list_machines(path)}
    if not name: return []
    with _open(path) as db: rows = db.execute('SELECT machine, number, address, status, message FROM alarms ORDER BY number, machine').fetchall()
    out = []
    for m, n, a, s, t in rows:
        t = alarm_text({'number': n, 'message': t}) or '[no text]'
        out.append({'machine': m, 'name': name[m], 'number': n, 'address': a, 'status': s, 'text': t, 'find': f'{n} {a} {t}'.casefold()})
    return out

def find_alarms(index, query):
    """(alarms that can appear, hidden alarms with exactly this number). Every word must match; exact numbers come first.
    An alarm without a known link is in both: it can come, so its text is shown."""
    from system_bits import HIDDEN, NOT_LINKED
    q = query.casefold().strip(); words = q.split()
    if not words: return [], []
    hits = [a for a in index if a['status'] not in HIDDEN and all(w in a['find'] for w in words)]
    hits += [a for a in index if a['status'] == NOT_LINKED and q in (a['number'].casefold(), a['address'].casefold())]
    return sorted(hits, key=lambda a: (q not in (a['number'].casefold(), a['address'].casefold()))), [a for a in index if a['status'] in HIDDEN and a['number'].casefold() == q]

def load_machine(machine, path=DB_PATH):
    with _open(path) as db: row = db.execute('SELECT payload FROM machines WHERE machine=?', (machine,)).fetchone()
    if row is None: raise KeyError(machine)
    data = json.loads(zlib.decompress(row[0])); data['operation'] = names().get(machine) or data.get('operation', ''); src = data.get('schematic_source')
    if src and src.get('rel'):          # the project folder may have moved: look upwards from the database
        for up in Path(path).resolve().parents:
            if (up / src['rel']).exists(): src['path'] = str(up / src['rel']); break
    from sectors import SECTORS, parts_for
    if Path(path).name != SECTORS[0].db.name and parts_for(path) != Path(path).with_name(SECTORS[0].parts.name): data['parts_db'] = str(parts_for(path))
    return data

def label(m): return ' '.join(x for x in (m['machine'], m['operation'], f"({m['kind']})") if x)

def _job(a):
    import s7_import
    t = time.time(); r = (s7_import.build_machine if a[1] in s7_import.OTHER_KINDS else build_machine)(*a); return r, time.time() - t

def main(root):
    from concurrent.futures import ProcessPoolExecutor
    root = Path(root).resolve(); machines = find_machines(root)
    if not machines: raise SystemExit(f'No SVnnnnn_xxx folder in {root}')
    print(f'{len(machines)} machines in {root}. Source folders are read-only.', flush=True); results = []
    with ProcessPoolExecutor(max(1, min(12, (os.cpu_count() or 2) // 2))) as ex:
        for r, sec in ex.map(_job, [(m, k, str(p), str(root)) for m, k, p in machines]):
            row = r[0]; results.append(r)
            print(f'{row[0]} {row[1]:10} {row[2]} alarms={row[4]} direct={row[5]} channels={row[6]} linked={row[7]} {sec:.0f}s' + (' | ' + row[8].replace('\n', ' | ') if row[8] else ''), flush=True)
    results = add_sister_comments(results)
    write_db(results); print(f'Database ready: {DB_PATH} ({DB_PATH.stat().st_size / 1e6:.1f} MB)')

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
