"""TIA Portal machines: makes the same record as s7_import from the XML export of a copy of the project.

<root>/CH3/SVnnnnn_TIA/Export      XML export (list.tsv, blocks, tags, texts_*.xlsx), made in the VM with CH3/_tia_export
<root>/CH3/SVnnnnn_TIA/Schematic   electrical drawing (PDF)
<root>/CH3/SVnnnnn_TIA/SOURCES.txt which project the export was made from
Everything is only read.
"""
import difflib, hashlib, re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import machine_db, s7_logic, tia_drawing, tia_logic
from s7_import import quoted, ORIGIN
from tia_project import TiaProject, best

ALARM_BLOCK = re.compile(r'alarm|error|fault|diagnos|messag|warning|störung|stoerung|meldung|fehler', re.I)
NOT_ALARMS = re.compile(r'UserDiag|HMI_ALARMS', re.I)
NUMBERED = re.compile(r'^-(\d)-\s*\[(\d+)\]\s*')          # Ecoclean: -1-[2]SITOP protection device tripped (priority, number on the panel)
LABEL = re.compile(r'^((?:M|G\d\d) L\d) - (.+? \[\d+\])\s*(?:[-:]\s*)?(.*)$')          # G02 L1 - Motion [154] - Inlet Fitting - ...
MIN_ALARMS = 8

def norm(t): return re.sub(r'\W+', '', t or '').casefold()

def alarm_blocks(project):
    """Data blocks whose bits are the alarms of the machine: the name says so and the bits have texts."""
    out = []
    for b in project.dbs.values():
        if b.instance_of or not ALARM_BLOCK.search(b.name) or NOT_ALARMS.search(b.name): continue
        bits = [x for x in b.members.bits(project.constants) if x.endswith(']') and b.members.comment(x)]
        if len(bits) >= MIN_ALARMS: out.append((b, bits))
    return out

def own_text(members, bit):
    """Text of this very element, not the title of the whole array."""
    bare = re.sub(r'\[[^\]]*\]', '', bit); return members.comments.get((bare, ','.join(re.findall(r'\[([^\]]*)\]', bit))), {})

def panel_places(project, blocks):
    """{address: panel texts} of alarm bits without a text in their data block. Two safe ways: the panel text names its place
    ('G04 L1 - Process [1]' = Groups[4].Level_1.Process[1]), or the panel messages of one list have the numbers of the bits (index + a fixed step)."""
    out = {}; numbered, said = {}, defaultdict(set)
    for name, langs in project.hmi_alarms():
        m = LABEL.match(langs.get('ENG', '')); p = m and re.fullmatch(r'(?:M|G(\d\d)) L(\d) - (.+?) \[(\d+)\]', f'{m[1]} - {m[2]}')
        if p and len(norm(m[3])) > 3: out.setdefault((f'Groups[{int(p[1])}]' if p[1] else 'Machine') + f'.Level_{p[2]}.' + re.sub(r'\W+', '_', p[3]) + f'[{p[4]}]', langs)
        n = re.fullmatch(r'(.*\D)(\d+)', name)
        if n and not m:
            numbered[n[1], int(n[2])] = langs
            for t in langs.values(): said[norm(t)].add((n[1], int(n[2])))
    found = {}
    for b, bits in blocks:
        lists = defaultdict(list)
        for x in b.members.bits(project.constants):
            m = re.fullmatch(r'(.*)\[(\d+)\]', x)
            if m: lists[m[1]].append((x, int(m[2]), own_text(b.members, x)))
        for name, rows in lists.items():
            votes = Counter(v for _, k, t in rows for v in {(kind, n - k) for s in t.values() if norm(s) for kind, n in said.get(norm(s), ())}); (kind, step), n = votes.most_common(1)[0] if votes else (('', 0), 0); known = sum(bool(t) for _, _, t in rows)
            for x, k, t in rows:
                langs = None if t else out.get(x) or (numbered.get((kind, k + step)) if n >= MIN_ALARMS and n > known / 2 else None)
                if langs: found[f'{b.short}.{x}'] = langs
    return found

