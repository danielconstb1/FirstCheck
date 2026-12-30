"""Fills a copy of the project (a Git worktree of the Orchestrator) with what a build needs and Git does not hold.

    python prepare_copy.py      then: python release.py --keep-databases
Copies the ready databases, the technician's comments and notes and the alarm list of the last release. The original folder is only read.
Drawings, Android tools and the signing key are not copied: make_portable.from_root() reads them from the original folder.
Rebuild the databases only in the original folder: the machine backups are there.
"""
import os, shutil
from pathlib import Path
import alarm_notes, coverage, make_portable, manuals_db, maximo_link, sectors, user_comments

CODE = Path(__file__).resolve().parent

def prepare(code=CODE, original=make_portable.ORIGINAL):
    code, original = Path(code).resolve(), Path(original).resolve(); root = code.parents[1]
    if root == original: raise SystemExit('This is the original folder: nothing to prepare.')
    source = original / code.relative_to(root) / 'data'; data = code / 'data'; made = []
    names = [p.name for s in sectors.SECTORS for p in (s.db, s.parts)] + [maximo_link.NAME]
    lost = [n for n in names if not (source / n).is_file()]
    if lost: raise SystemExit(f'Not found in {source}: {", ".join(lost)}')
    data.mkdir(exist_ok=True)
    for n in names: tmp = data / (n + '.tmp'); shutil.copy2(source / n, tmp); os.replace(tmp, data / n); made.append(data / n)
    if (source / manuals_db.NAME).is_file():
        tmp = data / (manuals_db.NAME + '.tmp'); shutil.copy2(source / manuals_db.NAME, tmp); os.replace(tmp, data / manuals_db.NAME); made.append(data / manuals_db.NAME)
    for m in (user_comments, alarm_notes):      # a text already in this copy stays
        for folder in (source, original / make_portable.NAME / 'app' / 'data'): m.merge(folder / m.PATH.name, data / m.PATH.name)
    known = original / coverage.FOLDER / coverage.KNOWN      # without it the release could not see a lost alarm
    if not known.is_file(): raise SystemExit(f'{known} not found: the release could not be compared with the last one.')
    (root / coverage.FOLDER).mkdir(exist_ok=True); shutil.copy2(known, root / coverage.FOLDER / known.name); return made

if __name__ == '__main__':
    made = prepare(); print(f'{len(made)} databases ready in {CODE / "data"} ({sum(p.stat().st_size for p in made) / 1e6:.0f} MB). Next: python release.py --keep-databases')
