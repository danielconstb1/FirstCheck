"""Siemens reader with a small invented program. No machine data in this file."""
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import alarm_parts, diagnostics as d, grob_drawing, ladder_view, machine_db, nc_alarms, parts_db, s7_import, s7_logic, sectors
from s7_code import Ins, s5time
from s7_project import Block, Declaration
from summary_view import concise, signal_info
from system_bits import constant_condition, load_project_constants

def ins(op, area='', n=0, bit=None, width='X', at=0, **k):
    return Ins(at, 2, op, area, n, bit, width, k.get('reg'), k.get('target'), k.get('params'))

def numbered(code): return [i._replace(at=k * 2) for k, i in enumerate(code)]

class FakeProject:
    """OB1 calls FC1. Network 1 of FC1: alarm = NOT I0.0 AND T1; network 2: T1 = I0.1, 5 s."""
    def __init__(self):
        self.symbols = {'I0.0': ('+M-1BG0.0:4', 'Door closed', 'BOOL'), 'T1': ('t_door', "It's late", 'TIMER'), 'M0.1': ('m_stat1', 'Status 1', 'BOOL'), 'FC1': ('FC_FAULT', '', 'FC 1')}
        self.types = {}; self.warnings = []; self.instance = {}; self.blocks = {}
        ob = [ins('SET'), ins('S', 'M', 0, 1), ins('UC', 'FC', 1, params=[]), ins('BE')]
        fc = [ins('OPN', 'DB', 2, width='W'), ins('AN', 'I', 0, 0), ins('A', 'T', 1), ins('A', 'M', 0, 1), ins('S', 'DB', 4, 0),
              ins('A', 'I', 0, 1), ins('L', 'const', (0x0C, 0x2005)), ins('SD', 'T', 1),
              ins('L', 'I', 2, width='B'), ins('T', 'M', 10, width='B'), ins('A', 'M', 10, 3), ins('=', 'Q', 1, 0), ins('BE')]
        for kind, n, code in (('OB', 1, ob), ('FC', 1, fc)):
            b = Block.__new__(Block); b.name = f'{kind}{n}'; b.kind = kind; b.number = n; b.protected = False; b.title = ''; b.declaration = Declaration(''); b.network_titles = ['Door fault']; b.lengths = []
            b.code = numbered(code); self.blocks[b.name] = b
    def db_layout(self, n):
        return {(4, 0): ('X_004_0_A_700001', 'Door open', 'BOOL'), (4, 1): ('X_004_1_A_700002', 'Never used', 'BOOL'), (4, 2): ('X_004_2_A_000000', '', 'BOOL')} if n == 2 else {}

def data(texts=None): return s7_import.program_data('SV00001', FakeProject(), texts or {})

