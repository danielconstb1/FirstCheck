import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import app_export
import machine_db
import manuals_db
import procedures
import sectors
import test_alarm_tools as base


class ProceduresTests(unittest.TestCase):
    def test_schema_and_payload_are_clean(self):
        payload = procedures.export_payload()
        self.assertGreaterEqual(len(payload), 12)
        ids = [p['id'] for p in payload]
        self.assertEqual(len(ids), len(set(ids)), 'Duplicate procedure IDs found')
        for p in payload:
            self.assertTrue(p['title'])
            self.assertTrue(p['category'])
            self.assertTrue(p['summary'])
            self.assertTrue(p['steps'], f"{p['id']} has no steps")
            self.assertNotIn('pdf_rel', p)
            dumped = json.dumps(p)
            self.assertNotIn('D:\\\\Manuals', dumped)

    def test_strict_machine_controller_sector_mapping(self):
        # Fanuc CH2 MAG
        mag_ids = {p['id'] for p in procedures.for_machine('SV39021', 'MAG', 'CH2', 'fanuc_31ia')}
        self.assertEqual(mag_ids, {'fanuc-encoder-zero', 'fanuc-mag-b-axis-ref', 'fanuc-backup-cmt'})

        # Fanuc CH2 GSA portal (no MAG B-axis guide)
        gsa_ids = {p['id'] for p in procedures.for_machine('SV39020', 'GSA', 'CH2', 'fanuc_31ia')}
        self.assertEqual(gsa_ids, {'fanuc-encoder-zero', 'fanuc-backup-cmt'})

        # Bayer CH2
        bayer_ids = {p['id'] for p in procedures.for_machine('SV39040', 'BAYER', 'CH2', '')}
        self.assertEqual(bayer_ids, {'bayer-dlp-backup'})

        # GROB 840D sl CH3
        grob_ids = {p['id'] for p in procedures.for_machine('SV94516', 'GROB', 'CH3', 'siemens_840dsl')}
        self.assertIn('grob-encoder-reference', grob_ids)
        self.assertIn('grob-replace-encoder', grob_ids)
        self.assertIn('grob-analog-encoder-serial', grob_ids)
        self.assertIn('grob-commutation-offset', grob_ids)
        self.assertIn('grob-spindle-0-adjust', grob_ids)
        self.assertIn('grob-chip-in-spindle', grob_ids)
        self.assertIn('grob-tool-breakage', grob_ids)
        self.assertIn('grob-840dsl-backup', grob_ids)
        self.assertIn('grob-ncu-eboot', grob_ids)
        self.assertNotIn('fanuc-encoder-zero', grob_ids)
        self.assertNotIn('ecoclean-jumo-ph', grob_ids)
        self.assertNotIn('keyence-op130-camera', grob_ids)

        # Ecoclean CH3
        eco_ids = {p['id'] for p in procedures.for_machine('SV94543', 'Ecoclean', 'CH3', '')}
        self.assertEqual(eco_ids, {'ecoclean-jumo-ph'})

        # OP130 Marposs CH3 only (not OP100/OP140/OP150)
        op130_1 = {p['id'] for p in procedures.for_machine('SV94548', 'Marposs', 'CH3', '')}
        op130_2 = {p['id'] for p in procedures.for_machine('SV94551', 'Marposs', 'CH3', '')}
        op100 = {p['id'] for p in procedures.for_machine('SV94538', 'Marposs', 'CH3', '')}
        self.assertEqual(op130_1, {'keyence-op130-camera'})
        self.assertEqual(op130_2, {'keyence-op130-camera'})
        self.assertEqual(op100, set())

        # Unrelated PLC-only machines get none
        self.assertEqual(procedures.for_machine('SV39033', 'LEHNERT', 'CH2', ''), [])
        self.assertEqual(procedures.for_machine('SV94537', 'Zeiss', 'CH3', ''), [])

    def test_contextual_alarm_links(self):
        # GROB encoder / reference / commutation / C-i-S / tool breakage
        grob_600100 = {p['id'] for p in procedures.for_alarm('SV94516', 'GROB', 'CH3', 'siemens_840dsl', '600100', 'X1-axel matningsspärr: Motorgivaren ej refererad')}
        self.assertIn('grob-encoder-reference', grob_600100)
        self.assertIn('grob-replace-encoder', grob_600100)

        grob_602500 = {p['id'] for p in procedures.for_alarm('SV94516', 'GROB', 'CH3', 'siemens_840dsl', '602500', 'ZM1-axel matningsspärr: Motorgivaren ej refererad')}
        self.assertIn('grob-encoder-reference', grob_602500)

        grob_25000 = {p['id'] for p in procedures.for_alarm('SV94516', 'GROB', 'CH3', 'siemens_840dsl', '25000', 'Axis hardware fault of active encoder')}
        self.assertIn('grob-encoder-reference', grob_25000)
        self.assertIn('grob-analog-encoder-serial', grob_25000)

        grob_cis = {p['id'] for p in procedures.for_alarm('SV94516', 'GROB', 'CH3', 'siemens_840dsl', '701032', 'C-i-S Spindel 1 störning rundgång')}
        self.assertEqual(grob_cis, {'grob-chip-in-spindle'})

        grob_tb = {p['id'] for p in procedures.for_alarm('SV94516', 'GROB', 'CH3', 'siemens_840dsl', '510221', 'verktygsbrott')}
        self.assertEqual(grob_tb, {'grob-tool-breakage'})

        # FANUC APC / battery / reference alarms
        for code in ('700209', 'DS0300', 'DS0306', 'DS0307', 'DS0308'):
            hits = {p['id'] for p in procedures.for_alarm('SV39021', 'MAG', 'CH2', 'fanuc_31ia', code, '')}
            self.assertIn('fanuc-encoder-zero', hits, f'{code} should link fanuc-encoder-zero')

        # Bayer DLP alarm
        bayer = {p['id'] for p in procedures.for_alarm('SV39040', 'BAYER', 'CH2', '', '702638', 'DLP-störning')}
        self.assertEqual(bayer, {'bayer-dlp-backup'})

        # Ecoclean pH alarm
        eco = {p['id'] for p in procedures.for_alarm('SV94543', 'Ecoclean', 'CH3', '', '1378', 'PH-värde mätkort utlöst')}
        self.assertEqual(eco, {'ecoclean-jumo-ph'})

        # OP130 Keyence alarm
        k130 = {p['id'] for p in procedures.for_alarm('SV94548', 'Marposs', 'CH3', '', 'M L1 - Communication [53]', 'Keyence XG-X i Fel')}
        self.assertEqual(k130, {'keyence-op130-camera'})

        # Unrelated alarm has no false positives
        self.assertEqual(procedures.for_alarm('SV39021', 'MAG', 'CH2', 'fanuc_31ia', '700401', 'Hydraulic filter dirty'), [])

    def test_web_zip_exports_procedures_and_optional_pdfs(self):
        d = base.AlarmToolTests().data()
        d['machine'] = 'SV39021'
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve()
            db = root / 'm.sqlite3'
            machine_db.write_db(
                [(('SV39021', 'OP20.1', 'MAG', 'Fanuc', 4, 2, 0, 0, '', '2026-12-31T10:00:00', machine_db._pack(d)), [], [], [])],
                db,
            )
            fake_manuals = root / 'fake_manuals'
            p_sample = next(p for p in procedures.PROCEDURES if p.get('pdf_rel'))
            pdf_file = fake_manuals / Path(p_sample['pdf_rel'].replace('\\', '/'))
            pdf_file.parent.mkdir(parents=True, exist_ok=True)
            pdf_file.write_bytes(b'%PDF-1.4\n%procedure-diagram\n')

            sec = sectors.Sector('CH2', 'CH2', db, root / 'none_parts.sqlite3', '')
            z_lite = root / 'firstcheck-web-data.zip'
            z_full = root / 'firstcheck-web-full.zip'
            with mock.patch.object(sectors, 'available', return_value=[sec]), mock.patch.object(manuals_db, 'DB_PATH', root / 'no_manuals.sqlite3'):
                _, meta_lite = app_export.export_web_zip(z_lite, root=root, include_pdfs=False, manuals_path=root / 'no_manuals.sqlite3', manuals_root=fake_manuals)
                _, meta_full = app_export.export_web_zip(z_full, root=root, include_pdfs=True, manuals_path=root / 'no_manuals.sqlite3', manuals_root=fake_manuals)

            self.assertEqual(meta_lite['procedures'], len(procedures.PROCEDURES))
            self.assertEqual(meta_lite['procedure_pdfs'], 0)
            with zipfile.ZipFile(z_lite) as zf:
                names = set(zf.namelist())
                self.assertIn('data/procedures.js', names)
                self.assertFalse(any(n.endswith('.pdf') for n in names))
                raw = zf.read('data/procedures.js').decode('utf-8')
                self.assertTrue(raw.startswith('BARROS.procedures('))
                parsed = json.loads(raw[len('BARROS.procedures('):-2])
                self.assertEqual(len(parsed), len(procedures.PROCEDURES))

            self.assertEqual(meta_full['procedure_pdfs'], 1)
            with zipfile.ZipFile(z_full) as zf:
                pdf_entry = f"procedures/{p_sample['id']}.pdf"
                self.assertIn(pdf_entry, zf.namelist())
                self.assertEqual(zf.getinfo(pdf_entry).compress_type, zipfile.ZIP_STORED)

    def test_docs_guides_ui_and_zero_factory_data(self):
        docs = Path(__file__).resolve().parents[2] / 'docs'
        if not docs.is_dir():
            self.skipTest('docs/ directory not present')
        bad = [f.name for f in docs.rglob('*') if f.is_file() and f.suffix.lower() in ('.sqlite3', '.db', '.pdf', '.zip', '.apk', '.exe')]
        self.assertEqual(bad, [])
        self.assertFalse((docs / 'data').exists(), 'docs/ must not contain exported data/ directory')
        app_js = (docs / 'app.js').read_text(encoding='utf-8')
        web_store = (docs / 'web_store.js').read_text(encoding='utf-8')
        for token in ('guidesScreen', 'guideDetailScreen', 'relatedGuidesHtml', 'guidesForAlarm', 'data/procedures.js', 'BARROS.procedures'.split('.')[1]):
            self.assertIn(token, app_js)
        for token in ('procedures/', 'hasProcedurePdf', 'openProcedurePdf'):
            self.assertIn(token, web_store)


if __name__ == '__main__':
    unittest.main()
