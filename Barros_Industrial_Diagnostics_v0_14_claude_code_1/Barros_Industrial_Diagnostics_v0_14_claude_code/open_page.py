"""Opens a PDF at a page. Windows drops '#page=138' when it opens a file address itself, so the browser is started directly."""
import os, subprocess, webbrowser
from pathlib import Path

BROWSERS = ('msedge.exe', 'chrome.exe', 'firefox.exe')      # all of them understand #page=
FOLDERS = (r'Microsoft\Edge\Application', r'Google\Chrome\Application', 'Mozilla Firefox')

def browser():
    """Path of the first installed browser, or None."""
    try: import winreg
    except ImportError: return None
    for name, folder in zip(BROWSERS, FOLDERS):
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try: path = winreg.QueryValue(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths' + '\\' + name).strip('"')
            except OSError: continue
            if path and Path(path).is_file(): return path
        for base in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            path = Path(os.environ.get(base) or '.') / folder / name
            if path.is_file(): return str(path)
    return None

def open_page(pdf, page=None):
    url = Path(pdf).resolve().as_uri() + (f'#page={page}' if page else ''); exe = browser()
    if exe:
        try: subprocess.Popen([exe, url]); return
        except OSError: pass
    webbrowser.open(url)