class SiemensTests(unittest.TestCase):
    def setUp(self): self.addCleanup(load_project_constants, None)

    def test_only_the_activated_alarm_is_direct(self):
        x = data(); st = d.StatusIndex(x, d.matching_transfers, d.transfers)
        self.assertEqual([(a['number'], st.status(a)) for a in x['alarms']], [('700001', 'Direct'), ('700002', 'Not referenced')])
        self.assertEqual(x['constants'], {'M0.1': True})

    def test_condition_and_summary(self):
        x = data(); st = d.StatusIndex(x, d.matching_transfers, d.transfers); text = concise(x, x['alarms'][0], d.matching_transfers, d.transfers)
        self.assertIn('Activation condition: NOT I0.0 AND T1 AND M0.1', text); self.assertIn('I0.0       alarm when 0', text); self.assertIn('SIMATIC Manager', text); self.assertNotIn('LADDER-III', text)
        self.assertIn('Network 1: Door fault', text)

    def test_ladder_is_drawn_from_the_decoded_program(self):
        x = data(); item = ladder_view.candidates(x, x['alarms'][0], d.matching_transfers, d.transfers)[0]
        self.assertEqual(ladder_view.addresses_of(item['graph']['expr']), ['I0.0', 'T1', 'M0.1']); self.assertEqual(item['graph']['coils'][0]['op'], 'SET')
        timer = ladder_view.candidates(x, {'address': 'T1'}, d.matching_transfers, d.transfers)[0]['graph']['expr']
        self.assertEqual(timer[1][1], ('func', 'on delay', ['5S'])); self.assertEqual(ladder_view.addresses_of(timer), ['I0.1'])

    def test_output_without_condition(self):
        x = data(); g = ladder_view.candidates(x, {'address': 'M0.1'}, d.matching_transfers, d.transfers)[0]['graph']
        self.assertEqual(g['expr'], ('const', True)); self.assertEqual(ladder_view.addresses_of(g['expr']), []); self.assertEqual(ladder_view.dimensions(g['expr']), (ladder_view.CELL_W, ladder_view.CELL_H))

    def test_byte_transfer_keeps_the_bit(self):
        x = data(); w = [r for r in x['refs'] if r['address'] == 'M10.3' and r['kind'] == 'write']
        self.assertEqual([(r['instruction'], r['condition']) for r in w], [('COPY M10.3', 'I2.3')])
        self.assertEqual(ladder_view.candidates(x, {'address': 'M10.3'}, d.matching_transfers, d.transfers)[0]['graph']['coils'][0]['op'], 'COPY')

    def test_a_bit_changed_by_a_byte_write_is_not_constant(self):
        p = FakeProject(); code = p.blocks['OB1'].code; code[2:2] = [ins('L', 'const', (0x03, 0)), ins('T', 'M', 0, width='B')]
        p.blocks['OB1'].code = numbered(code); p.symbols['M0.1'] = ('m_x', 'Selection', 'BOOL'); self.assertEqual(s7_import.program_data('SV00001', p, {})['constants'], {})

    def test_translation_only_when_the_english_text_is_the_same(self):
        name = 'X_004_0_A_700001'
        a = data({'SWE': {name: 'Dörr öppen'}, 'ENG': {name: 'Door open'}})['alarms'][0]; self.assertEqual((a['message'], a['raw_message']), ('Dörr öppen', 'Door open'))
        a = data({'SWE': {name: 'Hydraulik av'}, 'ENG': {name: 'Hydraulics off'}})['alarms'][0]; self.assertEqual(a['message'], 'Door open'); self.assertNotIn('translations', a)

    def test_project_text_in_german(self):
        name = 'X_004_0_A_700001'; a = data({'SWE': {name: 'Dörr öppen'}, 'ENG': {name: 'The gate'}, 'GER': {name: 'Door open'}})['alarms'][0]
        self.assertEqual((a['message'], a['translations']), ('Dörr öppen', {'SWE': 'Dörr öppen', 'ENG': 'The gate', 'GER': 'Door open'}))
        a = data({'SWE': {name: 'Dörr öppen'}, 'ENG': {name: 'Dörr öppen'}, 'GER': {name: 'Door open'}})['alarms'][0]; self.assertEqual(a['translations'], {'SWE': 'Dörr öppen', 'GER': 'Door open'})

    def test_condition_syntax(self):
        x = data(); load_project_constants(x)
        self.assertIs(constant_condition('DB2.DBX4.0 AND NOT M0.1'), False); self.assertIsNone(constant_condition('[MW4 == 3] AND M0.1')); self.assertIs(constant_condition('[MW4 == 3] AND NOT M0.1'), False)
        self.assertIs(constant_condition('NEVER'), False); self.assertIsNone(constant_condition('FC32#i_on AND T5'))
        self.assertEqual(ladder_view.parse_condition('NOT DB21.DBX6.1 AND FC32#i_on'), ('series', [('contact', 'DB21.DBX6.1', True), ('contact', 'FC32#i_on', False)]))
        self.assertEqual(ladder_view.addresses_of(('func', '==', ['MW4', 'W#16#3'])), ['MW4'])

    def test_origin_of_a_signal_without_writer(self):
        x = data(); self.assertIn('SINUMERIK', signal_info(x, 'DB21.DBX6.1')); self.assertIn('not found in the drawing', signal_info(x, 'I0.1')); self.assertNotIn('CNC (NC to PMC)', signal_info(x, 'FC1#a'))

    def test_layout_of_a_declaration(self):
        text = 'STRUCT a : BOOL ; //first\n b : BOOL ; c : INT ; d : ARRAY [1 .. 3 ] OF BOOL ; e : BYTE ; END_STRUCT ;'
        got = {v[0]: k for k, v in Declaration(text).layout({}).items()}
        self.assertEqual([got[n] for n in ('a', 'b', 'c', 'd[2]', 'e')], [(0, 0), (0, 1), (2, None), (4, 1), (6, None)])      # an array ends on a word

    def test_s5time(self): self.assertEqual([s5time(v) for v in (0x2005, 0x0050, 0x1123)], ['5S', '500MS', '12S300MS'])

    def test_logic_rules(self):
        a, b = ('contact', 'A', False), ('contact', 'B', False)
        self.assertEqual(s7_logic.join('series', [a, s7_logic.negate(a)]), s7_logic.FALSE); self.assertEqual(s7_logic.text(s7_logic.negate(('series', [a, b]))), 'NOT A OR NOT B')

