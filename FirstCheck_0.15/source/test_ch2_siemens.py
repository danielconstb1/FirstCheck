"""Readers of the Siemens machines of CH2 (Lehnert, Viverk, Bayer), with invented data. No machine data in this file."""
import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import app_export, diagnostics as d, eplan_drawing as e, hmi_texts, ladder_view, machine_db, parts_db, s7_alarms, s7_import, sectors
from summary_view import concise, signal_info
from system_bits import load_project_constants
from test_siemens import FakeProject, ins, numbered

class Reader:
    """Pages with text that is already in the A4 frame."""
    def __init__(self, *pages): self.pages = [{'/Rotate': 90}] * len(pages); self._barros_eplan = {i: sorted(p) for i, p in enumerate(pages)}

def io_page(title, extra=(), letter='E'):
    foot = [(440, 540, title), (768, 541, 'ST1'), (790, 556, '77')]
    return [(60 + 85 * b, 300, f'{letter}4.{b}') for b in range(4)] + foot + list(extra)

class HmiTests(unittest.TestCase):
    def test_bits_of_a_trigger_word(self):
        """The first eight bits of the message tag are the second byte of the word."""
        self.assertEqual([hmi_texts.bit_address(5, 0, b) for b in (0, 7, 8, 15, 16, 31)], ['DB5.DBX1.0', 'DB5.DBX1.7', 'DB5.DBX0.0', 'DB5.DBX0.7', 'DB5.DBX3.0', 'DB5.DBX2.7'])

    def test_language(self):
        self.assertEqual(hmi_texts.language(['Säkring utlöst', 'Dörr ej låst', 'Låg nivå', 'Nödstopp på'] * 2), 'SWE'); self.assertEqual(hmi_texts.language(['F1 F2', 'Text 1']), '')

class AlarmTests(unittest.TestCase):
    def setUp(self): self.addCleanup(load_project_constants, None)

    def test_number_and_text_of_the_panel(self):
        found = [{'number': '7', 'address': 'DB2.DBX4.0', 'texts': {'SWE': 'Dörr öppen <tag Drive.Code>', 'ENG': '<tag Drive.Code>'}}, {'number': '9', 'address': 'DB2.DBX4.1', 'texts': {'SWE': 'Larm 9'}}]
        with patch('hmi_texts.read', return_value=(found, 3)): reader, analog = s7_alarms.from_hmi('x.hmi')
        x = s7_import.program_data('SV00001', FakeProject(), {}, reader); row, = x['alarms']      # number 9 has no text and nothing uses it
        self.assertEqual((analog, row['number'], row['message'], 'translations' in row), (3, '7', 'Dörr öppen <value on the panel>', False)); self.assertTrue(x['symbols']['DB2.DBX4.0'].startswith('DB2.X_004_0'))

    def test_bayer_text_is_the_title_of_the_network(self):
        p = FakeProject(); f = p.blocks['FC1']; f.network_titles = ['M701840 Fuse']; f.network_notes = ['Stop at once']
        with patch.object(s7_alarms, 'BAYER_DB', 2): x = s7_import.program_data('SV00001', p, {}, s7_alarms.from_titles)
        row, = x['alarms']; self.assertEqual((row['number'], row['message']), (str(700000 + 32), 'Fuse')); x['alarms'].append({**row, 'address': 'DB2.DBX9.0'})
        self.assertEqual(s7_alarms.add_names(x), 1); self.assertEqual(row['message'], 'Fuse [NOT Door closed]')
        text = concise(x, row, d.matching_transfers, d.transfers); self.assertIn('Reaction written in the program: Stop at once', text); self.assertNotIn('The machine shows only', text)

    def test_protected_block_shows_what_the_program_gives_to_it(self):
        ref = lambda a, c, k='write': {'address': a, 'kind': k, 'file': 'FC1', 'line': 3, 'net': 'Network 1', 'block': 'FC1', 'instruction': 'WRT ' + a, 'condition': c, 'dependencies': [c], 'partial': False, 'source': ''}
        p = SimpleNamespace(blocks={'FC8': SimpleNamespace(protected=True)}); refs = [ref('FC8/1#i_sensor', 'I2.0'), ref('DB2.DBX4.0', 'FC8/1#o_fault')]
        out, = s7_alarms.protected_results(p, refs); self.assertEqual((out['address'], out['dependencies'], out['given'], out['partial']), ('FC8/1#o_fault', ['FC8/1#i_sensor'], [['i_sensor', 'I2.0']], True))
        text = signal_info({'symbols': {}, 'refs': [out], 'origin': 'Siemens'}, 'FC8/1#o_fault'); self.assertIn('protected', text); self.assertIn('i_sensor = I2.0', text)
        rec = {'file': 'FC1', 'net': 'Network 1', 'start_line': 3, 'block': 'FC1', 'commands': [{'line': 3, 'text': '', 'address': 'FC8/1#i_sensor'}], 'graph': {'expr': ('contact', 'I2.0', False), 'coils': [{'address': 'FC8/1#i_sensor', 'op': 'WRT', 'line': 3, 'extra': None}]}}
        x = {'machine': 'SV1', 'symbols': {}, 'refs': refs + [out], 'network_records': [rec], 'origin': 'Siemens'}; item, = ladder_view.candidates(x, {'address': 'FC8/1#o_fault'}, d.matching_transfers, d.transfers)      # the inputs are drawn, one can go on from there
        self.assertIn('Result of FC8: protected', item['where']); self.assertEqual(ladder_view.addresses_of(item['graph']['expr']), ['I2.0'])
        p.blocks['FC8'].protected = False; self.assertEqual(s7_alarms.protected_results(p, refs), [])

    def test_machine_without_nc(self):
        x = {'symbols': {}, 'refs': [], 'origin': 'Siemens'}; self.assertIn('SINUMERIK', signal_info(x, 'DB31.DBX60.0')); self.assertNotIn('SINUMERIK', signal_info({**x, 'no_nc': True}, 'DB31.DBX60.0'))

