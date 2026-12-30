"""What to check for an alarm: field devices (drawing) reached from its activation logic, nearest first."""
import re
from collections import defaultdict
from system_bits import SYSTEM_BITS, writer_blocked
import alarm_parts, maximo_link
from op20_checks import machine_checks

MEASURED = re.compile(r'\.(?:inst)?Actual_?Position$', re.I)      # TIA: position of an axis, measured by its drive
MAX_WRITERS = 4      # a relay set in more places than this is a general condition: not followed
MAX_READERS = 25     # a relay read in more places than this is a generic machine-wide interlock
_BIT_ADDR = re.compile(r'^([A-Za-z0-9]*?[A-Za-z]+)(\d+)\.([0-7])$')
_OUT_ADDR = re.compile(r'^(?:\d*[QY]\d|A\d+\.)', re.I)
_IN_ADDR = re.compile(r'^(?:\d*[IX]\d|E\d+\.)', re.I)

def short_device(e):
    """'-BE' -> 'BE'; '+OP-133UC01-133SF03' -> '133SF03'; '+M-480BG80.1/5' -> '480BG80.1'."""
    dev = e.get('device', '')
    return (dev.rpartition('-')[2].split('/')[0] if dev.startswith('+') else dev.lstrip('-')).upper()

def _device(e): return e.get('device') or e.get('module') or ''

def _is_output(o):
    """True for field outputs (Q/Y valves, coils, drive commands); False for sensors/inputs (I/X) or unknown."""
    e = o.get('field') or {}
    direction = (e.get('direction') or '').lower()
    if direction == 'output': return True
    if direction == 'input': return False
    for a in (o.get('address') or '', e.get('drawing_address') or ''):
        if _OUT_ADDR.match(a): return True
        if _IN_ADDR.match(a): return False
    return False

def _named(e, a, tags):
    """The alarm text names this device: same tag, or 'BE200.7' for device '-BE' on address 200.7."""
    dev = short_device(e)
    if not dev: return False
    return dev in tags or any(dev + re.sub(r'^\d?[A-Z]+', '', x) in tags for x in (a, e.get('drawing_address', '')) if '.' in x)

def _priority(item_idx):
    idx, o = item_idx
    out_flag = 1 if _is_output(o) else 0
    if o.get('named'): return (0, out_flag, 0, 0, idx)
    gen_flag = 1 if o.get('generic') else 0
    score = len(o['via']) + (2 if out_flag else 0) + (2 if gen_flag else 0)
    return (1, score, out_flag, len(o['via']), idx)

def field_checks(data, row, matching_transfers, ranges, depth=3, refs=None, axes=None):
    """[{address, field, via}]: via = relays between the alarm and the device ([] = used directly)."""
    fields = data.get('schematic', {})
    if data.get('origin') == 'Siemens': depth += 1      # one step more: the parameters of the blocks
    if refs is None:
        refs = defaultdict(list)
        for r in data['refs']: refs[r['address']].append(r)
    class Writers(dict):      # only for the signals that are visited
        def __missing__(self, a): self[a] = [r for r in refs.get(a, []) if r['kind'] == 'write' and not r['instruction'].startswith('RST') and not writer_blocked(r)]; return self[a]
    class Readers(dict):
        def __missing__(self, a): self[a] = sum(1 for r in refs.get(a, []) if r['kind'] == 'read'); return self[a]
    writers, readers = Writers(), Readers()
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
    level = [(d, [], False) for a in start for w in writers[a] for d in w['dependencies'] if d not in w.get('holding', ())]
    for step in range(depth + 1):
        following = []
        for a, via, generic in level:
            if a in seen or a in SYSTEM_BITS: continue
            seen.add(a); e = fields.get(a)
            if axes is not None and MEASURED.search(a): axes.append((a, via))
            if e:
                if not e.get('reserve') and a not in have:
                    item = {'address': a, 'field': e, 'via': via}
                    if generic: item['generic'] = True
                    out.append(item)
            elif step < depth and len(writers[a]) <= MAX_WRITERS:
                is_gen = generic or readers[a] > MAX_READERS
                if is_gen and step >= 2: continue      # do not expand deep generic machine-interlock chains
                following += [(d, via + [a], is_gen) for d in inputs(a)]
        level = following
    if any(o.get('named') or (not _is_output(o) and not o.get('generic') and len(o['via']) <= 1) for o in out):
        out = [o for o in out if o.get('named') or (len(o['via']) < 3 and not (o.get('generic') and len(o['via']) >= 2))]
    return [o for _, o in sorted(enumerate(out), key=_priority)]

def _parse_bit(addr):
    m = _BIT_ADDR.match(addr or '')
    return (m.group(1).upper(), int(m.group(2)), int(m.group(3))) if m else None

def format_addresses(addrs):
    """Collapse consecutive bit addresses (e.g. I47.0..I47.4) while preserving distinct addresses."""
    uniq = list(dict.fromkeys(a for a in addrs if a))
    if len(uniq) <= 1: return uniq[0] if uniq else ''
    parsed, other = [], []
    for a in uniq:
        p = _parse_bit(a)
        if p: parsed.append((p[0], p[1] * 8 + p[2], a))
        else: other.append(a)
    parsed.sort(key=lambda x: (x[0], x[1]))
    parts, i = [], 0
    while i < len(parsed):
        j = i
        while j + 1 < len(parsed) and parsed[j + 1][0] == parsed[i][0] and parsed[j + 1][1] == parsed[j][1] + 1:
            j += 1
        run = j - i + 1
        if run >= 3: parts.append(f'{parsed[i][2]}..{parsed[j][2]}')
        elif run == 2: parts.append(f'{parsed[i][2]}, {parsed[j][2]}')
        else: parts.append(parsed[i][2])
        i = j + 1
    parts.extend(other)
    if len(parts) > 4: return ', '.join(parts[:3]) + f' (+{len(parts) - 3} more)'
    return ', '.join(parts)

