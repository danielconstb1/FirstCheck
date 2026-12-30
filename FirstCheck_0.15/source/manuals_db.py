"""Offline manufacturer manual cross-reference database (FANUC 31i-A/B, SINUMERIK 840D sl / SINAMICS S120).

Read-only lookups backed by data/barros_manuals.sqlite3 (built by manuals_import.py / Build_Manuals.cmd).
Provides alarm cause/remedy summaries, NC<->PLC / PMC interface signal descriptions, and direct PDF page references.
"""
import os, re, sqlite3
from contextlib import closing
from pathlib import Path

NAME = 'barros_manuals.sqlite3'
DB_PATH = Path(__file__).resolve().parent / 'data' / NAME
MANUALS_ROOT = Path(r'D:\Manuals')

# Confirmed machine-to-controller mapping.
FANUC_31IA = frozenset({
    'SV39020', 'SV39021', 'SV39022', 'SV39023', 'SV39024', 'SV39025',
    'SV39029', 'SV39032', 'SV39036', 'SV39041', 'SV39042',
})
FANUC_31IB = frozenset({
    'SV39027', 'SV39028', 'SV39030', 'SV39031', 'SV39034', 'SV39035',
    'SV90426', 'SV90427',
})
SIEMENS_840DSL = frozenset({
    'SV94500', 'SV94502', 'SV94503', 'SV94504', 'SV94505', 'SV94506',
    'SV94507', 'SV94508', 'SV94509', 'SV94510', 'SV94511', 'SV94512',
    'SV94513', 'SV94514', 'SV94515', 'SV94516', 'SV94517', 'SV94518',
    'SV94519', 'SV94520', 'SV94521', 'SV94522', 'SV94523', 'SV94524',
    'SV94525', 'SV94526', 'SV94527', 'SV94528', 'SV94529', 'SV94530',
    'SV94531', 'SV94532', 'SV94533', 'SV94535', 'SV94539', 'SV94540',
    'SV94541', 'SV94542', 'SV94546', 'SV94552', 'SV94556',
})
# Siemens PLC-only machines have no 840D sl or Fanuc NC manual.
SIEMENS_PLC_ONLY = frozenset({
    'SV39033', 'SV39038', 'SV39040', 'SV39043', 'SV39044',
    'SV94534', 'SV94536', 'SV94537', 'SV94538', 'SV94543',
    'SV94547', 'SV94548', 'SV94551', 'SV94553', 'SV94554',
})
PLC_ONLY_KINDS = frozenset({'LEHNERT', 'VIVERK', 'BAYER', 'ECOCLEAN', 'JENOPTIK', 'ZEISS', 'MARPOSS'})

CONTROLLER_NAMES = {
    'fanuc_31ia': 'FANUC Series 31i-MODEL A',
    'fanuc_31ib': 'FANUC Series 31i-MODEL B',
    'siemens_840dsl': 'SINUMERIK 840D sl / SINAMICS S120',
}

SCHEMA = '''
CREATE TABLE manuals(
    id TEXT PRIMARY KEY,
    controller TEXT NOT NULL,
    title TEXT NOT NULL,
    filename TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    source_path TEXT NOT NULL,
    pages INTEGER NOT NULL,
    built_at TEXT NOT NULL
);
CREATE TABLE alarm_refs(
    controller TEXT NOT NULL,
    code TEXT NOT NULL,
    code_num TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    cause TEXT NOT NULL,
    remedy TEXT NOT NULL,
    manual_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    PRIMARY KEY (controller, code, manual_id)
);
CREATE TABLE signal_refs(
    controller TEXT NOT NULL,
    address TEXT NOT NULL,
    symbol TEXT NOT NULL,
    name TEXT NOT NULL,
    direction TEXT NOT NULL,
    manual_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    PRIMARY KEY (controller, address, manual_id)
);
CREATE INDEX alarm_refs_ctrl_code ON alarm_refs(controller, code);
CREATE INDEX alarm_refs_ctrl_num ON alarm_refs(controller, code_num);
CREATE INDEX signal_refs_ctrl_addr ON signal_refs(controller, address);
'''

FANUC_SIG = re.compile(r'^([GFXYR])0*(\d+)(?:[.#]([0-7]))?$', re.I)
SIEMENS_SIG = re.compile(r'^DB0*(\d+)\.DB([XBWD])0*(\d+)(?:\.([0-7]))?$', re.I)
FANUC_PREFIX_ALARM = re.compile(r'^(PS|BG|SR|SW|SV|OT|IO|PW|SP|OH|DS|IE|ERR|ER|WN|EX|SYS)0*(\d+)$', re.I)
SINAMICS_ALARM = re.compile(r'^([FANC])0*(\d+)$', re.I)


