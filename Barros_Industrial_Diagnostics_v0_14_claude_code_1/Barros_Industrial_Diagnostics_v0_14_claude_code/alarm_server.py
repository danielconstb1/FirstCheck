"""Second alarm list of the GROB machines: DB126 (DB_ALARM_SERVER, 704000 and up in the machining centres).

Some bits are set by an ordinary instruction. Most are the missing criteria of a function diagram: the program writes the criteria of a
diagram data block and gives this block, together with the number 126, to a protected block that reports them.
The protected block is never opened. The link comes from the diagram data block itself: its field 'adress_in_alarmDB'
("Target address for diagnosis data in alarm DB", or 'adress_in_extend_alarmDB' in the long lists) is the first byte of its criteria in DB126.
"""
import re
from system_bits import constant_condition, load_project_constants

DB = 126
FIELD, LONG_FIELD, COUNT = 'adress_in_alarmDB', 'adress_in_extend_alarmDB', 'criteria_ident'
NUMBER = re.compile(r'\W*(\d{6})\W*')
CRITERIA = re.compile(r'(?:criteria|kriterien|kriterier) (\d+)\s*-\s*(\d+)', re.I)      # output word of a protected block: 'DB2 faults criteria 1-32', in German 'Kriterien 1-32'
NO_LINK = 'No readable link to the program was found: this alarm can be made inside a protected block, or belong to equipment that this machine does not have. Use the text and the drawing.'
SIGNAL = re.compile(r'(?:DB\d+\.DBX|[EIAQM])\d+\.[0-7]')
RESERVE = re.compile(r'\breserve?\b', re.I)

def first_byte(project, n):
    """(first byte in DB126, number of criteria) as stored in the diagram data block, or None."""
    at = {v[0]: k[0] for k, v in project.db_layout(n).items() if k[1] is None}; data = project.db_data.get(n, b'')
    if FIELD not in at or len(data) <= at[FIELD]: return None
    byte = data[at[FIELD]]
    if LONG_FIELD in at: byte = int.from_bytes(data[at[LONG_FIELD]:at[LONG_FIELD] + 2], 'big') or byte
    elif byte == 255: return None
    return byte, data[at[COUNT]] if COUNT in at else 0

def links(project, program, refs, constants):
    """Write references of the DB126 bits that a protected block makes from the criteria of a diagram."""
    writes = {}; out = []; done = set(); layout = project.db_layout(DB)
    for r in refs:
        if r['kind'] == 'write' and not r['instruction'].startswith('RST'): writes.setdefault(r['address'], []).append(r)
    def diagram(n): return {int(v[0].rpartition('_')[2]): k for k, v in project.db_layout(n).items() if re.fullmatch(r'criterion_\d+', v[0])}
    def report(name, call, n, k, at, target):
        a = f'DB{n}.DBX{at[0]}.{at[1]}'
        if a not in writes or '_A_' not in layout.get(target, ('',))[0]: return
        own = writes[a]; conditions = list(dict.fromkeys(r['condition'] for r in own)); symbol = project.symbols.get(f'DB{n}', ('',))[0]; block = f"{name} {project.symbols.get(name, ('',))[0]}".strip()
        out.append({**call, 'address': f'DB{DB}.DBX{target[0]}.{target[1]}', 'kind': 'write', 'instruction': f'FB OUTPUT {name} alarm', 'condition': f'FB_INTERNAL({a})', 'dependencies': [a],
                    'given': [[f'criterion {k} ({a})', c if len(c) < 90 else c[:89] + '…'] for c in conditions[:3]], 'partial': True, 'source': '',
                    'blocked': all(constant_condition(r['condition']) is True and not r['partial'] for r in own),
                    'facts': [f'Criterion {k} of {symbol or "DB" + str(n)} ({a}) is missing. The protected block {block} reports it with this alarm; when it does this is not available.']
                             + [f'Criterion fulfilled when: {c}' for c in conditions[:2] if len(c) < 250]})
    load_project_constants({'constants': constants})
    try:
        for name, numbers, call in program.number_calls:
            if DB not in numbers: continue
            for n in numbers:
                start = first_byte(project, n) if n != DB else None
                if not start or n in done: continue
                done.add(n); criteria = diagram(n)
                if 1 not in criteria: continue
                for k, (byte, bit) in criteria.items():
                    if not start[1] or k <= start[1]: report(name, call, n, k, (byte, bit), (start[0] + byte - criteria[1][0], bit))
        for index, formal, (db, byte, size) in program.diagram_words:      # the program itself carries the result words of the block to DB126
            m = CRITERIA.search(formal[3]); name, numbers, call = program.number_calls[index]
            if db != DB or not m or int(m[2]) - int(m[1]) + 1 != size * 8: continue
            for n in numbers:
                for k, at in diagram(n).items():
                    if int(m[1]) <= k <= int(m[2]): x = k - int(m[1]); report(name, call, n, k, at, (byte + x // 8, x % 8))
    finally: load_project_constants(None)
    return out

def twins(rows):
    """Every text exists twice: alarm (A) and operator message (M). The message often has only the number of the alarm as its text.
    When all these numbers have the same distance, a message with a text of its own belongs to the alarm at this distance, if both texts name the same signal."""
    alarm = {r['number']: r for r in rows if r['source_kind'] == 'alarm DB'}; messages = [r for r in rows if r['source_kind'] == 'message DB']; steps = set()
    for r in rows: r['server'] = True
    def pair(a, r): a['twin'] = r['number']; r['twin'] = a['number']
    for r in messages:
        m = NUMBER.fullmatch(r['message']); a = alarm.get(m[1]) if m else None
        if a: steps.add(int(r['number']) - int(a['number']))
        if a and a['message']: pair(a, r); r.update({k: a[k] for k in ('message', 'raw_message', 'translations') if k in a})
    for r in messages if len(steps) == 1 else ():
        a = alarm.get(str(int(r['number']) - min(steps)))
        if a and 'twin' not in r and 'twin' not in a and set(SIGNAL.findall(r['raw_message'])) & set(SIGNAL.findall(a['raw_message'])): pair(a, r)
    return rows

def listed(rows, refs):
    """Rows worth keeping: with a link to the program, or with a text of their own (hidden, the search by number says why)."""
    writers = {}; out = []
    for r in refs:
        if r['kind'] == 'write' and r['address'].startswith(f'DB{DB}.') and not r['instruction'].startswith('RST'): writers.setdefault(r['address'], []).append(r)
    for a in rows:
        w = writers.get(a['address'], []); text = a['message'] and not RESERVE.search(a['message']) and not NUMBER.fullmatch(a['message'])
        if not any(not r.get('given') and not r['instruction'].startswith('COPY') for r in w) and (not text or a['source_kind'] == 'message DB' and 'twin' in a): continue
        facts = [f for r in w for f in r.get('facts', [])] + ([f"The same text is also {'operator message' if a['source_kind'] == 'alarm DB' else 'alarm'} {a['twin']}."] if a.get('twin') else [])
        if not w: facts.insert(0, NO_LINK)
        if facts: a['facts'] = facts
        out.append(a)
    for r in refs: r.pop('facts', None)
    return out
