import tempfile, unittest
from pathlib import Path
from symbolic_import import convert, is_symbolic
from diagnostics import compile_project, add_message_texts

SAMPLE = """%@A
%@2-D
iDoor                   R100.0:BOOL
$1 'Door closed'
$2 'Tuer zu'
OVAlarm0001             R6446.0:BOOL
$1 '700200 Timeout door'
vLocal                  R:BOOL
$1 'Local helper'
qLamp                   R200.1:BOOL
$1 'Lamp'
%
%@3-D
FC10_Door      SP                              ;<P1010   > "Door manager"
               RD        iDoor                 ;<R100.0  > "Door closed"
               PUSH      
               AND       qLamp                 ;<R200.1  > "Lamp"
               WRT       vLocal                ;<R       > "Local helper"
               POP       
               AND.NOT   vLocal                ;<R       > "Local helper"
               SET       OVAlarm0001           ;<R6446.0 > "700200 Timeout d               RD        iDoor                 ;<R100.0  > "Door closed"
               WRT       qLamp                 ;<R200.1  > "Lamp"
               $FB_ARGIN
               $ARG1_BEGIN
               RD        iDoor                 ;<R100.0  > "Door closed"
               WRT       EN                    ;
               $END_ARG1
               $END_FB_ARGIN
               $FB_CALL  Inst1 FB1_CHECK       ;"CHECK"
               $FB_DEF
                 $FB_IN
                 EN BOOL
                 $END_FB_IN
               $END_FB_DEF
               $FB_ARGOUT
               $ARG2     qLamp                 ;<R200.1  > "Lamp"
               $END_FB_ARGOUT
               SPE       
%
"""

class SymbolicTests(unittest.TestCase):
    def test_detect_and_convert(self):
        self.assertTrue(is_symbolic(SAMPLE))
        lines, extra = convert(SAMPLE)
        code = [c for _, s, c, _ in lines if s == '3']
        self.assertIn('RD R100.0', code)
        self.assertIn('SET R6446.0', code)
        self.assertIn('WRT R200.1', code)            # instruction glued to a cut comment is recovered
        self.assertEqual(extra['merged'], 1)
        self.assertTrue(any(c.startswith('WRT VL') for c in code))   # local symbol, virtual address
        self.assertEqual(extra['fb_writes'][0]['address'], 'R200.1')
        self.assertEqual(extra['fb_writes'][0]['deps'], ['R100.0'])

    def test_compile_symbolic_project(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'mag.txt'; p.write_text(SAMPLE, encoding='cp1252')
            data = compile_project([p], 'MAG test')
            alarm = next(a for a in data['alarms'] if a['address'] == 'R6446.0')
            self.assertEqual(alarm['number'], '700200')
            w = next(r for r in data['refs'] if r['address'] == 'R6446.0' and r['kind'] == 'write')
            self.assertIn('R100.0', w['condition']); self.assertIn('NOT VL', w['condition'])
            self.assertEqual(w['block'], 'P1010 — FC10_Door')
            fb = [r for r in data['refs'] if r['address'] == 'R200.1' and r['instruction'].startswith('FB OUTPUT')]
            self.assertTrue(fb and fb[0]['partial'])
            x = Path(d) / 'm.msgxml'
            x.write_text('<?xml version="1.0" encoding="UTF-16"?><FANUCPictureMsg><Sheet name="2ND"><Row Count="1"><Number>1</Number><Bit>0</Bit><Message>700200 Timeout dörr</Message></Row></Sheet></FANUCPictureMsg>', encoding='utf-16')
            data = add_message_texts(data, [x])
            alarm = next(a for a in data['alarms'] if a['address'] == 'R6446.0')
            self.assertEqual(alarm['message'], 'Timeout dörr')

    def test_functional_instruction_consumes_stack(self):
        text = SAMPLE.replace("               SPE       \n", """               RD        iDoor                 ;<R100.0  > "Door closed"
               RD.STK    qLamp                 ;<R200.1  > "Lamp"
               NUME      
                         0
               RD        iDoor                 ;<R100.0  > "Door closed"
               WRT       qLamp                 ;<R200.1  > "Lamp"
               SPE       
""")
        lines, _ = convert(text)
        code = [c for _, s, c, _ in lines if s == '3']
        k = code.index('SUB 23')
        self.assertTrue(code[k + 2].startswith('@'))   # next RD starts a new rung

if __name__ == '__main__': unittest.main()
