"""Order code of the devices of an alarm, from the spare parts list. Only certain matches: a wrong part is worse than none."""
import re, sqlite3
from pathlib import Path
from functools import lru_cache

TAG = re.compile(r'(?:\+(\w+))?-(\d*[A-Z]{1,4}\d[\w.]*)')
ACCESSORIES = ('Cables and connectors', 'Terminals', 'Pneumatics and lubrication', 'Cabinet, mounting and labels', 'Software')
ADD_ON = re.compile(r'VARISTOR|HJALPBRYTAR|KOPPLINGSELEMENT|KONTAKTBLOCK|KONTAKTGIVARE|LJUSELEMENT|SAMLINGSSKENA|TRYCK INSLAG|KLARSIKT|FASTSOCKEL|TACK')      # mounted on the device: listed after it
SHOWN = 3

@lru_cache(maxsize=4)
def _index(machine, path, stamp):
    """({full tag: parts}, {tag without place: full tags}) of one machine. Accessories have no parts here, but still count as a place."""
    import parts_db
    tags, short = {}, {}
    with parts_db.machine_db._open(path) as db: rows = db.execute(f"SELECT {','.join(parts_db.FIELDS)} FROM parts WHERE machine=? ORDER BY rowid", (machine,)).fetchall()
    for r in rows:
        p = dict(zip(parts_db.FIELDS, r)); short.setdefault(p['tag'].partition('-')[2], set()).add(p['tag'])
        if p['grp'] not in ACCESSORIES and (p['type'] or re.search(r'\d', p['article'])): tags.setdefault(p['tag'], []).append(p)
    for parts in tags.values(): parts.sort(key=lambda p: bool(ADD_ON.search(parts_db.plain(p['name']))))
    return tags, short

def index(machine, path=None):
    import parts_db
    path = Path(path or parts_db.DB_PATH)
    try: return _index(machine, path, path.stat().st_mtime_ns)
    except (OSError, sqlite3.Error): return {}, {}      # the alarm must open without the parts list

def _only(short, tag):
    """Full tag when only one place of the machine has it, else ''."""
    found = short.get(tag, ()); return next(iter(found)) if len(found) == 1 else ''

def text_tags(row, found):
    """Full tags written in the alarm text that are in the parts list. '+1WU2-M9' never becomes '+1WU1-M9'."""
    tags, short = found; out = []
    for place, tag in TAG.findall(' '.join([row.get('message', ''), *row.get('translations', {}).values()])):
        tag = tag.rstrip('.'); full = f'+{place}-{tag}' if place else _only(short, tag)
        if full in tags and full not in out: out.append(full)
    return out

def field_tag(e, found):
    """Full tag of a channel of the drawing. '-1BE' on 1X200.2 is 1BE200.2; without a device, only an input with a single B.../S... of its number."""
    tags, short = found; dev = e.get('device', '').lstrip('-').upper(); full = ''
    channel = re.fullmatch(r'(\d?)([XY])(\d+\.\d)', e.get('drawing_address', ''))
    if dev.startswith('+'): full = dev
    elif dev and re.search(r'\d$', dev): full = _only(short, dev)
    elif dev and channel: full = _only(short, dev + channel[3])
    elif channel and channel[2] == 'X':
        names = [t for t in short if re.fullmatch(channel[1] + r'[BS][A-Z]*' + re.escape(channel[3]), t)]
        if len(names) == 1: full = _only(short, names[0])
    return full if full in tags else ''

def part_lines(tag, found, stock=({}, '')):
    import maximo_link
    parts = found[0][tag]
    out = [l for p in parts[:SHOWN] for l in [f"      Part {tag}: " + ' | '.join(x for x in (p['type'] or p['article'], p['supplier'], p['name']) if x)] + maximo_link.lines(p, stock)]
    return out + ([f'      {len(parts) - SHOWN} more for {tag}: see Spare parts'] if len(parts) > SHOWN else [])
