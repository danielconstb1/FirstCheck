"""Local loopback HTTP server and Edge/Chrome app-window launcher for FirstCheck on Windows."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen
import webbrowser

import manuals_db

PREFERRED_PORTS = range(47153, 47163)
_MIME = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.png': 'image/png',
    '.svg': 'image/svg+xml',
    '.json': 'application/json; charset=utf-8',
    '.ico': 'image/x-icon',
    '.pdf': 'application/pdf',
}
_RANGE_RE = re.compile(r'^bytes=(\d*)-(\d*)$')
_CHUNK = 65536


def _safe_under(root, rel_path):
    root_resolved = Path(root).resolve()
    try:
        candidate = (root_resolved / rel_path).resolve()
        if not candidate.is_relative_to(root_resolved):
            return None
        return candidate
    except (OSError, ValueError):
        return None


def load_pdf_maps(www_dir, portable_root=None):
    """Load validated absolute drawing and manual PDF maps."""
    www_dir = Path(www_dir)
    root = Path(portable_root).resolve() if portable_root else www_dir.resolve().parents[1]
    drawings_map, manuals_map = {}, {}
    map_path = www_dir / 'pdf_map.json'
    if map_path.is_file():
        try:
            raw = json.loads(map_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raw = {}
        for machine, rel in (raw.get('drawings') or {}).items():
            resolved = _safe_under(root, str(rel).replace('\\', '/'))
            if resolved and resolved.is_file():
                drawings_map[str(machine)] = resolved
        for mid, rel in (raw.get('manuals') or {}).items():
            resolved = _safe_under(root, str(rel).replace('\\', '/'))
            if resolved and resolved.is_file():
                manuals_map[str(mid)] = resolved
    try:
        for m in manuals_db.list_manuals():
            mid = m['id']
            if mid not in manuals_map:
                pdf = manuals_db.resolve_pdf(m)
                if pdf and pdf.is_file():
                    manuals_map[mid] = pdf.resolve()
    except Exception:
        pass
    return drawings_map, manuals_map


def create_server(www_dir, portable_root=None, port=None):
    """Create a ThreadingHTTPServer bound strictly to 127.0.0.1."""
    www_path = Path(www_dir).resolve()
    root_path = Path(portable_root).resolve() if portable_root else www_path.parents[1]
    drawings_map, manuals_map = load_pdf_maps(www_path, root_path)
    assets_js = (
        'window.__FIRSTCHECK_ASSETS__='
        + json.dumps({'drawings': sorted(drawings_map), 'manuals': sorted(manuals_map)}, ensure_ascii=False)
        + ';'
    ).encode('utf-8')
    health_bytes = json.dumps({'app': 'FirstCheck', 'root': str(www_path)}).encode('utf-8')
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, format, *args):
            return

        def _write_bytes(self, status, body, content_type, cache_control='no-store'):
            try:
                self.send_response(status)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(body)))
                if cache_control:
                    self.send_header('Cache-Control', cache_control)
                self.end_headers()
                if self.command != 'HEAD' and body:
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def _serve_file(self, path, content_type, cache_control='no-store', allow_range=False):
            try:
                size = path.stat().st_size
                range_hdr = self.headers.get('Range') if allow_range else None
                start, end, status = 0, size - 1, 200
                if range_hdr:
                    m = _RANGE_RE.match(range_hdr.strip())
                    if not m:
                        self.send_response(416)
                        self.send_header('Content-Range', f'bytes */{size}')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    s_raw, e_raw = m.groups()
                    if s_raw == '' and e_raw == '':
                        self.send_response(416)
                        self.send_header('Content-Range', f'bytes */{size}')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    if s_raw == '':
                        suffix = int(e_raw)
                        if suffix <= 0:
                            self.send_response(416)
                            self.send_header('Content-Range', f'bytes */{size}')
                            self.send_header('Content-Length', '0')
                            self.end_headers()
                            return
                        start = max(0, size - suffix)
                        end = size - 1
                    else:
                        start = int(s_raw)
                        end = int(e_raw) if e_raw != '' else size - 1
                        if end >= size:
                            end = size - 1
                    if start >= size or start > end:
                        self.send_response(416)
                        self.send_header('Content-Range', f'bytes */{size}')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    status = 206
                length = max(0, end - start + 1) if size else 0
                self.send_response(status)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(length))
                if allow_range:
                    self.send_header('Accept-Ranges', 'bytes')
                if status == 206:
                    self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
                if cache_control:
                    self.send_header('Cache-Control', cache_control)
                self.end_headers()
                if self.command == 'HEAD' or length == 0:
                    return
                with open(path, 'rb') as f:
                    if start:
                        f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(_CHUNK, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def _handle(self):
            req_path = urlsplit(self.path).path
            if req_path == '/':
                index_file = www_path / 'index.html'
                if index_file.is_file():
                    self._serve_file(index_file, _MIME['.html'], cache_control='no-store')
                else:
                    self._write_bytes(404, b'Not found', 'text/plain; charset=utf-8')
                return
            if req_path == '/api/health':
                self._write_bytes(200, health_bytes, _MIME['.json'], cache_control='no-store')
                return
            if req_path == '/api/ping':
                with lock:
                    self.server.last_ping = time.monotonic()
                    self.server.ever_pinged = True
                self._write_bytes(204, b'', 'text/plain', cache_control='no-store')
                return
            if req_path == '/desktop_assets.js':
                self._write_bytes(200, assets_js, _MIME['.js'], cache_control='no-store')
                return
            if req_path.startswith('/drawings/') and req_path.endswith('.pdf'):
                name = unquote(req_path[len('/drawings/'):-4])
                pdf = drawings_map.get(name)
                if pdf and pdf.is_file():
                    self._serve_file(pdf, _MIME['.pdf'], cache_control='private, max-age=300', allow_range=True)
                else:
                    self._write_bytes(404, b'Not found', 'text/plain; charset=utf-8')
                return
            if req_path.startswith('/manuals/') and req_path.endswith('.pdf'):
                mid = unquote(req_path[len('/manuals/'):-4])
                pdf = manuals_map.get(mid)
                if pdf and pdf.is_file():
                    self._serve_file(pdf, _MIME['.pdf'], cache_control='private, max-age=300', allow_range=True)
                else:
                    self._write_bytes(404, b'Not found', 'text/plain; charset=utf-8')
                return
            rel = unquote(req_path.lstrip('/'))
            target = _safe_under(www_path, rel)
            if target and target.is_file():
                ctype = _MIME.get(target.suffix.lower(), 'application/octet-stream')
                self._serve_file(target, ctype, cache_control='no-store')
            else:
                self._write_bytes(404, b'Not found', 'text/plain; charset=utf-8')

        def do_GET(self):
            self._handle()

        def do_HEAD(self):
            self._handle()

    class DesktopServer(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    if port is not None:
        server = DesktopServer(('127.0.0.1', port), Handler)
    else:
        server = None
        for candidate in PREFERRED_PORTS:
            try:
                server = DesktopServer(('127.0.0.1', candidate), Handler)
                break
            except OSError:
                continue
        if server is None:
            server = DesktopServer(('127.0.0.1', 0), Handler)

    server.last_ping = time.monotonic()
    server.ever_pinged = False
    server._ping_lock = lock
    server.drawings_map = drawings_map
    server.manuals_map = manuals_map
    return server


def find_browser():
    """Locate Microsoft Edge or Google Chrome executable on Windows."""
    local_app = os.environ.get('LOCALAPPDATA', '')
    candidates = [
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
        os.path.join(local_app, r'Microsoft\Edge\Application\msedge.exe') if local_app else '',
        shutil.which('msedge') or '',
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        os.path.join(local_app, r'Google\Chrome\Application\chrome.exe') if local_app else '',
        shutil.which('chrome') or '',
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return Path(path)
    return None


def existing_instance_url(www_dir):
    """Return URL of an already running FirstCheck server for the same www_dir, else None."""
    target_root = str(Path(www_dir).resolve())
    for port in PREFERRED_PORTS:
        url = f'http://127.0.0.1:{port}/api/health'
        try:
            with urlopen(url, timeout=0.25) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                if data.get('app') == 'FirstCheck' and data.get('root') == target_root:
                    return f'http://127.0.0.1:{port}/'
        except Exception:
            continue
    return None


def _default_profile_dir():
    user_data = os.environ.get('BARROS_USER_DATA')
    if user_data:
        return Path(user_data) / 'web_profile'
    local_app = os.environ.get('LOCALAPPDATA', '')
    if local_app:
        return Path(local_app) / 'Barros_Industrial_Diagnostics' / 'my_data' / 'web_profile'
    return Path.home() / '.firstcheck_web_profile'


def launch_browser(url, profile_dir=None):
    """Open URL in an app-mode Edge/Chrome window, or default browser as fallback."""
    browser = find_browser()
    if browser:
        profile = Path(profile_dir) if profile_dir else _default_profile_dir()
        profile.mkdir(parents=True, exist_ok=True)
        return subprocess.Popen([
            str(browser),
            f'--app={url}',
            f'--user-data-dir={profile}',
            '--window-size=1280,860',
            '--no-first-run',
            '--no-default-browser-check',
        ])
    webbrowser.open(url)
    return None


def run(www_dir=None, portable_root=None):
    """Start the local server, open the app window, and wait until closed."""
    www_path = Path(www_dir) if www_dir else Path(__file__).resolve().with_name('www')
    root_path = Path(portable_root) if portable_root else Path(__file__).resolve().parents[1]
    reused = existing_instance_url(www_path)
    if reused:
        launch_browser(reused)
        return 0

    server = create_server(www_path, root_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f'http://127.0.0.1:{server.server_port}/'
    proc = launch_browser(url)
    try:
        if proc is not None:
            while proc.poll() is None:
                time.sleep(0.5)
            deadline = time.monotonic() + 5.0
            while not server.ever_pinged and time.monotonic() < deadline:
                time.sleep(0.25)
            while server.ever_pinged:
                with server._ping_lock:
                    age = time.monotonic() - server.last_ping
                if age >= 12.0:
                    break
                time.sleep(0.5)
        else:
            deadline = time.monotonic() + 30.0
            while not server.ever_pinged and time.monotonic() < deadline:
                time.sleep(0.5)
            while server.ever_pinged:
                with server._ping_lock:
                    age = time.monotonic() - server.last_ping
                if age >= 60.0:
                    break
                time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(run())
