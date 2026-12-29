"""Alarms of symbolic (MAG) ladders without symbol comments: taken from the HMI message table rows."""
import tempfile, unittest
from pathlib import Path
from diagnostics import compile_project, add_message_texts, hmi_symbols_without_number, matching_transfers, transfers
from summary_view import concise

LADDER = """%@A
%@2-D
iDoor                   R100.0:BOOL
OVAlarm0001             R6446.0:BOOL
{c1}OVAlarm0002             R6446.1:BOOL
{c2}OVAlarm0004             R6446.3:BOOL
vVOpMess0001            R871.0:BOOL
OVOpMess0001            R900.0:BOOL
%
%@3-D
FC10_Door      SP                              ;<P1010   >
               RD        iDoor                 ;<R100.0  >
               SET       OVAlarm0001           ;<R6446.0 >
               RD        iDoor                 ;<R100.0  >
               WRT       vVOpMess0001          ;<R871.0  >
               SPE
%
"""

def table(rows):
    """rows: {row number: {sheet: message}}"""
    sheets = {}
    for n, langs in rows.items():
        for k, t in langs.items():
            sheets.setdefault(k, []).append(f'<Row Count="{n}"><Number>{n}</Number><Bit>{n-1}</Bit><Message>{t}</Message></Row>')
    return ('<?xml version="1.0" encoding="UTF-16"?><FANUCPictureMsg>'
            + ''.join(f'<Sheet name="{k}">{"".join(v)}</Sheet>' for k, v in sheets.items()) + '</FANUCPictureMsg>')

ALARMS = {1: {'ENG': '700200', '2ND': '700200 Timeout dörr', '3RD': '700200 Timeout Tür'},
          2: {'ENG': '700201', '2ND': '700201 Lastspänning'},
          3: {'2ND': '700202 Hydraulik'},      # no OVAlarm0003 in the ladder
          4: {'ENG': '700203', '2ND': ''}}     # number without text
OPS = {1: {'ENG': '700000 Switch on', '2ND': '700000 BF Slå på'}}

class HmiRowTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = Path(t.name)

    def project(self, c1='', c2=''):
        p = self.d / 'mag.txt'; p.write_text(LADDER.format(c1=c1, c2=c2), encoding='utf-8')
        return compile_project([p], 'MAG')

    def file(self, name, rows):
        p = self.d / name; p.write_text(table(rows), encoding='utf-16'); return p

    def test_alarms_created_from_rows(self):
        data = self.project()
        self.assertEqual(data['alarms'], [])
        self.assertEqual(hmi_symbols_without_number(data), 4)
        out = add_message_texts(data, [self.file('MachineAlarm.msgxml', ALARMS), self.file('OPMessage.msgxml', OPS)])
        al = {a['address']: a for a in out['alarms']}
        self.assertEqual(set(al), {'R6446.0', 'R6446.1', 'R6446.3', 'R871.0'})
        self.assertEqual((al['R6446.0']['number'], al['R6446.0']['message']), ('700200', 'Timeout dörr'))
        self.assertEqual(al['R6446.0']['translations'], {'2ND': 'Timeout dörr', '3RD': 'Timeout Tür'})
        self.assertEqual((al['R871.0']['number'], al['R871.0']['message']), ('700000', 'BF Slå på'))
        self.assertEqual(al['R6446.3']['number'], '700203')          # number kept, text says it is missing
        self.assertTrue(al['R6446.3']['message'])
        self.assertEqual(al['R6446.0']['source_kind'], 'HMI table row')
        self.assertEqual(out['message_text_check']['created'], 4)
        self.assertEqual(data['alarms'], [])                         # input not changed
        self.assertEqual(hmi_symbols_without_number(out), 0)

    def test_summary_states_origin(self):
        out = add_message_texts(self.project(), [self.file('MachineAlarm.msgxml', ALARMS)])
        text = concise(out, next(a for a in out['alarms'] if a['address'] == 'R6446.0'), matching_transfers, transfers)
        self.assertIn('700200 | Timeout dörr', text); self.assertIn('OVAlarm0001', text); self.assertIn('MachineAlarm.msgxml', text)

    def test_import_twice_does_not_duplicate(self):
        f = self.file('MachineAlarm.msgxml', ALARMS)
        out = add_message_texts(add_message_texts(self.project(), [f]), [f])
        self.assertEqual(len(out['alarms']), 3)

    def test_ladder_number_wins_and_gaps_are_filled(self):
        out = add_message_texts(self.project(c1="$1 '700200 Timeout door'\n"), [self.file('MachineAlarm.msgxml', ALARMS)])
        al = [a for a in out['alarms'] if a['address'] == 'R6446.0']
        self.assertEqual(len(al), 1); self.assertEqual(al[0]['source_kind'], 'symbol comment')
        self.assertIn('R6446.1', {a['address'] for a in out['alarms']})

    def test_contradiction_with_ladder_creates_nothing(self):
        data = self.project(c1="$1 '700999 Other machine'\n")
        out = add_message_texts(data, [self.file('MachineAlarm.msgxml', ALARMS)])
        self.assertEqual([a['number'] for a in out['alarms']], ['700999'])
        self.assertEqual(out['message_text_check']['created'], 0)
        self.assertTrue(any('MachineAlarm.msgxml' in w for w in out['warnings']))

    def test_row_with_two_numbers_is_skipped(self):
        rows = dict(ALARMS); rows[1] = {'ENG': '700200 A', '2ND': '700555 B'}
        out = add_message_texts(self.project(), [self.file('MachineAlarm.msgxml', rows)])
        self.assertNotIn('R6446.0', {a['address'] for a in out['alarms']})

    def test_unknown_table_name_is_not_guessed(self):
        out = add_message_texts(self.project(), [self.file('Other.msgxml', ALARMS)])
        self.assertEqual(out['alarms'], [])

if __name__ == '__main__': unittest.main()
