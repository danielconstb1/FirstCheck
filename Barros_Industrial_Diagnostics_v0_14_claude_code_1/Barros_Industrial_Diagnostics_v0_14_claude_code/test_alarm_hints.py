import unittest
from alarm_hints import add_hints, hint
from signal_comments import Comments
from summary_view import alarm_name

def w(a, c, **k): return {'address': a, 'kind': 'write', 'instruction': 'SET ' + a, 'condition': c, 'partial': False, 'dependencies': [], 'net': 'N1', **k}

class HintTests(unittest.TestCase):
    data = {'schematic': {'R1.0': {'text': 'DOOR 4 CLOSED'}, 'R1.1': {'text': 'DOOR 4 RELEASED'}, 'R1.2': {'text': 'RESERV', 'reserve': True}}, 'symbols': {}}

    def test_names_addresses_and_limit(self):
        self.assertEqual(hint(self.data, [w('A1.0', '((NOT R1.0 AND R1.1) AND NOT R9.7)')]), 'NOT DOOR 4 CLOSED, DOOR 4 RELEASED ...')
        self.assertEqual(hint(self.data, [w('A1.0', '(NOT R9.6 OR R1.2)')]), 'NOT R9.6, R1.2')
        self.assertEqual(hint(self.data, [w('A1.0', 'TMRB(timer=300, preset=5000 ms, enable=(R1.1 AND NOT R1.0))')]), 'DOOR 4 RELEASED, NOT DOOR 4 CLOSED')

    def test_nothing_when_unclear(self):
        self.assertEqual(hint(self.data, [w('A1.0', 'NOT (R1.0 AND R1.1)')]), ''); self.assertEqual(hint(self.data, [w('A1.0', 'R1.0', partial=True)]), '')
        self.assertEqual(hint(self.data, [w('A1.0', 'R1.0'), w('A1.0', 'R1.1')]), ''); self.assertEqual(hint(self.data, []), '')

    def test_only_generic_alarms_that_can_appear(self):
        a = [{'number': str(n), 'address': f'A1.{i}', 'message': t, 'raw_message': t} for i, (n, t) in enumerate([(2040, '2040 FAULT GENERAL'), (2041, '2041 FAULT GENERAL /  DOOR'), (2042, '2042 FAULT GENERAL')])]
        d = {**self.data, 'alarms': a, 'refs': [w(f'A1.{i}', 'R1.1') for i in range(3)]}
        self.assertEqual(add_hints(d, lambda r: 'Disabled by logic' if r['number'] == '2042' else 'Direct'), 1)
        self.assertEqual([alarm_name(r) for r in a], ['2040 FAULT GENERAL [DOOR 4 RELEASED]', '2041 FAULT GENERAL / DOOR', '2042 FAULT GENERAL']); self.assertEqual(a[0]['raw_message'], '2040 FAULT GENERAL')

    def test_comment_of_signal_without_name(self):
        c = Comments({**self.data, 'refs': []}); self.assertEqual(c.get('R9.7'), 'no name in the drawing, not set in this ladder'); self.assertEqual(c.get('X9.7'), '')

if __name__ == '__main__': unittest.main()
