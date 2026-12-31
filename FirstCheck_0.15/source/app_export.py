"""Data of the Android viewer: one JavaScript file per machine, made from the ready database. Read-only viewer, no import."""
import argparse, json, os, shutil, sys, tempfile, time, zipfile
from collections import defaultdict, deque
from pathlib import Path
import alarm_notes, diagnostics as d, machine_db, make_portable, manuals_db, maximo_link, parts_db, procedures, product, sectors, sensor_pictures, user_comments
from diagnostics import io_direction
from fanuc_checks import manual_checks, remedy_label
from ladder_view import LadderIndex, addresses_of, candidates, protected_note
from summary_view import alarm_text, concise, plc_name, signal_info, symbol_parts
from system_bits import HIDDEN, NOT_LINKED, SYSTEM_BITS

MT, TR = d.matching_transfers, d.transfers

def export_machine(machine, kind, db=machine_db.DB_PATH, comments=user_comments.PATH, notes=alarm_notes.PATH):
    data = machine_db.load_machine(machine, db); data['user_comments'] = user_comments.for_machine(machine, kind, comments); data['alarm_notes'] = alarm_notes.for_machine(data, kind, notes)
    status = d.StatusIndex(data, MT, TR); index = LadderIndex(data, MT, TR); nets = []; net_ids = {}; signals = {}; texts = {}
    def networks(row):
        """Ids of the networks that make this signal. One network is stored once."""
        ids = []
        for i in candidates(data, row, MT, TR, index):
            r = i['record']; g = i.get('graph'); key = (r['file'], r['start_line'], row['address'] if i.get('simplified') or not g else g['coils'][0]['address'])
            if key not in net_ids:
                net_ids[key] = len(nets)
                n = {'t': ' | '.join(x for x in (r.get('block') or 'Block not identified', r['net'], f"{r['file']}:{r['start_line']}", 'block ' + r['via'] if r.get('via') else '') if x)}
                if g: n['e'] = g['expr']; n['c'] = [[c['address'], c['op']] + ([c['extra']] if c.get('extra') else []) for c in g['coils']]
                else: n['x'] = i['error']
                if i.get('simplified'): n['s'] = 1
                nets.append(n); texts.update({a: t for a, t in i.get('comments', {}).items() if t})
            ids.append(net_ids[key])
        return ids
    alarms, hidden, queue, loose = [], {}, deque(), []
    def follow(ids):
        for i in ids:
            n = nets[i]
            for a in addresses_of(n.get('e')) + [a for c in n.get('c', []) for a in [c[0]] + addresses_of(c[2] if len(c) > 2 else None)]:
                if a not in signals: signals[a] = None; queue.append(a)
    for a in data['alarms']:
        s = status.status(a)
        if s in HIDDEN: 
            hidden[a['number'] or a['address']] = HIDDEN[s]
            if s == NOT_LINKED: loose.append({'n': a['number'], 'a': a['address'], 'm': alarm_text(a) or '[no text]', 's': s, 't': concise(data, a, MT, TR), 'l': [], 'k': '', 'h': 1})      # the app shows it only for its exact number
            continue
        ids = list(dict.fromkeys(networks(a))); follow(ids); pictures = sensor_pictures.for_alarm(data, a, MT, index.ranges, index.refs)[0]; text = concise(data, a, MT, TR)
        alarms.append({'n': a['number'], 'a': a['address'], 'm': alarm_text(a) or '[no text]', 's': s, 't': text, 'l': ids, 'k': ' '.join(dict.fromkeys([*a.get('translations', {}).values()] + ([a['twin']] if a.get('twin') else [])))} | ({'w': 1} if alarm_notes.key(a) in data['alarm_notes'] else {}) | ({'q': 1} if a.get('nc') else {}) | ({'z': list(a['nc_plc'].values()), 'y': 'Raised by an NC program. Below: the PLC signals that it uses, not the alarm itself.'} if a.get('nc') and ids else {}) | ({'y': y} if (y := plc_name(data, a['address'])) else {}) | ({'p': [c for p in pictures for c in p['sensors']]} if pictures else {}))
    while queue:
        a = queue.popleft(); ids = networks({'address': a}); follow(ids); entry = {}
        name = symbol_parts(data['symbols'].get(a, ''))[0]; where = plc_name(data, a)
        if where: entry['y'] = where; name = ''      # TIA: the address already is the name
        elif protected_note(index.refs.get(a, [])): entry['y'] = protected_note(index.refs[a])
        if data.get('absolute', {}).get(a): entry['b'] = data['absolute'][a]
        if a in SYSTEM_BITS: name = SYSTEM_BITS[a][0] + (' | ' + name if name else '')
        if name: entry['s'] = name
        if a in texts or index.comments.get(a): entry['c'] = texts.get(a) or index.comments.get(a)
        if ids: entry['l'] = ids
        else: entry['i'] = signal_info({**data, 'refs': index.refs.get(a, [])}, a)
        page = (data.get('schematic', {}).get(a) or {}).get('pdf_page')
        if page: entry['p'] = page
        signals[a] = entry
    use = d.io_usage(data, status); position = {a['a']: i for i, a in enumerate(alarms)}; io = []
    for r in d.io_rows(data):
        e = r['io']; a = '' if r.get('unmapped') else r['address']; users = use.get(a, []) if a else []
        out = [r['number'], a, e.get('device', ''), e.get('text', ''), symbol_parts(data['symbols'].get(a, ''))[0] if a else '', e.get('sheet', ''), e.get('pdf_page') or 0, d.io_note(r),
               [position[x['address']] for x, direct in sorted(users, key=lambda t: not t[1]) if x['address'] in position], io_direction(r['number'], e)]
        io.append(out)
    alarms += loose; src = data.get('schematic_source') or {}
    ctrl = manuals_db.controller_for(machine, kind, data) or ''
    return {'machine': machine, 'controller': ctrl, 'alarms': alarms, 'hidden': hidden, 'nets': nets, 'signals': signals, 'io': io, 'pictures': sensor_pictures.for_machine(machine), 'drawing': src.get('rel', '')}

