import json
import tempfile
import unittest
from pathlib import Path

import app_export
import fanuc_parameters
import parameter_view


class FanucParametersTests(unittest.TestCase):
    def test_definitions_and_generate_and_search(self):
        sample_31ia = {
            106: (
                'DESCRIPTION OF PARAMETERS\n'
                '1803\n'
                '1803 TQF\n'
                '[Data type] Bit axis\n'
                '#4 TQF When torque control is performed, check SV0423.\n'
            ),
            127: (
                'DESCRIPTION OF PARAMETERS\n'
                '1885 Maximum allowable value for total travel during torque control\n'
                '[Data type] 2-word axis\n'
                'Sets the limit for SV0423.\n'
            ),
        }
        sample_31ib = {
            788: (
                'DESCRIPTION OF PARAMETERS\n'
                '12255 Maximum servo motor speed\n'
                '[Data type] 2-word axis\n'
                'Alarm DS0004.\n'
            ),
        }
        sample_servo = {
            99: '2086 Current rating parameter (RTCURR)\n',
        }
        sample_spindle = {
            28: '3000 4000 4133 Spindle motor model code\n',
        }
        pages_by_stem = {
            'B-63950EN_04_02': sample_31ia,
            'B-64490EN_08': sample_31ib,
            'B-65270EN_08': sample_servo,
            'B-65280EN_06': sample_spindle,
        }

        with tempfile.TemporaryDirectory() as tmp:
            idx_path = Path(tmp) / 'fanuc_parameters.json'
            fanuc_parameters.generate(lambda stem: pages_by_stem[stem], path=idx_path)
            rows = json.loads(idx_path.read_text(encoding='ascii'))
            self.assertTrue(any(r[0] == '31i-A' and r[1] == '1803#4' and 'SV0423' in r[6] for r in rows))
            self.assertTrue(any(r[0] == '31i-A' and r[1] == '1885' and 'SV0423' in r[6] for r in rows))
            self.assertTrue(any(r[0] == '31i-B' and r[1] == '12255' for r in rows))
            self.assertTrue(any(r[0] == 'AC Servo' and r[1] == '2086' for r in rows))
            self.assertTrue(any(r[0] == 'AC Spindle' and r[1] == '4133' for r in rows))

            index = [
                (r, parameter_view.normalize(' '.join(r[1:3])), parameter_view.normalize(' '.join(map(str, r))))
                for r in rows
            ]
            sv_hits = parameter_view.search(index, 'SV0423', '')
            self.assertGreaterEqual(len(sv_hits), 2)
            speed_hits = parameter_view.search(index, 'velocidade maxima', '31i-B')
            self.assertEqual(speed_hits[0][1], '12255')
            curr_hits = parameter_view.search(index, 'corrente', 'AC Servo')
            self.assertEqual(curr_hits[0][1], '2086')

            out_dir = Path(tmp) / 'out'
            out_dir.mkdir()
            app_export.export_parameters(out_dir, manuals_path=Path(tmp) / 'barros_manuals.sqlite3')
            js = (out_dir / 'parameters.js').read_text(encoding='ascii')
            self.assertTrue(js.startswith('BARROS.parameters(['))
            self.assertTrue(js.endswith(');'))


if __name__ == '__main__':
    unittest.main()
