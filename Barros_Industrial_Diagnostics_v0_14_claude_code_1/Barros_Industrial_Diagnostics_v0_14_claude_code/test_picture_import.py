import unittest,tempfile
from pathlib import Path
from diagnostics import compile_project,add_picture,parse_blocks,diagnose
from picture_import import bit_offset,picture_rows
class PictureTests(unittest.TestCase):
    def prepare(self,folder,count=0,start='R0.0'):
        p=Path(folder)
        (p/'SymbolFile.csv').write_text('ALARMSTART,R100.3,BOOL,\n')
        (p/'Screen.xml').write_text(f'<FANUCPicture><FPHistory ObjectID="Alarm"><Action><BitIF>1</BitIF><NumIF>0</NumIF><VTS>VtsData\\Alarms.msgxml</VTS><BlockNum>1</BlockNum><PMC Type="Start" Symbol="Off">{start}</PMC><BitCount>{count}</BitCount></Action></FPHistory></FANUCPicture>')
        (p/'Alarms.msgxml').write_text('<FANUCPictureMsg><Sheet name="ENG"><Row><Number>1</Number><Bit>0</Bit><Message>1234</Message></Row><Row><Number>2</Number><Bit>5</Bit><Message>1235 Alarm</Message></Row></Sheet><Sheet name="2ND"><Row><Number>1</Number><Bit>0</Bit><Message>1234 Fault</Message></Row></Sheet></FANUCPictureMsg>',encoding='utf-16')
        (p/'ladder.txt').write_text('%@3\nN1: RD X0.0\nSET A0.3\nN2: RD R2.0\nSUB 45\n2\nA0\nR100\n%')
        return compile_project([p/'ladder.txt'],'Test')
    def test_offset(self):
        self.assertEqual(bit_offset('R100.3',5),'R101.0')
        self.assertEqual(bit_offset('R100.0',511),'R163.7')
    def test_import_history(self):
        with tempfile.TemporaryDirectory() as t:
            d=add_picture(self.prepare(t),t,parse_blocks('1=ALARMSTART:512'))
            a,b=d['hmi_alarms']
            self.assertEqual(a['address'],'R100.3')
            self.assertEqual(b['address'],'R101.0')
            self.assertEqual(a['activation_refs'][0]['net'],'N1')
            self.assertEqual(a['translations']['2ND'],'1234 Fault')
            self.assertIn('unverified',a['mapping_status'])
            self.assertIn('SET A0.3',diagnose(d,a['address']))
    def test_placeholder_never_maps(self):
        with tempfile.TemporaryDirectory() as t:
            self.prepare(t);rows,_,_=picture_rows(t)
            self.assertTrue(all(not r['address'] for r in rows))
    def test_conflict_never_maps(self):
        with tempfile.TemporaryDirectory() as t:
            self.prepare(t,8,'R200.0');rows,_,_=picture_rows(t,parse_blocks('1=ALARMSTART:8'))
            self.assertTrue(all(not r['address'] for r in rows))
    def test_disabled_block(self):
        with tempfile.TemporaryDirectory() as t:
            self.prepare(t,8,'R100.3')
            with self.assertRaises(ValueError):picture_rows(t,parse_blocks('4=ALARMSTART:8'))
    def test_invalid(self):
        for value in ['1=R0.0:513','1=R0.0:0','1=x:2,1=y:3','2=bad']:
            with self.assertRaises(ValueError):parse_blocks(value)
if __name__=='__main__':unittest.main()
