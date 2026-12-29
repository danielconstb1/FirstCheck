"""TIA Portal reader with a small invented program. No machine data in this file."""
import tempfile, unittest
import xml.etree.ElementTree as ET
from pathlib import Path
import check_list, diagnostics as d, ladder_view, parts_db, tia_drawing, tia_import, tia_logic
from summary_view import plc_name, concise, row_matches, signal_info
from system_bits import ADDRESS, constant_condition, load_project_constants
from tia_project import Members, TiaProject
import re

FLG = 'http://www.siemens.com/automation/Openness/SW/NetworkSource/FlgNet/v3'
def member(name, typ, inside=''): return f'<Member Name="{name}" Datatype="{typ.replace(chr(34), "&quot;")}">{inside}</Member>'
def element(i, text): return f'<Subelement Path="{i}"><Comment><MultiLanguageText Lang="en-GB">{text}</MultiLanguageText></Comment></Subelement>'
def symbol(uid, *names):
    parts = ''
    for n in names:
        n, _, i = n.partition('['); parts += f'<Component Name="{n}">' + (f'<Access Scope="LiteralConstant"><Constant><ConstantType>DInt</ConstantType><ConstantValue>{i[:-1]}</ConstantValue></Constant></Access>' if i else '') + '</Component>'
    return f'<Access Scope="GlobalVariable" UId="{uid}"><Symbol>{parts}</Symbol></Access>'
def rung(title, contacts, coil, op='Coil'):
    """contacts: [(names, negated)] in series -> coil."""
    parts = ''.join(symbol(20 + i, *n) for i, (n, _) in enumerate(contacts)) + symbol(60, *coil)
    parts += ''.join(f'<Part Name="Contact" UId="{40 + i}">' + ('<Negated Name="operand" />' if neg else '') + '</Part>' for i, (_, neg) in enumerate(contacts)) + f'<Part Name="{op}" UId="70" />'
    wires = '<Wire UId="80"><Powerrail /><NameCon UId="40" Name="in" /></Wire>' + ''.join(f'<Wire UId="{81 + i}"><NameCon UId="{40 + i}" Name="out" /><NameCon UId="{41 + i if i + 1 < len(contacts) else 70}" Name="in" /></Wire>' for i in range(len(contacts)))
    wires += ''.join(f'<Wire UId="{100 + i}"><IdentCon UId="{20 + i}" /><NameCon UId="{40 + i}" Name="operand" /></Wire>' for i in range(len(contacts))) + '<Wire UId="120"><IdentCon UId="60" /><NameCon UId="70" Name="operand" /></Wire>'
    return f'<SW.Blocks.CompileUnit><AttributeList><NetworkSource><FlgNet xmlns="{FLG}"><Parts>{parts}</Parts><Wires>{wires}</Wires></FlgNet></NetworkSource><ProgrammingLanguage>LAD</ProgrammingLanguage></AttributeList><ObjectList><MultilingualText CompositionName="Title"><ObjectList><MultilingualTextItem><AttributeList><Culture>en-GB</Culture><Text>{title}</Text></AttributeList></MultilingualTextItem></ObjectList></MultilingualText></ObjectList></SW.Blocks.CompileUnit>'
def block(kind, name, number, section='', units=''):
    return f'<Document><SW.Blocks.{kind} ID="0"><AttributeList><Interface><Sections xmlns="x"><Section Name="Static">{section}</Section></Sections></Interface><Name>{name}</Name><Number>{number}</Number></AttributeList><ObjectList>{units}</ObjectList></SW.Blocks.{kind}></Document>'
def tag(name, address, text): return f'<SW.Tags.PlcTag><AttributeList><DataTypeName>Bool</DataTypeName><LogicalAddress>%{address}</LogicalAddress><Name>{name}</Name></AttributeList><ObjectList><MultilingualText CompositionName="Comment"><ObjectList><MultilingualTextItem><AttributeList><Culture>en-GB</Culture><Text>{text}</Text></AttributeList></MultilingualTextItem></ObjectList></MultilingualText></ObjectList></SW.Tags.PlcTag>'

TEXTS = {1: 'G01 L1 - Motion [1] - Lift - Door not closed (BG10.1)', 2: 'G01 L1 - Motion [2] - Lift - Never written (BG10.2)', 3: 'G01 L1 - Motion [3] - Lift - Only holds itself', 4: 'G01 L1 - Motion [4] - Lift - Timeout'}
for i in range(5, 12): TEXTS[i] = f'G01 L1 - Motion [{i}] - Spare'