class ServerProject(FakeProject):
    """FC1 writes criteria 1 to 3 of diagram DB50 and gives 50 and 126 to the protected FC2. DB50 says: criteria from byte 10 of DB126."""
    def __init__(self, start=10):
        super().__init__(); fc = self.blocks['FC1']
        fc.code = numbered([ins('SET'), ins('=', 'M', 0, 1), ins('OPN', 'DB', 50, width='W'), ins('A', 'I', 0, 0), ins('=', 'DB', 30, 0), ins('A', 'M', 0, 1), ins('=', 'DB', 30, 1), ins('A', 'I', 0, 2), ins('=', 'DB', 30, 2),
            ins('L', 'const', (0x03, 50)), ins('T', 'L', 0, width='W'), ins('L', 'const', (0x03, 126)), ins('T', 'L', 2, width='W'), ins('UC', 'FC', 2, params=[0x87000000, 0x87000010]),
            ins('OPN', 'DB', 126, width='W'), ins('A', 'I', 0, 3), ins('S', 'DB', 0, 0), ins('BE')])
        b = Block.__new__(Block); b.name = 'FC2'; b.kind = 'FC'; b.number = 2; b.protected = True; b.title = ''; b.declaration = Declaration('VAR_INPUT dd_no : INT ; db_fault : INT ; END_VAR'); b.network_titles = []; b.lengths = []; b.code = []
        self.blocks['FC2'] = b; self.db_data = {50: bytes(28) + bytes([start, 0])}
    def db_layout(self, n):
        if n == 50: return {(28, None): ('adress_in_alarmDB', '', 'BYTE'), (29, None): ('criteria_ident', '', 'BYTE')} | {(30, k): (f'criterion_{k + 1:02}', '', 'BOOL') for k in range(3)}
        if n != 126: return super().db_layout(n)
        texts = {(0, 0): ('A', '704000', 'Direct one I0.3'), (10, 0): ('A', '704080', 'Door I0.0 missing'), (10, 1): ('A', '704081', 'Always there'), (10, 2): ('A', '704082', 'Laser: Reserve'), (12, 0): ('A', '704096', 'Nobody sets this'), (12, 1): ('A', '704097', ''), (20, 0): ('M', '705280', '704080'), (10, 3): ('M', '705200', 'Own words: I0.3'), (10, 4): ('M', '705201', 'Another signal I0.4')}
        return {k: (f'X_{k[0]:03}_{k[1]}_{kind}_{number}', text, 'BOOL') for k, (kind, number, text) in texts.items()}

