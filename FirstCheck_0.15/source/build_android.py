"""Builds the Android viewer from the ready databases of all sectors.

    python build_android.py [root folder]
      -> <root>\\FirstCheck_Android\\FirstCheck.apk                 data of all machines
      -> <root>\\FirstCheck_Android\\FirstCheck_with_drawings.apk   the same app plus the electrical drawings
Both are the same app: installing one replaces the other. Only reads the sources.
Tools: <root>\\_android_tools (JDK 17, Android platform 34, build-tools 34). Signing key: <root>\\_android_key.
"""
import os, re, secrets, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
import app_export, machine_db, make_portable, manuals_db, product, sectors

CODE = Path(__file__).resolve().parent; SRC = CODE / 'android'; FOLDER, APKS = 'FirstCheck_Android', ('FirstCheck.apk', 'FirstCheck_with_drawings.apk')

def find(folder, name):
    hit = next(iter(sorted(Path(folder).rglob(name))), None)
    if not hit: raise SystemExit(f'{name} not found in {folder}.')
    return hit

def signing_key(folder, keytool):
    """The same key must sign every update; Android refuses an update signed with another key."""
    key, pw = folder / 'barros_viewer.p12', folder / 'password.txt'
    if key.exists() and pw.exists(): return key, pw
    if key.exists() or pw.exists(): raise SystemExit(f'{folder} is incomplete: restore both files from the backup.')
    folder.mkdir(parents=True, exist_ok=True); pw.write_text(secrets.token_urlsafe(24), encoding='ascii')
    subprocess.run([keytool, '-genkeypair', '-keystore', key, '-storetype', 'PKCS12', '-storepass:file', pw, '-alias', 'barros', '-keyalg', 'RSA', '-keysize', '3072', '-validity', '12000', '-dname', 'CN=FirstCheck'], check=True)
    return key, pw

def drawing_files(root, dbs=None):
    rows = []
    for db in dbs or [s.db for s in sectors.available()]:
        with machine_db._open(db) as con: rows += con.execute("SELECT DISTINCT machine, path FROM sources WHERE kind='drawing'").fetchall()
    return {m: f for m, p in rows if (f := make_portable.from_root(root, p)).exists()}

def manual_files(db_path=manuals_db.DB_PATH):
    """Manual PDFs referenced by barros_manuals.sqlite3 that exist locally."""
    out = {}
    for m in manuals_db.list_manuals(path=db_path):
        pdf = manuals_db.resolve_pdf(m, db_path)
        if pdf and pdf.is_file(): out[m['id']] = pdf
    return out

def build(root):
    root = Path(root).resolve(); tools = make_portable.from_root(root, '_android_tools'); keys = make_portable.from_root(root, '_android_key'); out = root / FOLDER / product.VERSION; run = lambda *a: subprocess.run([str(x) for x in a], check=True)
    if not tools.is_dir(): raise SystemExit(f'{tools} not found.')
    java, javac, keytool = (find(tools / 'jdk', n) for n in ('java.exe', 'javac.exe', 'keytool.exe')); platform = find(tools / 'platform', 'android.jar')
    aapt2, align, d8, signer = (find(tools / 'build-tools', n) for n in ('aapt2.exe', 'zipalign.exe', 'd8.jar', 'apksigner.jar'))
    if not all((keys / f).is_file() for f in ('barros_viewer.p12', 'password.txt')): raise SystemExit('Original signing key required')
    key, pw = signing_key(keys, keytool); version = int(time.time() // 60 - 28_000_000); made = []
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); assets = t / 'assets'; shutil.copytree(SRC / 'www', assets / 'www', ignore=shutil.ignore_patterns('data')); rows = app_export.export_all(assets / 'www' / 'data')
        run(aapt2, 'compile', '--dir', SRC / 'res', '-o', t / 'res.zip')
        run(aapt2, 'link', '-o', t / 'base.apk', '-I', platform, '--manifest', SRC / 'AndroidManifest.xml', '--version-code', version, '--version-name', product.VERSION, t / 'res.zip')
        run(javac, '-nowarn', '-encoding', 'UTF-8', '-source', '11', '-target', '11', '-Xlint:-options', '-classpath', platform, '-d', t / 'classes', *SRC.rglob('*.java'))
        (t / 'dex').mkdir(); run(java, '-cp', d8, 'com.android.tools.r8.D8', '--release', '--min-api', '24', '--lib', platform, '--output', t / 'dex', *(t / 'classes').rglob('*.class'))
        out.mkdir(parents=True, exist_ok=True)
        for name, drawings, m_pdfs in zip(APKS, ({}, drawing_files(root)), ({}, manual_files())):
            raw = t / 'raw.apk'; shutil.copy2(t / 'base.apk', raw)
            with zipfile.ZipFile(raw, 'a', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
                z.write(t / 'dex' / 'classes.dex', 'classes.dex')
                for f in sorted(assets.rglob('*')):
                    if f.is_file(): z.write(f, 'assets/' + f.relative_to(assets).as_posix())
                for m, f in sorted(drawings.items()): z.write(f, f'assets/drawings/{m}.pdf', zipfile.ZIP_DEFLATED, 6)
                for mid, f in sorted(m_pdfs.items()): z.write(f, f'assets/manuals/{mid}.pdf', zipfile.ZIP_DEFLATED, 6)
            for attempt in (1, 2, 3):      # seen once: a temporary file could not be read back; the old APK stays until a new one is verified
                try:
                    run(align, '-f', '4', raw, t / 'aligned.apk')
                    run(java, '-jar', signer, 'sign', '--ks', key, '--ks-key-alias', 'barros', '--ks-pass', f'file:{pw}', '--v4-signing-enabled', 'false', '--out', t / name, t / 'aligned.apk')
                    run(java, '-jar', signer, 'verify', '--min-sdk-version', '24', t / name)
                    break
                except subprocess.CalledProcessError:
                    if attempt == 3: raise
                    time.sleep(3)
            shutil.copy2(t / name, out / (name + '.new')); os.replace(out / (name + '.new'), out / name); made.append((out / name, len(drawings)))
    return made, rows

if __name__ == '__main__':
    made, rows = build(sys.argv[1] if len(sys.argv) > 1 else CODE.parents[1])
    print(f'{len(rows)} machines, {sum(r[1] for r in rows)} alarms')
    for p, n in made: print(f'{p} ({p.stat().st_size / 1e6:.0f} MB, {n} drawings)')
