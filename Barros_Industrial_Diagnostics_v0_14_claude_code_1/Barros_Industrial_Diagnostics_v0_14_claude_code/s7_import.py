"""SIMATIC Manager machines: makes the same record as the Fanuc reader from a copy of the project and the drawing.
GROB machines are in CH3; the Lehnert, Viverk and Bayer machines of CH2 are built together with the Fanuc machines by machine_db.py.

Build:  python s7_import.py [root folder]      -> data/barros_ch3.sqlite3 and data/barros_ch3_parts.sqlite3
<root>/CH3/SVnnnnn_GROB/SIMATIC    copy of the project (ombstx, YDBs)
<root>/CH3/SVnnnnn_GROB/Schematic  electrical drawing (PDF)
<root>/CH3/SVnnnnn_GROB/Texts      optional UDT_Alarme_SW / _UK / _GR.AWL of the same machine, oem_alarms_sve / _eng / _deu.ts (NC alarms)
<root>/CH3/SVnnnnn_GROB/NC         optional NC programs and definitions (*.ARC)
<root>/SVnnnnn_LEHNERT, _VIVERK, _BAYER   the same folders; Texts/PROJECT_n.hmi = WinCC flexible project of the panel, Schematic/sheets.csv = sheets of a drawing without text
Source folders are only read.
"""
import difflib, hashlib, re, sys, time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import alarm_server, eplan_drawing, grob_drawing, machine_db, nc_alarms, s7_alarms, s7_logic, sectors
from s7_project import Project

ORIGIN = 'Siemens'
OTHER_KINDS = ('LEHNERT', 'VIVERK', 'BAYER')
DRAWING_NAMES = {'SV39033': 'OP50 measuring', 'SV39038': 'Intermediate washer', 'SV39043': 'Final washer', 'SV39040': 'Assembly + leak test, valve parts', 'SV39044': 'Assembly + leak test, plugs'}      # what the title block says, in English
NO_NC = ('LEHNERT', 'VIVERK')      # no SINUMERIK: DB10 to DB61 are ordinary data blocks
ALARM_DB = 2
ALARM = re.compile(r'^(?:X_\d+_\d)?_([AM])_(\d{6})$')
TEXT_LINE = re.compile(r'^\s*(X_\d+_\d_[AM]_\d{6})\s*:\s*BOOL\s*;\s*//(.*)$')
LANGUAGES = (('SWE', 'SW'), ('ENG', 'UK'), ('GER', 'GR'))
STATUS = re.compile(r'\b(?:status|logical|alltid|statisk)\s*([01]|nolla|etta)\b', re.I)
BIT = re.compile(r'(DB(\d+)\.DBX|[IQM])(\d+)\.([0-7])')

def quoted(name, comment):
    """Symbol text in the form of the Fanuc reader: name 'comment'."""
    name = '_'.join(name.split()); comment = ' '.join(comment.replace("'", '’').split())
    return f"{name} '{comment}'" if comment else name

def source_texts(folder):
    out = {}
    for lang, end in LANGUAGES:
        for p in Path(folder).glob(f'UDT_Alarme_{end}.*') if Path(folder).is_dir() else ():
            out[lang] = {m[1]: ' '.join(m[2].split()) for m in map(TEXT_LINE.match, p.read_bytes().decode('cp1252', 'replace').splitlines()) if m and m[2].strip()}
    return out

