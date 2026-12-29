"""Comments written by the technician. Own file, so rebuilding the machine database never touches them.

{"SV39020": {"R24.0": "text"}, "*GSA": {...}}   "*GSA" = every machine of that type; the machine's own text wins.
"""
import json, os
from pathlib import Path
from summary_view import symbol_parts

SHIPPED = Path(__file__).resolve().parent / 'data'
FOLDER = Path(os.environ.get('BARROS_USER_DATA') or SHIPPED)      # the single-file program keeps the technician's files outside the build
PATH = FOLDER / 'my_comments.json'

def _read(path):
    path = Path(path)
    if not path.exists(): return {}
    try:
        store = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(store, dict) or not all(isinstance(v, dict) for v in store.values()): raise ValueError('unexpected format')
    except ValueError as e: raise ValueError(f'Comment file cannot be read, nothing was changed: {path} ({e})') from e
    return store

def _write(store, path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({k: v for k, v in sorted(store.items()) if v}, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8')
    os.replace(tmp, path)

def key(data, address):
    """Local signals have a virtual address that can change with a new export: keep them by name."""
    return (symbol_parts(data.get('symbols', {}).get(address, ''))[0] or address) if address.startswith('VL') else address

def for_machine(machine, kind='', path=PATH):
    store = _read(path)
    return {**(store.get('*' + kind, {}) if kind else {}), **store.get(machine, {})}

def is_shared(machine, kind, k, path=PATH):
    store = _read(path)
    return bool(kind) and k not in store.get(machine, {}) and k in store.get('*' + kind, {})

def save(machine, kind, k, text, shared=False, path=PATH):
    text = ' '.join(text.split())
    if not text: return delete(machine, kind, k, path)
    store = _read(path)
    if shared and kind:
        store.setdefault('*' + kind, {})[k] = text; store.get(machine, {}).pop(k, None)
    else: store.setdefault(machine, {})[k] = text
    _write(store, path)

def merge(source, target):
    """Adds the comments of file `source` to file `target`; a text already in target stays."""
    a, b = _read(source), _read(target)
    if a or b: _write({k: {**a.get(k, {}), **b.get(k, {})} for k in a.keys() | b.keys()}, target)

def take_shipped(shipped=SHIPPED, folder=FOLDER):
    """First start of a new build of the single-file program: adds the comments and notes that came with it. The technician's own texts stay."""
    import alarm_notes
    for m in (merge, alarm_notes.merge):
        name = (PATH if m is merge else alarm_notes.PATH).name; m(Path(shipped) / name, Path(folder) / name)

def delete(machine, kind, k, path=PATH):
    """Removes the text being shown: the machine's own, otherwise the shared one."""
    store = _read(path)
    for scope in (machine, '*' + kind):
        if k in store.get(scope, {}): del store[scope][k]; _write(store, path); return
