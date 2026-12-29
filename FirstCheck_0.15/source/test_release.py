import tempfile, unittest
from pathlib import Path
from unittest import mock
import coverage, machine_db, release

def database(folder, alarms):
    p = Path(folder) / 'barros_machines.sqlite3'
    machine_db.write_db([(('SV1', 'OP1', 'MAG', 'Fanuc', len(alarms), 0, 5, 4, '3 protected blocks: logic not available', '', b''), [], [('SV1', n, a, s, 'text', 'Fanuc') for n, a, s in alarms], [])], p); return p

class CoverageTests(unittest.TestCase):
    def rows(self, *alarms):
        with tempfile.TemporaryDirectory() as t: return coverage.read([('CH2', database(t, alarms))])

    def test_read(self):
        r = self.rows(('1', 'A1.0', 'Direct'), ('2', 'A1.1', 'Not linked'), ('3', 'A1.2', 'Not referenced'), ('4', 'A1.3', 'Unresolved'))['SV1']
        self.assertEqual(r['alarms'], {'1|A1.0': 3, '2|A1.1': 1, '4|A1.3': 2}); self.assertEqual((r['protected'], r['channels'], r['linked']), (3, 5, 4))

    def test_compare(self):
        old = coverage.snapshot(self.rows(('1', 'A1.0', 'Direct'), ('2', 'A1.1', 'Direct'), ('3', 'A1.2', 'Not linked'), ('4', 'A1.3', 'Unused')))
        new = coverage.snapshot(self.rows(('1', 'A1.0', 'Direct'), ('2', 'A1.1', 'Not linked'), ('3', 'A1.2', 'Direct')))
        lost, gained = coverage.compare(old, new)
        self.assertEqual(lost, {'SV1': ['alarm 2 A1.1: with its bit -> only in the search by exact number']}); self.assertEqual(list(map(len, gained.values())), [1])
        self.assertEqual(coverage.compare(old, old), ({}, {})); self.assertEqual(coverage.compare(old, {})[0], {'SV1': ['the whole machine']})
        self.assertEqual(coverage.compare(old, {'SV1': {**old['SV1'], 'parts': -1}})[0], {'SV1': ['spare parts: 0 -> -1']})

    def test_saved_and_page(self):
        rows = self.rows(('1', 'A1.0', 'Direct')); snap = coverage.snapshot(rows)
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(coverage.load_known(t)); coverage.save_known(t, snap); self.assertEqual(coverage.load_known(t), snap)
        page = coverage.report(rows, {'SV1': ['alarm <1>']}, {}); self.assertIn('alarm &lt;1&gt;', page); self.assertIn('OP1 (MAG)', page)

class ReleaseTests(unittest.TestCase):
    def test_stops_when_something_is_lost(self):
        with tempfile.TemporaryDirectory() as t:
            good = coverage.read([('CH2', database(t, [('1', 'A1.0', 'Direct')]))]); bad = coverage.read([('CH2', database(t, []))]); coverage.save_known(t, coverage.snapshot(good))
            with mock.patch.object(coverage, 'read', return_value=bad), mock.patch('builtins.print'):
                with self.assertRaises(SystemExit): release.check(Path(t), False)
                self.assertEqual(release.check(Path(t), True)[2], 1)
            with mock.patch.object(coverage, 'read', return_value=good), mock.patch('builtins.print'): self.assertEqual(release.check(Path(t), False)[2:], (0, 0))

    def test_databases_come_back(self):
        with tempfile.TemporaryDirectory() as t, mock.patch('builtins.print'):
            a, b = Path(t) / 'a.sqlite3', Path(t) / 'b.sqlite3'; a.write_text('old'); keep = Path(t) / 'keep'
            def work(): a.write_text('new'); b.write_text('new')
            def stop(): raise SystemExit('lost')
            with self.assertRaises(SystemExit): release.with_way_back([a, b], keep, work, stop)
            self.assertEqual(a.read_text(), 'old'); self.assertFalse(b.exists()); self.assertFalse(keep.exists())
            self.assertEqual(release.with_way_back([a, b], keep, work, lambda: 7), 7); self.assertEqual(a.read_text(), 'new')

    def test_a_script_that_fails(self):
        release.run(['-c', 'pass'])
        with self.assertRaises(SystemExit): release.run(['-c', 'pass'], ['-c', 'raise SystemExit(3)'])

if __name__ == '__main__': unittest.main()