def read_alarms(project):
    """The text in the data block is the truth; the panel texts add the other languages when they say the same."""
    by_label, by_text = {}, {}
    for name, langs in project.hmi_alarms():
        e = langs.get('ENG', ''); m = LABEL.match(e)
        if m: by_label.setdefault(f'{m[1]} - {m[2]}', langs)
        for k in ('ENG', 'GER'):
            if langs.get(k): by_text.setdefault(norm(langs[k]), langs)
    rows = []; blocks = alarm_blocks(project); extra = panel_places(project, blocks)
    for b, bits in blocks:
        for bit in dict.fromkeys(bits + [a.partition('.')[2] for a in extra if a.startswith(b.short + '.')]):
            own_langs = own_text(b.members, bit); t = dict(own_langs or extra.get(f'{b.short}.{bit}', {}))
            if not t: continue
            own = best(t); m = LABEL.match(t.get('ENG') or own); number, message = (f'{m[1]} - {m[2]}', m[3]) if m else (re.sub(r'\[(\d+)\]$', r' \1', bit.rpartition('.')[2]), '')
            coded = NUMBERED.match(own)
            if coded: number = coded[2]; message = NUMBERED.sub('', own) or '-'
            if m and re.search(r'^\W*$|-\s*$', message): empty = True
            else: empty = bool(re.fullmatch(r'\W*(?:spare|reserve?|reserv|-)?\W*', message or own, re.I))
            panel = by_label.get(number) if m else by_text.get(norm(t.get('ENG'))) or by_text.get(norm(t.get('GER')))
            if panel:
                same = difflib.SequenceMatcher(None, norm(panel.get('ENG') or panel.get('GER')), norm(t.get('ENG') or t.get('GER'))).ratio() > .8
                for k, v in panel.items() if same else (): t.setdefault(k, v)
            if t.get('SWE') and norm(t['SWE']) == norm(t.get('ENG')): del t['SWE']       # never translated
            if t.get('GER') and norm(t['GER']) == norm(t.get('ENG')): del t['GER']
            if m: t = {k: strip_label(v) for k, v in t.items()}
            if coded: t = {k: NUMBERED.sub('', v) for k, v in t.items()}
            shown = best(t, ('SWE', 'ENG', 'GER')) or ('' if m or coded else own)
            row = {'address': f'{b.short}.{bit}', 'number': number, 'message': shown, 'raw_message': own, 'file': b.short, 'line': 0, 'source_kind': 'alarm DB' if not re.search(r'warning|information|prompt|^message', bit, re.I) else 'message DB', 'empty': empty}
            t = {k: t[k] for k in ('SWE', 'ENG', 'GER') if t.get(k)}
            if len(t) > 1: row['translations'] = t
            if not own_langs: row['empty'] = True      # only the panel has a text: listed when the program uses the bit
            rows.append(row)
    return rows

def strip_label(v): return re.sub(r'^(?:M|G\d\d) L\d - .+? \[\d+\]\s*(?:[-:]\s*)?', '', v).strip()

def raises(e, a):
    """Condition with the alarm itself off: False when the alarm can only hold itself."""
    if e[0] == 'contact': return ('const', e[2]) if e[1] == a else e
    if e[0] in ('series', 'parallel'): return s7_logic.join(e[0], [raises(x, a) for x in e[1]])
    return e

RESET = re.compile(r'reset|quit|acknowl|kvitt|återst|rückset|\back\b', re.I)

def holding(e, a, symbols):
    """Signals that only keep the alarm on or clear it: they are no reason for the alarm."""
    def cause(e):
        if e[0] == 'contact': return [] if e[2] and RESET.search(symbols.get(e[1], '')) else [e[1]]
        return [x for y in e[1] for x in cause(y)] if e[0] in ('series', 'parallel') else tia_logic.signals(e)
    keep = set(cause(raises(e, a))); return [x for x in dict.fromkeys(tia_logic.signals(e)) if x not in keep]

