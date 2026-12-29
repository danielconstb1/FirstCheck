import tempfile, unittest
from pathlib import Path
from unittest import mock
import build_android, coverage, make_portable, maximo_link, prepare_copy, sectors

class CopyTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.old, self.copy = Path(t.name).resolve() / 'old', Path(t.name).resolve() / 'copy'
        self.code = self.copy / 'a' / 'code'; self.code.mkdir(parents=True); self.data = self.old / 'a' / 'code' / 'data'; self.data.mkdir(parents=True)
        self.names = [p.name for s in sectors.SECTORS for p in (s.db, s.parts)] + [maximo_link.NAME]
        for n in self.names: (self.data / n).write_text(n)
        (self.old / coverage.FOLDER).mkdir(); (self.old / coverage.FOLDER / coverage.KNOWN).write_text('last')

    def test_copy_gets_databases_and_last_release(self):
        before = sorted((p, p.stat().st_mtime_ns) for p in self.old.rglob('*')); prepare_copy.prepare(self.code, self.old)
        self.assertEqual(sorted(p.name for p in (self.code / 'data').iterdir()), sorted(self.names)); self.assertTrue((self.copy / coverage.FOLDER / coverage.KNOWN).is_file())
        self.assertEqual(before, sorted((p, p.stat().st_mtime_ns) for p in self.old.rglob('*')))

    def test_stops_in_the_original_or_when_something_is_missing(self):
        with self.assertRaises(SystemExit): prepare_copy.prepare(self.old / 'a' / 'code', self.old)
        (self.data / self.names[0]).unlink()
        with self.assertRaises(SystemExit): prepare_copy.prepare(self.code, self.old)

    def test_from_root_prefers_the_copy(self):
        (self.old / 'd.pdf').write_text('old')
        with mock.patch.object(make_portable, 'ORIGINAL', self.old):
            self.assertEqual(make_portable.from_root(self.copy, 'd.pdf'), self.old / 'd.pdf'); (self.copy / 'd.pdf').write_text('new')
            self.assertEqual(make_portable.from_root(self.copy, 'd.pdf'), self.copy / 'd.pdf')

    def test_never_makes_another_signing_key(self):
        for n in ('jdk/java.exe', 'jdk/javac.exe', 'jdk/keytool.exe', 'platform/android.jar', 'build-tools/aapt2.exe', 'build-tools/zipalign.exe', 'build-tools/d8.jar', 'build-tools/apksigner.jar'):
            p = self.old / '_android_tools' / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_text('x')
        with mock.patch.object(make_portable, 'ORIGINAL', self.old), mock.patch.object(build_android, 'signing_key') as make, self.assertRaisesRegex(SystemExit, 'signing key'): build_android.build(self.copy)
        make.assert_not_called(); self.assertFalse((self.old / '_android_key').exists() or (self.copy / '_android_key').exists())

if __name__ == '__main__': unittest.main()