class DrawingTests(unittest.TestCase):
    def test_channel_text_device_and_reserve(self):
        page = io_page('Ingångar E4.0-E4.3', [(62, 200, '-B4.0'), (147, 200, '-K4.1'), (232, 194, '-BE'), (232, 200, '4.2'), (55, 450, 'Door'), (55, 460, 'closed'), (140, 450, 'Reserv'), (225, 450, '3RH11 31-1BB40')])
        x = e.read_io(Reader(page), 'd.pdf'); self.assertEqual({a: (r['text'], r['device'], r['reserve'], r['sheet'], r['pdf_page']) for a, r in x.items()},
            {'I4.0': ('Door closed', '+ST1-B4.0', False, '77', 1), 'I4.1': ('Reserv', '', True, '77', 1), 'I4.2': ('', '+ST1-BE4.2', False, '77', 1), 'I4.3': ('', '', False, '77', 1)})      # an order code is no text, a relay is no input
        e.complete(x, Reader(page), {'I4.2': ('i_Gate', 'Gate shut', 'BOOL')}, {'I4.2', 'I9.0'}, 'd.pdf'); self.assertEqual((x['I4.2']['text'], x['I4.2']['text_from'], x['I4.3']['text'], 'I9.0' in x), ('Gate shut', 'program', '', False))

    def test_channels_of_a_drawing_without_text(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / 'sheets.csv'; f.write_text('PDF page;sheet;title (SV00001)\n48;0104;D4 Input 1.0-1.7\n49;0105;Layout box\n', 'utf-8-sig'); digits, sheets = e.read_sheets(f)
        x = e.sheet_io(sheets, {'I1.0': ('=F07', 'Fuse F07', 'BOOL')}, 'd.pdf'); r = x['I1.0']
        self.assertEqual((digits, len(x), r['text'], r['device'], r['module'], r['sheet'], r['pdf_page'], x['I1.1']['reserve']), ({'00001'}, 8, 'Fuse F07', 'F07', 'D4', '0104', 48, True))

    def test_parts_list(self):
        head = [(12, 26, 'stycklista')]; line = lambda v, *c: [(u, v, t) for u, t in zip((16, 133, 183, 406, 559, 679), c) if t]
        page = head + line(70, '=1+ST1-B4.0', '1', 'Sensor M18', 'BES 516', 'BALLUFF', 'BAL.BES 516') + line(80, '=1+ST1-K1', '2', 'Relä 4kW', '3RT10', '', 'X.99')
        rows, printed = e.read_parts(Reader(io_page('Ingångar E4.0-E4.3', [(62, 200, '-B4.0')]), page)); self.assertEqual((printed, len(rows)), (2, 2))
        self.assertEqual([(r['tag'], r['type'], r['article'], r['pdf_page']) for r in rows], [('=1+ST1-B4.0', 'BES 516', '', 1), ('=1+ST1-K1', '3RT10', 'X.99', None)])

    def test_groups(self):
        self.assertEqual([parts_db.eplan_group(n) for n in ('ind. närhetsbrytare M18x1', 'Ledningsskyddsbrytare 4A', 'Sicherheitsschalter', 'Leuchtdrucktaster weiss', 'Simodrive 611 basledning', 'SIMODRIVE 611U', '')],
                         ['Sensors and position switches', 'Relays, contactors and fuses', 'Sensors and position switches', 'Buttons and lamps', 'Cables and connectors', 'Motors and drives', 'Other'])

class BuildTests(unittest.TestCase):
    def test_every_kind_goes_to_its_reader(self):
        with patch('s7_import.build_machine', return_value='S7'), patch('machine_db.build_machine', return_value='FANUC'):
            self.assertEqual([machine_db._job(('SV1', k, '', ''))[0] for k in ('MAG', 'GSA', 'LEHNERT', 'VIVERK', 'BAYER')], ['FANUC', 'FANUC', 'S7', 'S7', 'S7'])

    def test_app_has_the_files_of_each_sector(self):
        row = lambda m: [((m, 'OP1', 'BAYER', 'Siemens', 0, 0, 0, 0, '', '2026-12-23T10:00:00', machine_db._pack(s7_import.program_data(m, FakeProject(), {}))), [], [], [])]; self.addCleanup(load_project_constants, None)
        with tempfile.TemporaryDirectory() as t:
            two = [sectors.Sector(n, n + ' machines', Path(t) / f'{n}.sqlite3', Path(t) / f'{n}_parts.sqlite3', '') for n in ('CH2', 'CH3')]
            for s, m in zip(two, ('SV1', 'SV2')): machine_db.write_db(row(m), s.db)
            none = Path(t) / 'none.json'; run = app_export.export
            with patch('sectors.available', return_value=two), patch('app_export.export', lambda out, db, sector: run(out, db, none, none, 1, sector)): self.assertEqual(len(app_export.export_all(Path(t) / 'out', manuals_path=none)), 2)
            names = {p.name for p in (Path(t) / 'out').iterdir()}; text = (Path(t) / 'out/machines.js').read_text('utf-8')
        self.assertEqual(names, {'machines.js', 'index_CH2.js', 'index_CH3.js', 'parts_CH2.js', 'parts_CH3.js', 'procedures.js', 'SV1.js', 'SV2.js'}); self.assertIn('"sector": "CH3"', text); self.assertIn('"title": "CH2 machines"', text)

if __name__ == '__main__': unittest.main()