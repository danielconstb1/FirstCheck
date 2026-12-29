import unittest
import tempfile,unittest
from pathlib import Path
from diagnostics import compile_project,matching_transfers,transfers,diagnose
from summary_view import concise,row_matches
from ladder_view import candidates,draw_ladder
from test_ladder_view import FakeCanvas
from system_bits import constant_condition, StatusIndex, status_matches, writer_blocked

class SystemBitTests(unittest.TestCase):
    def project(self,body):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'synthetic.txt'
            p.write_text('%@2\nR9091.0 0\nR9091.1 1\nA0.0 ALM0001\n%@3\n'+body+'\n%@4\nA0.0 2001 Test\n%')
            return compile_project([p],'Test')
    def status(self,d,address='A0.0',**kwargs):
        return StatusIndex(d,matching_transfers,transfers).status({'address':address,**kwargs})
    def test_constants_and_clocks(self):
        self.assertIs(constant_condition('R9091.0'),False)
        self.assertIs(constant_condition('NOT R9091.1'),False)
        self.assertIs(constant_condition('NOT R9091.0'),True)
        for a in ('R9091.5','R9091.6','R10.0','R9091.0 + R1.0','(R9091.0','UNKNOWN'):
            self.assertIsNone(constant_condition(a))
    def test_branches(self):
        for expr,expected in [
            ('(R9091.0 AND R20.0)',False),
            ('(R9091.0 OR R20.0)',None),
            ('((R9091.0 OR R20.0) AND NOT R9091.1)',False),
            ('(R9091.0 OR R9091.1)',True),
            ('NOT (R9091.1 AND R9091.1)',False)]:
            self.assertIs(constant_condition(expr),expected)
    def test_timer(self):
        self.assertIs(constant_condition('TMRB(timer=1, preset=3000 ms, enable=(R9091.0 AND R10.0))'),False)
        self.assertIsNone(constant_condition('TMRB(timer=1, preset=3000 ms, enable=R9091.1)'))
    def test_status_and_summary_graph_trace(self):
        d=self.project('N1: RD R10.0\nAND R9091.0\nSUB 24\n1\n3000\nSET A0.0')
        self.assertEqual(self.status(d),'Disabled by logic')
        self.assertEqual(d['symbols']['R9091.0'],'0')
        a=d['alarms'][0]
        s=concise(d,a,matching_transfers,transfers)
        self.assertIn('DISABLED BY LOGIC',s);self.assertIn('ALWAYS OFF (system) | 0',s)
        self.assertNotIn('alarm when',s);self.assertNotIn('Alarm request when',s)
        self.assertIn('ALWAYS OFF',diagnose(d,'R9091.0'))
        self.assertTrue(row_matches(d,dict(address='R9091.0',number='',message='0'),'always off'))
        canvas=FakeCanvas();draw_ladder(canvas,candidates(d,a,matching_transfers,transfers),d['symbols'])
        self.assertTrue(any('ALWAYS OFF' in k.get('text','') for _,_,k in canvas.calls))
    def test_alternative_activation(self):
        for body in ('N1: RD R9091.0\nOR R10.0\nSET A0.0',
                     'N1: RD R9091.0\nSET A0.0\nN2: RD R10.0\nSET A0.0',
                     'N1: RD.NOT R9091.0\nSET A0.0',
                     'N1: RD R9091.0\nWRT.NOT A0.0',
                     'N1: RD R9091.0\nSUB 57\nSET A0.0',
                     'N1: RD R9091.0\nSET A0.0\nN2: RD R10.0\nSUB 43\nR10\nA0'):
            self.assertEqual(self.status(self.project(body)),'Direct',body)
        self.assertFalse(writer_blocked({'partial':True,'condition':'R9091.0'}))
    def test_filter_statuses(self):
        d=self.project('N1: RD R9091.0\nSET A0.0\nN2: RD R10.0\nWRT A0.1\nN3: RD R10.0\nSUB 43\nA0\nR100')
        self.assertEqual(self.status(d,'A0.0'),'Disabled by logic')
        self.assertEqual(self.status(d,'A0.1'),'Direct')
        self.assertEqual(self.status(d,'A0.2'),'Not referenced')   # byte copied, bit itself unused
        self.assertEqual(self.status(d,'R9091.0'),'System bit')
        self.assertEqual(self.status(d,'R100.0'),'Byte copy')
        self.assertEqual(self.status(d,'R100.0',picture_row=1),'Unverified')
        self.assertEqual(self.status(d,'',picture_row=1),'Unresolved')
        self.assertTrue(status_matches('All statuses','Direct'))
        self.assertFalse(status_matches('Direct','Disabled by logic'))
        self.assertTrue(status_matches('Disabled by logic','Disabled by logic'))

if __name__=='__main__':unittest.main()


class ProjectConstantTests(unittest.TestCase):
    def test_symbol_comment_constants_are_per_project(self):
        from system_bits import load_project_constants, SYSTEM_BITS, constant_condition, system_label
        load_project_constants({'symbols':{'E0.1':"mXsHigh 'Softbus System: always logical 1'",'E0.0':"mXsLow 'Softbus System: Immer logisch 0'",'E5.0':"x 'normal'"}})
        self.assertIs(constant_condition('(E0.0 AND X1.0)'),False)
        self.assertIs(constant_condition('E0.1'),True)
        self.assertIn('per symbol comment',system_label('E0.1'))
        self.assertIsNone(constant_condition('E5.0'))
        load_project_constants({'symbols':{}})   # next project: constants removed, FANUC relays kept
        self.assertNotIn('E0.1',SYSTEM_BITS); self.assertIn('R9091.1',SYSTEM_BITS)
