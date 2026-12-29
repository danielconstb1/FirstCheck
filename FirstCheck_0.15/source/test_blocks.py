"""MAG message blocks opened from their exported body; constants; comparisons."""
import tempfile, unittest
from pathlib import Path
import test_ladder_view as base
from diagnostics import compile_project, matching_transfers, transfers
from ladder_view import candidates, draw_ladder
from symbolic_import import block_bodies

def body(name, extra, prg):
    return f"""$FB_DEF
$FB_NAME {name}
$FB_IN
EN BOOL
{extra}$END_FB_IN
$FB_INOUT
StatusBit BOOL 1 0
Reaction BOOL 1 0
$END_FB_INOUT
$FB_OUT
ENO BOOL
$END_FB_OUT
$FB_EXTERN
mXsHigh BOOL
$1 'Softbus System: always logical 1'
$END_FB_EXTERN
$FB_PRG
{prg}
$END_FB_PRG
$END_FB_DEF
"""
STATUS = body('FC9_Status', 'MSG_Enable BOOL\n', """RD.NOT mXsHigh
RD.STK mXsHigh
NUME
1
Vers
RD mXsHigh
PUSH
AND MSG_Enable
SET StatusBit
POP
SET Reaction""")

def source(block=STATUS):
    return f"""%@A
%@2-D
0                       Z91.0:BOOL
iDoor                   R100.0:BOOL
iLid                    R100.1:BOOL
iEnable                 R100.2:BOOL
OVAlarm0001             R6446.0:BOOL
$1 '700200 Door'
OVAlarm0002             R6446.1:BOOL
$1 '700201 Timer'
OVAlarm0003             R6446.2:BOOL
$1 '700202 Compare'
OVAlarm0004             R6446.3:BOOL
$1 '700203 Block output'
mReact                  E150.0:BOOL
wCount                  D100:BYTE
%
%@3-0
{block}%
%@3-D
FC10_Door      SP                              ;<P1010   >
               $FB_ARGIN
               $ARG1_BEGIN
               RD        iDoor                 ;<R100.0  >
               OR.NOT    iLid                  ;<R100.1  >
               WRT       EN                    ;
               $END_ARG1
               $ARG2     iEnable               ;<R100.2  >
               $ARG3     OVAlarm0001           ;<R6446.0 >
               $ARG4     mReact                ;<E150.0  >
               $END_FB_ARGIN
               $FB_CALL  Msg_Door FC9_Status   ;"x"
               $FB_ARGOUT
               $ARG2     OVAlarm0001           ;<R6446.0 >
               $ARG3     mReact                ;<E150.0  >
               $END_FB_ARGOUT
               RD        iDoor                 ;<R100.0  >
               TMRB      
                         0
                         120000
               SET       OVAlarm0002           ;<R6446.1 >
               RD        iDoor                 ;<R100.0  >
               NEB       
                         wCount                ;<D100    >
                         0
               SET       OVAlarm0003           ;<R6446.2 >
               $FB_ARGIN
               $ARG1     iLid                  ;<R100.1  >
               $END_FB_ARGIN
               $FB_CALL  Panel FB7_Panel       ;"x"
               $FB_ARGOUT
               $ARG1_BEGIN
               RD        ACTIV                 ;
               SET       OVAlarm0004           ;<R6446.3 >
               $END_ARG1
               $END_FB_ARGOUT
               SPE       
%
"""

class BlockTests(unittest.TestCase):
    def compile(self, text):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'mag.txt'; p.write_text(text, encoding='utf-8'); return compile_project([p], 'M')

    def items(self, d, a): return candidates(d, next(x for x in d['alarms'] if x['address'] == a), matching_transfers, transfers)

    def write(self, d, a): return [r for r in d['refs'] if r['address'] == a and r['kind'] == 'write']

    def test_proven_block_becomes_a_rung(self):
        d = self.compile(source()); w, = self.write(d, 'R6446.0')
        self.assertEqual(w['condition'], '((R100.0 OR NOT R100.1) AND R100.2)'); self.assertFalse(w['partial'])
        self.assertEqual(self.write(d, 'E150.0')[0]['condition'], '(R100.0 OR NOT R100.1)')   # reaction: without MSG_Enable
        item, = self.items(d, 'R6446.0'); self.assertIn('graph', item)
        c = base.FakeCanvas(); draw_ladder(c, [item], d['symbols'])
        self.assertTrue(any('FC9_Status (Msg_Door)' in k.get('text', '') for _, _, k in c.calls))

    def test_other_address_on_the_output_side(self):
        text = source(); i = text.index('$FB_ARGOUT')
        d = self.compile(text[:i] + text[i:].replace('$ARG2     OVAlarm0001           ;<R6446.0 >', '$ARG2     OVAlarm0005           ;<R6446.4 >', 1))
        self.assertEqual(self.write(d, 'R6446.4')[0]['condition'], '((R100.0 OR NOT R100.1) AND R100.2)')

    def test_block_that_is_not_proven_stays_partial(self):
        for bad in ('JMPB L1', 'RD Other\nSET StatusBit', 'RST StatusBit'):
            d = self.compile(source(STATUS.replace('RD mXsHigh\nPUSH', bad + '\nRD mXsHigh\nPUSH')))
            w, = self.write(d, 'R6446.0'); self.assertTrue(w['partial'], bad); self.assertTrue(w['instruction'].startswith('FB OUTPUT'), bad)

    def test_constant_with_a_symbol_of_the_same_name(self):
        d = self.compile(source()); w, = self.write(d, 'R6446.1')
        self.assertEqual(w['condition'], 'TMRB(timer=0, preset=120000 ms, enable=R100.0)')
        self.assertIn('graph', self.items(d, 'R6446.1')[0])

    def test_comparison_box(self):
        item, = self.items(self.compile(source()), 'R6446.2')
        self.assertEqual(item['graph']['expr'][1][-1], ('func', 'NEB  (not equal)', ['D100', '0']))
        c = base.FakeCanvas(); draw_ladder(c, [item], {}); self.assertTrue(any(k.get('text') == 'NEB  (not equal)' for _, _, k in c.calls))

    def test_output_of_a_block_as_contact(self):
        d = self.compile(source()); w, = self.write(d, 'R6446.3')
        self.assertIn('Panel.ACTIV', d['symbols'][w['condition']]); self.assertIn('graph', self.items(d, 'R6446.3')[0])

if __name__ == '__main__': unittest.main()
