import unittest
from theme import summary_tags

class ThemeTests(unittest.TestCase):
    def test_summary_tags(self):
        text = "2134 FAULT\n\nWHAT TO CHECK (nearest first)\n  [ ] -B1348.1  GRIPPER | R1348.1 | PDF page 152 | direct\nACTIVATION \u2014 LADDER LOCATION\nR10.0 text\nOFFLINE: static"
        t = {(n, tag): text.split('\n')[n - 1][a:b] for n, a, b, tag in summary_tags(text)}
        self.assertEqual(t[4, 'device'].strip(), '-B1348.1  GRIPPER'); self.assertEqual(t[4, 'page'], 'PDF page 152')
        self.assertEqual(t[4, 'mark'], '[ ]')
        self.assertEqual(t[4, 'check'], text.splitlines()[3])
        self.assertNotIn((6, 'mark'), t)
        self.assertIn((3, 'head'), t); self.assertIn((5, 'head'), t); self.assertNotIn((6, 'head'), t); self.assertIn((1, 'title'), t)
        self.assertIn((7, 'quiet'), t); self.assertNotIn((7, 'head'), t)

if __name__ == '__main__': unittest.main()
