import unittest,tempfile
from pathlib import Path
from diagnostics import compile_project, matching_transfers,transfers
from summary_view import concise,row_matches
class SummaryTests(unittest.TestCase):
    def project(self,body):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'ladder.txt'
            p.write_text('%@2\nA0036.6 ALM0295\n$1 \'Sample fault\'\nR10.0 ENABLE\nR10.1 FEEDBACK\n%@3\n'+body+'\n%@4\nA36.6 2295 Sample\n%')
            return compile_project([p],'Example')
    def test_symbol_search(self):
        d=self.project('N123: RD R10.0\nSET A36.6')
        a=d['alarms'][0]
        for query in ('A0295','A295','ALM0295','2295','A36.6'):
            self.assertTrue(row_matches(d,a,query))
        self.assertFalse(row_matches(d,a,'A029'))
    def test_compact_timer(self):
        d=self.project('N123: RD R10.0\nAND.NOT R10.1\nSUB 24\n466\n3000\nSET A36.6')
        s=concise(d,d['alarms'][0],matching_transfers,transfers)
        for item in ('N123','SET A36.6','3000 ms (3 s)','alarm when 0','alarm when 1','Sample fault'):
            self.assertIn(item,s)
        self.assertLess(len(s.splitlines()),30)
    def test_or_not_required(self):
        d=self.project('N123: RD R10.0\nOR.NOT R10.1\nSET A36.6')
        s=concise(d,d['alarms'][0],matching_transfers,transfers)
        self.assertNotIn('alarm when 0',s)
        self.assertIn('evaluate complete expression',s)
    def test_hmi_copy(self):
        d=self.project('N123: RD R10.0\nSET A36.6\nN124: RD R10.0\nSUB 45\n40\nA0\nR100')
        r={'address':'R136.6','number':'12345','message':'Other text','picture_row':295}
        s=concise(d,r,matching_transfers,transfers)
        for item in ('N123','N124','unverified','A36.6 → R136.6'):
            self.assertIn(item,s)
if __name__=='__main__':unittest.main()
