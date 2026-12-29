"""Alarms whose machine text is only 'FAULT GENERAL': add the signals of their ladder condition, in [brackets].

The names come from the electrical drawing; a signal without a name there is shown by its address. raw_message keeps the machine text.
"""
import re
from collections import defaultdict
from summary_view import alarm_text
from system_bits import SYSTEM_BITS, HIDDEN, writer_blocked

GENERIC = ('FAULT GENERAL',)
SIGNAL = re.compile(r'(NOT\s+)?\b([A-Z]{1,2}\d+\.[0-7])\b')

def hint(data, writers, limit=2, names=None, skip=()):
    """'NOT <name>, <name> ...' for the first signals of the activation; '' when the logic is not simple enough to say it."""
    writers = [w for w in writers if not writer_blocked(w)]
    if len(writers) != 1 or writers[0]['partial'] or re.search(r'NOT\s*\(|UNKNOWN', writers[0]['condition']): return ''
    out = []
    for no, a in SIGNAL.findall(writers[0]['condition']):
        if a in SYSTEM_BITS or a in skip: continue
        field = data.get('schematic', {}).get(a) or {}
        name = names(a) if names else '' if field.get('reserve') else field.get('text', '').strip()
        text = ('NOT ' if no else '') + (name or a)
        if text not in out: out.append(text)
    return ', '.join(out[:limit]) + (' ...' if len(out) > limit else '')

def add_hints(data, status):
    """Changes the message of the generic alarms that can appear; returns how many."""
    rows = [a for a in data['alarms'] if alarm_text(a).upper() in GENERIC and status(a) not in HIDDEN]
    if not rows: return 0
    writers = defaultdict(list); n = 0
    for r in data['refs']:
        if r['kind'] == 'write' and not r['instruction'].startswith('RST'): writers[r['address']].append(r)
    for a in rows:
        text = hint(data, writers[a['address']])
        if text: a['hint'] = text; a['message'] = f"{a['message'].rstrip()} [{text}]"; n += 1
    return n
