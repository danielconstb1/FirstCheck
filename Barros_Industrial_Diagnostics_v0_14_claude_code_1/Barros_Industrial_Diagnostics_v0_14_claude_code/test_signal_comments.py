import unittest
from ladder_view import candidates, draw_ladder, wrap_comment, COMMENT_LINES
from diagnostics import matching_transfers, transfers
from signal_comments import Comments, share_comments
import test_ladder_view as base

class CommentTests(unittest.TestCase):
    def data(self):
        d = base.LadderTests().compile("""N1: RD R1348.1
AND.NOT R1348.0
SUB 24
208
500
WRT R328.7
N2: RD R24.0
AND R328.7
AND R1348.1
SET A16.5
SET R35.7
N3: RD X0.0
SET R24.0
N4: RD X0.1
SET R24.0""")
        d['schematic'] = {'R1348.1': {'text': 'GRIPARE STÄNGD', 'device': '-B1348.1'}}
        d['alarms'] = [{'address': 'A16.5', 'number': '2134', 'message': 'FAULT GANTRY', 'file': '', 'line': 0}]
        return d

    def test_sources(self):
        c = Comments(self.data())
        self.assertEqual(c.get('R1348.1'), 'GRIPARE STÄNGD -B1348.1')
        self.assertEqual(c.get('A16.5'), '2134 FAULT GANTRY')
        d = self.data(); d['alarms'][0]['message'] = '2134 NO. 2134@0A0A@FAULT'
        self.assertEqual(Comments(d).get('A16.5'), '2134 FAULT')
        self.assertEqual(c.get('R328.7'), '= delay 500 ms: GRIPARE STÄNGD -B1348.1 AND NOT R1348.0')
        self.assertEqual(c.get('R24.0'), 'internal relay, see N3, N4')
        self.assertEqual(c.get('X0.0'), '')

    def test_drawn(self):
        d = self.data(); items = candidates(d, d['alarms'][0], matching_transfers, transfers)
        c = base.FakeCanvas(); draw_ladder(c, items, {})
        texts = [k.get('text', '') for n, a, k in c.calls if n == 'create_text']
        self.assertTrue(any('GRIPARE' in t and 'delay' not in t for t in texts))
        self.assertTrue(any('calculated from the ladder' in t for t in texts))

    def test_long_comment_is_cut_visibly(self):
        t = wrap_comment('palavra ' * 60); self.assertEqual(len(t.split('\n')), COMMENT_LINES); self.assertTrue(t.endswith('…'))

    def test_sister_machines(self):
        p = {'A': {'symbols': {'R1.0': "iDoor 'Door closed'", 'R2.0': "iPump 'Pump'", 'R3.0': "OVAlarm0001 '700200 X'", 'R4.0': "iLid 'Lid'"}},
             'B': {'symbols': {'R1.0': "iDoor 'Door closed'", 'R2.0': "iPump 'Other pump'"}},
             'C': {'symbols': {'R1.0': 'iDoor', 'R2.0': 'iPump', 'R3.0': 'OVAlarm0001', 'R4.0': 'iCover'}}}
        share_comments(p)
        self.assertEqual(p['C']['sister_comments'], {'R1.0': ['Door closed', 'A']})   # not: disagreement, alarm text, other name
        self.assertNotIn('sister_comments', p['A'])
        self.assertEqual(Comments(p['C']).get('R1.0'), 'Door closed (≈ A)')

if __name__ == '__main__': unittest.main()
