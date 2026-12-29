import re, unittest
from pathlib import Path
import product

HERE = Path(__file__).resolve().parent

class ProductTests(unittest.TestCase):
    def test_one_name(self):
        """The Android files hold the name as text: they must say the same as product.py."""
        read = lambda f: (HERE / 'android' / f).read_text(encoding='utf-8')
        self.assertIn(f'android:label="{product.NAME}"', read('AndroidManifest.xml')); self.assertIn(f'<title>{product.NAME}</title>', read('www/index.html'))
        self.assertIn(f"header('{product.NAME}', 'Choose the sector'", read('www/app.js')); self.assertIn(product.CREDIT, read('www/app.js'))

    def test_what_must_not_change(self):
        """An update has to find the technician's notes, and Android must accept it as the same app."""
        self.assertIn('"Barros_Industrial_Diagnostics")', (HERE / 'exe_launcher.cs').read_text(encoding='utf-8'))
        self.assertIn('package="com.barros.viewer"', (HERE / 'android/AndroidManifest.xml').read_text(encoding='utf-8'))

    def test_old_name_is_not_on_the_screen(self):
        for f in [*HERE.glob('*.py'), *(HERE / 'android/www').glob('*.*')]:
            if not f.name.startswith('test_'): self.assertIsNone(re.search(r'Barros (Industrial|Viewer|Diagnostics|only)', f.read_text(encoding='utf-8')), f.name)

if __name__ == '__main__': unittest.main()