class AlarmServerTests(unittest.TestCase):
    def setUp(self): self.addCleanup(load_project_constants, None)
    def rows(self, start=10):
        x = s7_import.program_data('SV00001', ServerProject(start), {}); st = d.StatusIndex(x, d.matching_transfers, d.transfers)
        return x, {a['number']: (a, st.status(a)) for a in x['alarms'] if a.get('server')}

    def test_link_through_the_address_field(self):
        x, rows = self.rows(); self.assertEqual({n: s for n, (_, s) in rows.items()}, {'704000': 'Direct', '704080': 'Direct', '704081': 'Disabled by logic', '704096': 'Not linked', '705201': 'Not linked'})
        self.assertEqual(rows['704080'][0]['address'], 'DB126.DBX10.0'); self.assertEqual(rows['704000'][0]['twin'], '705200')

    def test_number_126_given_through_another_block(self):
        """The conveyors give 126 to an open block, which hands it to the protected block."""
        class Through(ServerProject):
            def __init__(self):
                super().__init__(); fc = self.blocks['FC1']; code = [i for i in fc.code]; k = next(j for j, i in enumerate(code) if i.op == 'UC')
                b = Block.__new__(Block); b.name = 'FC5'; b.kind = 'FC'; b.number = 5; b.protected = False; b.title = ''; b.declaration = Declaration('VAR_INPUT alarm_db : INT ; END_VAR'); b.network_titles = []; b.lengths = []; self.blocks['FC5'] = b
                b.code = numbered([ins('L', 'const', (0x03, 50)), ins('T', 'L', 0, width='W'), ins('L', '#', 0, width='W'), ins('T', 'L', 2, width='W'), ins('UC', 'FC', 2, params=[0x87000000, 0x87000010]), ins('BE')])
                code[k] = ins('UC', 'FC', 5, params=[0x87000010]); fc.code = numbered(code)
        x = s7_import.program_data('SV00001', Through(), {}); st = d.StatusIndex(x, d.matching_transfers, d.transfers); rows = {a['number']: a for a in x['alarms']}
        self.assertEqual((st.status(rows['704080']), st.status(rows['704096'])), ('Direct', 'Not linked')); self.assertIn('No readable link', concise(x, rows['704096'], d.matching_transfers, d.transfers))

    def test_another_address_gives_no_link(self):
        self.assertEqual(self.rows(100)[1]['704080'][1], 'Not linked'); self.assertEqual(self.rows(255)[1]['704080'][1], 'Not linked')

    def test_screen_and_ladder_show_the_criterion(self):
        x, rows = self.rows(); a = rows['704080'][0]; text = concise(x, a, d.matching_transfers, d.transfers)
        for part in ('Criterion 1 of DB50 (DB50.DBX30.0) is missing', 'Criterion fulfilled when: I0.0', 'FC2', 'operator message 705280'): self.assertIn(part, text)
        item = ladder_view.candidates(x, a, d.matching_transfers, d.transfers)[0]
        self.assertEqual(ladder_view.addresses_of(item['graph']['expr']), ['I0.0']); self.assertIn('protected block', item['where'])
        self.assertTrue(d.row_matches(x, a, '705280'))