def export_parts(path):
    """Spare parts of all machines in one compact table: articles once, then the rows of each machine."""
    items, ids, rows = [], {}, {}; stock = maximo_link.load(path)
    for r in parts_db.load(path):
        key = (r['name'], r['text'], r['type'], r['supplier'], r['article'], parts_db.ORDER.index(r['grp']))
        if key not in ids: ids[key] = len(items); found, sure = maximo_link.of(r, stock); items.append([*key] + ([found[:3]] if found else []) + ([1] if found and not sure else []))
        rows.setdefault(r['machine'], []).append([r['tag'], ids[key], r['qty'], r['sheet'], r['pdf_page'] or r['list_page'], r['place'], r['list_page']])
    places = {r[5]: parts_db.place_label(r[5]) for x in rows.values() for r in x if r[5]}
    return {'groups': parts_db.ORDER, 'places': places, 'items': items, 'rows': rows, 'notes': parts_db.NOTES, 'maximo': stock[1], 'check': maximo_link.CHECK[0].upper() + maximo_link.CHECK[1:] + '.'}

def pack(x):
    """The summaries repeat the same lines: every line is stored once and a text is the list of its line numbers."""
    lines = {}
    for a in x['alarms']: a['t'] = [lines.setdefault(l, len(lines)) for l in a['t'].split('\n')]
    for s in x['signals'].values():
        if 'y' in s: s['y'] = lines.setdefault(s['y'], len(lines))
        if 'i' in s: s['i'] = [lines.setdefault(l, len(lines)) for l in s['i'].split('\n')]
    return {**x, 'lines': list(lines)}

def _job(a):
    machine, kind, out, db, comments, notes = a; x = export_machine(machine, kind, db, comments, notes)
    p = Path(out) / f'{machine}.js'; p.write_text('BARROS.data(' + json.dumps(pack(x), ensure_ascii=False, separators=(',', ':')).replace('\u2028', ' ').replace('\u2029', ' ') + ');', encoding='utf-8')
    return machine, sum('h' not in a for a in x['alarms']), len(x['nets']), len(x['signals']), len(x['io']), p.stat().st_size, x['drawing'], [[a['n'], a['a'], a['m'], a['k'].replace(a['m'], '').strip()] + ([1] if 'h' in a else []) for a in x['alarms']], x['hidden']