def read_alarms(project, texts, db=ALARM_DB):
    """Named bits of the alarm DB. The project text (English, German or Swedish) is the truth; the texts of the HMI are used only when one of them says the same."""
    out = []
    for (byte, bit), (path, comment, typ) in sorted(project.db_layout(db).items(), key=lambda t: (t[0][0], t[0][1] or 0)):
        m = ALARM.match(path)
        if not m or bit is None or m[2] == '000000': continue
        own = ' '.join(comment.split()); known = {lang: texts[lang][path] for lang, _ in LANGUAGES if path in texts.get(lang, {})}
        score = {lang: difflib.SequenceMatcher(None, own.casefold(), t.casefold()).ratio() for lang, t in known.items()} if own else {}
        language = max(score, key=score.get, default='ENG'); same = score.get(language, 0) > .6
        tr = {lang: t for lang, t in known.items() if same and (lang == 'SWE' or t != known.get('SWE'))}      # a text that was never translated
        if own and (language != 'SWE' or not same): tr[language if same else 'ENG'] = own
        row = {'address': f'DB{db}.DBX{byte}.{bit}', 'number': m[2], 'message': (tr.get('SWE') if same else '') or own, 'raw_message': own, 'file': f'DB{db}', 'line': 0,
               'source_kind': 'alarm DB' if m[1] == 'A' else 'message DB'}
        if len(tr) > 1: row['translations'] = {k: tr[k] for k in ('SWE', 'ENG', 'GER') if k in tr}
        out.append(row)
    return out

def bit_copies(program, wanted):
    """The bits of word and block transfers that somebody uses, written as one contact -> one output."""
    index = defaultdict(list); area = lambda a: 'DB' if a == 'DI' else a
    for c in program.copies:
        a, db, n = c['dst']
        for k in range(c['count']): index[(area(a), db, n + k)].append(c)
    refs, records = [], []; todo = list(wanted); seen = set()
    while todo:
        x = todo.pop()
        if x in seen: continue
        seen.add(x); m = BIT.fullmatch(x)
        if not m: continue
        for c in index.get(('DB', int(m[2]), int(m[3])) if m[2] else (m[1], None, int(m[3])), ()):
            a, db, n = c['src']; src = s7_logic.address(a, n + int(m[3]) - c['dst'][2], int(m[4]), 'X', db); cond = s7_logic.join('series', [c['when'], ('contact', src, False)]); line = c['line']
            if src == x: continue
            todo.append(src); deps = list(dict.fromkeys(s7_logic.signals(cond))); text = f'COPY {x}'
            partial = c['partial'] or s7_logic.unknown(cond)
            refs.append({'address': x, 'kind': 'write', 'file': c['file'], 'line': line, 'net': c['net'], 'instruction': text, 'condition': s7_logic.text(cond), 'dependencies': deps, 'partial': partial, 'source': '', 'block': c['block']})
            records.append({'file': c['file'], 'net': c['net'], 'start_line': line, 'block': c['block'], 'commands': [{'line': line, 'text': text, 'address': x}], 'graph': {'expr': cond, 'coils': [{'address': x, 'op': 'COPY', 'line': line, 'extra': None}]}})
    return refs, records

def numbered_alarms(program, rows):
    """An error number that sets the bit 'first bit + number - 1': one alarm for each number, as far as the texts of the list go."""
    refs, records = [], []; by = {r['address']: r for r in rows}; written = {r['address'] for r in program.refs if r['kind'] == 'write' and not r['instruction'].startswith('RST')}
    for x in program.numbered:
        parts = x['when'][1] if x['when'][0] == 'series' else [x['when']]; when = s7_logic.join('series', [p for p in parts if not (p[0] == 'func' and p[1] == '<>' and '0' in p[2])])      # 'number is not 0' says nothing new
        for k in range(256):
            at = x['at'][0] * 8 + x['at'][1] + k; a = f"DB{x['db']}.DBX{at // 8}.{at % 8}"; row = by.get(a); text = row['message'].strip() if row else ''
            if not text or text.endswith(':') or a in written: break
            if alarm_server.RESERVE.search(text): continue
            cond = s7_logic.join('series', [when, ('func', '==', [x['value'], str(k + 1)])]); t = f'SET {a}'; where = {n: x[n] for n in ('file', 'net', 'block')}
            refs.append({**where, 'address': a, 'kind': 'write', 'line': x['line'], 'instruction': t, 'condition': s7_logic.text(cond), 'dependencies': list(dict.fromkeys(s7_logic.signals(cond))), 'partial': True, 'source': ''})
            records.append({**where, 'start_line': x['line'], 'commands': [{'line': x['line'], 'text': t, 'address': a}], 'graph': {'expr': cond, 'coils': [{'address': a, 'op': 'SET', 'line': x['line'], 'extra': None}]}})
    return refs, records

