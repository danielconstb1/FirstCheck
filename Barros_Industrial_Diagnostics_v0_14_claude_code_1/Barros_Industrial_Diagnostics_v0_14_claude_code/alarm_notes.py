"""Technician's notes for an alarm (real cause, what was replaced). Own file: rebuilding the machine database never touches it.

{"SV39020": {"2134": {"text": "...", "alarm": "FAULT GANTRY", "kind": "GSA", "date": "2026-12-22T10:00:00"}}}
"""
from datetime import datetime
from summary_view import alarm_text
from user_comments import FOLDER, _read, _write
import machine_db

PATH = FOLDER / 'my_alarm_notes.json'

def key(row): return row.get('number') or row['address']

def get(machine, row, path=PATH): return _read(path).get(machine, {}).get(key(row), {}).get('text', '')

def save(machine, kind, row, text, path=PATH):
    """Empty text deletes the note."""
    text = '\n'.join(l.rstrip() for l in text.strip().splitlines()); store = _read(path)
    if text: store.setdefault(machine, {})[key(row)] = {'text': text, 'alarm': alarm_text(row), 'kind': kind, 'date': datetime.now().isoformat(timespec='seconds')}
    elif key(row) in store.get(machine, {}): del store[machine][key(row)]
    else: return
    _write(store, path)

def merge(source, target):
    """Adds the notes of file `source` to file `target`; for the same alarm the newest one stays."""
    a, b = _read(source), _read(target)
    for m, notes in a.items():
        for k, n in notes.items():
            if n.get('date', '') > b.get(m, {}).get(k, {}).get('date', ''): b.setdefault(m, {})[k] = n
    if b: _write(b, target)

def _lines(head, note):
    first, *rest = note['text'].split('\n'); return [f"  {head}{note.get('date', '')[:10]} | {first}"] + ['    ' + l for l in rest]

def for_machine(data, kind='', path=PATH):
    """{alarm: summary lines}: the note of this machine, then notes of the same alarm (same number and text) on machines of the same type."""
    store = _read(path); out = {}
    if not store: return out
    names = machine_db.names(); me = data['machine']
    for row in data['alarms']:
        k = key(row); own = store.get(me, {}).get(k); lines = _lines('', own) if own else []
        if kind:
            for m in sorted(store):
                n = store[m].get(k)
                if m != me and n and n.get('kind') == kind and n.get('alarm') == alarm_text(row): lines += _lines(' '.join(x for x in (names.get(m), m) if x) + ', ', n)
        if lines: out[k] = lines
    return out
