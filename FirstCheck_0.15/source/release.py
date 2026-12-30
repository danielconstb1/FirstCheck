"""One command for a complete release.

    python release.py [root folder] [--keep-databases] [--accept-losses]
1. all tests  2. databases from the backups  3. coverage against the last release  4. portable folder, exe and both APKs
5. release.json (version, size and SHA-256 of every file) and coverage.html in <root>\\FirstCheck_Release
Stops at the first problem. When alarms were lost, the old databases come back and no program file is made.
--keep-databases: only the program changed, use the databases as they are.
--accept-losses: the losses in coverage.html were checked and are right.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, time
from pathlib import Path
import build_android, coverage, machine_db, make_exe, manuals_db, maximo_link, parts_db, product, sectors

CODE = Path(__file__).resolve().parent

def say(text): print(f'\n[{time.strftime("%H:%M:%S")}] {text}', flush=True)

def run(*names):
    """Runs the scripts side by side; every one must finish well."""
    jobs = [(n, subprocess.Popen([sys.executable, '-X', 'utf8', *map(str, n)], cwd=CODE)) for n in names]; bad = [n[0] for n, p in jobs if p.wait()]
    if bad: raise SystemExit(f'STOPPED: {", ".join(map(str, bad))} did not finish. See the message above.')

def databases():
    return [p for s in sectors.SECTORS for p in (s.db, s.parts)] + [parts_db.DB_PATH.with_name(maximo_link.NAME), manuals_db.DB_PATH]

def rebuild(root, catalog):
    run(['machine_db.py', root]); run(['s7_import.py', root]); run(['parts_db.py', root])
    if catalog.exists(): run(['maximo_link.py', catalog])
    else: print(f'Maximo catalog not found ({catalog}): the shelves stay as they are.')
    if manuals_db.MANUALS_ROOT.is_dir(): run(['manuals_import.py', manuals_db.MANUALS_ROOT])
    else: print(f'Manuals folder not found ({manuals_db.MANUALS_ROOT}): manuals index stays as it is.')

def with_way_back(files, keep, work, check):
    """Does work(), then check(). When either stops, the files are as before."""
    keep = Path(keep); shutil.rmtree(keep, ignore_errors=True); keep.mkdir(parents=True); had = [f for f in files if Path(f).exists()]
    for f in had: shutil.copy2(f, keep / Path(f).name)
    try: work(); result = check()
    except BaseException:
        for f in had: tmp = Path(f).with_suffix('.back'); shutil.copy2(keep / Path(f).name, tmp); os.replace(tmp, f)
        for f in files:
            if f not in had: Path(f).unlink(missing_ok=True)
        print('The databases are as before.', flush=True); raise
    finally: shutil.rmtree(keep, ignore_errors=True)
    return result

def check(folder, accept):
    rows = coverage.read(); snap = coverage.snapshot(rows); known = coverage.load_known(folder)
    lost, gained = coverage.compare(known, snap) if known else (None, None)
    page = coverage.write(folder, rows, lost, gained, time.strftime('%Y-%m-%d %H:%M')); count = lambda x: sum(map(len, (x or {}).values()))
    print('First release: nothing to compare with.' if known is None else f'Lost: {count(lost)}. Gained: {count(gained)}.', flush=True)
    if lost and not accept:
        for m, t in list(lost.items())[:20]: print(f'  {m}: {len(t)}, for example {t[0]}')
        raise SystemExit(f'STOPPED: something was lost since the last release. Look at {page}. If it is right, run again with --accept-losses.')
    return rows, snap, count(lost), count(gained)

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(1 << 20): h.update(block)
    return h.hexdigest()

def manifest(root, folder, files, rows, lost, gained, started):
    data = {'name': product.NAME, 'version': product.VERSION, 'made_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'tests': 'all passed', 'machines': len(rows),
            'alarms_with_their_bit': sum(r['status']['Direct'] for r in rows.values()), 'lost_since_last_release': lost, 'gained_since_last_release': gained, 'files': []}
    for f in files:
        if f.stat().st_mtime < started: raise SystemExit(f'STOPPED: {f} is older than this release.')
        data['files'].append({'file': f.relative_to(root).as_posix(), 'bytes': f.stat().st_size, 'sha256': sha256(f)})
    p = folder / 'release.json'; p.write_text(json.dumps(data, indent=1), encoding='utf-8'); return p

def main(argv=None):
    a = argparse.ArgumentParser(description='Tests, databases, coverage, portable folder, exe and APKs in one command.')
    a.add_argument('root', nargs='?', type=Path, default=CODE.parents[1]); a.add_argument('--keep-databases', action='store_true'); a.add_argument('--accept-losses', action='store_true'); a.add_argument('--include-manuals', action='store_true')
    a = a.parse_args(argv); root = a.root.resolve(); folder = root / coverage.FOLDER; started = time.time()
    say(f'{product.TITLE}: tests'); run(['-m', 'unittest'])
    catalog = Path(os.environ.get('LOCALAPPDATA', '')) / 'MaximoSearch' / 'Data' / 'maximo_article_catalog.db'; checked = lambda: check(folder, a.accept_losses)
    if a.keep_databases: say('Coverage'); rows, snap, lost, gained = checked()
    else: say('Databases from the backups, then coverage'); rows, snap, lost, gained = with_way_back(databases(), CODE / 'data' / 'before_release', lambda: rebuild(root, catalog), checked)
    say('Portable folder, exe and APKs'); exe_cmd = ['make_exe.py', root] + (['--include-manuals'] if a.include_manuals else []); run(exe_cmd, ['build_android.py', root])
    files = [root / make_exe.NAME, *(root / build_android.FOLDER / product.VERSION / n for n in build_android.APKS)]
    page = manifest(root, folder, files, rows, lost, gained, started); coverage.save_known(folder, snap)
    say(f'RELEASE READY in {(time.time() - started) / 60:.0f} minutes')
    for f in files: print(f'  {f} ({f.stat().st_size / 1e6:.0f} MB)')
    print(f'  {page}\n  {folder / "coverage.html"}')

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    main()