def export(out, db=machine_db.DB_PATH, comments=user_comments.PATH, notes=alarm_notes.PATH, workers=8, sector=''):
    """One sector. The search index and the spare parts are files of the sector, so the phone only loads what it shows."""
    from concurrent.futures import ProcessPoolExecutor
    out = Path(out); out.mkdir(parents=True, exist_ok=True); machines = machine_db.list_machines(db)
    with ProcessPoolExecutor(workers) as ex: rows = list(ex.map(_job, [(m['machine'], m['kind'], str(out), str(db), str(comments), str(notes)) for m in machines]))
    files = {p['file'] + '.png' for m in machines for p in (sensor_pictures.for_machine(m['machine']) or {'pages': []})['pages']}
    if files: (out / 'pictures').mkdir(exist_ok=True)
    for f in files: shutil.copy2(sensor_pictures.FOLDER / f, out / 'pictures' / f)
    end = f'_{sector}.js' if sector else '.js'
    (out / f'parts{end}').write_text('BARROS.parts(' + json.dumps({'sector': sector, **export_parts(sectors.parts_for(db))}, ensure_ascii=False, separators=(',', ':')) + ');', encoding='utf-8')
    index = [{'id': m['machine'], 'name': m['operation'], 'kind': m['kind'], 'sector': sector, 'controller': manuals_db.controller_for(m['machine'], m['kind']) or '', 'alarms': r[1], 'io': r[4], 'drawing': bool(r[6])} for m, r in zip(machines, rows)]
    hidden = {}
    for i, r in enumerate(rows):
        for n, why in r[8].items(): hidden.setdefault(why, {}).setdefault(n, []).append(i)
    (out / f'index{end}').write_text('BARROS.index(' + json.dumps({'sector': sector, 'alarms': [[i, *a] for i, r in enumerate(rows) for a in r[7]], 'hidden': hidden}, ensure_ascii=False, separators=(',', ':')) + ');', encoding='utf-8')
    return rows, index, max(m['built_at'] for m in machines)[:10]

def export_manuals(out, path=None, controllers=None):
    """One offline JS manual alarm index per controller family (loaded on demand in Android)."""
    if path is None: path = manuals_db.DB_PATH
    out = Path(out); out.mkdir(parents=True, exist_ok=True); written = []
    if not manuals_db.available(path): return written
    by_ctrl = defaultdict(dict)
    for m in manuals_db.list_manuals(path=path):
        if controllers is None or m['controller'] in controllers: by_ctrl[m['controller']][m['id']] = m['title']
    for ctrl, titles in sorted(by_ctrl.items()):
        all_rows = manuals_db.all_alarms(ctrl, path=path)
        for a in all_rows: titles.setdefault(a['manual_id'], a['manual_title'])
        rows = [[a['code'], a['category'], a['title'], a['cause'], a['remedy'], a['manual_id'], a['page'], manual_checks(ctrl, a), remedy_label(ctrl, a)] for a in all_rows]
        payload = {'controller': ctrl, 'label': manuals_db.controller_label(ctrl), 'manuals': titles, 'alarms': rows}
        p = out / f'manuals_{ctrl}.js'
        p.write_text('BARROS.manuals(' + json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('\u2028', ' ').replace('\u2029', ' ') + ');', encoding='utf-8')
        written.append((ctrl, len(rows), p.stat().st_size))
    return written

def export_parameters(out, manuals_path=None):
    base = Path(manuals_path or manuals_db.DB_PATH)
    parameters = base.with_name('fanuc_parameters.json')
    if parameters.is_file():
        (Path(out) / 'parameters.js').write_bytes(b'BARROS.parameters(' + parameters.read_bytes() + b');')
    siemens = base.with_name('siemens_parameters.json')
    if siemens.is_file():
        (Path(out) / 'siemens_parameters.js').write_bytes(b'BARROS.siemensParameters(' + siemens.read_bytes() + b');')