def bit_copies(program, wanted):
    """The bits of copied structures that somebody uses, written as one contact -> one output."""
    index = defaultdict(list)
    for c in program.copies: index[c['dst']].append(c)
    refs, records, seen, todo = [], [], set(), list(wanted)
    while todo:
        x = todo.pop()
        if x in seen or not x.startswith('DB'): continue
        seen.add(x)
        for m in re.finditer(r'[.\[]', x):
            for c in index.get(x[:m.start()], ()):
                src = c['src'] + x[m.start():]; cond = s7_logic.join('series', [c['when'], ('contact', src, False)])
                if src == x: continue
                todo.append(src); deps = list(dict.fromkeys(tia_logic.signals(cond))); partial = c['partial'] or s7_logic.unknown(cond); t = f'COPY {x}'
                refs.append({'address': x, 'kind': 'write', 'file': c['file'], 'line': c['line'], 'net': c['net'], 'instruction': t, 'condition': s7_logic.text(cond), 'dependencies': deps, 'partial': partial, 'source': '', 'block': c['block']})
                records.append({'file': c['file'], 'net': c['net'], 'start_line': c['line'], 'block': c['block'], 'commands': [{'line': c['line'], 'text': t, 'address': x}], 'graph': {'expr': cond, 'coils': [{'address': x, 'op': 'COPY', 'line': c['line'], 'extra': None}]}})
    return refs, records

def constants(project, refs):
    """{M bit: value} for bits that every cycle gives the same value."""
    out = {t.address: bool(re.search(r'true|on|1$', n, re.I)) for n, t in project.tags.items() if re.fullmatch(r'always_?(true|false|on|off|0|1)', n, re.I)}; writes = defaultdict(list)
    for r in refs:
        if r['kind'] == 'write' and re.fullmatch(r'M\d+\.[0-7]', r['address']): writes[r['address']].append(r)
    for a, rs in writes.items():
        found = set()
        for r in rs:
            op, c = r['instruction'].split()[0], r['condition']; sure = not r['partial'] and 'called when' not in r['block']
            on = c in ('ALWAYS', f'{a} OR NOT {a}', f'NOT {a} OR {a}'); off = c == 'NEVER'
            found.add(True if sure and on and op in ('WRT', 'SET') else False if sure and (off and op == 'WRT' or on and op == 'RST') else None)
        if len(found) == 1 and None not in found: out[a] = found.pop()
    return out

def comment(project, address):
    """Texts of the names on the way, e.g. '[083] Selector Valve Guide | Advance | Stuck'."""
    names = address.split('.'); own = best(project.comment(address)); out = []
    for i in range(2, len(names)):
        if names[i - 1].endswith(']'):
            t = best(own_text(project.members_of(address)[0], '.'.join(names[1:i]))) if project.members_of(address)[0] else ''
            if t and t not in out: out.append(t)
    last = names[-1].replace('_', ' ')
    if own and own not in out: out.append(own)
    elif out and not own: out.append(last)
    return ' | '.join(out)

def operands(e):
    """Texts inside the boxes of a condition, also the ones that are no fixed address."""
    return e[2] if e[0] == 'func' else [p for x in e[1] for p in operands(x)] if e[0] in ('series', 'parallel') else []

