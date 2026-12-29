"""Pictures that show where a sensor sits. pictures/pictures.json links drawing channels (1X121.0) to a point of a picture.

A machine is listed only with the sensors that exist in its own electrical drawing.
"""
import json
from functools import lru_cache
from pathlib import Path
from check_list import field_checks

FOLDER = Path(__file__).resolve().parent / 'pictures'

@lru_cache(maxsize=None)
def _sets():
    p = FOLDER / 'pictures.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else []

def for_machine(machine):
    """{'note', 'cautions', 'pages': [{title, file, sensors: {channel: [label, x, y]}}]} with x and y from 0 to 1, or None."""
    for s in _sets():
        m = s['machines'].get(machine)
        if m:
            have = set(m['sensors']); pages = [{**p, 'sensors': {a: v for a, v in p['sensors'].items() if a in have}} for p in s['pages']]
            return {'note': m['note'], 'cautions': s.get('cautions', []), 'pages': [p for p in pages if p['sensors']]}
    return None

def for_channels(machine, channels):
    """(pages with only these sensors, text lines below the picture)."""
    found = for_machine(machine); channels = set(channels)
    if not found: return [], []
    pages = [{**p, 'sensors': {a: v for a, v in p['sensors'].items() if a in channels}} for p in found['pages']]; pages = [p for p in pages if p['sensors']]
    if not pages: return [], []
    return pages, [found['note']] + [c['text'] for c in found['cautions'] if channels & set(c['sensors'])]

def for_alarm(data, row, matching_transfers, ranges, refs=None):
    """Sensors named in the alarm text or used by its ladder logic, when a picture shows them."""
    if not for_machine(data.get('machine')) or not row.get('address'): return [], []
    return for_channels(data['machine'], [o['field'].get('drawing_address') for o in field_checks(data, row, matching_transfers, ranges, refs=refs)])

def summary_lines(data, row, matching_transfers, ranges, refs=None):
    pages, notes = for_alarm(data, row, matching_transfers, ranges, refs)
    if not pages: return []
    return ['SENSOR POSITION (see the picture)'] + [f"  {v[0]} | {p['title']}" for p in pages for v in p['sensors'].values()] + ['  ' + n for n in notes] + ['']
