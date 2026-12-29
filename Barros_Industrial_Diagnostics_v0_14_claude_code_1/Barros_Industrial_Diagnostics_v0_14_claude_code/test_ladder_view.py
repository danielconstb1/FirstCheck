import unittest,tempfile
from pathlib import Path
from diagnostics import compile_project,matching_transfers,transfers
from ladder_view import candidates,parse_rung,draw_ladder
from summary_view import concise
class FakeCanvas:
    def __init__(self):self.calls=[]
    def __getattr__(self,name):
        return lambda *a,**k:self.calls.append((name,a,k))
class LadderTests(unittest.TestCase):
    def compile(self,body):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'source.txt';p.write_text('%@3\n'+body+'\n%')
            return compile_project([p],'Test')
    def test_scope_and_two_coils(self):
        d=self.compile('N1: SUB 71 ; SP\nP23 ;(ALARM_RPC)\nN2: RD R24.0\nAND R1384.3\nAND.NOT R1381.3\nSUB 24\n466\n3000\nSET A36.6\nSET R350.0\nN3: SUB 72\nN4: RD X0.0\nWRT A0.0')
        r=next(r for r in d['refs'] if r['address']=='A36.6')
        self.assertEqual(r['block'],'P23 — ALARM_RPC')
        self.assertEqual(next(r for r in d['refs'] if r['address']=='A0.0')['block'],'')
        row=next(r for r in d['alarms'] if r['address']=='A36.6')
        self.assertIn('P23 — ALARM_RPC',concise(d,row,matching_transfers,transfers))
        items=candidates(d,row,matching_transfers,transfers)
        self.assertEqual(len(items),1)
        graph=items[0]['graph']
        self.assertEqual(graph['expr'][1][-1],('timer','466','3000'))
        self.assertEqual(graph['expr'][1][-2],('contact','R1381.3',True))
        self.assertEqual([c['address'] for c in graph['coils']],['A36.6','R350.0'])
        c=FakeCanvas();draw_ladder(c,items,{})
        self.assertTrue(any(x[0]=='create_text' and x[2].get('text')=='TMRB 466' for x in c.calls))
        self.assertTrue(any(x[0]=='create_text' and x[2].get('text')=='A36.6' for x in c.calls))
    def test_parallel(self):
        r={'commands':[{'line':i,'text':s} for i,s in enumerate(['RD X0.0','RD.STK X0.1','AND X0.2','OR.STK','WRT A0.0'])]}
        g=parse_rung(r);self.assertEqual(g['expr'][0],'parallel');self.assertEqual(g['expr'][1][1][0],'series')
    def test_unsupported_fallback(self):
        d=self.compile('N1: RD X0.0\nSUB 57\nWRT A0.0')
        items=candidates(d,d['alarms'][0],matching_transfers,transfers)
        self.assertIn('error',items[0]);self.assertNotIn('graph',items[0])
    def test_multiple_independent_rungs_rejected(self):
        r={'commands':[{'line':i,'text':s} for i,s in enumerate(['RD X0.0','SET A0.0','RD X0.1','SET A0.1'])]}
        with self.assertRaises(ValueError):parse_rung(r)
    def test_old_db_fallback(self):
        d=self.compile('N1: RD X0.0\nWRT A0.0');d.pop('network_records')
        self.assertEqual(candidates(d,d['alarms'][0],matching_transfers,transfers),[])
    def test_push_pop_output_branches(self):
        r={'commands':[{'line':i,'text':s} for i,s in enumerate(['RD E0.1','PUSH','AND G46.6','WRT R1.0','POP','AND R2.0','AND.NOT E14.3','SET R873.6','SUB 72'])]}
        g=parse_rung(r)
        self.assertEqual(g['expr'],('contact','E0.1',False))
        self.assertEqual(g['coils'][0]['extra'],('contact','G46.6',False))
        self.assertEqual(g['coils'][1]['extra'],('series',[('contact','R2.0',False),('contact','E14.3',True)]))
        c=FakeCanvas();draw_ladder(c,[{'record':{'block':'P1','net':'@1','file':'f','start_line':1},'graph':g,'highlight':{'R873.6'}}],{})
        self.assertTrue(any(x[0]=='create_text' and x[2].get('text')=='R873.6' for x in c.calls))
    def test_nested_push_rejected(self):
        r={'commands':[{'line':i,'text':s} for i,s in enumerate(['RD E0.1','PUSH','AND X1.0','PUSH','WRT R1.0','POP','POP'])]}
        with self.assertRaises(ValueError):parse_rung(r)
    def test_condition_fallback(self):
        from ladder_view import parse_condition
        e=parse_condition('((E0.1 AND (R1.0 OR R2.0)) AND NOT E3.0)')
        self.assertEqual(e,('series',[('contact','E0.1',False),('parallel',[('contact','R1.0',False),('contact','R2.0',False)]),('contact','E3.0',True)]))
        self.assertEqual(parse_condition('TMRB(timer=1, preset=200 ms, enable=R1.0)'),('series',[('contact','R1.0',False),('timer','1','200')]))
        with self.assertRaises(ValueError):parse_condition('FB_INTERNAL(R1.0)')
if __name__=='__main__':unittest.main()
