import json
import tempfile
import unittest
from pathlib import Path

import app_export
import parameter_view
import siemens_parameters


class SiemensParametersTests(unittest.TestCase):
    def test_md_sd_and_drive_parsing_and_search(self):
        sample_pages = {
            129: (
                '12202 PERMANENT_FEED N01, N09 Z1, V1\n'
                'mm/min Fixed feedrates for linear axes DOUBLE Reset\n'
                'Description: Traversing is done with a fixed feedrate.\n'
            ),
            450: (
                '32000 MAX_AX_VELO A01, A04, A11 G2, B1\n'
                'mm/min Maximum axis velocity DOUBLE Reset\n'
                'Description: Maximum velocity for axis.\n'
            ),
            1200: (
                'p2508[0...3] BI: LR activate reference mark search / Ref_mark act\n'
                'Changeable: T Calculation: - Access level: 1\n'
                'Data type: Unsigned32 / Binary\n'
                'Description: Activates reference mark search.\n'
            ),
        }

        with tempfile.TemporaryDirectory() as tmp:
            idx_path = Path(tmp) / 'siemens_parameters.json'
            rows = siemens_parameters.generate(lambda: sample_pages, path=idx_path, manuals_db_path=Path(tmp) / 'none.sqlite3')
            self.assertEqual(len(rows), 3)
            self.assertTrue(any(r[0] == '840D MD/SD' and r[1] == 'MD32000' and 'Maximum axis velocity' in r[2] for r in rows))
            self.assertTrue(any(r[0] == '840D MD/SD' and r[1] == 'MD12202' and 'Fixed feedrates' in r[2] for r in rows))
            self.assertTrue(any(r[0] == 'S120 Drive' and r[1] == 'p2508' for r in rows))

            index = [
                (r, parameter_view.normalize(' '.join(r[1:3])), parameter_view.normalize(' '.join(map(str, r))))
                for r in rows
            ]
            self.assertEqual(parameter_view.search(index, '32000', '')[0][1], 'MD32000')
            self.assertEqual(parameter_view.search(index, 'MD32000', '840D MD/SD')[0][1], 'MD32000')
            self.assertEqual(parameter_view.search(index, 'p2508', 'S120 Drive')[0][1], 'p2508')

            out_dir = Path(tmp) / 'out'
            out_dir.mkdir()
            app_export.export_parameters(out_dir, manuals_path=Path(tmp) / 'barros_manuals.sqlite3')
            js = (out_dir / 'siemens_parameters.js').read_text(encoding='ascii')
            self.assertTrue(js.startswith('BARROS.siemensParameters(['))
            self.assertTrue(js.endswith(');'))


if __name__ == '__main__':
    unittest.main()