def constants(project, program):
    """{M bit: value} for bits that every cycle gives the same value: only unconditional writes in blocks that are always called."""
    writes = defaultdict(list); out = {}
    for r in program.refs:
        if r['kind'] == 'write' and re.fullmatch(r'M\d+\.[0-7]', r['address']): writes[r['address']].append(r)
    words = {n + k for area, _, n, count in program.word_writes if area == 'M' for k in range(count)} | {c['dst'][2] + k for c in program.copies if c['dst'][0] == 'M' for k in range(c['count'])}
    for a, rs in writes.items():
        values = set()
        for r in rs:
            op = r['instruction'].split()[0]; always = r['condition'] == 'ALWAYS' or op == 'SET' and r['condition'] == f'NOT {a}' or op == 'RST' and r['condition'] == a
            value = False if op == 'RST' and always or op == 'WRT' and r['condition'] == 'NEVER' else True if op in ('SET', 'WRT') and always else None
            values.add(value if not r['partial'] and 'called when' not in r['block'] else None)
        named = STATUS.search(project.symbols.get(a, ('', '', ''))[1])      # the project's own 'Status 0' is also used as a dummy output
        if named and (named[1] in ('1', 'etta')) in values: out[a] = named[1] in ('1', 'etta')
        elif len(values) == 1 and None not in values and a not in program.made_by and int(a[1:].split('.')[0]) not in words: out[a] = values.pop()
    return out

def device_of(symbol):
    """'+M-480BG80.1/5:4' (device and pin) -> '+M-480BG80.1/5'."""
    return symbol.split(':')[0] if re.match(r'\+\w+-\w', symbol) else ''

def program_data(machine, project, texts, reader=None, nc=None):
    """reader(project, program) gives the alarms of a machine that is not from GROB."""
    program = s7_logic.build(project); alarms = reader(project, program) if reader else read_alarms(project, texts); refs = list(program.refs); records = program.records
    for a, how in program.made_by.items():
        refs.append({'address': a, 'kind': 'write', 'file': how.split()[2], 'line': 0, 'net': '', 'instruction': how, 'condition': 'FB_INTERNAL(inputs not decoded)', 'dependencies': [], 'partial': True, 'source': '', 'block': how.split()[2]})
    if reader: refs += s7_alarms.protected_results(project, refs)
    server = [] if reader else alarm_server.twins(read_alarms(project, texts, alarm_server.DB)); alarms += server; fixed = constants(project, program)
    more, drawn = numbered_alarms(program, alarms); refs += more; records = records + drawn
    if server: refs += alarm_server.links(project, program, refs, fixed)
    nc = nc(program.fast_data) if nc else []; asked = {a for r in nc for a in r['nc_plc'].values()}      # signals the NC alarms ask for
    used = asked | {d for r in refs for d in r['dependencies']} | {a['address'] for a in alarms} | {a for a in project.symbols if a[0] == 'Q'}
    more, drawn = bit_copies(program, used); refs += more; records = records + drawn
    if server: alarms = [a for a in alarms if not a.get('server')] + alarm_server.listed(server, refs)
    for r in [r for r in refs if r['kind'] == 'write']:
        refs += [{'address': d, 'kind': 'read', 'file': r['file'], 'line': r['line'], 'net': r['net'], 'instruction': 'A ' + d, 'condition': '', 'dependencies': [], 'partial': False, 'source': '', 'block': r['block']} for d in r['dependencies']]
    symbols = {a: quoted(n, c) for a, (n, c, _) in project.symbols.items() if n or c}
    for a in {r['address'] for r in refs} | asked:
        m = re.fullmatch(r'DB(\d+)\.DB([XBWD])(\d+)(?:\.([0-7]))?', a)
        if not m or int(m[1]) in (ALARM_DB, alarm_server.DB if server else ALARM_DB) and not reader: continue
        v = project.db_layout(int(m[1])).get((int(m[3]), int(m[4]) if m[4] else None))
        if v: symbols[a] = quoted(f"{project.symbols.get('DB' + m[1], ('DB' + m[1],))[0] or 'DB' + m[1]}.{v[0]}", v[1])
    for a in alarms: symbols[a['address']] = a.pop('symbol', None) or quoted(f"X_{a['address'].split('DBX')[1].replace('.', '_')}_{a['number']}", '')
    alarms += nc
    protected = sorted(b.name for b in project.blocks.values() if b.protected); idle = sorted(n for n, b in project.blocks.items() if n not in program.seen_blocks and not b.protected)
    warnings = list(project.warnings) + ([f"{len(protected)} blocks are protected by the manufacturer, their logic cannot be shown: {', '.join(protected)}"] if protected else []) \
        + ([f"{len(idle)} blocks are not called by this program: {', '.join(idle)}"] if idle else [])
    return {'machine': machine, 'origin': ORIGIN, 'files': [], 'alarms': alarms, 'symbols': symbols, 'refs': refs, 'warnings': warnings, 'functions': [],
            'network_count': len({(r['file'], r['net']) for r in records}), 'network_records': records, 'constants': fixed}

