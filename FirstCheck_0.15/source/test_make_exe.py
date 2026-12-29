import os, shutil, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
import make_exe, make_portable, user_comments

class ExeTests(unittest.TestCase):
    def test_icon(self):
        data = make_exe.icon((16, 32)); self.assertEqual(data[:6], b'\0\0\1\0\2\0'); self.assertEqual(data[38:42], b'\x89PNG')

    @unittest.skipUnless(make_exe.CSC.exists(), 'needs the C# compiler of Windows')
    def test_starts_from_one_file(self):
        """The launcher unpacks the folder and starts pythonw.exe with the program. The antivirus can hold a new exe for some seconds."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); folder = t / 'p'; home = t / 'home'; base = Path(sys.base_prefix)
            for f in ('python', 'app', 'SV1'): (folder / f).mkdir(parents=True)
            (folder / make_portable.MARK).write_text('x'); (folder / 'SV1/d.pdf').write_text('drawing')
            (folder / 'app/diagnostics.py').write_text('import os\nwith open(os.environ["BARROS_HOME"] + "/log.txt", "a") as f: f.write("|".join([__file__, os.environ["BARROS_USER_DATA"], os.environ.get("BARROS_NEW_BUILD", "")]) + "\\n")\n')
            for f in [base / 'pythonw.exe', *base.glob('*.dll')]: shutil.copy2(f, folder / 'python' / f.name)
            (folder / 'python' / f'python{sys.version_info[0]}{sys.version_info[1]}._pth').write_text(f'{base / "Lib"}\n{base / "DLLs"}\n')
            env = {**os.environ, 'BARROS_HOME': str(home)}; run = lambda e: subprocess.run([str(e)], env=env, timeout=180).returncode
            one = make_exe.build(folder, t / 'one.exe', 'b1'); self.assertIsNone(zipfile.ZipFile(one).testzip())
            self.assertEqual([run(one), run(one)], [0, 0]); self.assertEqual((home / 'b1/SV1/d.pdf').read_text(), 'drawing')
            two = make_exe.build(folder, t / 'two.exe', 'b2'); (home / 'my_data').mkdir(); (home / 'my_data/keep.json').write_text('{}'); self.assertEqual(run(two), 0)
            log = [l.split('|') for l in (home / 'log.txt').read_text().splitlines()]
            self.assertEqual([x[0] for x in log], [str(home / b / 'app\\diagnostics.py') for b in ('b1', 'b1', 'b2')]); self.assertEqual([x[2] for x in log], ['1', '', '1'])
            self.assertEqual(sorted(p.name for p in home.iterdir()), ['b2', 'log.txt', 'my_data']); self.assertTrue((home / 'my_data/keep.json').exists())

    def test_comments_of_a_new_build(self):
        with tempfile.TemporaryDirectory() as t:
            shipped, mine = Path(t) / 'shipped', Path(t) / 'mine'
            user_comments.save('M', '', 'R1.0', 'shipped', path=shipped / user_comments.PATH.name); user_comments.save('M', '', 'R2.0', 'shipped', path=shipped / user_comments.PATH.name)
            user_comments.save('M', '', 'R1.0', 'mine', path=mine / user_comments.PATH.name)
            user_comments.take_shipped(shipped, mine); self.assertEqual(user_comments.for_machine('M', path=mine / user_comments.PATH.name), {'R1.0': 'mine', 'R2.0': 'shipped'})

if __name__ == '__main__': unittest.main()
