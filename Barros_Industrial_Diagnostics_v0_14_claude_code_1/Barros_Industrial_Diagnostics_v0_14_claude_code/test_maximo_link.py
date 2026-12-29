import sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
import maximo_link as x, theme
from check_list import check_lines      # imports as in the program

COLUMNS = 'item_number, type_designation, manufacturers_product_number, manufacturer, site, storeroom, bin, status, location_status, description'
def part(type_, supplier=''): return {'type': type_, 'supplier': supplier, 'name': 'x', 'article': ''}

class MaximoLinkTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup); d = Path(self.dir.name); self.catalog, self.db = d / 'catalog.db', d / x.NAME
        rows = [('100', 'BES 0060', '', 'Balluff AB', 'S-TÄLJE', '001F', 'HYLLA 1', 'ACTIVE', 'ACTIVE', 'GIVARE'), ('100', 'BES 0060', '', 'Balluff AB', 'S-TÄLJE', '178', 'H1', 'ACTIVE', 'ACTIVE', 'GIVARE'),
                ('100', 'BES 0060', '', 'Balluff AB', 'LULEÅ', '900', 'L1', 'ACTIVE', 'ACTIVE', 'GIVARE'), ('100', 'BES 0060', '', 'Balluff AB', 'S-TÄLJE', '155', 'OLD', 'ACTIVE', 'OBSOLETE', 'GIVARE'),
                ('100-R', 'BES 0060', '', 'Balluff AB', 'S-TÄLJE', '001F', 'REP', 'ACTIVE', 'ACTIVE', 'GIVARE'), ('200', '61813', '', 'SKF', 'S-TÄLJE', '001F', 'KULLAGER', 'ACTIVE', 'ACTIVE', 'LAGER'),
                ('300', '', '6ES7-131', 'Siemens AG', None, None, None, 'ACTIVE', None, 'MODUL'), ('400', 'GONE99', '', 'Festo', 'S-TÄLJE', '178', 'H9', 'OBSOLETE', 'ACTIVE', 'VENTIL')]
        with closing(sqlite3.connect(self.catalog)) as db, db:
            db.execute(f'CREATE TABLE items({COLUMNS})'); db.executemany('INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?)', rows)
            db.execute('CREATE TABLE meta(key, value)'); db.execute("INSERT INTO meta VALUES('exported_at', '2026-12-23 11:17')")
        self.parts = [part('BES0060', 'BALLUFF'), part('BES0060'), part('61813', 'MOELLER'), part('6ES7 131', 'SIEMENS'), part('GONE99', 'FESTO')]
        self.result = x.build(self.catalog, self.db, self.parts); self.stock = x.load(self.db.with_name('parts.sqlite3'))

    def test_same_code_and_maker(self):
        self.assertEqual(self.result, (5, 3, 2, '2026-12-23'))
        self.assertEqual(x.of(self.parts[0], self.stock), ([['100', [['001F', 'HYLLA 1'], ['178', 'H1']]]], True))      # no other site, no closed shelf, no repair item
        self.assertEqual(x.lines(self.parts[0], self.stock), ['      Maximo 100: 001F, HYLLA 1 | 178, H1'])

    def test_other_maker_and_obsolete_are_not_shown(self):
        self.assertEqual(x.of(self.parts[2], self.stock)[0], []); self.assertEqual(x.of(self.parts[4], self.stock)[0], [])

    def test_no_maker_in_the_drawing_is_marked(self):
        self.assertIn('check before ordering', x.lines(self.parts[1], self.stock)[0])

    def test_item_without_shelf(self): self.assertEqual(x.lines(self.parts[3], self.stock), ['      Maximo 300: no shelf in Södertälje'])

    def test_without_the_file(self): self.assertEqual(x.load(Path(self.dir.name) / 'none' / 'parts.sqlite3'), ({}, '')); self.assertEqual(x.lines(self.parts[0], ({}, '')), [])

    def test_makers(self):
        for a, b, same in (('GE-FANUC AUTOM.', 'FANUC LTD', True), ('Weidmüller', 'WEIDMULLER INTERFACE', True), ('ABB AUTOMATION', 'SEW AUTOMATION', False), ('SMC', 'SMC PNEUMATICS', True), ('PXC', 'Phoenix Contact', True)): self.assertEqual(x.same_maker(a, b), same, (a, b))

    def test_shelves_are_tags_in_the_summary(self):
        line = '      Maximo 100: 001F, HYLLA 1 | 178, H1 (the drawing does not name the maker: check before ordering)'
        self.assertEqual([line[a:b] for _, a, b, tag in theme.summary_tags('title\n' + line) if tag == 'shelf'], ['001F, HYLLA 1', '178, H1'])
        self.assertFalse([1 for *_, tag in theme.summary_tags('title\n      Maximo 300: no shelf in Södertälje') if tag == 'shelf'])

    def test_unknown_look_keeps_the_present_one(self):
        before = dict(theme.look); theme.use('Pink', 'Night'); self.assertEqual(theme.look, before)

if __name__ == '__main__': unittest.main()
