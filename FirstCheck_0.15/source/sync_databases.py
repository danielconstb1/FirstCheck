"""Download or copy FirstCheck offline SQLite databases into data/.

    python sync_databases.py                              # download from private GitHub Release via gh CLI
    python sync_databases.py --tag 0.15-databases         # specify release tag
    python sync_databases.py --from path/to/folder_or.zip # sync from a local zip or Google Drive folder

Only updates *.sqlite3 files inside data/; technician notes (my_*.json) are never touched.
"""
import argparse, os, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

CODE = Path(__file__).resolve().parent
DATA = CODE / 'data'
DEFAULT_REPO = 'danielconstb1/FirstCheck'
DEFAULT_TAG = '0.15-databases'
ASSET_NAME = 'firstcheck-databases.zip'


def _copy_atomic(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + '.tmp')
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def install_from_zip(zip_path, data_dir=DATA):
    """Extract only *.sqlite3 files from a release archive into data_dir atomically."""
    zip_path = Path(zip_path)
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    installed = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = Path(info.filename).name
            if info.is_dir() or not name.lower().endswith('.sqlite3'):
                continue
            dst = data_dir / name
            tmp = dst.with_suffix('.sqlite3.tmp')
            with zf.open(info) as src, open(tmp, 'wb') as out:
                shutil.copyfileobj(src, out)
            os.replace(tmp, dst)
            installed.append(dst)
    if not installed:
        raise SystemExit(f'No .sqlite3 database files found in {zip_path}.')
    return sorted(installed)


def install_from_folder(folder, data_dir=DATA):
    """Copy *.sqlite3 files from a local or Google Drive synced folder into data_dir."""
    folder = Path(folder)
    files = sorted(folder.glob('*.sqlite3'))
    if not files:
        raise SystemExit(f'No .sqlite3 database files found in {folder}.')
    installed = []
    for src in files:
        dst = Path(data_dir) / src.name
        _copy_atomic(src, dst)
        installed.append(dst)
    return installed


def download_from_release(repo=DEFAULT_REPO, tag=DEFAULT_TAG, asset=ASSET_NAME, data_dir=DATA):
    """Download the databases archive from a GitHub Release using gh CLI."""
    if not shutil.which('gh'):
        raise SystemExit('GitHub CLI (gh) not found. Install gh and run `gh auth login`, or use --from <zip_or_folder>.')
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ['gh', 'release', 'download', tag, '--repo', repo, '--pattern', asset, '--dir', tmp]
        res = subprocess.run(cmd, check=False)
        if res.returncode != 0:
            raise SystemExit(f'Failed to download {asset} from {repo} release {tag}. Check `gh auth status`.')
        archive = Path(tmp) / asset
        if not archive.is_file():
            raise SystemExit(f'Downloaded asset not found: {archive}')
        return install_from_zip(archive, data_dir)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Sync FirstCheck offline SQLite databases into data/.')
    ap.add_argument('--from', dest='source', help='Local .zip archive or folder containing *.sqlite3 files (e.g. Google Drive)')
    ap.add_argument('--repo', default=DEFAULT_REPO, help=f'GitHub repository (default: {DEFAULT_REPO})')
    ap.add_argument('--tag', default=DEFAULT_TAG, help=f'GitHub Release tag (default: {DEFAULT_TAG})')
    ap.add_argument('--asset', default=ASSET_NAME, help=f'Release zip filename (default: {ASSET_NAME})')
    args = ap.parse_args(argv)
    if args.source:
        src = Path(args.source)
        if src.is_file() and src.suffix.lower() == '.zip':
            installed = install_from_zip(src)
        elif src.is_dir():
            installed = install_from_folder(src)
        else:
            raise SystemExit(f'Source path not found: {src}')
    else:
        installed = download_from_release(args.repo, args.tag, args.asset)
    print(f'Synced {len(installed)} database(s) into {DATA}:')
    for p in installed:
        print(f'  {p.name} ({p.stat().st_size / 1e6:.2f} MB)')


if __name__ == '__main__':
    main()
