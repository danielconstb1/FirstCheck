import sqlite3, tempfile, unittest
from pathlib import Path
from unittest import mock
import alarm_parts as ap, parts_db
from check_list import check_lines

ROWS = [('+1CF1-1BE121.0', 'GRÄNSLÄGESBRYTARE', 'BES-516', 'BALLUFF'), ('+1CF1-1BE121.0', 'KABEL', 'CABLE-1', 'LAPP'), ('+FC-1BE200.2', 'GRÄNSLÄGESBRYTARE', 'BES-200', 'BALLUFF'), ('+MA-S3', 'SÄKERHETSBRYTARE', '085180', 'EUCHNER'),
        ('+MOP-S3', 'TRYCKKNAPP', '3SB3', 'SIEMENS'), ('+1WU1-M9', 'PUMP', 'P-9', 'KNOLL'), ('+CC-F9', 'KABEL', 'CABLE-2', 'LAPP'), ('+CC-K1', 'VARISTOR', '3RT19', 'SIEMENS'), ('+CC-K1', 'HJÄLPSKYDD', '3RT', 'SIEMENS'), ('+MA-1H200.2', 'SIGNAL LAMPA', 'LAMP', 'SIEMENS')]

def channel(address, device=''): return {'device': device, 'drawing_address': address, 'text': 'Closed', 'pdf_page': 7}

class AlarmPartsTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.path = Path(t.name) / 'parts.sqlite3'; db = sqlite3.connect(self.path); db.execute(f"CREATE TABLE parts({','.join(parts_db.FIELDS)})")
        for tag, name, kind, supplier in ROWS:
            r = dict.fromkeys(parts_db.FIELDS, '') | {'machine': 'SV1', 'tag': tag, 'grp': parts_db.group(name), 'name': name, 'type': kind, 'supplier': supplier, 'qty': 1, 'pdf_page': 138}
            db.execute(f"INSERT INTO parts VALUES({','.join('?' * len(r))})", tuple(r.values()))
        db.commit(); db.close(); self.found = ap.index('SV1', self.path)

    def test_only_certain_matches(self):
        def text(m): return ap.text_tags({'message': m}, self.found)
        self.assertEqual(text('Fault +1CF1-1BE121.0.'), ['+1CF1-1BE121.0'])      # the cable of the same tag is not the part
        self.assertEqual(text('Fault -K1 and -K1'), ['+CC-K1'])
        for other in ('+1WU2-M9', '-S3', '+CC-F9', '-K99', 'no tag'): self.assertEqual(text(other), [], other)      # other place, two places, only a cable, unknown
        def field(*a): return ap.field_tag(channel(*a), self.found)
        self.assertEqual([field('1X200.2', '-1BE'), field('1X121.0'), field('1X8.0', '-K1')], ['+FC-1BE200.2', '+1CF1-1BE121.0', '+CC-K1'])
        self.assertEqual([field('1Y200.2'), field('1X200.3', '-1BE'), field('2X121.0'), field('1X9.0', '-S3')], [''] * 4)

    def test_lines_in_the_alarm(self):
        data = {'machine': 'SV1', 'schematic': {'R10.0': channel('1X121.0')}, 'refs': [{'address': 'A0.0', 'kind': 'write', 'instruction': 'SET', 'dependencies': ['R10.0'], 'condition': 'R10.0', 'partial': False}], 'symbols': {}}
        def lines(m, d=data):
            with mock.patch.object(parts_db, 'DB_PATH', self.path): return check_lines(d, {'address': 'A0.0', 'message': m}, lambda *a, **k: [], [])
        s = lines('Switch +1CF1-1BE121.0'); self.assertEqual(sum('Part ' in x for x in s), 1); self.assertEqual(s[2], '      Part +1CF1-1BE121.0: BES-516 | BALLUFF | GRÄNSLÄGESBRYTARE')
        s = lines('Contactor -K1'); self.assertEqual(s[1:4], ['  [ ] +CC-K1  HJÄLPSKYDD | PDF page 138 | named in the alarm text', '      Part +CC-K1: 3RT | SIEMENS | HJÄLPSKYDD', '      Part +CC-K1: 3RT19 | SIEMENS | VARISTOR'])
        self.assertFalse(any('Part ' in x for x in lines('Contactor -K1', data | {'machine': 'SV2'})))

    def test_a_bad_parts_database_never_stops_the_alarm(self):
        bad = self.path.with_name('bad.sqlite3'); bad.write_bytes(b'not a database' * 100)
        self.assertEqual([ap.index('SV1', bad), ap.index('SV1', self.path.with_name('none.sqlite3'))], [({}, {})] * 2)

if __name__ == '__main__': unittest.main()
