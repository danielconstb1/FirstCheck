import json, unittest
import sensor_pictures as sp

class SensorPictureTests(unittest.TestCase):
    def test_every_picture_exists_and_points_are_inside(self):
        for s in sp._sets():
            known = {a for p in s['pages'] for a in p['sensors']}
            for p in s['pages']:
                for size in ('', '_pc', '_pc_small'): self.assertTrue((sp.FOLDER / (p['file'] + size + '.png')).exists())
                for a, (label, x, y) in p['sensors'].items(): self.assertEqual(a[2:], label[2:]); self.assertTrue(0 < x < 1 and 0 < y < 1)
            for m in s['machines'].values(): self.assertLessEqual(set(m['sensors']), known)

    def test_only_sensors_of_the_machine(self):
        pages, notes = sp.for_channels('SV39021', ['1X121.0', '1X125.1', 'X1.0'])
        self.assertEqual([(p['title'], list(p['sensors'])) for p in pages], [('Fixture 1, side B', ['1X121.0']), ('Fixture 2, side A', ['1X125.1'])]); self.assertEqual(len(notes), 1)
        self.assertEqual(sp.for_channels('SV39022', ['1X121.4']), ([], []))         # not wired on this machine
        self.assertEqual(sp.for_channels('SV39024', ['1X121.0']), ([], [])); self.assertEqual(sp.for_channels('SV39021', ['1X121.3']), ([], []))
        self.assertEqual(len(sp.for_channels('SV39023', ['1X121.6'])[1]), 2)         # opposite order in the source pictures
        self.assertEqual([len({a for p in sp.for_machine(m)['pages'] for a in p['sensors']}) for m in ('SV39021', 'SV39022', 'SV39023')], [30, 20, 30])

    def test_summary(self):
        row = {'address': 'R1.0', 'number': '1', 'message': 'x'}; field = {'drawing_address': '1X121.0', 'text': 't'}
        data = {'machine': 'SV39021', 'schematic': {'R121.0': field}, 'refs': [{'address': 'R1.0', 'kind': 'write', 'instruction': 'SET R1.0', 'dependencies': ['R121.0']}]}
        lines = sp.summary_lines(data, row, lambda *a, **k: [], []); self.assertEqual(lines[1], '  BE121.0 | Fixture 1, side B')
        self.assertEqual(sp.summary_lines({**data, 'machine': 'SV39024'}, row, lambda *a, **k: [], []), [])

if __name__ == '__main__': unittest.main()