def project(folder):
    """OB1 writes three alarms of DB126 from a sensor, a state bit of DB20 and itself."""
    root = Path(folder); (root / 'blocks').mkdir(); (root / 'tags').mkdir(); motion = lambda i: ('MG_DIAGNOSTIC', 'Groups[1]', f'Motion[{i}]')
    diag = member('Groups', 'Array[1..1] of "UDT"', '<Sections><Section Name="None">' + member('Motion', 'Array[0..15] of Bool', ''.join(element(f'1,{i}', t) for i, t in TEXTS.items())) + '</Section></Sections>')
    units = rung('Door state', [(('BG10.1',), True)], ('MOVES', 'Lift', 'Not_Closed')) + rung('Door alarm', [(('MOVES', 'Lift', 'Not_Closed'), False), (('Reset',), True)], motion(1)) \
        + rung('Dead alarm', [(motion(3), False), (('Reset',), True)], motion(3)) + rung('Timeout alarm', [(('BG10.2',), False)], motion(4), 'SCoil')
    files = {'OB1.xml': block('OB', 'Main', 1, units=units), 'DB126.xml': block('GlobalDB', 'MG_DIAGNOSTIC', 126, diag), 'DB20.xml': block('GlobalDB', 'MOVES', 20, member('Lift', 'Struct', member('Not_Closed', 'Bool')))}
    for n, t in files.items(): (root / 'blocks' / n).write_text(t, 'utf-8')
    (root / 'tags' / 'a.xml').write_text('<Document>' + tag('BG10.1', 'I10.1', 'DOOR CLOSED') + tag('BG10.2', 'I10.2', 'DOOR OPEN') + tag('Reset', 'M5.0', 'Faults reset') + '</Document>', 'utf-8')
    rows = [('OB', 1, 'Main', 'LAD', 'blocks\\OB1.xml'), ('GlobalDB', 126, 'MG_DIAGNOSTIC', 'DB', 'blocks\\DB126.xml'), ('GlobalDB', 20, 'MOVES', 'DB', 'blocks\\DB20.xml'), ('FB', 9, 'SECRET', 'LAD', 'PROTECTED')]
    (root / 'list.tsv').write_text('\n'.join('\t'.join(['BLOCK', '', k, str(n), name, lang, f]) for k, n, name, lang, f in rows), 'utf-8'); return TiaProject(root)

class PanelTextTests(unittest.TestCase):
    """Alarm bits without a text in the data block, but with one on the panel."""
    def project(self, types, comments, panel):
        m = Members(); m.types = types; m.comments = comments
        b = type('B', (), {'instance_of': '', 'name': 'DB_Errors', 'short': 'DB140', 'members': m})(); return type('P', (), {'dbs': {'DB140': b}, 'constants': {}, 'hmi_alarms': lambda self: panel})()

    def test_place_written_in_the_panel_text(self):
        types = {'Machine': 'Struct', 'Machine.Level_1': 'Struct', 'Machine.Level_1.Safety': 'Array[0..9] of Bool'}
        p = self.project(types, {('Machine.Level_1.Safety', str(i)): {'ENG': f'M L1 - Safety [{i}] - Guard {i} open'} for i in range(8)}, [('a', {'ENG': 'M L1 - Safety [8] - E-Stop Pressed', 'SWE': 'M L1 - Safety [8] - Nödstopp'}), ('b', {'ENG': 'M L1 - Safety [9] -'})])
        rows = {r['number']: r for r in tia_import.read_alarms(p)}; r = rows['M L1 - Safety [8]']; self.assertEqual((r['address'], r['message'], r['raw_message'], r['empty']), ('DB140.Machine.Level_1.Safety[8]', 'Nödstopp', 'M L1 - Safety [8] - E-Stop Pressed', True)); self.assertEqual(len(rows), 9)

    def test_numbers_of_the_panel_follow_the_bits(self):
        types = {'Errors': 'Array[1..12] of Bool'}; said = lambda i: {'ENG': f'Door {chr(64 + i)} open'}
        panel = [(f'Message_{i + 10}', said(i)) for i in range(1, 11)]
        rows = {r['address']: r for r in tia_import.read_alarms(self.project(types, {('Errors', str(i)): said(i) for i in range(1, 10)}, panel))}; self.assertEqual((len(rows), rows['DB140.Errors[10]']['number'], rows['DB140.Errors[10]']['message']), (10, 'Errors 10', 'Door J open'))
        mixed = [(f'Message_{i * 3}', said(i)) for i in range(1, 11)]; self.assertEqual(len(tia_import.read_alarms(self.project(types, {('Errors', str(i)): said(i) for i in range(1, 10)}, mixed))), 9)      # no fixed step: nothing is guessed

