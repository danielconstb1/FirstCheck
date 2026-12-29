"""What to check for an alarm: field devices (drawing) reached from its activation logic, nearest first."""
import re
from collections import defaultdict
from system_bits import SYSTEM_BITS, writer_blocked
import alarm_parts, maximo_link

MEASURED = re.compile(r'\.(?:inst)?Actual_?Position$', re.I)      # TIA: position of an axis, measured by its drive
MAX_WRITERS = 4      # a relay set in more places than this is a general condition: not followed

def short_device(e):
    """'-BE' -> 'BE'; '+OP-133UC01-133SF03' -> '133SF03'; '+M-480BG80.1/5' -> '480BG80.1'."""
    dev = e.get('device', '')
    return (dev.rpartition('-')[2].split('/')[0] if dev.startswith('+') else dev.lstrip('-')).upper()

def _device(e): return e.get('device') or e.get('module') or ''

def _named(e, a, tags):
    """The alarm text names this device: same tag, or 'BE200.7' for device '-BE' on address 200.7."""
    dev = short_device(e)
    if not dev: return False
    return dev in tags or any(dev + re.sub(r'^\d?[A-Z]+', '', x) in tags for x in (a, e.get('drawing_address', '')) if '.' in x)

def field_checks(data, row, matching_transfers, ranges, depth=3, refs=None, axes=None):
    """[{address, field, via}]: via = relays between the alarm and the device ([] = used directly)."""
    fields = data.get('schematic', {})
    if data.get('origin') == 'Siemens': depth += 1      # one step more: the parameters of the blocks
    if refs is None:
        refs = defaultdict(list)
        for r in data['refs']: refs[r['address']].append(r)
    class Writers(dict):      # only for the signals that are visited
        def __missing__(self, a): self[a] = [r for r in refs.get(a, []) if r['kind'] == 'write' and not r['instruction'].startswith('RST') and not writer_blocked(r)]; return self[a]
    writers = Writers()
    def sources(a): return [s for _, s in matching_transfers(data, a, ranges=ranges)]
    def inputs(a): return list(dict.fromkeys(sources(a) + [d for w in writers[a] for d in w['dependencies']]))
    out = []; tags = {t.upper() for t in re.findall(r'-([0-9]*[A-Z]{1,4}[0-9][\w.]*)', row.get('message', ''))}
    if data.get('tool') == 'TIA Portal':      # '(A375.4, BG372.4)': devices and channels without a sign in front
        words = list(dict.fromkeys(re.findall(r'(?<![\w.+-])([A-Z]{1,3}\d+\.\d)(?![\w.])', row.get('message', '')))); tags |= set(words)      # in the order of the text
        for w in words:
            a = {'E': 'I', 'A': 'Q'}.get(w[0], '') + w[1:] if w[1:2].isdigit() else ''
            if a in fields and not fields[a].get('reserve'): out.append({'address': a, 'field': fields[a], 'via': [], 'named': True})
    if tags:
        for a, e in list(fields.items()) + [('', e) for e in data.get('schematic_unmapped', [])]:
            if _named(e, a, tags) and not e.get('reserve') and not any(o['address'] == a for o in out): out.append({'address': a, 'field': e, 'via': [], 'named': True})
    start = [row['address']] + sources(row['address']); seen = set(start); have = {o['address'] for o in out}
    level = [(d, []) for a in start for w in writers[a] for d in w['dependencies'] if d not in w.get('holding', ())]
    for step in range(depth + 1):
        following = []
        for a, via in level:
            if a in seen or a in SYSTEM_BITS: continue
            seen.add(a); e = fields.get(a)
            if axes is not None and MEASURED.search(a): axes.append((a, via))
            if e:
                if not e.get('reserve') and a not in have: out.append({'address': a, 'field': e, 'via': via})
            elif step < depth and len(writers[a]) <= MAX_WRITERS: following += [(d, via + [a]) for d in inputs(a)]
        level = following
    return out

def check_lines(data, row, matching_transfers, ranges, limit=10, refs=None):
    if not data.get('schematic'): return []
    axes = [] if data.get('tool') == 'TIA Portal' else None; found = field_checks(data, row, matching_transfers, ranges, refs=refs, axes=axes)
    lines = ['WHAT TO CHECK (sensors and valves in this alarm, nearest first)']
    parts = alarm_parts.index(data.get('machine', ''), data.get('parts_db')); tags = [alarm_parts.field_tag(o['field'], parts) for o in found[:limit]]; done = set(); stock = maximo_link.load(data.get('parts_db'))
    def end(): return ([maximo_link.source_line(stock)] if any(l.startswith('      Maximo ') for l in lines) else []) + ['']
    for t in alarm_parts.text_tags(row, parts):      # devices of the alarm text that are not one of the channels below
        if t in tags: continue
        p = parts[0][t][0]; done.add(t)
        lines.append('  [ ] ' + ' | '.join(x for x in (f"{t}  {p['name']}".strip(), f"PDF page {p['pdf_page']}" if p['pdf_page'] else '', 'named in the alarm text') if x)); lines += alarm_parts.part_lines(t, parts, stock)
    if not found and done: return lines + end()
    if not found and axes:      # no switch at all: the program compares the measured position
        for a, via in axes: lines.append(f"  [ ] Measured position of the axis: {data.get('db_names', {}).get(a.split('.')[0], '')} ({a}). It comes from the axis drive, not from a sensor in the drawing.")
        return lines + ['      Check the drive of this axis, its position measurement and the position limits. Click the relays in the Ladder graphic to follow the logic.', '']
    if not found: return lines + ['  No device from the drawing was found for this alarm. Click the relays in the Ladder graphic to follow the logic.', '']
    def name(a):
        if data.get('tool') == 'TIA Portal' and re.match(r'DB\d|\w+#', re.sub(r'/[\w.]+(?=#)', '', a)): return a.rpartition('.')[2] if '.' in a else a.rpartition('#')[2]      # the names are long: the end says what it is
        return (data.get('symbols', {}).get(a, '').split() or [a])[0] if a.startswith('VL') else a
    for o, tag in zip(found, tags):
        e = o['field']; page = f"PDF page {e['pdf_page']}" if e.get('pdf_page') else ''
        how = 'named in the alarm text' if o.get('named') else 'via ' + ' > '.join(map(name, o['via'])) if o['via'] else 'direct'
        lines.append('  [ ] ' + ' | '.join(x for x in (f"{_device(e) or '(no device tag)'}  {e.get('text', '')}".strip(), o['address'] or e.get('drawing_address', ''), page, how) if x))
        if tag and tag not in done: done.add(tag); lines += alarm_parts.part_lines(tag, parts, stock)
    if len(found) > limit: lines.append(f'  ... {len(found) - limit} more further back in the logic: click the relays in the Ladder graphic.')
    return lines + end()
