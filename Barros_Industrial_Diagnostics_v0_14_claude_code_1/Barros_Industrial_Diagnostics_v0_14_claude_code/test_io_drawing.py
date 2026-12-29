import unittest
from schematic_import import map_to_ladder, IO_ADDR, NOT_DESC
from diagnostics import io_rows, io_usage, io_summary

def project():
    ref=lambda a,k,ins,deps=(),cond='': dict(address=a,kind=k,file='m',line=1,net='@1',instruction=ins,condition=cond,dependencies=list(deps),partial=False,source='',block='P1')
    return {'symbols':{'R100.0':"iMopEStop 'MOP: Estop actuated'",'X8.2':"iSafe 'safe speed'",'R1100.2':"qLedMaOn 'Machine on'",'R200.1':"x 'used'"},
            'refs':[ref('R100.0','read','RD R100.0'),ref('R887.7','write','SET R887.7',['R100.0'],'R100.0'),ref('X8.2','read','RD X8.2'),ref('R200.1','read','RD R200.1')],
            'functions':[{'file':'m','line':5,'net':'@5','code':'45','name':'MOVN','input_partial':False,'condition':'E0.1','dependencies':[],
                          'params':[{'line':6,'value':'50'},{'line':7,'value':'R1300'},{'line':8,'value':'R100'}],'block':'P1156'}],
            'alarms':[{'address':'R887.7','number':'700239','message':'Nödstopp på huvudpanel intryckt +MOP-SN1'}]}

def transfers(data):
    for f in data['functions']:
        yield {'function':f,'count':50,'src_area':'R','src_base':1300,'dst_area':'R','dst_base':100}

def entry(a,text,device='',reserve=False):
    return {'address':a,'drawing_address':a,'text':text,'device':device,'sheet':'720','pdf_page':152,'reserve':reserve,'source':'d.pdf','module':''}

class IoTests(unittest.TestCase):
    def test_mapping_rules(self):
        d=project()
        e={k:entry(k,t) for k,t in [('1X100.0','Nödstopp'),('1X8.2','Säker hastighet'),('1Y100.2','Maskin inkopplad'),('3X10.0','Kontaktor'),('1X150.0','x')]}
        m,u=map_to_ladder(e,d,transfers)
        self.assertEqual(m['R100.0']['drawing_address'],'1X100.0'); self.assertIn('R1300 -> R100',m['R100.0']['rule'])
        self.assertIn('X8.2',m); self.assertIn('R1100.2',m)
        self.assertEqual({x['drawing_address'] for x in u},{'3X10.0','1X150.0'})
    def test_description_filter(self):
        self.assertTrue(NOT_DESC.search('8 POINT')); self.assertTrue(NOT_DESC.search('VERSAPOINT INPUT')); self.assertFalse(NOT_DESC.search('Nödstopp'))
    def test_summary_lists_alarms(self):
        d=project(); e={'1X100.0':entry('1X100.0','Nödstopp huvudpanel påverkad','-SN1')}
        m,u=map_to_ladder(e,d,transfers); d['schematic']=m; d['schematic_unmapped']=u
        rows=io_rows(d); s=io_summary(d,rows[0],io_usage(d))
        self.assertIn('-SN1',s); self.assertIn('700239',s); self.assertIn('iMopEStop',s)
    def test_natural_order_and_notes(self):
        from diagnostics import io_note
        d=project(); e={k:entry(k,t) for k,t in [('1X100.0','Nödstopp'),('1X8.2','Säker hastighet'),('3X10.0','Kontaktor'),('1X150.0','Givare'),('1X150.1','Reserv')]}
        e['1X150.1']['reserve']=True
        m,u=map_to_ladder(e,d,transfers); d['schematic']=m; d['schematic_unmapped']=u
        rows=io_rows(d)
        self.assertEqual([r['number'] for r in rows],['1X8.2','1X100.0','1X150.0','1X150.1','3X10.0'])
        notes={r['number']:io_note(r) for r in rows}
        self.assertEqual(notes['3X10.0'],'other PMC / DCS'); self.assertEqual(notes['1X150.0'],'wired, not found in ladder'); self.assertEqual(notes['1X150.1'],'reserve')
if __name__=='__main__':unittest.main()
