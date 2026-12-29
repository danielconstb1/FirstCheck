"""Coverage of every machine: which alarms the program explains, and what was lost since the last release.

    python coverage.py [root folder]      -> <root>\\FirstCheck_Release\\coverage.html
Only reads the ready databases. release.py uses compare() to stop a release that would lose alarms.
"""
import gzip, html, json, os, re, sys
from collections import Counter
from pathlib import Path
import machine_db, parts_db, product, sectors
from system_bits import HIDDEN, NOT_LINKED

FOLDER, KNOWN = 'FirstCheck_Release', 'alarms_of_last_release.json.gz'
DIRECT, SHOWN, SEARCH_ONLY = 3, 2, 1      # how well an alarm is explained; 0 = the program says that it never comes
LEVEL = {DIRECT: 'with its bit', SHOWN: 'in the list, without its own bit', SEARCH_ONLY: 'only in the search by exact number', 0: 'hidden'}

def level(status): return DIRECT if status == 'Direct' else SEARCH_ONLY if status == NOT_LINKED else 0 if status in HIDDEN else SHOWN

def read(places=None):
    """{machine: row of the report}. places: [(sector, machine database)]."""
    out = {}
    for sector, db in places or [(s.name, s.db) for s in sectors.available()]:
        machines = machine_db.list_machines(db); parts = sectors.parts_for(db)
        parts_of = Counter(p['machine'] for p in parts_db.load(parts)) if Path(parts).exists() else {}
        for m in machines:
            closed = re.search(r'^(\d+) protected blocks', m['notes'] or '', re.M)
            out[m['machine']] = {'sector': sector, 'name': m['operation'], 'kind': m['kind'], 'status': Counter(), 'alarms': {}, 'channels': m['channels'], 'linked': m['channels_linked'],
                                 'parts': parts_of.get(m['machine'], 0), 'protected': int(closed[1]) if closed else 0, 'notes': m['notes'] or ''}
        with machine_db._open(db) as con:
            for m, number, address, status in con.execute('SELECT machine, number, address, status FROM alarms'):
                r = out[m]; r['status'][status] += 1; k = f'{number}|{address}'; n = level(status)
                if n: r['alarms'][k] = max(n, r['alarms'].get(k, 0))
    return out

def snapshot(rows): return {m: {k: r[k] for k in ('alarms', 'channels', 'linked', 'parts')} for m, r in rows.items()}

def compare(old, new):
    """(lost, gained), each {machine: [text]}. An alarm that is still there but explained less well is a loss too."""
    lost, gained = {}, {}
    for m in sorted(old.keys() | new.keys()):
        if m not in new: lost[m] = ['the whole machine']; continue
        if m not in old: gained[m] = ['new machine']; continue
        a, b = old[m], new[m]; down, up = lost.setdefault(m, []), gained.setdefault(m, [])
        for k in sorted(a['alarms'].keys() | b['alarms'].keys()):
            x, y = a['alarms'].get(k, 0), b['alarms'].get(k, 0)
            if x != y: (down if y < x else up).append(f"alarm {k.replace('|', ' ')}: {LEVEL[x]} -> {LEVEL[y]}")
        for k, name in (('channels', 'inputs and outputs'), ('linked', 'inputs and outputs used by the program'), ('parts', 'spare parts')):
            if a[k] != b[k]: (down if b[k] < a[k] else up).append(f'{name}: {a[k]} -> {b[k]}')
    return {m: x for m, x in lost.items() if x}, {m: x for m, x in gained.items() if x}

def load_known(folder):
    p = Path(folder) / KNOWN
    return json.loads(gzip.decompress(p.read_bytes())) if p.exists() else None

def save_known(folder, snap):
    p = Path(folder) / KNOWN; p.parent.mkdir(exist_ok=True); tmp = p.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(snap, separators=(',', ':')).encode('utf-8'), 6, mtime=0)); os.replace(tmp, p)