class PlcNameTests(unittest.TestCase):
    def test_bit_address_of_a_standard_block(self):
        m = Members(); m.types = {'Error': 'Bool', 'Warning': 'Bool', 'Status': 'Word', 'Errors': 'Array[1..48] of Bool', 'Note': 'String[5]', 'Box': 'Struct', 'Box.A': 'Byte', 'Box.On': 'Bool', 'Rows': 'Array[0..2] of "T"', 'Rows.V': 'Real', 'Rows.F': 'Bool', 'Last': 'Bool', 'Strange': 'TO_Axis', 'After': 'Bool'}
        self.assertEqual([m.bit(x) for x in ('Error', 'Warning', 'Errors[1]', 'Errors[10]', 'Box.On', 'Rows[1].F')], ['0.0', '0.1', '4.0', '5.1', '19.0', '30.0'])
        for x in ('Errors', 'Status', 'Missing', 'After'): self.assertEqual(m.bit(x), '')
        self.assertEqual([m.at(x) for x in ('Status', 'Box.A', 'Rows[1].V', 'Error', 'Errors', 'Note', 'After')], ['W2', 'B18', 'D26', 'X0.0', '', '', ''])

class TiaTests(unittest.TestCase):
    def test_name_to_search_in_tia_portal(self):
        row = self.alarm['G01 L1 - Motion [1]']; self.assertIn('In TIA Portal: "MG_DIAGNOSTIC".Groups[1].Motion[1]', concise(self.data, row, d.matching_transfers, d.transfers))
        self.assertNotIn('DBX', plc_name(self.data, row['address'])); self.assertTrue(row_matches(self.data, row, '"MG_DIAGNOSTIC".Groups[1].Motion[1]'))
        self.project.dbs['DB126'].layout = 'Optimized'; data = tia_import.program_data('SV00002', self.project); self.assertIn('no DBX address', plc_name(data, row['address']))
        self.project.dbs['DB126'].layout = 'Standard'; data = tia_import.program_data('SV00002', self.project); self.assertTrue(plc_name(data, row['address']).endswith('=  DB126.DBX0.1')); self.assertTrue(row_matches(data, row, 'DB126.DBX0.1'))
        title = ladder_view.candidates(self.data, {'address': 'DB20.Lift.Not_Closed'}, d.matching_transfers, d.transfers)[0]['title']; self.assertEqual(title.count('Not_Closed'), 1)

    def test_main_block_that_was_not_exported(self):
        root = Path(self.folder.name); f = root / 'list.tsv'; t = f.read_text('utf-8').replace('OB\t1\tMain\tLAD\tblocks\\OB1.xml', 'FC\t5\tDoors\tLAD\tblocks\\OB1.xml\nBLOCK\t\tOB\t1\tMain\tLAD\tINCONSISTENT'); f.write_text(t, 'utf-8')
        p = TiaProject(root); data = tia_import.program_data('SV00002', p); st = d.StatusIndex(data, d.matching_transfers, d.transfers); row = next(a for a in data['alarms'] if a['number'] == 'G01 L1 - Motion [1]')
        self.assertEqual(st.status(row), 'Direct'); self.assertEqual(data['loose'], 1); self.assertIn('a block that was not exported calls it', concise(data, row, d.matching_transfers, d.transfers)); self.assertEqual(self.data['loose'], 0)

    def test_place_of_a_list_and_measured_position(self):
        self.assertEqual(self.project.place('MOVES.Lift[j].Not_Closed'), 'place [j] of a list, chosen while the program runs'); self.assertEqual(self.project.place('MOVES.Lift[1].Not_Closed'), '')
        self.assertEqual(ladder_view.box_lines(('func', '==', ['Recipe10Parameter.partProSel[j].partProSel.programNr', '0']), {})[0][0], 'Recipe10Parameter.')
        tia_import.add_drawing(self.data, self.project, None, None); row = self.alarm['G01 L1 - Motion [4]']
        for r in self.data['refs']:
            if r['address'] == row['address'] and r['kind'] == 'write': r['dependencies'] = ['DB20.instActualPosition']
        self.assertIn('Measured position of the axis: MOVES (DB20.instActualPosition)', '\n'.join(check_list.check_lines(self.data, row, d.matching_transfers, [])))

    def setUp(self):
        self.addCleanup(load_project_constants, None); self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        self.project = project(self.folder.name); self.data = tia_import.program_data('SV00002', self.project); self.alarm = {a['number']: a for a in self.data['alarms']}

    def test_only_alarms_that_the_program_can_raise_are_direct(self):
        st = d.StatusIndex(self.data, d.matching_transfers, d.transfers)
        self.assertEqual({n: st.status(a) for n, a in self.alarm.items()}, {'G01 L1 - Motion [1]': 'Direct', 'G01 L1 - Motion [2]': 'Not referenced', 'G01 L1 - Motion [3]': 'Disabled by logic', 'G01 L1 - Motion [4]': 'Direct'})

    def test_text_condition_and_program_name(self):
        text = concise(self.data, self.alarm['G01 L1 - Motion [1]'], d.matching_transfers, d.transfers)
        for x in ('Alarm bit: DB126.Groups[1].Motion[1]', 'Lift - Door not closed (BG10.1)', 'Activation condition: DB20.Lift.Not_Closed AND NOT M5.0', 'Network 2: Door alarm', 'verify in TIA Portal.'): self.assertIn(x, text)
        self.assertNotIn('SIMATIC Manager', text)

    def test_sensor_behind_the_state_bit(self):
        tia_import.add_drawing(self.data, self.project, None, None); row = self.alarm['G01 L1 - Motion [1]']; found = check_list.field_checks(self.data, row, d.matching_transfers, [])
        self.assertEqual([(o['address'], o['field']['device'], o['field']['text']) for o in found], [('I10.1', '-BG10.1', 'DOOR CLOSED')])
        found = check_list.field_checks(self.data, self.alarm['G01 L1 - Motion [4]'], d.matching_transfers, []); self.assertEqual([(o['address'], o['via']) for o in found], [('I10.2', [])])

    def test_ladder_and_long_names(self):
        g = ladder_view.candidates(self.data, self.alarm['G01 L1 - Motion [4]'], d.matching_transfers, d.transfers)[0]['graph']
        self.assertEqual((g['expr'], g['coils'][0]['op']), (('contact', 'I10.2', False), 'SET'))
        self.assertEqual(ladder_view.short_name('DB1200.Movements[83].Diagnostic.Movements_Status[1].Stuck'), ('DB1200.Movements[83].\nDiagnostic.\nMovements_Status[1]', 'Stuck'))
        self.assertEqual(ladder_view.short_name('DB20.Lift.Not_Closed'), ('DB20', 'Lift.Not_Closed'))

    def test_result_of_a_timer_block_and_row_of_a_protected_panel_block(self):
        """The called block gives its result with SAVE; the panel block is protected but its inputs are wired in the caller."""
        run = tia_logic.Run(tia_logic.Program(self.project), self.project.blocks['MOVES'], 'FC9', '', {'Action': 'M5.0', 'TIMERVALUE': 'DB20.T', 'MAX': ('const', '20')}, '')
        var = lambda n: f'<Access Scope="LocalVariable"><Symbol><Component Name="{n}" /></Symbol></Access>'; line = lambda w, n='': f'<StlStatement><StlToken Text="{w}" />{var(n) if n else ""}</StlStatement>'
        run.net = (1, 'Network 1'); run.stl(ET.fromstring('<StatementList>' + line('L', 'TIMERVALUE') + line('L', 'MAX') + line('GE_I') + line('A', 'Action') + line('SAVE') + '</StatementList>'))
        self.assertEqual(run.result, ('series', [('func', '>=', ['DB20.T', '20']), ('contact', 'M5.0', False)]))
        run.result = None; run.stl(ET.fromstring('<StatementList>' + line('A', 'Action') + line('JNB') + line('SAVE') + '</StatementList>')); self.assertIsNone(run.result)      # jumps are not guessed
        self.assertEqual(tia_logic.put(('series', [('contact', 'FC9#A', True), ('contact', 'M1.0', False)]), {'FC9#A': ('contact', 'I1.0', False)}), ('series', [('contact', 'I1.0', True), ('contact', 'M1.0', False)]))

    def test_number_and_priority_in_front_of_the_text(self):
        m = tia_import.NUMBERED.match('-1-[2]SITOP protection device tripped'); self.assertEqual((m[1], m[2]), ('1', '2')); self.assertIsNone(tia_import.NUMBERED.match('Door [2] open'))

    def test_reset_and_holding_contacts_are_no_reason_for_the_alarm(self):
        c = lambda a, n=False: ('contact', a, n); symbols = {'M5.0': '"Reset" Faults reset', 'M6.0': '"Door"'}
        e = ('series', [('parallel', [c('I1.0'), ('series', [c('A'), c('M7.0')])]), c('M5.0', True), c('M6.0', True)])
        self.assertEqual(tia_import.holding(e, 'A', symbols), ['A', 'M7.0', 'M5.0'])
        self.assertEqual(tia_import.holding(('series', [c('M5.0')]), 'A', symbols), [])      # an alarm raised by the reset button itself

    def test_search_without_the_brackets(self): self.assertTrue(row_matches(self.data, self.alarm['G01 L1 - Motion [4]'], 'motion 4'))

    def test_addresses_of_tia_and_of_simatic(self):
        for a in ('DB126.Groups[2].Level_1.Motion[154]', 'DB2.DBX554.0', 'FB520/245#tTimers_Outputs[2]', 'DB20.Lift.Not_Closed'): self.assertTrue(re.fullmatch(ADDRESS, a), a)
        for a in ('DB2.DBW10', 'DB20'): self.assertFalse(re.fullmatch(ADDRESS, a), a)
        self.assertIsNone(constant_condition('DB126.Groups[2].Fault AND NOT [DB20.Step == 4]')); self.assertFalse(constant_condition('DB126.Groups[2].Fault AND NEVER'))

    def test_signal_without_writer_and_protected_block(self):
        self.assertNotIn('SINUMERIK', signal_info(self.data, 'DB20.Lift.Other')); self.assertTrue(any('protected' in w and 'SECRET' in w for w in self.data['warnings']))

