"""Unit tests for check_list grouping, prioritization, and generic interlock tightening."""
import unittest
from check_list import MAX_READERS, check_lines, field_checks, format_addresses, group_checks


def _no_transfers(*args, **kwargs):
    return []


class CheckListTests(unittest.TestCase):
    def test_format_addresses(self):
        self.assertEqual(format_addresses(['I47.0', 'I47.1', 'I47.2', 'I47.3', 'I47.4']), 'I47.0..I47.4')
        self.assertEqual(format_addresses(['Q38.3', 'Q38.2', 'Q38.1', 'Q38.0']), 'Q38.0..Q38.3')
        self.assertEqual(format_addresses(['Q32.1', 'Q32.3']), 'Q32.1, Q32.3')
        self.assertEqual(format_addresses(['I47.0', 'I47.1', 'I47.2', 'I47.5']), 'I47.0..I47.2, I47.5')
        self.assertEqual(format_addresses(['I82.0', 'I82.1']), 'I82.0, I82.1')
        self.assertEqual(format_addresses(['1X100.4', '1X100.5', '1X100.6', '1X100.7']), '1X100.4..1X100.7')
        self.assertEqual(format_addresses(['I47.0']), 'I47.0')
        self.assertEqual(format_addresses([]), '')

    def test_groups_consecutive_channels_of_same_device(self):
        data = {
            'origin': 'Siemens',
            'schematic': {
                f'I47.{i}': {'device': '+C-247XG01', 'text': f'EKS ingång {i + 1}', 'direction': 'input', 'pdf_page': 77}
                for i in range(5)
            },
            'refs': [
                {'address': 'DB2.DBX311.5', 'kind': 'write', 'instruction': '=', 'dependencies': ['M415.5']},
                {'address': 'M415.5', 'kind': 'write', 'instruction': '=', 'dependencies': [f'I47.{i}' for i in range(5)]},
            ],
            'symbols': {},
        }
        row = {'address': 'DB2.DBX311.5', 'message': 'Feed hold'}
        lines = check_lines(data, row, _no_transfers, [])
        check_items = [l for l in lines if l.startswith('  [ ] ')]
        self.assertEqual(len(check_items), 1)
        self.assertIn('+C-247XG01  EKS ingång 1..5 (5 channels)', check_items[0])
        self.assertIn('| I47.0..I47.4 | PDF page 77 | via M415.5', check_items[0])

    def test_inputs_prioritized_over_outputs_and_grouped_separately(self):
        data = {
            'origin': 'Siemens',
            'schematic': {
                'Q38.3': {'device': '+CV3-28MA10', 'text': 'Slow speed', 'direction': 'output', 'pdf_page': 80},
                'Q38.2': {'device': '+CV3-28MA10', 'text': 'Enable', 'direction': 'output', 'pdf_page': 80},
                'Q38.1': {'device': '+CV3-28MA10', 'text': 'Left', 'direction': 'output', 'pdf_page': 80},
                'Q38.0': {'device': '+CV3-28MA10', 'text': 'Right', 'direction': 'output', 'pdf_page': 80},
                'I37.3': {'device': '+CV3-28MA10', 'text': 'Drive ready', 'direction': 'input', 'pdf_page': 72},
            },
            'refs': [
                {'address': 'DB126.DBX26.2', 'kind': 'write', 'instruction': '=', 'dependencies': ['Q38.3', 'Q38.2', 'Q38.1', 'Q38.0', 'I37.3']},
            ],
            'symbols': {},
        }
        row = {'address': 'DB126.DBX26.2', 'message': 'Drive fault'}
        found = field_checks(data, row, _no_transfers, [])
        self.assertEqual(found[0]['address'], 'I37.3')
        lines = check_lines(data, row, _no_transfers, [])
        check_items = [l for l in lines if l.startswith('  [ ] ')]
        self.assertEqual(len(check_items), 2)
        self.assertIn('I37.3', check_items[0])
        self.assertIn('Q38.0..Q38.3', check_items[1])

    def test_untagged_and_generic_prefix_devices_not_overgrouped(self):
        found = [
            {'address': 'I2.1', 'field': {'device': '', 'text': 'Door 1', 'direction': 'input', 'pdf_page': 61}, 'via': []},
            {'address': 'I2.3', 'field': {'device': '', 'text': 'Door 2', 'direction': 'input', 'pdf_page': 61}, 'via': []},
            {'address': 'R200.2', 'field': {'device': '-1BE', 'text': 'Hatch 1', 'direction': 'input', 'pdf_page': 142}, 'via': []},
            {'address': 'R200.4', 'field': {'device': '-1BE', 'text': 'Hatch 2', 'direction': 'input', 'pdf_page': 142}, 'via': []},
            {'address': 'R121.0', 'field': {'device': '-1BE', 'text': 'Clamp 1', 'direction': 'input', 'pdf_page': 133}, 'via': []},
        ]
        groups = group_checks(found)
        self.assertEqual(len(groups), 4)
        self.assertEqual([len(g['items']) for g in groups], [1, 1, 2, 1])

    def test_tightens_deep_generic_interlock_when_near_sensor_exists(self):
        refs = [
            {'address': 'A0.1', 'kind': 'write', 'instruction': 'SET', 'dependencies': ['M1.0', 'T12']},
            {'address': 'M1.0', 'kind': 'write', 'instruction': '=', 'dependencies': ['I10.0']},
            {'address': 'T12', 'kind': 'write', 'instruction': '=', 'dependencies': ['M17.6']},
            {'address': 'M17.6', 'kind': 'write', 'instruction': '=', 'dependencies': ['M862.2']},
            {'address': 'M862.2', 'kind': 'write', 'instruction': '=', 'dependencies': ['I39.6', 'Q32.1']},
        ]
        # Make T12 a widely-read generic machine-on interlock
        refs.extend({'address': 'T12', 'kind': 'read', 'instruction': 'A', 'dependencies': []} for _ in range(MAX_READERS + 5))
        data = {
            'origin': 'Siemens',
            'schematic': {
                'I10.0': {'device': '+M-BG10', 'text': 'Direct fixture sensor', 'direction': 'input', 'pdf_page': 12},
                'I39.6': {'device': '+C-12QA17', 'text': 'Main contactor ok', 'direction': 'input', 'pdf_page': 75},
                'Q32.1': {'device': '+C-45KF00', 'text': 'ALM enable', 'direction': 'output', 'pdf_page': 80},
            },
            'refs': refs,
            'symbols': {},
        }
        row = {'address': 'A0.1', 'message': 'Fixture sensor fault'}
        found = field_checks(data, row, _no_transfers, [])
        self.assertEqual([o['address'] for o in found], ['I10.0'])

    def test_generic_interlock_kept_when_no_near_sensor_exists(self):
        refs = [
            {'address': 'A0.2', 'kind': 'write', 'instruction': 'SET', 'dependencies': ['M415.5']},
            {'address': 'M415.5', 'kind': 'write', 'instruction': '=', 'dependencies': ['DB18.DBX72.6']},
            {'address': 'DB18.DBX72.6', 'kind': 'write', 'instruction': '=', 'dependencies': ['I47.0']},
        ]
        refs.extend({'address': 'M415.5', 'kind': 'read', 'instruction': 'A', 'dependencies': []} for _ in range(MAX_READERS + 10))
        data = {
            'origin': 'Siemens',
            'schematic': {
                'I47.0': {'device': '+C-247XG01', 'text': 'EKS input 1', 'direction': 'input', 'pdf_page': 77},
            },
            'refs': refs,
            'symbols': {},
        }
        row = {'address': 'A0.2', 'message': 'Operating mode conflict'}
        found = field_checks(data, row, _no_transfers, [])
        self.assertEqual([o['address'] for o in found], ['I47.0'])


if __name__ == '__main__':
    unittest.main()
