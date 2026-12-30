"""Tests for the Windows local HTTP desktop web host and portable web bundle."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import desktop_web
import machine_db
import make_portable


class DesktopServerTests(unittest.TestCase):
    def test_server_endpoints_ranges_and_traversal_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            www = root / 'app' / 'www'
            www.mkdir(parents=True)
            (www / 'index.html').write_text('<!DOCTYPE html><title>FirstCheck</title>', encoding='utf-8')
            (www / 'app.js').write_text('console.log("ok");', encoding='utf-8')
            (root / 'SV1').mkdir()
            (root / 'SV1' / 'drawing.pdf').write_bytes(b'%PDF-1.7 sample drawing content')
            (root / 'Manuals').mkdir()
            (root / 'Manuals' / 'LIS1sl.pdf').write_bytes(b'%PDF-1.7 sample manual content')
            (root / 'secret.txt').write_text('top-secret', encoding='utf-8')
            (www / 'pdf_map.json').write_text(json.dumps({
                'drawings': {'SV1': 'SV1/drawing.pdf', 'BAD': '../secret.txt'},
                'manuals': {'LIS1sl': 'Manuals/LIS1sl.pdf'},
            }), encoding='utf-8')

            with patch('desktop_web.manuals_db.list_manuals', return_value=[]):
                server = desktop_web.create_server(www, portable_root=root, port=0)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def req(method, path, headers=None):
                    conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                    conn.request(method, path, headers=headers or {})
                    resp = conn.getresponse()
                    body = resp.read()
                    hdrs = dict(resp.getheaders())
                    conn.close()
                    return resp.status, hdrs, body

                st, hdrs, body = req('GET', '/')
                self.assertEqual(st, 200)
                self.assertIn(b'FirstCheck', body)
                self.assertEqual(hdrs.get('Cache-Control'), 'no-store')

                st, _, body = req('GET', '/api/health')
                self.assertEqual(st, 200)
                health = json.loads(body.decode('utf-8'))
                self.assertEqual(health['app'], 'FirstCheck')
                self.assertEqual(health['root'], str(www.resolve()))

                self.assertFalse(server.ever_pinged)
                st, _, _ = req('GET', '/api/ping')
                self.assertEqual(st, 204)
                self.assertTrue(server.ever_pinged)

                st, _, body = req('GET', '/desktop_assets.js')
                self.assertEqual(st, 200)
                text = body.decode('utf-8')
                self.assertTrue(text.startswith('window.__FIRSTCHECK_ASSETS__='))
                assets = json.loads(text[len('window.__FIRSTCHECK_ASSETS__='):-1])
                self.assertEqual(assets['drawings'], ['SV1'])
                self.assertEqual(assets['manuals'], ['LIS1sl'])

                st, hdrs, body = req('GET', '/drawings/SV1.pdf')
                self.assertEqual(st, 200)
                self.assertTrue(body.startswith(b'%PDF-1.7'))
                self.assertEqual(hdrs.get('Accept-Ranges'), 'bytes')

                st, hdrs, body = req('GET', '/drawings/SV1.pdf', {'Range': 'bytes=0-3'})
                self.assertEqual(st, 206)
                self.assertEqual(body, b'%PDF')
                self.assertEqual(hdrs.get('Content-Range'), f'bytes 0-3/{len(b"%PDF-1.7 sample drawing content")}')

                st, _, body = req('GET', '/manuals/LIS1sl.pdf')
                self.assertEqual(st, 200)
                self.assertTrue(body.startswith(b'%PDF-1.7'))

                self.assertEqual(req('GET', '/drawings/NOPE.pdf')[0], 404)
                self.assertEqual(req('GET', '/drawings/BAD.pdf')[0], 404)
                self.assertEqual(req('GET', '/../../secret.txt')[0], 404)
                self.assertEqual(req('GET', '/%2e%2e/secret.txt')[0], 404)
            finally:
                server.shutdown()
                server.server_close()

    def test_make_portable_bundles_web_ui(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            code = root / 'FirstCheck_0.15' / 'source'
            docs = root / 'docs'
            py = root / 'py'
            for d in (code / 'vendor', code / 'data', docs / 'vendor' / 'pdfjs', py / 'DLLs', py / 'Lib', py / 'tcl'):
                d.mkdir(parents=True)
            for rel in (
                'diagnostics.py', 'desktop_web.py', 'desktop_bridge.js', 'vendor/v.py',
            ):
                (code / rel).write_text('ok', encoding='utf-8')
            for rel in (
                'app.js', 'style.css', 'look.js', 'ladder.js', 'icon-192.png',
                'vendor/pdfjs/pdf.min.js', 'vendor/pdfjs/pdf.worker.min.js',
            ):
                (docs / rel).write_text('web', encoding='utf-8')
            for rel in ('pythonw.exe', 'python3.dll', 'DLLs/a', 'Lib/os.py', 'tcl/a'):
                (py / rel).write_text('py', encoding='utf-8')
            (root / 'SV1' / 'Schematic').mkdir(parents=True)
            (root / 'SV1' / 'Schematic' / 'd.pdf').write_bytes(b'%PDF-1.7')
            db = root / 'm.sqlite3'
            machine_db.write_db([
                (('SV1', 'OP1', 'MAG', 'FANUC', 0, 0, 0, 0, '', '2026-12-30T10:00:00',
                  machine_db._pack({'machine': 'SV1', 'kind': 'MAG', 'alarms': [], 'refs': [], 'files': [], 'symbols': {}, 'warnings': []})),
                 [('SV1', 'drawing', 'SV1/Schematic/d.pdf', '')], [], []),
            ], db)
            (db.with_name('fanuc_parameters.json')).write_text('[]', encoding='ascii')

            def fake_export(out, db_path, **kwargs):
                Path(out).mkdir(parents=True, exist_ok=True)
                (Path(out) / 'SV1.js').write_text('BARROS.data({});', encoding='utf-8')
                return [('SV1', 0, 0, 0, 0, 16, 'SV1/Schematic/d.pdf', [], {})], [{'id': 'SV1', 'sector': 'CH2'}], '2026-12-30'

            with patch('app_export.export', side_effect=fake_export):
                target, missing = make_portable.build(root, code, py, db, include_web=True)

            self.assertEqual(missing, [])
            www = target / 'app' / 'www'
            for rel in (
                'index.html', 'desktop_bridge.js', 'app.js', 'style.css', 'look.js', 'ladder.js',
                'vendor/pdfjs/pdf.min.js', 'vendor/pdfjs/pdf.worker.min.js',
                'pdf_map.json', 'data/machines.js', 'data/parameters.js', 'data/SV1.js',
            ):
                self.assertTrue((www / rel).is_file(), f'Missing {rel}')
            html = (www / 'index.html').read_text(encoding='utf-8')
            self.assertIn('desktop_bridge.js', html)
            self.assertNotIn('web_store.js', html)
            self.assertNotIn('serviceWorker', html)
            pdf_map = json.loads((www / 'pdf_map.json').read_text(encoding='utf-8'))
            self.assertEqual(pdf_map['drawings'], {'SV1': 'SV1/Schematic/d.pdf'})


if __name__ == '__main__':
    unittest.main()