class WordProject(FakeProject):
    """Alarms that are switched on with a whole byte or word, by number, or by a protected block with result words."""
    ROWS = {(0, 0): ('750000', 'Drive not ready'), (0, 1): ('750001', ''), (2, 0): ('750016', 'No code carrier'), (4, 0): ('750032', 'Error 1 = no place'), (4, 1): ('750033', 'Error 2 = Reserve'), (4, 2): ('750034', 'Error 3 = place empty'), (4, 3): ('750035', 'Error:'), (6, 0): ('750048', 'Safety M9.1 missing'), (8, 0): ('750064', 'Two sources')}
    def __init__(self):
        super().__init__(); L = lambda n: 0x87000000 | n << 3
        self.blocks['OB1'].code = numbered([ins('SET'), ins('S', 'M', 0, 1), ins('UC', 'FC', 1, params=[]), ins('BE')])
        def block(n, code, declaration='', protected=False):
            b = Block.__new__(Block); b.name = f'FC{n}'; b.kind = 'FC'; b.number = n; b.protected = protected; b.title = ''; b.declaration = Declaration(declaration); b.network_titles = []; b.lengths = []; b.code = numbered(code); self.blocks[b.name] = b
        load, move = (lambda area, n, w: ins('L', area, n, width=w)), (lambda area, n, w: ins('T', area, n, width=w)); db = lambda n, area='DB': ins('OPN', area, n, width='W')
        block(3, [db(50), ins('A', 'I', 0, 0), ins('=', 'DB', 20, 0), load('DB', 20, 'B'), move('#', 0, 'B'), ins('BE')], 'VAR_OUTPUT faults : BYTE ; END_VAR')
        block(4, [], 'VAR_INPUT db_no : INT ; END_VAR\nVAR_OUTPUT\n word1 : WORD ; //DB2-Störungen Kriterien 1-16\n END_VAR', True)
        jump = [ins('A', 'I', 1, 0), ins('JNB', target=0)]
        code = [ins('UC', 'FC', 3, params=[L(0)]), load('L', 0, 'B'), db(126), move('DB', 0, 'B'),
                *jump, db(60, 'DI'), load('DI', 24, 'W'), move('L', 2, 'W'), ins('NOP 0'), ins('A', 'I', 1, 1), ins('JNB', target=0), load('L', 2, 'W'), db(126), move('DB', 2, 'W'), ins('NOP 0'),
                load('const', (3, 0), 'W'), load('L', 4, 'W'), ins('==I'), ins('JC', target=0), load('const', (3, 1), 'W'), ins('-I'), ins('LAR1'), db(126), ins('SET'), ins('S', 'DB', 4, 0, reg='AR1'), ins('NOP 0'),
                db(70), ins('A', 'I', 2, 0), ins('=', 'DB', 30, 0), load('const', (3, 70), 'W'), move('L', 6, 'W'), ins('UC', 'FC', 4, params=[L(6), L(8)]), load('L', 8, 'W'), db(126), move('DB', 6, 'W'),
                *jump, load('DB', 100, 'W'), move('L', 10, 'W'), db(61), load('DB', 100, 'W'), move('L', 10, 'W'), ins('NOP 0'), load('L', 10, 'W'), db(126), move('DB', 8, 'W'), ins('BE')]
        code = numbered(code); ends = [i.at for i in code if i.op == 'NOP 0']
        code = [i._replace(target=next(e for e in ends if e > i.at)) if i.op in ('JNB', 'JC') else i for i in code]; self.db_data = {}
        block(1, []); self.blocks['FC1'].code = code
    def db_layout(self, n):
        if n == 70: return {(30, 0): ('criterion_01', '', 'BOOL')}
        return {k: (f'X_{k[0]:03}_{k[1]}_A_{number}', text, 'BOOL') for k, (number, text) in self.ROWS.items()} if n == 126 else {(3, 1): ('_A_700841', 'Axis overloaded', 'BOOL')} if n == 2 else {}

class WholeWordTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(load_project_constants, None); x = self.x = s7_import.program_data('SV00001', WordProject(), {}); st = d.StatusIndex(x, d.matching_transfers, d.transfers)
        self.status = {a['number']: st.status(a) for a in x['alarms']}; self.alarm = {a['number']: a for a in x['alarms']}
    def writes(self, number): return [(r['instruction'], r['condition'], r['partial']) for r in self.x['refs'] if r['address'] == self.alarm[number]['address'] and r['kind'] == 'write']

    def test_byte_from_the_output_of_a_called_block(self):
        self.assertEqual(self.writes('750000'), [('COPY DB126.DBX0.0', 'DB50.DBX20.0', False)]); self.assertEqual(self.status['750000'], 'Direct'); self.assertNotIn('750001', self.status)      # no text: not listed

    def test_word_kept_in_a_local_word(self):
        self.assertEqual(self.writes('750016'), [('COPY DB126.DBX2.0', 'I1.1 AND DB60.DBX24.0', True)]); self.assertEqual(self.status['750064'], 'Not linked')      # two sources: not guessed

    def test_error_number_sets_the_bit(self):
        self.assertEqual([(n, self.writes(n)[0][:2]) for n in ('750032', '750034')], [('750032', ('SET DB126.DBX4.0', '[FC1#L4 == 1]')), ('750034', ('SET DB126.DBX4.2', '[FC1#L4 == 3]'))])
        self.assertEqual({n: self.status.get(n) for n in ('750032', '750033', '750034')}, {'750032': 'Direct', '750033': None, '750034': 'Direct'}); self.assertEqual(self.writes('750035'), [])
        item, = ladder_view.candidates(self.x, self.alarm['750034'], d.matching_transfers, d.transfers); self.assertEqual(item['graph']['expr'], ('func', '==', ['FC1#L4', '3']))

    def test_result_word_of_a_protected_block(self):
        self.assertEqual(self.writes('750048'), [('FB OUTPUT FC4 alarm', 'FB_INTERNAL(DB70.DBX30.0)', True)]); text = concise(self.x, self.alarm['750048'], d.matching_transfers, d.transfers); self.assertIn('Criterion fulfilled when: I2.0', text)

    def test_short_name_of_an_alarm_bit(self): self.assertEqual(self.status['700841'], 'Not referenced')

