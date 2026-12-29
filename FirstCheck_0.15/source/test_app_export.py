import json, tempfile, unittest
from pathlib import Path
import alarm_notes, app_export, machine_db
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

if __name__ == '__main__': unittest.main()
