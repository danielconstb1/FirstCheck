import tempfile,unittest
from pathlib import Path
from diagnostics import compile_project,matching_transfers,transfers
from system_bits import StatusIndex,status_matches
from summary_view import concise

class UsageTests(unittest.TestCase):
    def index(self,body):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'demo.txt'
            p.write_text('%@3\n'+body+'\n%@4\nA0.0 2001 Spare\nA0.1 2002 Test\nA1.0 2009 Other\n%')
            data=compile_project([p],'Synthetic')
        return StatusIndex(data,matching_transfers,transfers)
    def test_individual_vs_bulk(self):
        s=self.index('N1: RD R9091.1\nSUB 45\n2\nA0\nR100\nN2: RD A0.1\nWRT R10.1')
        self.assertEqual(s.status({'address':'A0.0'}),'Unused')
        self.assertEqual(s.status({'address':'A1.0'}),'Unused')
        self.assertEqual(s.status({'address':'A0.1'}),'Unresolved')
        row=next(a for a in s.data['alarms'] if a['address']=='A0.1')
        self.assertIn('INDIVIDUAL REFERENCES',concise(s.data,row,matching_transfers,transfers))
        self.assertIn('N2',concise(s.data,row,matching_transfers,transfers))
        self.assertEqual(s.status({'address':'A0.0','type':'HMI mapping (user supplied)'}),'Unresolved')
        self.assertEqual(s.status({'address':'A0.0','picture_row':1}),'Unverified')
    def test_incoming_copy_or_reset(self):
        s=self.index('N1: RD R9091.1\nSUB 43\nR100\nA0\nN2: RD R10.0\nRST A1.0')
        self.assertEqual(s.status({'address':'A0.1'}),'Byte copy')
        self.assertEqual(s.status({'address':'A1.0'}),'Unresolved')
    def test_shared_clear_vs_unknown_indirect(self):
        init='N1: RD R9091.1\nSUB 40\n1\n0\nR196\n'
        xm='N2: RD R9091.1\nRD.STK R9091.0\nRD.STK R9091.1\nSUB 35\n1\nR590\nA0\nR196\nR592\nWRT R899.2'
        s=self.index(init+xm)
        self.assertEqual(s.status({'address':'A1.0'}),'Unused')
        self.assertIn('N2',s.usage.explanation('A1.0'))
        s=self.index(xm)   # possible indirect write to the byte: ignored by the bit-level rule
        self.assertEqual(s.status({'address':'A1.0'}),'Not referenced')
        s=self.index(init+xm+'\nN3: RD R10.0\nWRT R196.1')
        self.assertEqual(s.status({'address':'A1.0'}),'Not referenced')
    def test_unknown_byte_range(self):
        s=self.index('N1: RD R9091.1\nSUB 57\nA0\nWRT R10.0')
        self.assertEqual(s.status({'address':'A1.0'}),'Not referenced')
    def test_old_database_and_filters(self):
        s=self.index('N1: RD R10.0\nWRT R10.1')
        self.assertEqual(s.status({'address':'A0.0'}),'Unused')
        s.data.pop('network_records')
        s=StatusIndex(s.data,matching_transfers,transfers)
        self.assertEqual(s.status({'address':'A0.0'}),'Not referenced')
        for status in ('Direct','Unresolved','Byte copy','Unverified'):
            self.assertTrue(status_matches('In use',status))
        for status in ('Unused','Disabled by logic'):
            self.assertFalse(status_matches('In use',status))
            self.assertTrue(status_matches('All statuses',status))
            self.assertTrue(status_matches(status,status))

    def test_not_referenced_like_cross_reference(self):
        s=self.index('N1: RD R10.0\nWRT R10.1')
        self.assertEqual(s.status({'address':'R20.0'}),'Not referenced')
        self.assertFalse(status_matches('In use','Not referenced'))
        s=self.index('N1: RD R10.0\nWRT R10.1\nN2: RD R10.0\nSUB 43\nR20\nR30')   # byte use is ignored
        self.assertEqual(s.status({'address':'R20.0'}),'Not referenced')
        s=self.index('N1: RD R10.0\nWRT R10.1\nN2: RD R10.2\nSUB 40\n1\n0\nR20')   # start-up zero clear only
        self.assertEqual(s.status({'address':'R20.0'}),'Not referenced')
        s=self.index('N1: RD R20.0\nWRT R10.1')   # read but never written
        self.assertEqual(s.status({'address':'R20.0'}),'Unresolved')
if __name__=='__main__':unittest.main()
