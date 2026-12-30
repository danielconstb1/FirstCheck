import json, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
import alarm_notes, app_export, machine_db, manuals_db, sectors
import test_alarm_tools as base

class AppExportTests(unittest.TestCase):
    def test_export(self):
        d = base.AlarmToolTests().data(); d['machine'] = 'SV1'
        with tempfile.TemporaryDirectory() as t:
            db = Path(t) / 'm.sqlite3'; machine_db.write_db([(('SV1', 'Portal 20', 'GSA', 'Fanuc', 4, 2, 0, 0, '', '2026-12-22T10:00:00', machine_db._pack(d)), [], [], [])], db)
            notes = Path(t) / 'notes.json'; alarm_notes.save('SV1', 'GSA', {'number': '2001', 'address': 'A0.1', 'message': 'x'}, 'Sensor B1 dirty', notes)
            x = app_export.export_machine('SV1', 'GSA', db, Path(t) / 'none.json', notes)
            app_export.export(Path(t) / 'out', db, Path(t) / 'none.json', notes, workers=1); index = json.loads((Path(t) / 'out/index.js').read_text(encoding='utf-8')[len('BARROS.index('):-2])
        self.assertEqual([a[:3] for a in index['alarms']], [[0, '2001', 'A0.1'], [0, '2002', x['alarms'][1]['a']]]); self.assertEqual([v['2000'] for v in index['hidden'].values() if '2000' in v], [[0]])
        self.assertIn('| Sensor B1 dirty', x['alarms'][0]['t']); self.assertEqual([a.get('w') for a in x['alarms']], [1, None])
        self.assertEqual([a['n'] for a in x['alarms']], ['2001', '2002']); self.assertIn('always false', x['hidden']['2000'])
        net = x['nets'][x['alarms'][0]['l'][0]]; self.assertEqual(net['c'][0], ['A0.1', 'SET']); self.assertIn('WHAT TO CHECK', x['alarms'][0]['t'])
        self.assertTrue(x['signals']['R328.7']['l']); self.assertIn('FIELD SIGNAL', x['signals']['R1348.0']['i']); self.assertEqual(x['signals']['R1348.0']['p'], 7)
        for n in x['nets']:      # every signal on a drawing can be opened
            self.assertTrue(set(app_export.addresses_of(n.get('e'))) <= set(x['signals']))

    def test_direction(self):
        f = app_export.io_direction
        self.assertEqual([f('1X8.0', {'direction': 'input'}), f('R1320.0', {'module': '-AQ1320', 'device': '-K1320.0'}), f('R1300.1', {'module': '-AI1300'}), f('Y8.0', {}), f('R1340.0', {'module': '-A1340', 'device': '-B1340.0'}), f('R1340.1', {'module': '-A1340', 'device': ''})], ['I', 'O', 'I', 'O', 'I', ''])

    def test_export_web_zip_and_clean_docs_shell(self):
        d = base.AlarmToolTests().data(); d['machine'] = 'SV39021'
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            db = root / 'm.sqlite3'
            drw = root / 'SV39021' / 'drawing.pdf'
            drw.parent.mkdir(parents=True)
            drw.write_bytes(b'%PDF-1.4\n%fake-drawing\n')
            machine_db.write_db(
                [(('SV39021', 'OP20.1', 'MAG', 'Fanuc', 4, 2, 0, 0, '', '2026-12-30T10:00:00', machine_db._pack(d)), [('SV39021', 'drawing', 'SV39021/drawing.pdf', '')], [], [])],
                db,
            )
            man_pdf = root / 'Manuals' / 'Fanuc' / 'B-65270EN.pdf'
            man_pdf.parent.mkdir(parents=True)
            man_pdf.write_bytes(b'%PDF-1.4\n%fake-manual\n')
            mdb = root / 'barros_manuals.sqlite3'
            manuals_db.write_db(
                [('B-65270EN', 'fanuc_31ia', 'FANUC Servo Parameter Manual', 'B-65270EN.pdf', 'Fanuc/B-65270EN.pdf', str(man_pdf), 644, '2026-12-30T00:00:00')],
                [('fanuc_31ia', 'SV0410', '410', 'SV', 'EXCESS ERROR (STOP)', 'Positional deviation.', 'Check motor.', 'B-65270EN', 155)],
                [],
                mdb,
            )
            sec = sectors.Sector('CH2', 'CH2', db, root / 'none_parts.sqlite3', '')
            z_lite = root / 'firstcheck-web-data.zip'
            z_full = root / 'firstcheck-web-full.zip'
            with mock.patch.object(sectors, 'available', return_value=[sec]), mock.patch.object(manuals_db, 'DB_PATH', mdb):
                _, meta_lite = app_export.export_web_zip(z_lite, root=root, include_pdfs=False, manuals_path=mdb)
                _, meta_full = app_export.export_web_zip(z_full, root=root, include_pdfs=True, manuals_path=mdb)
            self.assertEqual(meta_lite['machines'], 1)
            self.assertEqual(meta_lite['drawings'], 0)
            self.assertEqual(meta_lite['manuals'], 0)
            with zipfile.ZipFile(z_lite) as zf:
                names = set(zf.namelist())
                self.assertIn('manifest_data.json', names)
                self.assertIn('data/machines.js', names)
                self.assertIn('data/SV39021.js', names)
                self.assertIn('data/manuals_fanuc_31ia.js', names)
                self.assertFalse(any(n.endswith('.pdf') for n in names))
            self.assertEqual(meta_full['drawings'], 1)
            self.assertEqual(meta_full['manuals'], 1)
            with zipfile.ZipFile(z_full) as zf:
                self.assertIn('drawings/SV39021.pdf', zf.namelist())
                self.assertIn('manuals/B-65270EN.pdf', zf.namelist())
                self.assertEqual(zf.getinfo('drawings/SV39021.pdf').compress_type, zipfile.ZIP_STORED)
                self.assertEqual(zf.getinfo('manuals/B-65270EN.pdf').compress_type, zipfile.ZIP_STORED)
        # Verify the GitHub Pages shell in docs/ contains zero factory data, databases, zips or PDFs
        docs = Path(__file__).resolve().parents[2] / 'docs'
        if docs.is_dir():
            bad = [f.name for f in docs.rglob('*') if f.is_file() and f.suffix.lower() in ('.sqlite3', '.db', '.pdf', '.zip', '.apk', '.exe')]
            self.assertEqual(bad, [], f'docs/ must never contain factory data or binaries: {bad}')
            self.assertTrue((docs / 'index.html').is_file())
            self.assertTrue((docs / 'web_store.js').is_file())
            self.assertTrue((docs / 'manifest.json').is_file())
            self.assertTrue((docs / 'sw.js').is_file())

    def test_docs_onedrive_download_ui(self):
        docs = Path(__file__).resolve().parents[2] / 'docs'
        if not docs.is_dir():
            self.skipTest('docs/ directory not present')
        app_js = (docs / 'app.js').read_text(encoding='utf-8')
        style_css = (docs / 'style.css').read_text(encoding='utf-8')
        expected_url = 'https://scaniaazureservices-my.sharepoint.com/:f:/g/personal/daniel_x_barros_scania_com/IgDnHH1HBOwXRIsdpH0YnrpDAfOzxMMJ8I8MJBYqjgoRAfA?e=O43eLe'
        self.assertIn(expected_url, app_js)
        self.assertIn('class="next link-btn"', app_js)
        self.assertIn('target="_blank" rel="noopener">Download data package</a>', app_js)
        self.assertIn('Download the data package (.zip) with your Scania account and save it in Files.', app_js)
        self.assertIn('Come back here and load it.', app_js)
        # Ensure both the first-time setup screen and the sector screen card include steps + download button before loadZipBtn
        setup_block = app_js.split('function setupScreen', 1)[1].split('function triggerZipImport', 1)[0]
        sector_block = app_js.split('function sectorList', 1)[1].split('function alarmRow', 1)[0]
        for label, block in (('setupScreen', setup_block), ('sectorList', sector_block)):
            self.assertIn('DATA_STEPS', block, f'{label} missing 2-step instructions')
            self.assertIn('DATA_DOWNLOAD_BTN', block, f'{label} missing download button')
            self.assertLess(block.index('DATA_DOWNLOAD_BTN'), block.index('id="loadZipBtn"'), f'{label} download button should be above loadZipBtn')
        self.assertIn('.link-btn', style_css)

    def test_docs_pdfjs_and_clean_review_ui(self):
        root = Path(__file__).resolve().parents[2]
        docs = root / 'docs'
        if not docs.is_dir():
            self.skipTest('docs/ directory not present')
        self.assertTrue((docs / 'vendor/pdfjs/pdf.min.js').is_file())
        self.assertTrue((docs / 'vendor/pdfjs/pdf.worker.min.js').is_file())
        sw_js = (docs / 'sw.js').read_text(encoding='utf-8')
        self.assertIn('./vendor/pdfjs/pdf.min.js', sw_js)
        self.assertIn('./vendor/pdfjs/pdf.worker.min.js', sw_js)
        web_store = (docs / 'web_store.js').read_text(encoding='utf-8')
        for token in ('pdfjsLib', '<canvas id="pdfCanvas">', 'id="pdfPrev"', 'id="pdfNext"', 'id="pdfPage"', 'id="pdfZoomOut"', 'id="pdfZoomIn"', 'Open raw PDF'):
            self.assertIn(token, web_store)
        self.assertNotIn('<iframe class="pdf-frame"', web_store)
        for app_path in (docs / 'app.js', Path(__file__).resolve().parent / 'android/www/app.js'):
            js = app_path.read_text(encoding='utf-8')
            self.assertNotIn('reviewed · Session only', js)
            self.assertNotIn('id="meter"', js)
            self.assertNotIn('id="resetMarks"', js)
            self.assertNotIn('Review marks do not confirm live PLC values', js)
            block = js.split('function installChecks', 1)[1].split('function alarmText', 1)[0]
            self.assertIn('b.onclick=', block)
            self.assertNotIn('c.onclick=', block)

if __name__ == '__main__': unittest.main()