class NcAlarmTests(unittest.TestCase):
    CODE = '''%_N_LOADER_C3_SPF
N100 PROC LOADER_C3
N200 IF(DBI_new==TRUE)
N300    IF(tNum>0) ; "note"
N400       ;>> undefine position
N500       WHEN TRUE DO SETAL(66538) DBO_C3
N600    ELSE
N700       WHEN($AC_TIME>2)AND(I_CLOSED==FALSE) DO SETAL(67560) DBO_C3
N800    ENDIF
N900 ENDIF
N950 IF tNum==1 GOTOF LAB
;N960 SETAL(66999)
N970 SETAL(66538)
'''
    def rows(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); (t / 'NC').mkdir(); (t / 'NC' / 'A.ARC').write_text(self.CODE, 'cp1252'); (t / 'NC' / 'B.ARC').write_text(self.CODE.replace('LOADER_C3_SPF', 'LOADER_C3_OLD_SPF'), 'cp1252')
            (t / 'NC' / 'D.ARC').write_text("%_N_MMAC_DEF\nN10 DEFINE DBI_new AS ($A_DBB[32] B_AND 'B00001000')/8 ; x\n", 'cp1252')
            (t / 'oem_alarms_sve.ts').write_text('<source>66538/NCK</source>\n<translation>Gripare &gt; E-axel ==&gt;&gt; Kanal %1 sats %2</translation>', 'utf-8')
            return nc_alarms.read(t / 'NC', t, [(4, ('DB', 209, 0, 150), 0, 'FC209', 'Network 2'), (3, ('DB', 209, 200, 50), 200, 'FC212', 'Network 4')])

    def test_places_and_conditions(self):
        a, b = self.rows(); self.assertEqual((a['number'], a['message'], a['address'], b['number']), ('66538', 'Gripare > E-axel', 'NC66538', '67560'))
        self.assertEqual([(p['program'], p['n'], p['if'], p['note']) for p in a['nc']], [('LOADER_C3', 'N500', ['(DBI_new==TRUE)', '(tNum>0)'], 'undefine position'), ('LOADER_C3', 'N970', [], '')])
        self.assertEqual((b['nc'][0]['if'][1], b['nc'][0]['when']), ('NOT ((tNum>0))', '($AC_TIME>2)AND(I_CLOSED==FALSE)')); self.assertEqual(a['nc_names'], {'DBI_new': "($A_DBB[32] B_AND 'B00001000')/8"})

    def test_plc_signals_and_values(self):
        f = nc_alarms.plc_address; fast = [(4, ('DB', 209, 0, 150), 0), (3, ('DB', 209, 200, 50), 200), (4, ('DB', 7, 10, 4), 900)]
        self.assertEqual([f(x, fast) for x in ("($A_DBB[32] B_AND 'B00001000')/8", '$A_DBB[4]', 'ITOR($A_DBW[902])', '$A_DBB[201]', "($A_DBW[4] B_AND 'B1')", '$A_IN[3]', '$A_DBD[148]')], ['DB209.DBX32.3', 'DB209.DBB4', 'DB7.DBW12', '', '', '', ''])
        self.assertEqual(nc_alarms.values(['N1 DEF REAL eTol=0.2, wait=310.0 ;out', 'N2 DEF INT n=1', 'N3 n=2', 'N4 IF(eTol==3)', 'N5 DEF REAL z=x+1']), {'ETOL': '0.2', 'WAIT': '310.0'})
        a, _ = self.rows(); self.assertEqual(a['nc_plc'], {'DBI_new': 'DB209.DBX32.3'}); text = '\n'.join(nc_alarms.summary_lines(a, {'DB209.DBX32.3': "DB_FAST.DBI_new 'new tool in gripper.'"})); self.assertIn('DB209.DBX32.3  new tool in gripper  (DBI_new)', text); self.assertNotIn('B_AND', text)
        rec = {'file': 'FC77', 'net': 'Network 50', 'start_line': 3, 'block': 'FC77', 'commands': [{'line': 3, 'text': '', 'address': 'DB209.DBX32.3'}], 'graph': {'expr': ('contact', 'I2.0', False), 'coils': [{'address': 'DB209.DBX32.3', 'op': 'WRT', 'line': 3, 'extra': None}]}}
        ref = {'address': 'DB209.DBX32.3', 'kind': 'write', 'file': 'FC77', 'line': 3, 'net': 'Network 50', 'instruction': 'WRT DB209.DBX32.3', 'condition': 'I2.0', 'dependencies': ['I2.0'], 'partial': False, 'source': '', 'block': 'FC77'}
        item, = ladder_view.candidates({'machine': 'SV1', 'symbols': {}, 'refs': [ref], 'network_records': [rec], 'origin': 'Siemens'}, a, d.matching_transfers, d.transfers); self.assertIn('used by this NC alarm: DB209.DBX32.3', item['where'])

    def test_shown_like_the_other_alarms(self):
        x = data(); x['alarms'] += self.rows(); a = x['alarms'][-2]; st = d.StatusIndex(x, d.matching_transfers, d.transfers); self.addCleanup(load_project_constants, None)
        self.assertEqual(st.status(a), 'Direct'); text = concise(x, a, d.matching_transfers, d.transfers); self.assertIn('N500  |  LOADER_C3', text); self.assertIn('not by the PLC', text); self.assertEqual(ladder_view.candidates(x, a, d.matching_transfers, d.transfers), [])

