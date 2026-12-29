import tempfile, unittest
from pathlib import Path
import alarm_notes as n
from diagnostics import matching_transfers, transfers
from summary_view import concise
import test_signal_comments as base

class AlarmNoteTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.p = Path(t.name) / 'data' / 'n.json'

    def test_own_and_other_machines(self):
        d = base.CommentTests().data(); d['machine'] = 'A'; row = d['alarms'][0]; k = n.key(row)
        n.save('A', 'GSA', row, ' Sensor dirty \n\ncleaned ', self.p); n.save('B', 'GSA', row, 'Cable broken', self.p); n.save('C', 'MAG', row, 'other type', self.p); n.save('D', 'GSA', {**row, 'message': 'Other text'}, 'other alarm', self.p)
        self.assertEqual(n.get('A', row, self.p), 'Sensor dirty\n\ncleaned')
        d['alarm_notes'] = n.for_machine(d, 'GSA', self.p); lines = d['alarm_notes'][k]
        self.assertEqual(len(lines), 4); self.assertTrue(lines[0].endswith('| Sensor dirty')); self.assertTrue(lines[3].startswith('  B, ') and lines[3].endswith('| Cable broken'))
        text = concise(d, row, matching_transfers, transfers); self.assertLess(text.index('TECHNICIAN NOTES'), text.index('WHAT TO CHECK'))
        n.save('A', 'GSA', row, ' ', self.p); self.assertEqual(n.get('A', row, self.p), ''); self.assertEqual(len(n.for_machine(d, 'GSA', self.p)[k]), 1)

    def test_no_note_no_heading(self):
        d = base.CommentTests().data(); self.assertNotIn('TECHNICIAN NOTES', concise(d, d['alarms'][0], matching_transfers, transfers))

    def test_merge_keeps_the_newest(self):
        q = self.p.with_name('m.json'); note = lambda t, day: {'M': {'1': {'text': t, 'date': day}}}
        n._write(note('old', '2026-01-01'), self.p); n._write(note('new', '2026-02-01'), q)
        n.merge(self.p, q); self.assertEqual(n._read(q)['M']['1']['text'], 'new'); n.merge(q, self.p); self.assertEqual(n._read(self.p)['M']['1']['text'], 'new')

if __name__ == '__main__': unittest.main()
