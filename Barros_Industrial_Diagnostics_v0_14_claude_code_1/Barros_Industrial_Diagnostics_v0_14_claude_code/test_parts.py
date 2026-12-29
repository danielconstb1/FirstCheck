import re, sqlite3, tempfile, unittest
from pathlib import Path
from unittest import mock
import app_export, open_page, parts_db as p, parts_import as q

ROW = ('=MA+1CF1-1BE121.0', '1', 'GRÄNSLÄGESBRYTARE', 'INDUKTIV', '24VDC', 'BES-516-325-E5-C-S4', 'BALLUFF GMBH&CO.', 'A.1014.1021', '=MA+CC/746.   2')
AT = (24, 134, 184, 314, 425, 654, 812, 922, 1023)

def raw(**k): return {'tag': '=MA+FC-D1', 'qty': '1', 'name': 'INPUTBLOCK', 'text1': 'A', 'text2': '', 'type': 'IC676', 'supplier': 'GE', 'article': 'X.1.2', 'sheet': '570.2', 'pdf_page': 93, 'list_page': 316, **k}

class ReadTests(unittest.TestCase):
    def check(self, frags):
        rows = q.page_rows(frags); self.assertEqual(len(rows), 2); self.assertEqual(tuple(rows[0].values()), ROW); self.assertEqual(rows[1]['text2'], '')

    def test_both_page_layouts(self):
        second = [(u, t) for u, t in zip(AT, ROW) if t != '24VDC']
        self.check([(u, 100, t) for u, t in zip(AT, ROW)] + [(u, 89, t) for u, t in second])                         # fragments are (y, x, text): older drawings print the page turned, first line = largest x
        self.check([(500, u * .7518, t) for u, t in zip(AT, ROW)] + [(491.7, u * .7518, t) for u, t in second])         # newer drawings
        self.assertEqual(q.page_rows([(10, 10, 'Stycklista')]), []); self.assertTrue(q.REF.search(ROW[-1]))

class PartsTests(unittest.TestCase):
    def test_collect_adds_quantities_and_drops_remarks(self):
        rows = p.collect('SV1', [raw(), raw(qty='2', sheet='571.2'), raw(type='OTHER'), raw(name='', type='', article='SCHIENE')])
        self.assertEqual([(r['tag'], r['type'], r['qty'], r['sheet'], r['place']) for r in rows], [('+FC-D1', 'IC676', 3, '570.2, 571.2', 'FC'), ('+FC-D1', 'OTHER', 1, '570.2', 'FC')])

    def test_groups_and_places(self):
        for name, g in (('GRÄNSLÄGESBRYTARE', 'Sensors and position switches'), ('SAEKERHETSRELAE', 'Relays, contactors and fuses'), ('SÄKERHETSRELÄ', 'Relays, contactors and fuses'), ('VÄGVENTIL', 'Valves'), ('SERVO MOTOR', 'Motors and drives'),
                        ('ENCODER KABEL', 'Cables and connectors'), ('RING KABELSKO', 'Cabinet, mounting and labels'), ('SERVO CARD B13', 'CNC, panels and I/O modules'), ('', 'Other')): self.assertEqual(p.group(name), g, name)
        self.assertEqual({g for g, _ in p.GROUPS + p.TIA_GROUPS} | {p.OTHER}, set(p.ORDER))
        self.assertEqual([p.place_label(x) for x in ('1CF1', 'CC', 'SOP2', 'CB1', '')], ['Clamping fixture 1 (+1CF1)', 'Electrical cabinet (+CC)', 'Station panel 2 (+SOP2)', '+CB1', ''])

    def database(self, folder):
        path = Path(folder) / 'parts.sqlite3'; db = sqlite3.connect(path); db.execute(f"CREATE TABLE parts({','.join(p.FIELDS)})")
        rows = p.collect('SV1', [raw(), raw(tag='=MA+1CF1-1BE121.0', name='GRÄNSLÄGESBRYTARE', type='BES-516-325', supplier='BALLUFF')]) + p.collect('SV2', [raw(tag='=MA+FC-D9', qty='4')])
        db.executemany(f"INSERT INTO parts VALUES({','.join('?' * len(p.FIELDS))})", [tuple(r[f] for f in p.FIELDS) for r in rows]); db.commit(); db.close(); return path

    def test_search_same_part_and_app_table(self):
        with tempfile.TemporaryDirectory() as t:
            path = self.database(t); rows = p.load(path)
            for text in ('1be121.0', 'BES516325', 'bes-516', 'granslages', 'balluff 121.0'): self.assertEqual([r['type'] for r in p.search(rows, text)], ['BES-516-325'], text)
            self.assertEqual(p.search(rows, 'nothing'), []); self.assertEqual(len(p.search(rows, '', 'SV1', 'CNC, panels and I/O modules', 'FC')), 1)
            self.assertEqual(p.same_part(rows, p.search(rows, 'ic676', 'SV1')[0]), {'SV1': 1, 'SV2': 4}); self.assertEqual(rows[0]['grp'], 'Sensors and position switches')
            x = app_export.export_parts(path); self.assertEqual([len(x['items']), {m: len(r) for m, r in x['rows'].items()}, x['places']['1CF1']], [2, {'SV1': 2, 'SV2': 1}, 'Clamping fixture 1 (+1CF1)'])
        self.assertEqual(p.load(Path(t) / 'missing.sqlite3'), []); self.assertEqual(app_export.export_parts(Path(t) / 'missing.sqlite3')['rows'], {})

class OpenPageTests(unittest.TestCase):
    def test_page_goes_to_the_browser(self):
        pdf = Path(tempfile.gettempdir()) / 'a b.pdf'
        with mock.patch.object(open_page, 'browser', return_value='edge.exe'), mock.patch.object(open_page.subprocess, 'Popen') as run:
            open_page.open_page(pdf, 138); open_page.open_page(pdf)
        urls = [c.args[0][1] for c in run.call_args_list]; self.assertTrue(urls[0].endswith('/a%20b.pdf#page=138')); self.assertTrue(urls[1].endswith('/a%20b.pdf'))
        with mock.patch.object(open_page, 'browser', return_value=None), mock.patch.object(open_page.webbrowser, 'open') as fallback: open_page.open_page(pdf, 5)
        self.assertTrue(fallback.call_args.args[0].endswith('#page=5'))

if __name__ == '__main__': unittest.main()