class ComparisonBoxTests(unittest.TestCase):
    def test_operator_between_the_values_and_long_names_cut(self):
        rows = ladder_view.box_lines(('func', '>=', ['FC3405#SP2.BearingFrontTempValueOfTheSpindle', '1']), {})
        self.assertEqual(rows[-2:], [('>=', True), ('1', False)]); self.assertEqual(''.join(t for t, b in rows[:-2]), 'SP2.BearingFrontTempValueOfTheSpindle'); self.assertTrue(all(len(t) <= ladder_view.BOX_CHARS for t, _ in rows))
        self.assertEqual(ladder_view.box_lines(('func', '==', ['MW4', '3']), {'MW4': "mode 'x'"}), [('mode', False), ('MW4', False), ('==', True), ('3', False)])

class DrawingTests(unittest.TestCase):
    def reader(self, *pages):
        r = type('R', (), {})(); r.pages = [None] * len(pages); r.__dict__['_barros_pieces'] = dict(enumerate(pages)); return r

    def test_channels_and_texts_by_column(self):
        page = [(574, 543, 'Ingångar I47.0 - I47.7'), (796, 553, '247'), (78, 435, '-247KF02'), (127, 445, 'I47.0'), (204, 445, 'I47.1'), (282, 445, 'I47.2                 Reserv'), (115, 499, 'EKS ingång 1'), (170, 499, 'Tryck i kylsystemet'), (173, 492, 'inte för högt larm'), (668, 504, '(*)')]
        io = grob_drawing.read_io(self.reader(page), 'x.pdf')
        self.assertEqual([(io[a]['text'], io[a]['reserve']) for a in ('I47.0', 'I47.1', 'I47.2')], [('EKS ingång 1', False), ('inte för högt larm Tryck i kylsystemet', False), ('Reserv', True)])
        self.assertEqual((io['I47.0']['sheet'], io['I47.0']['module'], io['I47.0']['pdf_page']), ('247', '-247KF02', 1))

    def test_parts_list_line(self):
        head = [(574, 543, 'Artikelstycklista el')]; sheet = [(574, 543, 'x'), (796, 553, '270')]
        line = [(278, 499, '1'), (309, 504, '2A'), (309, 497, 'Terminalblock'), (452, 496, 'ET200SP'), (546, 496, '6ES7193-6BP00-0BA0'), (660, 496, 'Siemens'), (35, 495, '+C-270KF01'), (184, 495, '&EFS+C/270.01'), (726, 495, '2462752')]
        rows, printed = grob_drawing.read_parts(self.reader(head + line, sheet)); r = rows[0]
        self.assertEqual((len(rows), printed, r['tag'], r['name'], r['type'], r['supplier'], r['pdf_page']), (1, 1, '+C-270KF01', 'Terminalblock', '6ES7193-6BP00-0BA0', 'Siemens', 2)); self.assertEqual(r['text1'], '2A, ET200SP')

    def test_list_page_without_title_and_twice_printed_number(self):
        line = [(278, 499, '1'), (309, 497, 'Terminalblock'), (546, 496, 'X1'), (35, 495, '+C-1KF01'), (726, 495, '2462752'), (726, 495, '2462752'), (35.2, 34.3, 'Stycklista')]
        rows, printed = grob_drawing.read_parts(self.reader(line)); self.assertEqual((len(rows), printed, rows[0]['article']), (1, 1, '2462752'))

    def test_name_of_the_machine(self):
        self.assertEqual(grob_drawing.operation(self.reader([(345, 564, 'OP0110.1')])), 'OP110.1'); self.assertEqual(grob_drawing.operation(self.reader([(210, 549.4, 'Bansys'), (230, 549.4, 'tem')])), 'Conveyor')

    def test_group_of_a_foreign_name_comes_from_the_same_article(self):
        a = {'article': '5', 'grp': 'Terminals'}; b = {'article': '5', 'grp': parts_db.OTHER}; c = {'article': '6', 'grp': parts_db.OTHER}
        parts_db.group_by_article([('A', [a], 1), ('B', [b, c], 2)]); self.assertEqual((b['grp'], c['grp']), ('Terminals', parts_db.OTHER))

