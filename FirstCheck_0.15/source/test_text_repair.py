import unittest
from text_repair import build_vocab, repair, LOST

class RepairTests(unittest.TestCase):
    def test_common_words_and_compounds(self):
        v=build_vocab()
        self.assertEqual(repair(f'BF Sl{LOST} p{LOST} styrsp{LOST}nning',v),'BF Slå på styrspänning')
        self.assertEqual(repair(f'Givarst{LOST}rning',v),'Givarstörning')
    def test_machine_vocabulary_wins(self):
        v=build_vocab(['Mätslid SP1 bak'])
        self.assertEqual(repair(f'M{LOST}tslid SP1',v),'Mätslid SP1')
    def test_unknown_word_is_left_unchanged(self):
        v=build_vocab()
        self.assertEqual(repair(f'Xq{LOST}zk',v),f'Xq{LOST}zk')
    def test_german_comment_uses_german_letters(self):
        from text_repair import repair_symbol
        vs={'sv':build_vocab(),'de':build_vocab(lang='de')}
        d=repair_symbol(f"OVAlarm1 '701000 Sp{LOST}nnfixtur st{LOST}rning' '701000 K{LOST}hlmittel {LOST}berlast'",vs)
        self.assertEqual(d,"OVAlarm1 '701000 Spännfixtur störning' '701000 Kühlmittel Überlast'")
    def test_machine_terms_break_ties(self):
        v=build_vocab()
        self.assertEqual(repair(f'Inl{LOST}sningssp{LOST}rr',v),'Inläsningsspärr')
        self.assertEqual(repair(f'BF K{LOST}r till utg{LOST}ngsl{LOST}ge',v),'BF Kör till utgångsläge')
if __name__=='__main__':unittest.main()
