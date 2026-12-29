"""Always-false alarms, check list, signal information and PDF."""
import io, unittest
import test_ladder_view as base
from check_list import field_checks, check_lines
from diagnostics import matching_transfers, transfers
from ladder_view import candidates, draw_ladder
from pdf_export import alarm_pdf
from schematic_import import load_pypdf
from summary_view import alarm_name, concise, exact_match, signal_info
from system_bits import StatusIndex, HIDDEN, VISIBLE_STATUSES

BODY = """N1: RD R24.0
AND Z91.0
SET A0.0
N2: RD R328.7
AND R1348.1
SET A0.1
N3: RD R1348.0
AND R30.0
WRT R328.7
N4: RD Z91.0
SET R328.7
N5: RD R24.0
OR Z91.0
SET A0.2"""

class AlarmToolTests(unittest.TestCase):
    def data(self):
        d = base.LadderTests().compile(BODY)
        d['schematic'] = {'R1348.0': {'text': 'GRIPPER OPEN', 'device': '-B1348.0', 'pdf_page': 7}, 'R1348.1': {'text': 'GRIPPER CLOSED', 'device': '-B1348.1', 'pdf_page': 8},
                          'R30.0': {'text': 'RESERV', 'reserve': True}}
        d['alarms'] = [{'address': f'A0.{i}', 'number': f'200{i}', 'message': f'200{i} FAULT', 'file': '', 'line': 0} for i in range(4)]
        d['alarms'][3]['address'] = 'A5.3'
        return d

    def test_always_false_is_hidden(self):
        d = self.data(); c = StatusIndex(d, matching_transfers, transfers); s = [c.status(a) for a in d['alarms']]
        self.assertEqual(s, ['Disabled by logic', 'Direct', 'Direct', s[3]]); self.assertIn(s[3], ('Not referenced', 'Unused'))
        self.assertIn('always false', HIDDEN[s[0]]); self.assertFalse(set(HIDDEN) & set(VISIBLE_STATUSES)); self.assertNotIn('All statuses', VISIBLE_STATUSES)
        self.assertTrue(exact_match(d, d['alarms'][0], ' 2000 ')); self.assertTrue(exact_match(d, d['alarms'][0], 'a0.0'))
        self.assertFalse(exact_match(d, d['alarms'][0], '200')); self.assertFalse(exact_match(d, d['alarms'][0], ''))

    def test_check_list(self):
        d = self.data(); r = list(transfers(d)); found = field_checks(d, d['alarms'][1], matching_transfers, r)
        self.assertEqual([(f['address'], f['via']) for f in found], [('R1348.1', []), ('R1348.0', ['R328.7'])])     # nearest first, reserve left out
        s = concise(d, d['alarms'][1], matching_transfers, transfers)
        self.assertLess(s.index('WHAT TO CHECK'), s.index('ACTIVATION')); self.assertIn('-B1348.0  GRIPPER OPEN | R1348.0 | PDF page 7 | via R328.7', s)
        d['schematic'] = {'R9.9': {}}; self.assertIn('No device', check_lines(d, d['alarms'][1], matching_transfers, r)[1])

    def test_device_named_in_the_alarm_text(self):
        d = self.data(); d['schematic']['R200.7'] = {'device': '-1BE', 'text': 'DOOR', 'drawing_address': '1X200.7'}
        d['alarms'][1]['message'] = 'Door not closed +MA-1BE200.7'
        first = field_checks(d, d['alarms'][1], matching_transfers, list(transfers(d)))[0]; self.assertEqual((first['address'], first['named']), ('R200.7', True))

    def test_indexed_clear_with_extended_system_bits(self):
        move = 'N9: RD Z91.1\nRD.STK Z91.0\nRD.STK Z91.1\nSUB 35\n1\nR590\nA0\nR196\nR592'
        for clear, state in (('N8: RD Z91.1\nSUB 40\n1\n0\nR196\n', 'Disabled by logic'), ('N8: RD R1.0\nWRT R196.0\n', 'Direct')):
            d = base.LadderTests().compile(clear + move + '\nN10: RD R24.0\nAND Z91.0\nSET A0.0')
            d['alarms'] = [{'address': 'A0.0', 'number': '2000', 'message': 'x', 'file': '', 'line': 0}]
            self.assertEqual(StatusIndex(d, matching_transfers, transfers).status(d['alarms'][0]), state)

    def test_alarm_name_is_the_title(self):
        d = self.data(); a = d['alarms'][1]; a['message'] = '2001 NO. 2001@0A0A@ FAULT GANTRY /  GRIPPER'
        self.assertEqual(alarm_name(a), '2001 FAULT GANTRY / GRIPPER'); self.assertEqual(alarm_name({'number': '2384', 'message': '2384 NO. 2384@0A0A@'}), '2384 [no text]')
        c = base.FakeCanvas(); draw_ladder(c, candidates(d, a, matching_transfers, transfers), d['symbols'])
        self.assertEqual(c.calls[[k.get('text') for _, _, k in c.calls].index('2001 FAULT GANTRY / GRIPPER')][2]['font'][1], 14)
        self.assertTrue(candidates(d, {'address': 'R328.7'}, matching_transfers, transfers)[0]['title'].startswith('R328.7'))

    def test_signal_info(self):
        d = self.data(); self.assertIn('-B1348.1', signal_info(d, 'R1348.1')); self.assertIn('CNC', signal_info(d, 'F1.0')); self.assertIn('ALWAYS OFF', signal_info(d, 'Z91.0'))

    def test_pdf(self):
        d = self.data(); a = d['alarms'][1]; items = candidates(d, a, matching_transfers, transfers)
        text = concise(d, a, matching_transfers, transfers) + '\nÅÄÖ (x) \\ ≈ ✎ ' + 'long ' * 80
        reader = load_pypdf().PdfReader(io.BytesIO(alarm_pdf('M | 2001', text, items, d['symbols'])))
        self.assertGreaterEqual(len(reader.pages), 2); t = '\n'.join(p.extract_text() for p in reader.pages)
        for word in ('WHAT TO CHECK', 'ÅÄÖ (x) \\ ~ *', 'R328.7', 'A0.1', 'GRIPPER CLOSED', 'page 2 of'): self.assertIn(word, t)

if __name__ == '__main__': unittest.main()