def add_drawing(data, path, reader, entries=None):
    own = entries is not None; entries = entries if own else grob_drawing.read_io(reader, path.name); used = {r['address'] for r in data['refs']}
    for a, e in entries.items():
        sym = data['symbols'].get(a, ''); e['ladder_symbol'] = sym; e['device'] = e['device'] if own else device_of(sym.split()[0] if sym else '')
        e['rule'] = 'drawing address = program address'; e['ladder_address'] = a; e['reserve_but_used'] = bool(e['reserve'] and a in used)
    data['schematic'] = entries; data['schematic_unmapped'] = []
    data['schematic_source'] = {'name': path.name, 'path': str(path.resolve()), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'entries': len(entries)}
    n = sum(a in used for a in entries); data['schematic_check'] = {'in_ladder': n, 'not_in_ladder': len(entries) - n, 'unmapped': 0}
    return data

def build_machine(machine, kind, folder, root):
    import diagnostics as d, schematic_import as s
    folder, root = Path(folder), Path(root); notes = []; sources = []
    def source(k, p): h = hashlib.sha256(p.read_bytes()).hexdigest(); sources.append((machine, k, p.relative_to(root).as_posix(), h)); return h
    project = Project(folder / 'SIMATIC'); other = kind in OTHER_KINDS; reader = s7_alarms.from_titles if kind == 'BAYER' else None
    if other and not reader:
        reader, analog = s7_alarms.from_hmi(next((folder / 'Texts').glob('*.hmi')))
        if analog: notes.append(f'{analog} more messages of the panel compare a measured value with a limit; they have no alarm bit and are not in the list.')
    data = program_data(machine, project, source_texts(folder / 'Texts'), reader, lambda fast_data: nc_alarms.read(folder / 'NC', folder / 'Texts', fast_data))
    if kind in NO_NC: data['no_nc'] = True
    for p in (project.folder, project.folder.with_suffix('.DBT')): data['files'].append({'name': p.name, 'sha256': source('program', p)})
    for p in sorted((folder / 'Texts').glob('*')): source('texts', p)
    nc = [a for a in data['alarms'] if a.get('nc')]
    for p in sorted((folder / 'NC').rglob('*.*')) if nc else (): source('NC program', p)
    if not nc and not other: notes.append('No NC programs: alarms raised by the NC are missing.')
    drawings, readers = [], {}; listed = folder / 'Schematic' / 'sheets.csv'; sheets = eplan_drawing.read_sheets(listed) if listed.exists() else None
    for p in sorted((folder / 'Schematic').glob('*.pdf')): readers[p] = s.load_pypdf().PdfReader(str(p)); drawings.append((p, sheets[0] if sheets else (eplan_drawing if other else grob_drawing).machines(readers[p])))
    own, rejected = machine_db.choose_drawing(machine, drawings); operation = ''
    for p, nums in rejected: notes.append(f"{p.name}: title block is for {', '.join('SV' + n for n in sorted(nums)) or 'unidentified machine'}; not used.")
    if own:
        p = own[0]; entries = None if not other else eplan_drawing.sheet_io(sheets[1], project.symbols, p.name) if sheets else eplan_drawing.complete(eplan_drawing.read_io(readers[p], p.name), readers[p], project.symbols, {x['address'] for x in data['refs']}, p.name)
        if sheets: notes.append('The drawing is a picture without text: the names of the inputs and outputs come from the program, the page from the title of each sheet.')
        if not other: operation = grob_drawing.operation(readers[p])
        add_drawing(data, p, readers[p], entries); data['schematic_source']['rel'] = p.relative_to(root).as_posix(); source('drawing', p)
    else: notes.append('No electrical drawing for this machine.')
    if other: s7_alarms.add_names(data, same_title=kind == 'BAYER')
    if kind == 'BAYER': notes.append(s7_alarms.SCREEN_TEXT)
    operation = machine_db.names().get(machine) or DRAWING_NAMES.get(machine) or operation; data['operation'] = operation; data['prebuilt'] = True
    n = sum(b.protected for b in project.blocks.values())
    if n: notes.append(f'{n} protected blocks: logic not available')
    status = d.StatusIndex(data, d.matching_transfers, d.transfers)
    alarms = [(machine, a['number'], a['address'], status.status(a), a['message'], ORIGIN) for a in data['alarms']]
    io = [(machine, r['number'], r['address'], r['io'].get('device', ''), r['message'], r['io'].get('sheet', ''), r['io'].get('pdf_page'), d.io_note(r), ORIGIN) for r in d.io_rows(data)]
    used = {r['address'] for r in data['refs']}
    row = (machine, operation, kind, ORIGIN, len(alarms), Counter(a[3] for a in alarms)['Direct'], len(io), sum(r[2] in used for r in io), '\n'.join(notes), datetime.now().isoformat(timespec='seconds'), machine_db._pack(data))
    return row, sources, alarms, io