def program_data(machine, project):
    program = tia_logic.build(project); alarms = read_alarms(project); refs, records = list(program.refs), program.records; written = {r['address'] for r in refs if r['kind'] == 'write' and not r['instruction'].startswith('RST')}
    alarms = [a for a in alarms if not a.pop('empty') or a['address'] in written]       # places without a text that nothing uses
    for a in alarms: a.pop('empty', None)
    for a, how in program.made_by.items():
        where = how.split()[2]; refs.append({'address': a, 'kind': 'write', 'file': where, 'line': 0, 'net': '', 'instruction': how, 'condition': 'FB_INTERNAL(inputs not decoded)', 'dependencies': [], 'partial': True, 'source': '', 'block': where})
    more, drawn = bit_copies(program, {d for r in refs for d in r['dependencies']} | {a['address'] for a in alarms}); refs += more; records = records + drawn
    own = {a['address'] for a in alarms}; graph = {}; latch = []
    for r in records:
        for c in r['graph']['coils']:
            if c['address'] in own: graph[r['file'], r['net'], c['op'], c['address'], s7_logic.text(r['graph']['expr'])] = r['graph']['expr']
    for r in refs:
        if r['address'] in own and r['kind'] == 'write' and not r['instruction'].startswith('RST'):
            e = graph.get((r['file'], r['net'], r['instruction'].split()[0], r['address'], r['condition']))
            if e and raises(e, r['address']) == s7_logic.FALSE: r['blocked'] = True
            if e: latch.append((r, e))
    for r in [r for r in refs if r['kind'] == 'write']:
        refs += [{'address': d, 'kind': 'read', 'file': r['file'], 'line': r['line'], 'net': r['net'], 'instruction': 'A ' + d, 'condition': '', 'dependencies': [], 'partial': False, 'source': '', 'block': r['block']} for d in r['dependencies']]
    symbols = {t.address: quoted(n, best(t.comment)) for n, t in project.tags.items()}
    for a in {r['address'] for r in refs}:
        if a.startswith('DB') and '.' in a and a.split('.')[0] in project.dbs: symbols[a] = quoted(f"{project.dbs[a.split('.')[0]].name}.{a.partition('.')[2]}", comment(project, a))
    named = {r['address'] for r in refs if r['address'].startswith('DB') and '.' in r['address']} | {a['address'] for a in alarms}; tia_names = {a: n for a in named if (n := project.tia_name(a))}
    boxes = {x for r in records for x in operands(r['graph']['expr']) if re.match(r'DB\d+\.', x)}; absolute = {a: x for a in named | boxes if (x := project.absolute(a))}; places = {x: t for x in {x for r in records for x in operands(r['graph']['expr'])} if '[' in x and not re.match(r'DB\d', x) and (t := project.place(x))}
    # only names that cannot be made from the number of the block are kept
    db_names = {b: project.dbs[b].name for b in {a.partition('.')[0] for a in named} if b in project.dbs}; tia_names = {a: n for a, n in tia_names.items() if n != f'"{db_names[a.partition(".")[0]]}".' + a.partition('.')[2]}
    for r, e in latch:
        h = holding(e, r['address'], symbols)
        if h: r['holding'] = h
    for a in alarms: symbols[a['address']] = quoted(a['address'].partition('.')[2], '')
    blocks = [b for b in project.blocks.values() if b.kind != 'DB']; protected = sorted(b.name for b in blocks if b.protected); idle = sorted(b.name for b in blocks if b.name not in program.seen_blocks and not b.protected and not b.missing)
    warnings = list(dict.fromkeys(project.warnings)) + ([f"{len(protected)} blocks are protected by the manufacturer, their logic cannot be shown: {', '.join(protected)}"] if protected else []) + ([f"{len(idle)} blocks are not called by this program: {', '.join(idle)}"] if idle else [])
    if program.loose: warnings.append(f"The main program was not exported; {len(program.loose)} blocks are followed without knowing how they are called: {', '.join(program.loose)}")
    return {'loose': len(program.loose), 'machine': machine, 'origin': ORIGIN, 'tool': 'TIA Portal', 'files': [], 'alarms': alarms, 'symbols': symbols, 'refs': refs, 'warnings': warnings, 'functions': [], 'network_count': len({(r['file'], r['net']) for r in records}), 'network_records': records, 'constants': constants(project, refs), 'protected': len(protected),
            'db_names': db_names, 'tia_names': tia_names, 'absolute': absolute, 'places': places, 'optimized': sorted(b for b in db_names if project.dbs[b].layout == 'Optimized')}

DEVICE = re.compile(r'^-?([A-Z]{2}\d+(?:\.\d+)?)(?![\w.])')

