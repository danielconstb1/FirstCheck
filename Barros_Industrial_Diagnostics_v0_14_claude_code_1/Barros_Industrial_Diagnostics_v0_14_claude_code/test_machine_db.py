import tempfile, unittest
from pathlib import Path
import machine_db as m, schematic_import as s
from test_hmi_rows import LADDER, ALARMS, table

class MachineDbTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root = Path(t.name)
        f = self.root / 'SV00001_MAG' / 'HMI' / 'VtsData'; f.mkdir(parents=True)
        (self.root / 'SV00001_MAG' / 'SV00001_PMC1.txt').write_text(LADDER.format(c1='', c2=''), encoding='utf-8')
        (f / 'MachineAlarm.msgxml').write_text(table(ALARMS), encoding='utf-16')
        (self.root / '_mnemonic_work').mkdir()

    def test_build_list_and_load(self):
        found = m.find_machines(self.root); self.assertEqual([x[:2] for x in found], [('SV00001', 'MAG')])
        db = self.root / 'data' / 'x.sqlite3'
        m.write_db([m.build_machine(*found[0], self.root)], db)
        row, = m.list_machines(db)
        self.assertEqual((row['machine'], row['alarms'], row['direct'], row['origin']), ('SV00001', 3, 1, 'Fanuc'))
        self.assertIn('No electrical drawing', row['notes'])
        data = m.load_machine('SV00001', db)
        self.assertEqual(next(a for a in data['alarms'] if a['address'] == 'R6446.0')['message'], 'Timeout dörr')
        with self.assertRaises(KeyError): m.load_machine('SV99999', db)

    def test_names_and_search(self):
        f = self.root / 'names.csv'; f.write_bytes('machine,name\r\nSV00001;OP80.1\r\nsv00002,Portal 2 OP20\r\nbad;x\r\nSV00003;\r\n'.encode('utf-8-sig'))
        self.assertEqual(m.names(f), {'SV00001': 'OP80.1', 'SV00002': 'Portal 2 OP20'}); self.assertEqual(m.names(self.root / 'no.csv'), {})
        db = self.root / 'x.sqlite3'; real = m.NAMES; m.NAMES = f; self.addCleanup(setattr, m, 'NAMES', real)
        row = lambda k: (k, 'OP80', 'MAG', 'Fanuc', 0, 0, 0, 0, '', '', m._pack({'operation': 'OP80'}))
        m.write_db([(row(k), [], [(k, '700001', 'R1.0', s, 'Dörr öppen', 'Fanuc'), (k, '7', 'R7.0', 'Direct', 'See 700001', 'Fanuc')], []) for k, s in (('SV00001', 'Direct'), ('SV00004', 'Not referenced'))], db)
        self.assertEqual([x['operation'] for x in m.list_machines(db)], ['OP80.1', 'OP80']); self.assertEqual(m.load_machine('SV00001', db)['operation'], 'OP80.1')
        index = m.alarm_index(db); found, hidden = m.find_alarms(index, ' 700001 ')
        self.assertEqual([(a['machine'], a['number']) for a in found], [('SV00001', '700001'), ('SV00001', '7'), ('SV00004', '7')]); self.assertEqual([a['machine'] for a in hidden], ['SV00004'])
        self.assertEqual([a['name'] for a in m.find_alarms(index, 'ÖPPEN dörr')[0]], ['OP80.1']); self.assertEqual(m.find_alarms(index, ' '), ([], []))

    def test_alarm_without_a_link_is_found_by_its_exact_number(self):
        index = [{'machine': 'SV1', 'name': '', 'number': n, 'address': a, 'status': s, 'text': t, 'find': f'{n} {a} {t}'.casefold()} for n, a, s, t in (('752061', 'DB126.DBX257.5', 'Not linked', 'Stop closed missing'), ('752062', 'DB126.DBX257.6', 'Not referenced', 'Stop open'))]
        find = lambda q: [[a['number'] for a in x] for x in m.find_alarms(index, q)]
        self.assertEqual(find('752061'), [['752061'], ['752061']]); self.assertEqual(find('db126.dbx257.5')[0], ['752061']); self.assertEqual(find('stop')[0], []); self.assertEqual(find('752062'), [[], ['752062']])

    def test_real_names(self):
        n = m.names(); self.assertEqual((n['SV39041'], n['SV39025'], n['SV39020']), ('OP80.1', 'Portal 2 OP20', 'Portal 20')); ch2 = [v for k, v in n.items() if not k.startswith('SV945')]; self.assertEqual((len(ch2), len(set(ch2))), (19, 19)); self.assertEqual(sum(v.startswith('Portal ') for k, v in n.items() if k.startswith('SV945')), 8)

    def test_missing_database(self): self.assertEqual(m.list_machines(self.root / 'no.sqlite3'), [])

    def test_drawing_of_other_machine_is_rejected(self):
        a, b, c = Path('SV00001.pdf'), Path('copy.pdf'), Path('Other.pdf')
        own, rejected = m.choose_drawing('SV00001', [(b, {'00001'}), (a, {'00001'}), (c, {'00002'})])
        self.assertEqual(own, [a, b]); self.assertEqual(rejected, [(c, {'00002'})])

    def test_gsa_is_a_portal(self):
        self.assertEqual(m.area_name('GSA', 'OP20.1'), 'Portal 20'); self.assertEqual(m.area_name('GSA', 'OP80'), 'Portal 80')
        self.assertEqual(m.area_name('MAG', 'OP20.1'), 'OP20.1'); self.assertEqual(m.area_name('GSA', ''), '')

    def test_operation(self):
        self.assertEqual(m._operation(['X', 'OP30_2']), 'OP30.2'); self.assertEqual(m._operation(['OP20/1']), 'OP20.1')
        self.assertEqual(m._operation(['OP50']), 'OP50'); self.assertEqual(m._operation(['none']), '')

class DrawingTextTests(unittest.TestCase):
    def test_all_lines_on_the_grid(self):
        col = [(197.6, 5, 'BKS 1'), (187.4, 5, 'Filter'), (177.2, 5, 'inte smutsigt'), (175.0, 5, 'Spindel 1'), (164, 5, 'Panel'), (220, 5, '8 POINT')]
        self.assertEqual(s._description(col, 197.6), 'BKS 1 Filter inte smutsigt')
        self.assertEqual(s._description([(187.4, 5, 'Reserv')], 197.6), 'Reserv')

    def test_ghostscript_letters(self):
        self.assertEqual(s._cp437('Ing\u2020ng N\u201ddstopp'), 'Ingång Nödstopp'); self.assertEqual(s._cp437('/c142NDRING'), 'ÄNDRING')

if __name__ == '__main__': unittest.main()
