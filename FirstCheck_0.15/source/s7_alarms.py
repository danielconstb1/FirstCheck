"""Alarms of the SIMATIC Manager machines that are not from GROB.

HMI machines (Lehnert, Viverk): number, text and trigger bit come from the WinCC flexible project of the panel (hmi_texts.py).
Bayer (SINUMERIK): number = 700000 + bit number in DB126; the project has no screen texts, the text is the title of the network that sets the bit.
"""
import re
from collections import Counter, defaultdict
import hmi_texts

BAYER_DB = 126
GROUPS = range(55, 62)      # Viverk: the network of an alarm also sets the same bit of one of these blocks (wash, dryer, transport, stop, warning ...)
LANGUAGES = ('SWE', 'ENG', 'GER')
NOT_USED = re.compile(r'^\W*(?:(?:larm|alarm|reserve?|störung|fault)\W*)?\d*\W*$', re.I)      # 'Larm 208', '244': a place without an alarm
SCREEN_TEXT = 'Text: title of the network in the PLC program. The project backup does not have the texts of the screen, they can be written in another way.'

NO_TEXT = 'The panel has no text for this message; what is shown here comes from the PLC program.'
VALUE = re.compile(r'<tag [^>]*>')      # place where the panel writes a number

def setters(program, dbs):
    """{address: [write references that can turn the bit on]} for the given data blocks."""
    out = defaultdict(list)
    for r in program.refs:
        m = re.match(r'DB(\d+)\.DBX', r['address'])
        if m and int(m[1]) in dbs and r['kind'] == 'write' and not r['instruction'].startswith('RST'): out[r['address']].append(r)
    return out

def title(net): return re.sub(r'^\s*M\d{6}\s*', '', re.sub(r'^Network \d+\s*:?\s*', '', net)).strip()

def bit_name(project, address):
    db, byte, bit = re.fullmatch(r'DB(\d+)\.DBX(\d+)\.(\d)', address).groups(); v = project.db_layout(int(db)).get((int(byte), int(bit)))
    return f"{project.symbols.get('DB' + db, ('',))[0] or 'DB' + db}.{v[0] if v else byte + '.' + bit}"

def from_hmi(path):
    messages, analog = hmi_texts.read(path)
    def reader(project, program):
        used = setters(program, {int(re.match(r'DB(\d+)', m['address'])[1]) for m in messages}); groups = setters(program, set(GROUPS)); out = []
        for m in messages:
            a, tr = m['address'], {k: VALUE.sub('<value on the panel>', m['texts'][k]) for k in LANGUAGES if VALUE.sub('', m['texts'].get(k, '')).strip()}; own = next((t for t in tr.values() if not NOT_USED.match(t)), '')
            if not own:      # no text on the screen
                if a not in used: continue
                own = next((t for t in (title(r['net']) for r in used[a]) if not NOT_USED.match(t)), ''); tr = {}
            row = {'address': a, 'number': m['number'], 'message': own, 'raw_message': own, 'file': a.split('.')[0], 'line': 0, 'source_kind': 'alarm DB', 'symbol': bit_name(project, a)}
            if len(set(tr.values())) > 1: row['translations'] = tr
            nets = {r['net'] for r in used.get(a, ())}; bit = a.partition('.')[2]; facts = []
            for db in GROUPS:
                g = f'DB{db}.{bit}'
                if any(r['net'] in nets for r in groups.get(g, ())): facts.append(f"Alarm group in the program: {re.sub(r'^DB\d+ ', '', project.symbols.get(f'DB{db}', ('',))[0])} ({g})")
            if not tr: facts.append(NO_TEXT)
            if facts: row['facts'] = facts
            out.append(row)
        return out
    return reader, analog

def from_titles(project, program):
    """Bayer: one alarm for every bit of DB126 that a network turns on."""
    out = []
    for a, refs in setters(program, {BAYER_DB}).items():
        byte, bit = map(int, re.fullmatch(r'DB\d+\.DBX(\d+)\.(\d)', a).groups()); r = refs[0]; text = title(r['net']); facts = [SCREEN_TEXT]
        block = project.blocks.get(r['file'].split('.')[0]); n = re.match(r'Network (\d+)', r['net']); notes = getattr(block, 'network_notes', []); k = int(n[1]) - 1 if n else -1
        if 0 <= k < len(notes) and notes[k]: facts.insert(0, 'Reaction written in the program: ' + ' '.join(notes[k].split()))
        out.append({'address': a, 'number': str(700000 + byte * 8 + bit), 'message': text, 'raw_message': text, 'file': a.split('.')[0], 'line': 0, 'source_kind': 'alarm DB', 'symbol': bit_name(project, a), 'facts': facts})
    return sorted(out, key=lambda x: int(x['number']))

def protected_results(project, refs):
    """Results of protected blocks. The logic inside is not available, but the caller shows which signals it gives to the block: these are the ones to check."""
    given, wired, called, out = defaultdict(list), defaultdict(list), {}, []; made = {r['address'] for r in refs if r['kind'] == 'write'}
    for r in refs:
        m = re.match(r'(F[BC]\d+)/\d+#', r['address']) if r['kind'] == 'write' else None
        if m and project.blocks.get(m[1]) and project.blocks[m[1]].protected:
            call = r['address'].partition('#')[0]; called.setdefault(call, r)
            if r['address'] not in given[call]: given[call].append(r['address']); wired[call].append([r['address'].partition('#')[2], r['condition'] if len(r['condition']) < 90 else r['condition'][:89] + '…'])
    for x in sorted({d for r in refs for d in r['dependencies']} - made):
        call, hash_, name = x.partition('#')
        if not hash_ or call not in called: continue
        c, block = called[call], call.partition('/')[0]
        out.append({**{k: c[k] for k in ('file', 'line', 'net', 'block')}, 'address': x, 'kind': 'write', 'instruction': f'FB OUTPUT {block} {name}', 'condition': f"FB_INTERNAL({' , '.join(given[call])})", 'dependencies': list(given[call]), 'given': wired[call], 'partial': True, 'source': ''})
    return out

def add_names(data, same_title=True):
    """Alarms without any text. Bayer also: many networks have the same title ('Ledningsskyddsbrytare') or none. The names of their signals are added in [brackets]."""
    from alarm_hints import hint
    from summary_view import symbol_parts
    count = Counter(a['raw_message'].casefold() for a in data['alarms']); writers = defaultdict(list); uses = Counter()
    for r in data['refs']:
        if r['kind'] == 'write' and not r['instruction'].startswith('RST'): writers[r['address']].append(r)
    for a in data['alarms']: uses.update({d for w in writers[a['address']] for d in w['dependencies']})
    general = {d for d, n in uses.items() if n > 12} | set(data.get('constants', {}))      # 'control on' and the like say nothing about this alarm
    def name(x): return symbol_parts(data['symbols'].get(x, ''))[1] or (data.get('schematic', {}).get(x) or {}).get('text', '')
    n = 0
    for a in data['alarms']:
        if a['raw_message'] and (not same_title or count[a['raw_message'].casefold()] < 2): continue
        text = hint(data, writers[a['address']], names=name, skip=general)
        if text: a['hint'] = text; a['message'] = f"{a['message']} [{text}]".strip(); n += 1
    return n