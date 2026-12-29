import tempfile, unittest
from pathlib import Path
from diagnostics import compile_project,diagnose,save_db,load_db,canon,matching_transfers,signal_rows,add_hmi_csv,read_source
class PrototypeTests(unittest.TestCase):
    def project(self,text):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'sample.txt';p.write_text(text,encoding='utf-8')
            return compile_project([p],'Test')
    def test_demo(self):
        d=compile_project([Path(__file__).parent/'demo_fanuc.txt'],'Demo')
        self.assertEqual(len(d['alarms']),2)
        s=diagnose(d,'A0001.0');self.assertIn('N00002 | WRT A1.0',s)
        self.assertIn('(X10.1 AND NOT X10.0)',s)
    def test_unknown(self):
        d=self.project('%@3\nN7: RD X0.0\nSUB 40\nA1\nWRT A1.0\n%')
        self.assertIn('PARTIAL —',diagnose(d,'A1.0'))
        self.assertIn('UNRESOLVED reference',diagnose(d,'A1.0'))
    def test_multiple_and_cycle(self):
        d=self.project('%@3\nRD A1.0\nWRT A1.0\nRD X0.0\nWRT A1.0\n%')
        s=diagnose(d,'A1.0');self.assertIn('MULTIPLE WRITES',s);self.assertIn('CYCLE',s)
    def test_symbols_comments(self):
        d=self.project('%@2\nR0001.0 MEMORY\n%@3\n(* RD X99.0\nWRT A99.0 *)\nRD MEMORY\nWRT A0.0\n%')
        s=diagnose(d,'A0.0');self.assertIn('R1.0',s);self.assertNotIn('A99',str(d['refs']))
    def test_no_invented_network(self):
        d=self.project('RD X0.0\nWRT A0.0')
        self.assertIn('net not exported',diagnose(d,'A0.0'))
    def test_database(self):
        d=self.project('RD X0.0\nWRT A0.0')
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'a.db';save_db(d,p);save_db(d,p)
            self.assertEqual(len(load_db(p)),1);self.assertEqual(load_db(p)[0][3],d)
    def test_stack_parallel(self):
        d=self.project('%@3\nN1: RD X0.0\nAND X0.1\nRD.STK.NOT X0.2\nOR.STK\nSET A0.0\n%')
        self.assertIn('((X0.0 AND X0.1) OR NOT X0.2)',diagnose(d,'A0.0'))
        self.assertIn('Set/latch request',diagnose(d,'A0.0'))
    def test_push_pop(self):
        d=self.project('%@3\nN1: RD X0.0\nPUSH\nAND X0.1\nWRT R0.0\nPOP\nAND X0.2\nWRT A0.0\n%')
        self.assertIn('(X0.0 AND X0.2)',diagnose(d,'A0.0'))
    def test_inline_comment(self):
        d=self.project('%@3\nN1: RD X0.0 ; (* symbolic comment\nWRT A0.0\n%')
        self.assertIn('WRT A0.0',diagnose(d,'A0.0'))
    def test_timer(self):
        d=self.project('%@3\nN1: RD X0.0\nSUB 24\n1\n500\nWRT A0.0\n%')
        self.assertIn('TMRB(timer=1, preset=500 ms, enable=X0.0)',diagnose(d,'A0.0'))
    def test_movn_range(self):
        d=self.project('%@3\nN1: RD X0.0\nSET A0.0\nN2: RD R1.0\nSUB 45\n2\nA0\nR100\n%')
        self.assertEqual([src for _,src in matching_transfers(d,'R101.7')],['A1.7'])
        self.assertEqual(list(matching_transfers(d,'R102.0')),[])
        self.assertIn('R100.0 ← A0.0',diagnose(d,'R100.0'))
        self.assertIn('SET A0.0',diagnose(d,'R100.0'))
    def test_hmi_mapping(self):
        d=self.project('%@2\nR1.0 CUSTOM_ALARM\n%@3\nRD X0.0\nWRT R1.0\n%')
        self.assertTrue(any(r['address']=='R1.0' for r in signal_rows(d,True)))
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'hmi.csv';p.write_text('number,message,address\n42,Custom, R0001.0\n')
            mapped=add_hmi_csv(d,p)
            self.assertEqual(mapped['hmi_alarms'][0]['address'],'R1.0')
            self.assertEqual(mapped['hmi_alarms'][0]['number'],'42')
    def test_normalization(self):
        self.assertEqual(canon('r0001.0'),'R1.0')
if __name__=='__main__':unittest.main()


class MixedEncodingTest(unittest.TestCase):
    def test_mixed_utf8_and_ansi_lines(self):
        import tempfile, os
        raw=("R1.0 X1 $1 'ZUR\u00dcCK'\n").encode('utf-8')+("R1.1 X2 $1 'ZUR\u00dcCK'\n").encode('cp1252')
        with tempfile.NamedTemporaryFile(delete=False,suffix='.txt') as f: f.write(raw); name=f.name
        try:
            text,_=read_source(name)
            self.assertEqual(text.count('ZUR\u00dcCK'),2)
            self.assertNotIn('\u00c3',text)
        finally: os.unlink(name)
