import tempfile, unittest
from pathlib import Path
import user_comments as u
from signal_comments import Comments
from ladder_view import candidates, draw_ladder
from summary_view import concise
from diagnostics import matching_transfers, transfers
import test_signal_comments as base, test_ladder_view

class UserCommentTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.p = Path(t.name) / 'data' / 'c.json'

    def test_scopes(self):
        u.save('A', 'GSA', 'R24.0', ' Gantry\n ready ', shared=True, path=self.p)
        self.assertEqual(u.for_machine('B', 'GSA', self.p), {'R24.0': 'Gantry ready'}); self.assertEqual(u.for_machine('C', 'MAG', self.p), {})
        self.assertTrue(u.is_shared('B', 'GSA', 'R24.0', self.p))
        u.save('B', 'GSA', 'R24.0', 'Only B', path=self.p)
        self.assertEqual(u.for_machine('B', 'GSA', self.p)['R24.0'], 'Only B'); self.assertEqual(u.for_machine('A', 'GSA', self.p)['R24.0'], 'Gantry ready')
        u.save('B', 'GSA', 'R24.0', '', path=self.p)            # empty = delete own, shared text shows again
        self.assertEqual(u.for_machine('B', 'GSA', self.p)['R24.0'], 'Gantry ready')
        u.delete('A', 'GSA', 'R24.0', self.p); self.assertEqual(u.for_machine('B', 'GSA', self.p), {})

    def test_damaged_file_is_not_overwritten(self):
        self.p.parent.mkdir(); self.p.write_text('{oops', encoding='utf-8')
        with self.assertRaises(ValueError): u.save('A', '', 'R1.0', 'x', path=self.p)
        self.assertEqual(self.p.read_text(encoding='utf-8'), '{oops')

    def test_shown_in_graphic_and_summary(self):
        d = base.CommentTests().data(); d['user_comments'] = {'R24.0': 'Gantry ready', 'R1348.1': 'Gripper closed'}
        self.assertEqual(Comments(d).get('R24.0'), '✎ Gantry ready')
        self.assertEqual(Comments(d).documented('R1348.1'), 'GRIPARE STÄNGD -B1348.1')
        self.assertIn('Gripper closed AND NOT', Comments(d).get('R328.7'))
        c = test_ladder_view.FakeCanvas(); draw_ladder(c, candidates(d, d['alarms'][0], matching_transfers, transfers), {})
        self.assertTrue(any('✎ Gantry ready' == k.get('text') for _, _, k in c.calls))
        self.assertIn('R24.0', [b[4] for b in c.signal_boxes])
        self.assertIn('✎ Gantry ready', concise(d, d['alarms'][0], matching_transfers, transfers))

    def test_local_signal_is_kept_by_name(self):
        self.assertEqual(u.key({'symbols': {'VL3.1': "vAlarm 'x'"}}, 'VL3.1'), 'vAlarm'); self.assertEqual(u.key({}, 'R1.0'), 'R1.0')

if __name__ == '__main__': unittest.main()