def _group_text(items):
    texts = list(dict.fromkeys((o['field'].get('text') or '').strip() for o in items if (o['field'].get('text') or '').strip()))
    n = len(items)
    if not texts: return f'({n} channels)' if n > 1 else ''
    if n == 1: return texts[0]
    if len(texts) == 1: return f'{texts[0]} ({n} channels)'
    nums = [re.fullmatch(r'(.+?)\s+(\d+)', t) for t in texts]
    if all(nums) and len({m.group(1).casefold() for m in nums}) == 1:
        vals = sorted(int(m.group(2)) for m in nums)
        if vals == list(range(vals[0], vals[0] + len(vals))):
            return f'{nums[0].group(1)} {vals[0]}..{vals[-1]} ({n} channels)'
        return f'{nums[0].group(1)} ({n} channels)'
    return f'{texts[0]} (+{n - 1} channel{"s" if n > 2 else ""})'

def group_checks(found):
    """Combine repeated/consecutive channels of the same device and direction into one check entry."""
    groups, by_key = [], {}
    for o in found:
        dev = _device(o['field']).strip()
        if dev:
            # Generic prefixes without trailing digits (e.g. '-1BE') only group on the same drawing page
            page_key = '' if re.search(r'\d$', dev) else (o['field'].get('pdf_page') or '')
            key = (dev.upper(), _is_output(o), page_key)
        else:
            key = None
        if key and key in by_key:
            by_key[key]['items'].append(o)
        else:
            entry = {'device': dev, 'items': [o]}
            groups.append(entry)
            if key: by_key[key] = entry
    return groups

def check_lines(data, row, matching_transfers, ranges, limit=10, refs=None):
    if not data.get('schematic'): return []
    axes = [] if data.get('tool') == 'TIA Portal' else None; found = field_checks(data, row, matching_transfers, ranges, refs=refs, axes=axes)
    lines = ['WHAT TO CHECK (sensors and valves in this alarm, nearest first)']
    guidance = machine_checks(data, row)
    if guidance: lines.append(guidance[0])
    groups = group_checks(found)
    parts = alarm_parts.index(data.get('machine', ''), data.get('parts_db'))
    tags = [next((t for o in g['items'] if (t := alarm_parts.field_tag(o['field'], parts))), '') for g in groups[:limit]]
    done = set(); stock = maximo_link.load(data.get('parts_db'))
    def end(): return ([maximo_link.source_line(stock)] if any(l.startswith('      Maximo ') for l in lines) else []) + ['']
    for t in alarm_parts.text_tags(row, parts):      # devices of the alarm text that are not one of the channels below
        if t in tags: continue
        p = parts[0][t][0]; done.add(t)
        lines.append('  [ ] ' + ' | '.join(x for x in (f"{t}  {p['name']}".strip(), f"PDF page {p['pdf_page']}" if p['pdf_page'] else '', 'named in the alarm text') if x)); lines += alarm_parts.part_lines(t, parts, stock)
    # HMI labels can appear on a different sheet from the logic input.
    for reference in guidance[1:]:
        device = reference.split(' ', 1)[0]
        if device in done:
            continue
        lines.append(('  [ ] ' if not groups else '') + reference)
    if not groups and (done or guidance): return lines + end()
    if not groups and axes:      # no switch at all: the program compares the measured position
        for a, via in axes: lines.append(f"  [ ] Measured position of the axis: {data.get('db_names', {}).get(a.split('.')[0], '')} ({a}). It comes from the axis drive, not from a sensor in the drawing.")
        return lines + ['      Check the drive of this axis, its position measurement and the position limits. Click the relays in the Ladder graphic to follow the logic.', '']
    if not groups: return lines + ['  No device from the drawing was found for this alarm. Click the relays in the Ladder graphic to follow the logic.', '']
    def name(a):
        if data.get('tool') == 'TIA Portal' and re.match(r'DB\d|\w+#', re.sub(r'/[\w.]+(?=#)', '', a)): return a.rpartition('.')[2] if '.' in a else a.rpartition('#')[2]      # the names are long: the end says what it is
        return (data.get('symbols', {}).get(a, '').split() or [a])[0] if a.startswith('VL') else a
    for g, tag in zip(groups[:limit], tags):
        items = g['items']; first = items[0]
        addrs = format_addresses([o['address'] or o['field'].get('drawing_address', '') for o in items])
        pages = list(dict.fromkeys(o['field']['pdf_page'] for o in items if o['field'].get('pdf_page')))
        page = ', '.join(f'PDF page {p}' for p in pages[:3]) + (f' (+{len(pages) - 3})' if len(pages) > 3 else '')
        how = 'named in the alarm text' if any(o.get('named') for o in items) else 'via ' + ' > '.join(map(name, first['via'])) if first['via'] else 'direct'
        head = f"{g['device'] or '(no device tag)'}  {_group_text(items)}".strip()
        lines.append('  [ ] ' + ' | '.join(x for x in (head, addrs, page, how) if x))
        if tag and tag not in done: done.add(tag); lines += alarm_parts.part_lines(tag, parts, stock)
    if len(groups) > limit: lines.append(f'  ... {len(groups) - limit} more further back in the logic: click the relays in the Ladder graphic.')
    return lines + end()