def add_drawing(data, project, path, reader):
    """Channels of the drawing, and the channels that only the program names (panel, network, or a sheet that does not say the address)."""
    names = {t.address: (n, best(t.comment, ('SWE', 'ENG', 'GER'))) for n, t in project.tags.items() if re.fullmatch(r'[IQ]\d+\.[0-7]', t.address)}
    found = tia_drawing.read_io(reader, path.name, names) if reader else {}; used = {r['address'] for r in data['refs']}; out = {}
    for a in sorted(set(found) | (set(names) & used), key=lambda a: (a[0], *map(int, a[1:].split('.')))):
        name, note = names.get(a, ('', '')); e = found.get(a) or {'address': a, 'drawing_address': a, 'module': '', 'device': '', 'sheet': '', 'text': '', 'pdf_page': None, 'list_page': None, 'reserve': False, 'source': 'PLC program', 'direction': 'input' if a[0] == 'I' else 'output'}
        e['rule'] = 'drawing address = program address' if a in found else 'not found in the drawing: name of the PLC program'
        if not e['text']: e['text'] = note or name.replace('_', ' ')
        if not e['device'] and DEVICE.match(name): e['device'] = '-' + DEVICE.match(name)[1]
        e['ladder_symbol'] = data['symbols'].get(a, ''); e['ladder_address'] = a; e['reserve_but_used'] = bool(e['reserve'] and a in used); out[a] = e
    data['schematic'] = out; data['schematic_unmapped'] = []; n = sum(a in used for a in out); data['schematic_check'] = {'in_ladder': n, 'not_in_ladder': len(out) - n, 'unmapped': 0}
    if reader: data['schematic_source'] = {'name': path.name, 'path': str(path.resolve()), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'entries': len(found)}
    return sum(a in found for a in names), len(names)

def build_machine(machine, kind, folder, root):
    import diagnostics as d, schematic_import as s
    folder, root = Path(folder), Path(root); notes = []; sources = []
    def source(k, p): h = hashlib.sha256(p.read_bytes()).hexdigest(); sources.append((machine, k, p.relative_to(root).as_posix(), h)); return h
    export = folder / 'Export'; project = TiaProject(export); data = program_data(machine, project)
    for p in [folder / 'Export.zip'] if (folder / 'Export.zip').exists() else sorted(p for p in export.rglob('*') if p.is_file()): h = source('program', p); data['files'].append({'name': p.name, 'sha256': h})
    readers = {p: s.load_pypdf().PdfReader(str(p)) for p in sorted((folder / 'Schematic').glob('*.pdf'))}; drawings = [(p, tia_drawing.machines(r)) for p, r in readers.items()]
    own, rejected = machine_db.choose_drawing(machine, drawings)
    if not own:      # one drawing prints no machine number at all: the file name says which one it is
        own = [p for p, nums in drawings if not nums and machine[2:] in p.stem]; rejected = [x for x in rejected if x[0] not in own]
        if own: notes.append(f'{own[0].name}: no machine number in the title block; taken from the file name.')
    for p, nums in rejected: notes.append(f"{p.name}: title block is for {', '.join('SV' + n for n in sorted(nums)) or 'unidentified machine'}; not used.")
    operation = ''
    if own:
        p = own[0]; operation = tia_drawing.operation(readers[p]); found, n = add_drawing(data, project, p, readers[p]); data['schematic_source']['rel'] = p.relative_to(root).as_posix(); source('drawing', p)
        notes.append(f'{found} of the {n} inputs and outputs of the program are in the drawing')
    else: add_drawing(data, project, None, None); notes.append('No electrical drawing for this machine.')
    if own: kind = tia_drawing.maker(readers[own[0]]) or kind      # the maker says more than the name of the software
    operation = machine_db.names().get(machine) or operation; data['operation'] = operation; data['prebuilt'] = True
    if data['protected']: notes.append(f"{data['protected']} protected blocks: logic not available")
    left = [f'{b.short}' for b in project.blocks.values() if b.missing and b.kind != 'DB' and not b.language.startswith('ProDiag')]
    if data['loose']: notes.append(f"not compiled in the backup, so not exported: {', '.join(left)}; the call of some blocks is not known")
    status = d.StatusIndex(data, d.matching_transfers, d.transfers)
    alarms = [(machine, a['number'], a['address'], status.status(a), a['message'], ORIGIN) for a in data['alarms']]
    io = [(machine, r['number'], r['address'], r['io'].get('device', ''), r['message'], r['io'].get('sheet', ''), r['io'].get('pdf_page'), d.io_note(r), ORIGIN) for r in d.io_rows(data)]
    used = {r['address'] for r in data['refs']}
    row = (machine, operation, kind, ORIGIN, len(alarms), Counter(a[3] for a in alarms)['Direct'], len(io), sum(r[2] in used for r in io), '\n'.join(notes), datetime.now().isoformat(timespec='seconds'), machine_db._pack(data))
    return row, sources, alarms, io
