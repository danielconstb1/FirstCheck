import unittest

from fanuc_checks import manual_checks, remedy_label
from op20_checks import machine_checks
from manuals_db import format_manual_alarm_summary


class DiagnosticContextTests(unittest.TestCase):
    def test_torque_is_not_a_parameter_change_instruction(self):
        row = dict(code='SV0423', controller='fanuc_31ia', manual_id='B-63945EN',
                   page=729, manual_title='Maintenance', cause='Travel exceeded', remedy='')
        text = format_manual_alarm_summary(row)
        for token in ('1803#4', '1805#1', '1885', '107, 127', '1957', 'page 729'):
            self.assertIn(token, text)
        self.assertNotIn('Remedy:', text)
        self.assertFalse(manual_checks('fanuc_31ib', row))
        self.assertNotIn('1885', str(manual_checks('fanuc_31ia', dict(row, code='PS0423'))))

    def test_fragment_and_complete_action(self):
        row = dict(code='SV0004', cause='The limit was exceeded.', remedy='limit was exceeded.')
        self.assertIn('verify', remedy_label('fanuc_31ia', row))
        self.assertIn('6287', str(manual_checks('fanuc_31ia', row)))
        row['remedy'] = 'Check the manual page for axis details.'
        self.assertEqual('Remedy', remedy_label('fanuc_31ia', row))
        self.assertFalse(manual_checks('fanuc_31ia', row))

    def test_machine_and_revision_scope(self):
        data = dict(machine='SV39021',
                    files=[dict(sha256='16a658b48e71f2c0207d658dc03848351be82a8a0aaef413121f52e7b0ff7d29')],
                    schematic_source=dict(sha256='53769c3ce5c3881432b83190bd830c98c13de4cdad39c2b9100f31587f04b3bf'))
        row = dict(number='700405', address='R6454.5')
        result = machine_checks(data, row)
        self.assertIn('R2030.0', result[0])
        self.assertIn('+FC-1BPH206.5', result[1])
        self.assertIn('PDF page 148', result[1])
        from check_list import check_lines
        from unittest.mock import patch
        with patch('check_list.field_checks', return_value=[]), patch('check_list.alarm_parts.text_tags', return_value=[]):
            lines = check_lines(dict(data, schematic={'test': {}}), row, None, [])
        self.assertEqual(1, sum('[ ] +FC-1BPH206.5' in line for line in lines))
        self.assertNotIn('No device', str(lines))
        for change in (dict(machine='SV39022'), dict(files=[]), dict(schematic_source={})):
            self.assertFalse(machine_checks(dict(data, **change), row))
        self.assertFalse(machine_checks(data, dict(row, address='R6454.6')))
        self.assertFalse(machine_checks(data, dict(row, number='700200')))

        indirect = dict(number='702309', address='R6509.1', message='Test NcPrEr10')
        self.assertIn('86630', machine_checks(data, indirect)[0])
        self.assertFalse(machine_checks(data, dict(indirect, address='R6509.2')))
        self.assertFalse(machine_checks(data, dict(indirect, message='Other')))

    def test_page_boundary_and_mismatched_neighbor(self):
        from manuals_db import _alarm_row
        fields = ['manual_id', 'cause', 'remedy']
        header = 'A.ALARM LIST APPENDIX B-63945EN/04 - 692 - Number Message Description 5066'
        entry = _alarm_row(fields, ['B-63945EN', 'Axis already controlled. ' + header, header])
        self.assertEqual('Axis already controlled.', entry['cause'])
        self.assertEqual('', entry['remedy'])
        for code in ('SP1988', 'SP1989'):
            self.assertNotIn('3716', str(manual_checks('fanuc_31ia', dict(code=code))))
