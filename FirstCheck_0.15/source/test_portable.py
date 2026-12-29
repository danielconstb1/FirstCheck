import os, tempfile, unittest
from pathlib import Path
from unittest import mock
import machine_db, make_portable as mp, user_comments

class PortableTests(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); code = root / 'code'; py = root / 'py'
            for f in ('code/diagnostics.py', 'code/test_x.py', 'code/vendor/v.py', 'code/data/x', 'py/pythonw.exe', 'py/python3.dll', 'py/DLLs/a', 'py/Lib/os.py', 'py/Lib/test/t.py', 'py/tcl/a', 'SV1/Schematic/d.pdf'):
                (root / f).parent.mkdir(parents=True, exist_ok=True); (root / f).write_text('x')
            db = root / 'code/data/m.sqlite3'; machine_db.write_db([(('M', '', 'GSA', 'Fanuc', 0, 0, 0, 0, '', '', b''), [('M', 'drawing', 'SV1/Schematic/d.pdf', ''), ('M', 'ladder', 'SV1/l.txt', '')], [], [])], db)
            user_comments.save('M', '', 'R1.0', 'from code', path=code / 'data' / user_comments.PATH.name)
            target, missing = mp.build(root, code, py, db); self.assertEqual(missing, [])
            have = {p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()}
            self.assertLessEqual({'FirstCheck.cmd', 'app/diagnostics.py', 'app/vendor/v.py', 'app/data/m.sqlite3', 'SV1/Schematic/d.pdf', 'python/pythonw.exe', 'python/Lib/os.py'}, have)
            self.assertFalse({'app/test_x.py', 'python/Lib/test/t.py', 'SV1/l.txt'} & have)
            kept = target / 'app/data' / user_comments.PATH.name; user_comments.save('M', '', 'R2.0', 'written in the copy', path=kept)
            mp.build(root, code, py, db)
            self.assertEqual(user_comments.for_machine('M', path=kept), {'R1.0': 'from code', 'R2.0': 'written in the copy'})
            (target / mp.MARK).unlink()
            with self.assertRaises(SystemExit): mp.build(root, code, py, db)        # not ours: never replaced

    def test_folder_held_for_a_moment(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t) / 'a', Path(t) / 'b'; a.mkdir(); real, calls = os.replace, []
            def held(x, y):
                calls.append(x)
                if len(calls) < 3: raise PermissionError(5, 'Access is denied')
                return real(x, y)
            with mock.patch.object(mp.os, 'replace', held), mock.patch.object(mp.time, 'sleep'): mp.move(a, b)
            self.assertTrue(b.is_dir()); self.assertEqual(len(calls), 3)
            with mock.patch.object(mp.os, 'replace', side_effect=PermissionError), self.assertRaises(PermissionError): mp.move(b, a, 0)

if __name__ == '__main__': unittest.main()