class SectorTests(unittest.TestCase):
    def test_each_machine_database_has_its_own_parts(self):
        self.assertEqual(sectors.parts_for(Path('x') / 'barros_ch3.sqlite3').name, 'barros_ch3_parts.sqlite3'); self.assertEqual(sectors.parts_for(Path('x') / 'machines.sqlite3').name, 'barros_parts.sqlite3')

    def test_ch3_database_round_trip(self):
        x = data(); x['operation'] = 'OP1'
        with tempfile.TemporaryDirectory() as t:
            db = Path(t) / 'barros_ch3.sqlite3'; row = ('SV00001', 'OP1', 'GROB', 'Siemens', 2, 1, 0, 0, '', '2026-01-01', machine_db._pack(x))
            machine_db.write_db([(row, [], [('SV00001', '700001', 'DB2.DBX4.0', 'Direct', 'Door open', 'Siemens')], [])], db)
            got = machine_db.load_machine('SV00001', db); self.assertEqual(Path(got['parts_db']).name, 'barros_ch3_parts.sqlite3'); self.assertEqual(alarm_parts.index('SV00001', got['parts_db']), ({}, {}))
            self.assertEqual(machine_db.find_alarms(machine_db.alarm_index(db), '700001')[0][0]['name'], 'OP1')

    def test_sector_screen_only_when_there_is_a_choice(self):
        with patch.object(sectors, 'available', return_value=[sectors.SECTORS[0]]): self.assertIs(d.choose_sector(), sectors.SECTORS[0])
        with patch.object(d, 'choose_sector', side_effect=[sectors.SECTORS[0], sectors.SECTORS[1]]), patch.object(d, 'run_window', side_effect=[True, False]) as w:
            d.gui(); self.assertEqual([c.args[0].name for c in w.call_args_list], ['CH2', 'CH3'])

if __name__ == '__main__': unittest.main()