def controller_for(machine, kind='', data=None):
    """Controller family key for a machine, or None when no NC/controller manual applies."""
    if data and data.get('controller') in CONTROLLER_NAMES:
        return data['controller']
    m = (machine or '').strip().upper()
    k = (kind or '').strip().upper()
    if m in SIEMENS_PLC_ONLY or k in PLC_ONLY_KINDS:
        return None
    if data and (data.get('no_nc') or data.get('tool') == 'TIA Portal'):
        return None
    if m in FANUC_31IA:
        return 'fanuc_31ia'
    if m in FANUC_31IB:
        return 'fanuc_31ib'
    if m in SIEMENS_840DSL or k == 'GROB':
        return 'siemens_840dsl'
    return None


def controller_label(controller):
    return CONTROLLER_NAMES.get(controller, '')


def db_path_for(data=None, path=None):
    """Resolve the manuals SQLite database path (explicit override, data hint, or default)."""
    if path is not None:
        return Path(path)
    if data and data.get('manuals_db'):
        return Path(data['manuals_db'])
    return DB_PATH


def _open(path):
    return closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True))


def write_db(manuals, alarms, signals, path=DB_PATH):
    """Atomically write the manuals index database."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.unlink(missing_ok=True)
    with closing(sqlite3.connect(tmp)) as db, db:
        db.executescript(SCHEMA)
        if manuals:
            db.executemany(
                'INSERT OR REPLACE INTO manuals(id,controller,title,filename,rel_path,source_path,pages,built_at) VALUES(?,?,?,?,?,?,?,?)',
                manuals,
            )
        if alarms:
            db.executemany(
                'INSERT OR IGNORE INTO alarm_refs(controller,code,code_num,category,title,cause,remedy,manual_id,page) VALUES(?,?,?,?,?,?,?,?,?)',
                alarms,
            )
        if signals:
            db.executemany(
                'INSERT OR IGNORE INTO signal_refs(controller,address,symbol,name,direction,manual_id,page) VALUES(?,?,?,?,?,?,?)',
                signals,
            )
    os.replace(tmp, path)
    return path


def available(path=DB_PATH):
    return Path(path).is_file()


def list_manuals(controller=None, path=DB_PATH):
    p = Path(path)
    if not p.is_file():
        return []
    cols = ('id', 'controller', 'title', 'filename', 'rel_path', 'source_path', 'pages', 'built_at')
    try:
        with _open(p) as db:
            if controller:
                rows = db.execute(f"SELECT {','.join(cols)} FROM manuals WHERE controller=? ORDER BY id", (controller,)).fetchall()
            else:
                rows = db.execute(f"SELECT {','.join(cols)} FROM manuals ORDER BY controller, id").fetchall()
        result = [dict(zip(cols, r)) for r in rows]
        if p.with_name('fanuc_parameters.json').exists():
            for ctrl, name, pages in [('fanuc_31ia','B-63950EN_04_02',682), ('fanuc_31ib','B-64490EN_08',1022)]:
                mid = name.split('_')[0]
                if (not controller or controller == ctrl) and not any(m['id']==mid for m in result):
                    result.append(dict(id=mid, controller=ctrl, title='CNC Parameter Manual '+mid,
                                       filename=name+'.pdf', rel_path='Fanuc/'+name+'.pdf',
                                       source_path='', pages=pages, built_at=''))
        if p.with_name('siemens_parameters.json').exists():
            if (not controller or controller == 'siemens_840dsl') and not any(m['id']=='LIS1sl' for m in result):
                result.append(dict(id='LIS1sl', controller='siemens_840dsl',
                                   title='SINUMERIK 840D sl / SINAMICS S120 Parameter Manual (LIS1sl)',
                                   filename='LIS1sl_1015_en_en-US_109481530.pdf',
                                   rel_path='DocOnCd V4.7 SP4/data/tomcat/webapps/NCCOM04/data/LIS1sl_1015_en_en-US_109481530.pdf',
                                   source_path='', pages=1822, built_at=''))
        return result
    except sqlite3.Error:
        return []


def manual_by_id(manual_id, path=DB_PATH):
    p = Path(path)
    if not p.is_file() or not manual_id:
        return None
    cols = ('id', 'controller', 'title', 'filename', 'rel_path', 'source_path', 'pages', 'built_at')
    try:
        with _open(p) as db:
            row = db.execute(f"SELECT {','.join(cols)} FROM manuals WHERE id=?", (manual_id,)).fetchone()
        if row:
            return dict(zip(cols, row))
        return next((m for m in list_manuals(path=p) if m['id']==manual_id), None)
    except sqlite3.Error:
        return None


def resolve_pdf(manual, db_path=DB_PATH, manuals_root=None):
    """Locate the PDF file for a manual entry: portable Manuals/ folder first, then D:\\Manuals, then recorded source_path."""
    if not manual:
        return None
    rel = (manual.get('rel_path') or '').replace('\\', '/').lstrip('/')
    filename = manual.get('filename') or (Path(rel).name if rel else '')
    candidates = []
    env_root = os.environ.get('FIRSTCHECK_MANUALS_DIR')
    if manuals_root:
        candidates.append(Path(manuals_root) / rel)
        if filename:
            candidates.append(Path(manuals_root) / filename)
    if env_root:
        candidates.append(Path(env_root) / rel)
        if filename:
            candidates.append(Path(env_root) / filename)
    if db_path:
        for up in Path(db_path).resolve().parents:
            if rel:
                candidates.append(up / 'Manuals' / rel)
            if filename:
                candidates.append(up / 'Manuals' / filename)
    if rel:
        candidates.append(MANUALS_ROOT / rel)
    if manual.get('source_path'):
        candidates.append(Path(manual['source_path']))
    for c in candidates:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def canonical_signal(controller, address):
    """Return ordered candidate canonical addresses for a controller interface signal, or []."""
    addr = (address or '').strip().upper()
    if not addr or not controller:
        return []
    if controller.startswith('fanuc_'):
        m = FANUC_SIG.fullmatch(addr)
        if not m:
            return []
        area, byte_s, bit = m.groups()
        area = area.upper()
        byte_n = int(byte_s)
        if area not in ('G', 'F') and not (area == 'R' and 9000 <= byte_n <= 9499):
            return []
        if bit is not None:
            return [f'{area}{byte_n}.{bit}', f'{area}{byte_n}']
        return [f'{area}{byte_n}']
    if controller == 'siemens_840dsl':
        m = SIEMENS_SIG.fullmatch(addr)
        if not m:
            return []
        db_n, size, byte_s, bit = int(m.group(1)), m.group(2).upper(), int(m.group(3)), m.group(4)
        if db_n == 10:
            db_key = 'DB10'
        elif 21 <= db_n <= 30:
            db_key = 'DB21-30'
        elif 31 <= db_n <= 61:
            db_key = 'DB31-61'
        elif db_n in (11, 18, 19, 20, 71, 72, 73):
            db_key = f'DB{db_n}'
        else:
            return []
        if size == 'X' and bit is not None:
            return [f'{db_key}.DBX{byte_s}.{bit}', f'{db_key}.DBB{byte_s}']
        return [f'{db_key}.DB{size}{byte_s}', f'{db_key}.DBB{byte_s}']
    return []


def lookup_signal(controller, address, path=DB_PATH):
    """Look up an NC<->PLC or PMC interface signal in the manuals database."""
    p = Path(path)
    if not controller or not p.is_file():
        return None
    keys = canonical_signal(controller, address)
    if not keys:
        return None
    sql = '''
        SELECT s.controller, s.address, s.symbol, s.name, s.direction, s.manual_id, s.page,
               m.title, m.filename, m.rel_path, m.source_path
        FROM signal_refs s JOIN manuals m ON m.id = s.manual_id
        WHERE s.controller=? AND s.address=?
        ORDER BY s.manual_id LIMIT 1
    '''
    cols = ('controller', 'address', 'symbol', 'name', 'direction', 'manual_id', 'page',
            'manual_title', 'filename', 'rel_path', 'source_path')
    try:
        with _open(p) as db:
            for k in keys:
                row = db.execute(sql, (controller, k)).fetchone()
                if row:
                    return dict(zip(cols, row))
    except sqlite3.Error:
        return None
    return None


def _alarm_candidates(controller, code):
    """(exact_codes, numeric_codes) to match in alarm_refs."""
    raw = (code or '').strip().upper().replace(' ', '')
    if not raw:
        return [], []
    exact, nums = [], []
    if controller.startswith('fanuc_'):
        m = FANUC_PREFIX_ALARM.fullmatch(raw)
        if m:
            pref, num = m.group(1).upper(), int(m.group(2))
            if pref in ('ER', 'WN', 'ERR'):
                exact.extend([f'{pref}{num:02d}', f'{pref}{num}'])
            elif pref == 'SYS':
                exact.append(f'SYS{num:03d}')
            else:
                exact.extend([f'{pref}{num:04d}', f'{pref}{num}'])
        elif raw.isdigit():
            n = int(raw)
            exact.append(raw)
            nums.append(str(n))
        else:
            exact.append(raw)
    elif controller == 'siemens_840dsl':
        m = SINAMICS_ALARM.fullmatch(raw)
        if m:
            pref, num = m.group(1).upper(), int(m.group(2))
            exact.extend([f'{pref}{num:05d}', f'{pref}{num}'])
            # SINUMERIK 840D sl maps SINAMICS faults/alarms into 200000 + code.
            if num < 100000:
                exact.append(str(200000 + num))
            nums.append(str(num))
        elif raw.isdigit():
            n = int(raw)
            exact.append(str(n))
            nums.append(str(n))
            # 840D sl SINAMICS alarm 20xxxx -> S120 F0xxxx / A0xxxx
            if 200000 <= n < 300000:
                sub = n - 200000
                exact.extend([f'F{sub:05d}', f'A{sub:05d}', f'N{sub:05d}', f'C{sub:05d}'])
        else:
            exact.append(raw)
    else:
        exact.append(raw)
    return list(dict.fromkeys(exact)), list(dict.fromkeys(nums))


def _alarm_row(columns, values):
    entry = dict(zip(columns, values))
    # Legacy two-page scans can append the next table to the previous alarm.
    if entry['manual_id'] in ('B-63945EN', 'B-65270EN'):
        for field in ('cause', 'remedy'):
            text = entry.get(field)
            if text:
                entry[field] = text.partition('A.ALARM LIST APPENDIX B-63945EN/04')[0].rstrip()
    return entry


def lookup_alarm(controller, code, path=DB_PATH, limit=5):
    """Look up an NC/system/drive alarm code in the manuals database."""
    p = Path(path)
    if not controller or not code or not p.is_file():
        return []
    exact, nums = _alarm_candidates(controller, code)
    if not exact and not nums:
        return []
    cols = ('controller', 'code', 'code_num', 'category', 'title', 'cause', 'remedy',
            'manual_id', 'page', 'manual_title', 'filename', 'rel_path', 'source_path')
    base_sql = '''
        SELECT a.controller, a.code, a.code_num, a.category, a.title, a.cause, a.remedy,
               a.manual_id, a.page, m.title, m.filename, m.rel_path, m.source_path
        FROM alarm_refs a JOIN manuals m ON m.id = a.manual_id
        WHERE a.controller=? AND
    '''
    out = []
    seen = set()
    try:
        with _open(p) as db:
            if exact:
                ph = ','.join('?' * len(exact))
                rows = db.execute(base_sql + f" a.code IN ({ph}) ORDER BY (a.remedy = ''), a.code, a.manual_id", [controller, *exact]).fetchall()
                for r in rows:
                    k = (r[1], r[7])
                    if k not in seen:
                        seen.add(k)
                        out.append(_alarm_row(cols, r))
            if not out and nums:
                ph = ','.join('?' * len(nums))
                rows = db.execute(base_sql + f" a.code_num IN ({ph}) ORDER BY (a.remedy = ''), a.code, a.manual_id", [controller, *nums]).fetchall()
                for r in rows:
                    k = (r[1], r[7])
                    if k not in seen:
                        seen.add(k)
                        out.append(_alarm_row(cols, r))
    except sqlite3.Error:
        return []
    return out[:limit]


def search_alarms(controller, query='', path=DB_PATH, limit=120):
    """Search NC/system/drive alarms in the manuals database for a controller."""
    p = Path(path)
    if not controller or not p.is_file():
        return []
    q = (query or '').strip()
    cols = ('controller', 'code', 'code_num', 'category', 'title', 'cause', 'remedy',
            'manual_id', 'page', 'manual_title', 'filename', 'rel_path', 'source_path')
    base_sql = '''
        SELECT a.controller, a.code, a.code_num, a.category, a.title, a.cause, a.remedy,
               a.manual_id, a.page, m.title, m.filename, m.rel_path, m.source_path
        FROM alarm_refs a JOIN manuals m ON m.id = a.manual_id
        WHERE a.controller=?
    '''
    try:
        with _open(p) as db:
            if not q:
                rows = db.execute(base_sql + ' ORDER BY a.code LIMIT ?', (controller, limit)).fetchall()
                return [_alarm_row(cols, r) for r in rows]
            # Exact code matches come first.
            direct = lookup_alarm(controller, q, path=p, limit=limit)
            seen = {(r['code'], r['manual_id']) for r in direct}
            words = q.split()
            clauses = ' AND '.join(
                "(a.code LIKE ? OR a.title LIKE ? OR a.cause LIKE ? OR a.remedy LIKE ?)"
                for _ in words
            )
            params = [controller]
            for w in words:
                like = f'%{w}%'
                params.extend([like, like, like, like])
            params.append(limit)
            rows = db.execute(base_sql + f' AND {clauses} ORDER BY a.code LIMIT ?', params).fetchall()
            out = list(direct)
            for r in rows:
                d = _alarm_row(cols, r)
                k = (d['code'], d['manual_id'])
                if k not in seen:
                    seen.add(k)
                    out.append(d)
                if len(out) >= limit:
                    break
            return out
    except sqlite3.Error:
        return []


def all_alarms(controller, path=DB_PATH):
    """All indexed alarms for one controller (deduplicated per code, preferring entries with remedy)."""
    p = Path(path)
    if not controller or not p.is_file():
        return []
    cols = ('code', 'category', 'title', 'cause', 'remedy', 'manual_id', 'page', 'manual_title')
    sql = '''
        SELECT a.code, a.category, a.title, a.cause, a.remedy, a.manual_id, a.page, m.title
        FROM alarm_refs a JOIN manuals m ON m.id = a.manual_id
        WHERE a.controller=?
        ORDER BY a.code, (a.remedy = ''), a.manual_id
    '''
    try:
        with _open(p) as db:
            by_code = {}
            for r in db.execute(sql, (controller,)).fetchall():
                d = _alarm_row(cols, r)
                if d['code'] not in by_code:
                    by_code[d['code']] = d
            return list(by_code.values())
    except sqlite3.Error:
        return []


def format_alarm_lines(entries):
    """Concise lines for the Technician Summary / manual alarm view."""
    if not entries:
        return []
    from fanuc_checks import remedy_label
    out = ['MANUFACTURER MANUAL']
    for e in entries[:3]:
        head = f"  {e['code']}  {e['title']}" if e['title'] else f"  {e['code']}"
        out.append(head)
        if e.get('cause'):
            out.append('    Cause: ' + e['cause'])
        if e.get('remedy'):
            out.append('    ' + remedy_label(e.get('controller'), e) + ': ' + e['remedy'])
        out.append(f"    Source: {e['manual_title']} | Manual [{e['manual_id']}] page {e['page']}")
    return out


def format_manual_alarm_summary(entry, machine=''):
    """Full summary text when viewing an NC/System alarm directly from the manufacturer manual."""
    ctrl = controller_label(entry.get('controller', ''))
    title = f"{entry['code']}  {entry['title']}" if entry.get('title') else entry['code']
    lines = [title, '']
    if machine or ctrl:
        lines.append('    '.join(x for x in (f'Machine: {machine}' if machine else '', f'Controller: {ctrl}' if ctrl else '') if x))
    if entry.get('category'):
        lines.append(f"Category: {entry['category']} alarm (from manufacturer manual; not in machine PLC/PMC alarm list)")
    lines.append('')
    from fanuc_checks import manual_checks, remedy_label
    checks = manual_checks(entry.get('controller'), entry)
    if checks:
        lines.extend(['WHAT TO CHECK (diagnostic context, read only)', *checks, ''])
    lines.append('MANUFACTURER MANUAL')
    if entry.get('cause'):
        lines.append('  Cause: ' + entry['cause'])
    if entry.get('remedy'):
        lines.append('  ' + remedy_label(entry.get('controller'), entry) + ': ' + entry['remedy'])
    if not entry.get('cause') and not entry.get('remedy'):
        lines.append('  See the manual page for details.')
    lines.append(f"  Source: {entry['manual_title']} | Manual [{entry['manual_id']}] page {entry['page']}")
    lines.append('')
    lines.append('OFFLINE: manufacturer manual reference only. Click the manual link or Open manual to inspect the PDF page.')
    return '\n'.join(lines)


def format_signal_line(entry):
    """One-line manual cross-reference for an interface signal."""
    if not entry:
        return ''
    sym = f"{entry['symbol']} — " if entry.get('symbol') else ''
    direction = f" ({entry['direction']})" if entry.get('direction') else ''
    return f"{sym}{entry['name']}{direction} | Manual [{entry['manual_id']}] page {entry['page']}"


def manual_files(path=DB_PATH):
    """Unique (rel_path, source_path) pairs of all manuals indexed in the database."""
    seen = set()
    out = []
    for m in list_manuals(path=path):
        k = (m['rel_path'], m['source_path'])
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out