STYLE = """body{margin:0;padding:24px 28px;background:#00131f;color:#e6eef4;font:15px 'Segoe UI',sans-serif}h1{margin:0;font-size:26px}h2{margin:30px 0 8px;font-size:19px}p{max-width:75ch;color:#a9bccb}
table{border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:6px 12px;text-align:right;border-bottom:1px solid #17364a}th{position:sticky;top:0;background:#0a2536;color:#a9bccb;font-weight:600;vertical-align:bottom}
th:nth-child(-n+2),td:nth-child(-n+2){text-align:left}tr:hover td{background:#0a2536}.total td{font-weight:600;border-top:2px solid #4db8ff}.warn{color:#ffb84d}li{margin:3px 0}details{margin:6px 0}summary{cursor:pointer}
@media print{body{background:#fff;color:#000}th{background:#eee;color:#000;position:static}p{color:#333}}"""

def report(rows, lost=None, gained=None, date=''):
    """The page for the person who makes the release."""
    e = html.escape; heads = 'Machine', 'Name', 'Alarms with their bit', 'In the list, no own bit', 'Only by exact number', 'Never come', 'Protected blocks', 'Inputs / outputs', 'Used by the program', 'Spare parts'
    def cells(rs):
        lv = Counter()
        for r in rs:
            for s, n in r['status'].items(): lv[level(s)] += n
        return [lv[DIRECT], lv[SHOWN], lv[SEARCH_ONLY], lv[0], *(sum(r[k] for r in rs) for k in ('protected', 'channels', 'linked', 'parts'))]
    line = lambda c, first, css='': f'<tr{css}>' + ''.join(f'<td>{e(x)}</td>' for x in first) + ''.join(f'<td>{n:,}</td>' for n in c) + '</tr>'
    out = [f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>{product.NAME} coverage</title><style>{STYLE}</style><h1>{product.TITLE} coverage</h1>',
           f'<p>{e(date)}. Read from the backups and the drawings, not from a running machine. "Never come" are texts that the program does not use or switches off; a high number there is not a fault. "Only by exact number" are alarms whose bit was not found.</p>']
    if lost is not None:
        out.append('<h2>Compared with the last release</h2>')
        for title, x, css in (('Lost', lost, ' class="warn"'), ('Gained', gained, '')):
            if not x: out.append(f'<p>{title}: nothing.</p>'); continue
            out.append(f'<p{css}>{title}: {sum(map(len, x.values())):,} in {len(x)} machines.</p>')
            out += [f'<details><summary>{e(m)}: {len(t):,}</summary><ul>' + ''.join(f'<li>{e(i)}</li>' for i in t[:500]) + (f'<li>and {len(t) - 500:,} more</li>' if len(t) > 500 else '') + '</ul></details>' for m, t in x.items()]
    for s in dict.fromkeys(r['sector'] for r in rows.values()):
        mine = {m: r for m, r in rows.items() if r['sector'] == s}
        out.append(f'<h2>{e(s)}: {len(mine)} machines</h2><table><tr>' + ''.join(f'<th>{h}</th>' for h in heads) + '</tr>' + ''.join(line(cells([r]), (m, f"{r['name']} ({r['kind']})".strip())) for m, r in mine.items()) + line(cells(mine.values()), ('Total', ''), ' class="total"') + '</table>')
    return '\n'.join(out) + '</html>\n'

def write(folder, rows, lost=None, gained=None, date=''):
    p = Path(folder) / 'coverage.html'; p.parent.mkdir(exist_ok=True); p.write_text(report(rows, lost, gained, date), encoding='utf-8'); return p

if __name__ == '__main__':
    import time
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]) / FOLDER; rows = read(); known = load_known(folder)
    lost, gained = compare(known, snapshot(rows)) if known else (None, None)
    print(write(folder, rows, lost, gained, time.strftime('%Y-%m-%d %H:%M')))
    if known: print(f'Lost since the last release: {sum(map(len, lost.values()))}. Gained: {sum(map(len, gained.values()))}.')