def _job(a):
    import tia_import
    t = time.time(); r = (tia_import.build_machine if a[1] == 'TIA' else build_machine)(*a); return r, time.time() - t

def main(root, sector=sectors.get('CH3')):
    import os, parts_db
    from concurrent.futures import ProcessPoolExecutor
    root = Path(root).resolve(); machines = machine_db.find_machines(root / sector.folder) if (root / sector.folder).is_dir() else []
    def incomplete(p):      # no export yet, or a project that was left without compiling: TIA Portal leaves out its blocks
        f = p / 'Export' / 'list.tsv'
        if not f.exists(): return True
        rows = [x for x in f.read_text('utf-8-sig').splitlines() if x.startswith('BLOCK')]; return sum(x.endswith('INCONSISTENT') for x in rows) > len(rows) / 10
    waiting = [m for m, k, p in machines if k == 'TIA' and incomplete(p)]
    if waiting: print('Not exported from TIA Portal yet: ' + ', '.join(waiting), flush=True); machines = [x for x in machines if x[0] not in waiting]
    if not machines: raise SystemExit(f'No SVnnnnn_xxx folder in {root / sector.folder}')
    print(f'{len(machines)} machines. Source folders are read-only.', flush=True); results = []
    with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) // 2))) as ex:
        for r, sec in ex.map(_job, [(m, k, str(p), str(root)) for m, k, p in machines]):
            row = r[0]; results.append(r); print(f'{row[0]} {row[1]:10}{row[2]} alarms={row[4]} direct={row[5]} channels={row[6]} used={row[7]} {sec:.0f}s' + (' | ' + row[8].replace('\n', ' | ') if row[8] else ''), flush=True)
    machine_db.write_db(machine_db.add_sister_comments(results), sector.db); print(f'Database ready: {sector.db} ({sector.db.stat().st_size / 1e6:.1f} MB)', flush=True)
    for m, lines, n in parts_db.build(root, sector.parts, sector.db): print(f'{m}: {lines} lines in the parts list, {n} parts')

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
