"""Builds one .exe with the program, Python, the machine databases and the electrical drawings inside.

    python make_exe.py [root folder]      -> <root>\\FirstCheck.exe
Refreshes the portable folder first, then packs it. Uses only the C# compiler that comes with Windows; nothing is downloaded.
"""
import argparse, os, struct, subprocess, sys, tempfile, time, zipfile, zlib
from pathlib import Path
import make_portable, product

NAME = 'FirstCheck.exe'
HERE = Path(__file__).resolve().parent
CSC = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
WHITE, BLUE, NAVY = (255, 255, 255), (127, 182, 230), (20, 40, 60)
# the same drawing as the icon of the Android app: a ladder contact and a coil
LINES = [((27, 34), (27, 74)), ((81, 34), (81, 74)), ((27, 54), (40, 54)), ((50, 54), (58, 54)), ((76, 54), (81, 54)), ((40, 44), (40, 64)), ((50, 44), (50, 64))]
CURVES = [((64, 43), (56, 49), (56, 59), (64, 65)), ((70, 43), (78, 49), (78, 59), (70, 65))]

def _curve(p, steps=10):
    at = lambda t: tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t * t * c + t ** 3 * d for a, b, c, d in zip(*p))
    pts = [at(i / steps) for i in range(steps + 1)]; return list(zip(pts, pts[1:]))

def _distance(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]; t = max(0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)))
    return ((x - a[0] - t * dx) ** 2 + (y - a[1] - t * dy) ** 2) ** .5

def png(size):
    """The icon as a PNG picture. The mark is enlarged to fill the square."""
    marks = [(LINES, WHITE), ([s for c in CURVES for s in _curve(c)], BLUE)]; rows = b''; unit = 68 / size
    for j in range(size):
        rows += b'\0'
        for i in range(size):
            x, y = 20 + (i + .5) * unit, 20 + (j + .5) * unit; color = NAVY
            for segments, c in marks:
                k = max(0, min(1, (2.4 - min(_distance(x, y, a, b) for a, b in segments)) / unit + .5)); color = tuple(round(o + (n - o) * k) for o, n in zip(color, c))
            rows += bytes(color) + b'\xff'
    part = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return b'\x89PNG\r\n\x1a\n' + part(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)) + part(b'IDAT', zlib.compress(rows)) + part(b'IEND', b'')

def icon(sizes=(16, 32, 48, 128)):
    pictures = [png(s) for s in sizes]; at = 6 + 16 * len(sizes); out = struct.pack('<HHH', 0, 1, len(sizes))
    for s, p in zip(sizes, pictures): out += struct.pack('<BBBBHHII', s, s, 0, 0, 1, 32, len(p), at); at += len(p)
    return out + b''.join(pictures)

def build(folder, target, name=None, csc=CSC):
    """folder: a folder of make_portable.py. The old exe is replaced only when the new one is complete."""
    folder, target = Path(folder), Path(target); name = name or time.strftime('%Y%m%d_%H%M%S')
    if not (folder / make_portable.MARK).exists(): raise SystemExit(f'{folder} is not a portable folder.')
    tmp = target.with_suffix('.tmp')
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); (t / 'a.ico').write_bytes(icon())
        (t / 'a.cs').write_text((HERE / 'exe_launcher.cs').read_text(encoding='utf-8').replace('@BUILD@', name).replace('@NAME@', product.NAME).replace('@VERSION@', product.VERSION), encoding='utf-8-sig')
        r = subprocess.run([str(csc), '/nologo', '/target:winexe', '/platform:x64', '/optimize', f'/win32icon:{t / "a.ico"}', f'/out:{t / "a.exe"}', '/r:System.IO.Compression.dll', '/r:System.IO.Compression.FileSystem.dll', str(t / 'a.cs')], capture_output=True, text=True, errors='replace')
        if r.returncode: raise SystemExit('The launcher was not compiled:\n' + r.stdout)
        tmp.write_bytes((t / 'a.exe').read_bytes())
    files = [f for f in sorted(folder.rglob('*')) if f.is_file()]; mark = folder / make_portable.MARK
    with zipfile.ZipFile(tmp, 'a', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in [f for f in files if f != mark] + [mark]: z.write(f, f.relative_to(folder).as_posix())
    make_portable.move(tmp, target); return target

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Build single-file FirstCheck.exe.')
    ap.add_argument('root', nargs='?', type=Path, default=HERE.parents[1])
    ap.add_argument('--include-manuals', action='store_true', help='Include manufacturer manual PDFs inside the portable copy and exe')
    args = ap.parse_args()
    root = args.root; folder, missing = make_portable.build(root, include_manuals=args.include_manuals)
    target = build(folder, root / NAME)
    print(f'Ready: {target} ({target.stat().st_size / 1e6:.0f} MB)' + (' | files not found: ' + ', '.join(missing) if missing else ''))