def export_procedures(out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    p = out / 'procedures.js'
    p.write_text('BARROS.procedures(' + json.dumps(procedures.export_payload(), ensure_ascii=False, separators=(',', ':')).replace('\u2028', ' ').replace('\u2029', ' ') + ');', encoding='utf-8')
    return p


def export_all(out, manuals_path=None):
    """Every sector that has a database, and the list of machines the app starts with."""
    rows, index, built, there = [], [], '', sectors.available()
    for s in there: r, i, b = export(out, s.db, sector=s.name); rows += r; index += i; built = max(built, b)
    export_parameters(out, manuals_path)
    export_procedures(out)
    used_ctrls = {m['controller'] for m in index if m.get('controller')}
    if used_ctrls: export_manuals(out, path=manuals_path, controllers=used_ctrls)
    (Path(out) / 'machines.js').write_text('BARROS.machines(' + json.dumps({'built': built, 'sectors': [{'id': s.name, 'title': s.title} for s in there], 'list': index}, ensure_ascii=False) + ');', encoding='utf-8')
    return rows

def _web_drawing_files(root, dbs=None):
    rows = []
    for db in dbs or [s.db for s in sectors.available()]:
        with machine_db._open(db) as con:
            rows += con.execute("SELECT DISTINCT machine, path FROM sources WHERE kind='drawing'").fetchall()
    return {m: f for m, p in rows if (f := make_portable.from_root(root, p)).exists()}


def _web_manual_files(db_path=manuals_db.DB_PATH):
    out = {}
    for m in manuals_db.list_manuals(path=db_path):
        pdf = manuals_db.resolve_pdf(m, db_path)
        if pdf and pdf.is_file():
            out[m['id']] = pdf
    return out


def export_web_zip(zip_path, root=None, include_pdfs=False, manuals_path=None, manuals_root=None):
    """Export offline browser/iPhone PWA data package (.zip) for client-side loading into IndexedDB."""
    if manuals_path is None: manuals_path = manuals_db.DB_PATH
    zip_path = Path(zip_path).resolve()
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(root).resolve() if root else Path(__file__).resolve().parents[2]
    tmp_zip = zip_path.with_suffix(zip_path.suffix + '.tmp')
    with tempfile.TemporaryDirectory() as tmp:
        data_dir = Path(tmp) / 'data'
        rows = export_all(data_dir, manuals_path=manuals_path)
        drawings = _web_drawing_files(root) if include_pdfs else {}
        m_pdfs = _web_manual_files(manuals_path) if include_pdfs else {}
        p_pdfs = procedures.curated_pdf_files(manuals_root=manuals_root) if include_pdfs else {}
        meta = {
            'name': product.NAME,
            'version': product.VERSION,
            'built_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'machines': len(rows),
            'alarms': sum(r[1] for r in rows),
            'drawings': len(drawings),
            'manuals': len(m_pdfs),
            'procedures': len(procedures.PROCEDURES),
            'procedure_pdfs': len(p_pdfs),
            'include_pdfs': bool(include_pdfs),
        }
        with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr('manifest_data.json', json.dumps(meta, indent=2))
            for f in sorted(data_dir.rglob('*')):
                if f.is_file():
                    zf.write(f, 'data/' + f.relative_to(data_dir).as_posix(), zipfile.ZIP_DEFLATED, 6)
            # Store PDFs uncompressed so iPhone Safari loads them rapidly with minimal memory.
            for m, f in sorted(drawings.items()):
                zf.write(f, f'drawings/{m}.pdf', zipfile.ZIP_STORED)
            for mid, f in sorted(m_pdfs.items()):
                zf.write(f, f'manuals/{mid}.pdf', zipfile.ZIP_STORED)
            for pid, f in sorted(p_pdfs.items()):
                zf.write(f, f'procedures/{pid}.pdf', zipfile.ZIP_STORED)
    os.replace(tmp_zip, zip_path)
    return zip_path, meta


if __name__ == '__main__':
    if len(sys.argv) >= 2 and sys.argv[1].startswith('--'):
        ap = argparse.ArgumentParser(description='Export FirstCheck data for Android or iPhone Web PWA (.zip).')
        ap.add_argument('--web-zip', required=True, help='Output .zip path (e.g. firstcheck-web-data.zip)')
        ap.add_argument('--root', default=str(Path(__file__).resolve().parents[2]), help='Root folder for drawings lookup')
        ap.add_argument('--include-pdfs', action='store_true', help='Also bundle electrical drawings and manual PDFs')
        args = ap.parse_args()
        out_p, meta = export_web_zip(args.web_zip, root=args.root, include_pdfs=args.include_pdfs)
        print(
            f"Web package ready: {out_p} ({out_p.stat().st_size / 1e6:.2f} MB) | "
            f"{meta['machines']} machines, {meta['alarms']} alarms, {meta['drawings']} drawings, {meta['manuals']} manuals, "
            f"{meta['procedures']} guides ({meta['procedure_pdfs']} PDFs)"
        )
    else:
        for r in export_all(sys.argv[1]): print(*r[:7])
