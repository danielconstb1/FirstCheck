import tempfile, unittest
from pathlib import Path
from schematic_import import parse_csv, describe, _cp437, _rows
from summary_view import concise
from diagnostics import matching_transfers, transfers

class SchematicTests(unittest.TestCase):
    def test_eplan_dos_characters(self):
        self.assertEqual(_cp437('S\x8eNDARE K\x99-MAX \x8fTER'),'SÄNDARE KÖ-MAX ÅTER')

    def test_rows_group_by_height_and_order_by_x(self):
        rows=_rows([(100.0,300,'B'),(100.4,50,'A'),(80,10,'C')])
        self.assertEqual([r[2] for r in rows],['A B','C'])

    def test_csv_import_and_reserve(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'io.csv'
            p.write_text('address;module;device;sheet;text;pdf_page\nr1381.1;-AI1381;-B1381.1;323.2;STOPP 2 STÄNGD;166\nR1383.2;-AQ1383;;325.5;RESERV;167\n',encoding='cp1252')
            e=parse_csv(p)
        self.assertEqual(e['R1381.1']['pdf_page'],166)
        self.assertFalse(e['R1381.1']['reserve']); self.assertTrue(e['R1383.2']['reserve'])
        self.assertIn('-B1381.1',describe(e['R1381.1'])); self.assertIn('PDF page 166',describe(e['R1381.1']))

    def test_csv_rejects_non_bit_address(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.csv'; p.write_text('address,text\nR1381,byte only\n',encoding='utf-8')
            with self.assertRaises(ValueError): parse_csv(p)

    def test_summary_shows_field_and_reserve(self):
        ref=lambda a,k,ins,cond='',deps=None: dict(address=a,kind=k,file='m',line=1,net='N1',instruction=ins,condition=cond,dependencies=deps or [],partial=False,source='',block='P1')
        data={'machine':'T','symbols':{},'alarms':[],'functions':[],
              'refs':[ref('A1.0','write','SET A1.0','(R1.0 AND NOT R2.0)',['R1.0','R2.0'])],
              'schematic':{'R2.0':{'address':'R2.0','module':'-AI2','device':'-B2.0','sheet':'10.1','text':'DOOR CLOSED','pdf_page':5,'reserve':False},
                           'R1.0':{'address':'R1.0','module':'-AQ1','device':'','sheet':'11.1','text':'RESERV','pdf_page':6,'reserve':True}},
              'schematic_source':{'name':'drawing.pdf'}}
        row={'address':'A1.0','number':'1001','message':'X'}
        out=concise(data,row,matching_transfers,transfers)
        self.assertIn('FIELD: DOOR CLOSED | -B2.0, module -AI2 | sheet 10.1 (PDF page 5)',out)
        self.assertIn('RESERVE in drawing',out)
        self.assertIn('Drawing: drawing.pdf',out)

if __name__=='__main__':unittest.main()