class Page:
    def __init__(self, frags, w=1191, h=842):
        self.frags = frags; self.mediabox = type('Box', (), {'width': w, 'height': h, '__getitem__': None})()
    def extract_text(self, visitor_text):
        for x, y, t in self.frags: visitor_text(t, [1, 0, 0, 1, 0, 0], [1, 0, 0, 1, x, y], None, 8)
class Reader:
    def __init__(self, *pages): self.pages = pages

def foot(doc, place, n): return [(999, 8, '&'), (1009, 6, doc), (1064, 8, '+'), (1074, 6, place), (1134, 19, n)]

class DrawingTests(unittest.TestCase):
    def test_channels_listed_one_under_the_other(self):
        rows = [x for i in range(5) for x in ((213, 600 - 45 * i, f'E12.{i}'), (292, 600 - 45 * i, f'&EFS/7.{i}'), (334, 600 - 45 * i, f'-BG12.{i}:4'), (420, 600 - 45 * i, 'SPARE' if i == 4 else f'DOOR {i} CLOSED'))]
        r = Reader(Page([(10, 700, 'MARPOSS')] + foot('BAA', 'CC1', '1')), Page(rows + foot('EFA', 'CC1', '39')), Page(foot('EFS', 'CC1', '7'))); io = tia_drawing.read_io(r, 'x.pdf')
        self.assertEqual({k: io['I12.1'][k] for k in ('text', 'device', 'sheet', 'pdf_page', 'list_page', 'direction')}, {'text': 'DOOR 1 CLOSED', 'device': '-BG12.1', 'sheet': '7.1', 'pdf_page': 3, 'list_page': 2, 'direction': 'input'})
        self.assertTrue(io['I12.4']['reserve']); self.assertEqual(len(io), 5)

    def test_parts_line_with_order_number_type_and_place(self):
        head = [(54, 779, 'Device tag'), (1003, 773, 'SPI'), (54, 757, 'Placement')]
        row = [(54, 739, '+M1-16BG4'), (224, 739, '1 PCE'), (224, 738.9, '1'), (286, 739, 'INDUCTIVE SENSOR'), (655, 739, 'IFC210'), (825, 739, 'IFM'), (1003, 734, 'Q-00015560'), (54, 729, '+M1&EFS/7.6'), (655, 728, 'IFKC004'), (825, 728, 'IFM')]
        rows, printed = tia_drawing.read_parts(Reader(Page(head + [r for r in row if r[2] != '1 PCE']), Page(foot('EFS', 'M1', '7'))))
        self.assertEqual(printed, 1); self.assertEqual({k: rows[0][k] for k in ('tag', 'qty', 'name', 'type', 'text1', 'supplier', 'article', 'sheet', 'pdf_page')},
                         {'tag': '+M1-16BG4', 'qty': '1', 'name': 'INDUCTIVE SENSOR', 'type': 'IFC210', 'text1': 'IFKC004', 'supplier': 'IFM', 'article': 'Q-00015560', 'sheet': '7.6', 'pdf_page': 2})

    def test_english_part_names_have_a_group(self):
        self.assertEqual([parts_db.tia_group(n) for n in ('INDUCTIVE SENSOR', 'EXTENSION CORD PUR 3 M', 'CIRCUIT BREAKER 10KA', 'SILENCER G1/2')], ['Sensors and position switches', 'Cables and connectors', 'Relays, contactors and fuses', 'Pneumatics and lubrication'])

if __name__ == '__main__': unittest.main()
