import json, tempfile, unittest
from pathlib import Path
import app_export, machine_db, make_portable, manuals_db, manuals_import as mi
from diagnostics import compile_project, matching_transfers, transfers
from signal_comments import Comments
from summary_view import concise, signal_info
from theme import summary_tags


class ControllerMappingTests(unittest.TestCase):
    def test_fanuc_31ia_and_31ib(self):
        a = ['SV39020', 'SV39021', 'SV39022', 'SV39023', 'SV39024', 'SV39025', 'SV39029', 'SV39032', 'SV39036', 'SV39041', 'SV39042']
        b = ['SV39027', 'SV39028', 'SV39030', 'SV39031', 'SV39034', 'SV39035', 'SV90426', 'SV90427']
        self.assertEqual(len(a), 11)
        self.assertEqual(len(b), 8)
        for m in a:
            self.assertEqual(manuals_db.controller_for(m), 'fanuc_31ia', m)
        for m in b:
            self.assertEqual(manuals_db.controller_for(m), 'fanuc_31ib', m)

    def test_siemens_840dsl_vs_plc_only(self):
        self.assertEqual(len(manuals_db.SIEMENS_840DSL), 41)
        for m in manuals_db.SIEMENS_840DSL:
            self.assertEqual(manuals_db.controller_for(m, 'GROB'), 'siemens_840dsl', m)
        ch2_plc = ['SV39033', 'SV39038', 'SV39040', 'SV39043', 'SV39044']
        ch3_tia = ['SV94534', 'SV94536', 'SV94537', 'SV94538', 'SV94543', 'SV94547', 'SV94548', 'SV94551', 'SV94553', 'SV94554']
        for m in ch2_plc + ch3_tia:
            self.assertIsNone(manuals_db.controller_for(m), m)
        self.assertIsNone(manuals_db.controller_for('SV99999', 'Ecoclean'))
        self.assertIsNone(manuals_db.controller_for('SV99999', 'LEHNERT'))
        self.assertIsNone(manuals_db.controller_for('SV94516', 'GROB', {'no_nc': True}))


class ParserTests(unittest.TestCase):
    def test_fanuc_alarm_parser(self):
        # Synthetic CNC PS + SV + Serial Spindle + PMC pages
        p1 = [
            (745.0, 78.0, 'Number Message Description'),
            (735.0, 78.0, '(1) Alarms on program and operation (PS alarm)'),
            (720.0, 79.0, '0010 IMPROPER G-CODE'),
            (720.0, 297.0, 'An unusable G code is specified. Modify the program.'),
            (690.0, 78.0, '(5) Servo alarms (SV alarm)'),
            (675.0, 79.0, 'SV0401 SERVO ALARM: V READY OFF'),
            (675.0, 297.0, 'The servo amplifier ready signal went off. Check MCC and power supply.'),
        ]
        p2 = [
            (745.0, 77.0, 'A.3 ALARM LIST (SERIAL SPINDLE)'),
            (733.0, 77.0, 'Number Message'),
            (733.0, 263.0, 'Faulty location and remedy Description'),
            (708.0, 78.0, 'SP9009 SSPA:09 OVERHEAT'),
            (708.0, 226.0, '09'),
            (708.0, 263.0, '1 Improve cooling fan.'),
            (708.0, 390.0, 'Heatsink temperature is abnormally high.'),
        ]
        p3 = [
            (745.0, 77.0, 'A.2.1 Messages That May Be Displayed on the PMC Alarm Screen'),
            (733.0, 77.0, 'Alarm number Faulty location/corrective action Contents'),
            (708.0, 78.0, 'ER32 NO I/O DEVICE'),
            (708.0, 210.0, 'Check whether I/O device power is on.'),
            (708.0, 360.0, 'No I/O unit detected on I/O Link.'),
        ]
        rows = mi.parse_fanuc_alarm_pages([(10, p1), (20, p2), (30, p3)], 'fanuc_31ia', 'B-63945EN')
        by_code = {r[1]: r for r in rows}
        self.assertIn('PS0010', by_code)
        self.assertEqual(by_code['PS0010'][2], '10')
        self.assertIn('Modify the program', by_code['PS0010'][6])
        self.assertIn('SV0401', by_code)
        self.assertEqual(by_code['SV0401'][8], 10)
        self.assertIn('SP9009', by_code)
        self.assertIn('Improve cooling fan', by_code['SP9009'][6])
        self.assertIn('Heatsink temperature', by_code['SP9009'][5])
        self.assertIn('ER32', by_code)
        self.assertEqual(by_code['ER32'][3], 'PMC')

    def test_fanuc_troubleshooting_and_amp_remedies(self):
        ch10 = """10.18 ALARM OH0700 (OVERHEAT: CONTROL UNIT)
Causes and Countermeasures
This alarm is issued if the ambient temperature of the CNC control unit is abnormally high.
- Ambient temperature
Take appropriate action to the cabinet so that the temperature falls within the proper range.
10.19 ALARM OH0701 (OVERHEAT: FAN MOTOR)
Causes and Countermeasures
This alarm is issued if a fan motor stops.
- Fan motors
If this alarm is issued, replace the fan motor.
"""
        tr = mi.parse_fanuc_troubleshooting_pages([(765, ch10)])
        self.assertIn('OH0700', tr)
        self.assertIn('Take appropriate action', tr['OH0700'][1])
        self.assertIn('replace the fan motor', tr['OH0701'][1])

        amp = """4.2.1 Blinking Alarm Code 1, 1 (SV0444)
(1) Meaning
The internal cooling fan in the servo amplifier has stopped.
(2) Cause and troubleshooting
(a) Check whether there is any foreign material in the fan.
(b) Replace the fan motor.
© MyFANUC ABC123456789
7169FW2AxJCpYQRD/B/K0ZkjL12UhQvaMrXQPWupGb7DYZIwC+2wd68VWEg==
4.3 SERVO SOFTWARE
No. Message Description
SV0436 Software thermal error (OVC)
The digital servo control software detected OVC.
→ See Note 2.
DS0306 APC alarm: Battery voltage 0
Battery voltage dropped. Replace the battery with the machine turned on.
→ See Note 5.
Note 2: OVC alarm-related
Check parameters 2062-2065 and diagnosis No. 750.
Note 5: Battery-related
Check the connection and voltage of battery.
4.4 SPINDLE AMPLIFIER
"""
        rows = mi.parse_fanuc_amp_troubleshooting_pages([(115, amp)], ('fanuc_31ia', 'fanuc_31ib'), 'B-65515EN')
        by_key = {(r[0], r[1]): r for r in rows}
        self.assertIn(('fanuc_31ib', 'SV0444'), by_key)
        self.assertIn('Replace the fan motor', by_key[('fanuc_31ib', 'SV0444')][6])
        self.assertNotIn('MyFANUC', by_key[('fanuc_31ib', 'SV0444')][6])
        self.assertNotIn('7169FW2Ax', by_key[('fanuc_31ib', 'SV0444')][6])
        self.assertIn(('fanuc_31ib', 'SV0436'), by_key)
        self.assertIn('2062-2065', by_key[('fanuc_31ib', 'SV0436')][6])
        self.assertIn(('fanuc_31ia', 'DS0306'), by_key)
        self.assertIn('voltage of battery', by_key[('fanuc_31ia', 'DS0306')][6])

    def test_fanuc_signal_parser(self):
        self.assertEqual(mi.expand_fanuc_addresses('G008#4'), ['G8.4'])
        self.assertEqual(mi.expand_fanuc_addresses('G018#0 to #3'), ['G18.0', 'G18.1', 'G18.2', 'G18.3'])
        self.assertEqual(mi.expand_fanuc_addresses('G009.0 – G009.2'), ['G9.0', 'G9.1', 'G9.2'])
        self.assertEqual(mi.expand_fanuc_addresses('G014#0, #1'), ['G14.0', 'G14.1'])
        self.assertEqual(mi.expand_fanuc_addresses('G010, G011'), ['G10', 'G11'])
        txt = """9.1.2 List of Signals (in Order of Addresses)
Address Signal name Symbol T M
X004.7 Skip signal SKIP ○ ○
G008.4 Emergency stop signals *ESP ○ ○
G008.5 Feed hold signal *SP ○ ○
F000.5 Automatic operation signal OP ○ ○
G018#0 to #1 Manual handle feed axis selection
signals HS1A, HS1B A A
9.2 LIST OF ADDRESSES
"""
        sigs = mi.parse_fanuc_signal_text([(548, txt)], 'fanuc_31ib', 'B-64487EN')
        by_addr = {s[1]: s for s in sigs}
        self.assertNotIn('X4.7', by_addr)
        self.assertEqual(by_addr['G8.4'][2], '*ESP')
        self.assertIn('Emergency stop', by_addr['G8.4'][3])
        self.assertEqual(by_addr['G8.4'][4], 'PMC -> CNC')
        self.assertEqual(by_addr['F0.5'][4], 'CNC -> PMC')
        self.assertIn('G18.0', by_addr)
        self.assertIn('G18.1', by_addr)

    def test_siemens_da_and_s120_parsers(self):
        da_txt = """3000 Emergency stop
Explanation: The EMERGENCY STOP request is applied to DB10 DBX56.1.
Reaction: NC not ready.
Remedy: Release emergency stop switch and acknowledge.
Programm
continuation:
Clear alarm with the RESET key.
NC alarms
25 Diagnostics Manual, 10/2015
234802 <location>VSM: Time slice overflow
Cause: A time slice overflow occurred on the VSM.
Remedy: Replace the Voltage Sensing Module.
SINAMICS alarms
1280 Diagnostics Manual, 10/2015
"""
        da_rows = mi.parse_siemens_da_pages([(25, da_txt)], 'siemens_840dsl', 'DAsl')
        by_code = {r[1]: r for r in da_rows}
        self.assertIn('3000', by_code)
        self.assertIn('DB10 DBX56.1', by_code['3000'][5])
        self.assertIn('Release emergency stop', by_code['3000'][6])
        self.assertIn('234802', by_code)

        s120_txt = """4.2 List of faults and alarms
F07403 (N, A) Drive: Lower DC link voltage threshold reached
Cause: The DC link voltage fell below the threshold.
Remedy: Check the line supply voltage and infeed.
A01774 SI Motion: Test stop required
Cause: Forced checking procedure timer expired.
Remedy: Perform safety test stop.
"""
        s120_rows = mi.parse_s120_pages([(2800, s120_txt)], 'siemens_840dsl', 'S120')
        by_s120 = {r[1]: r for r in s120_rows}
        self.assertIn('F07403', by_s120)
        self.assertEqual(by_s120['F07403'][2], '7403')
        self.assertIn('DC link voltage', by_s120['F07403'][5])
        self.assertIn('A01774', by_s120)

    def test_siemens_lis2_coordinate_parser(self):
        frags = [
            (667.3, 42.5, 'Table 4-39 DB10, general signals to the NC'),
            (656.4, 101.3, 'Signals to the NC (PLC → NC)'),
            (642.1, 101.3, 'Bit 7'), (642.1, 156.4, 'Bit 6'), (642.1, 211.5, 'Bit 5'), (642.1, 266.6, 'Bit 4'),
            (642.1, 321.7, 'Bit 3'), (642.1, 376.8, 'Bit 2'), (642.1, 431.9, 'Bit 1'), (642.1, 487.0, 'Bit 0'),
            (618.9, 46.2, 'DBB56'),
            (618.9, 382.4, 'Acknowl‐'), (607.9, 377.7, 'edge emer‐'), (596.9, 378.9, 'gency stop'),
            (618.9, 436.0, 'Emergen‐'), (607.9, 441.6, 'cy stop'), (593.9, 441.1, '/Z1-A2/'),
        ]
        sigs = mi.parse_siemens_lis2_pages([(752, frags)], 'siemens_840dsl', 'LIS2sl')
        by_addr = {s[1]: s for s in sigs}
        self.assertIn('DB10.DBX56.1', by_addr)
        self.assertEqual(by_addr['DB10.DBX56.1'][3], 'Emergency stop')
        self.assertEqual(by_addr['DB10.DBX56.1'][4], 'PLC -> NC')
        self.assertIn('DB10.DBX56.2', by_addr)
        self.assertEqual(by_addr['DB10.DBX56.2'][3], 'Acknowledge emergency stop')

    def test_fanuc_servo_param_spindle_and_pmc_parsers(self):
        servo_txt = """4.αiS/αiF/βiS/βiF/LiS/DiS SERIES PARAMETER ADJUSTMENT B-65270EN/08
(1) Hardware and overload alarms
SV0436 SOFTTHERMAL(OVC) The digital servo software detected a software thermal (OVC). → See Supplementary 3.
Action 3: OVC alarms
When an OVC alarm occurs, check parameters 2062 to 2065 and Diagnosis No. 750.
(3) Illegal servo parameter setting alarm
SV0417 ILL DGTL SERVO PARAMETER A digital servo parameter setting is incorrect.
(4) Other alarms
SV0410 EXCESS ERROR (STOP) The amount of positional deviation during stopping exceeded parameter No. 1829.
Check whether the motor is not locked and whether the detector is connected properly.
SV0415 MOTION VALUE OVERFLOW The specified feedrate exceeded the limit. (See Appendix D).
Decrease the feedrate.
"""
        s_rows = mi.parse_fanuc_servo_param_pages([(156, servo_txt)], ('fanuc_31ia', 'fanuc_31ib'), 'B-65270EN', sv417_page=59, app_d_page=529)
        by_s = {(r[0], r[1]): r for r in s_rows}
        self.assertIn(('fanuc_31ia', 'SV0410'), by_s)
        self.assertIn('motor is not locked', by_s[('fanuc_31ia', 'SV0410')][6])
        self.assertIn('Appendix D (p. 529)', by_s[('fanuc_31ib', 'SV0415')][6])
        self.assertEqual(by_s[('fanuc_31ia', 'SV0417')][8], 59)
        self.assertIn('DGN 352', by_s[('fanuc_31ia', 'SV0417')][6])
        self.assertIn('2062', by_s[('fanuc_31ib', 'SV0436')][6])

        ai_txt = """3.4 SPINDLE AMPLIFIER
3.4.1 Alarm Code 01
The inside temperature of the motor is higher than the specified temperature.
(1) If this alarm is issued during cutting
(a) Check the cooling state of the motor.
3.4.73 Alarm Code C9
Excessive positional deviation during spindle synchronous control.
(1) Check the spindle load and synchronization parameter settings.
"""
        ai_rows = mi.parse_fanuc_ai_spindle_pages([(105, ai_txt)], ('fanuc_31ia',), 'B-65285EN')
        by_ai = {r[1]: r for r in ai_rows}
        self.assertIn('SP9001', by_ai)
        self.assertIn('cooling state', by_ai['SP9001'][6])
        self.assertIn('SP9129', by_ai)
        self.assertIn('spindle load', by_ai['SP9129'][6])

        state_frags = [
            (580.0, 115.0, 'Neither *ESP nor MRDY is input while SFR is ON.'),
            (575.0, 80.0, '01'),
            (580.0, 335.0, 'Check the *ESP and MRDY sequence (Param 4001#0).'),
        ]
        st_rows = mi.parse_fanuc_spindle_state_pages([(729, state_frags)], ('fanuc_31ib',), 'B-65280EN')
        self.assertEqual(len(st_rows), 1)
        self.assertEqual(st_rows[0][1], 'ERR01')
        self.assertIn('4001#0', st_rows[0][6])

        pmc_frags = [
            (707.4, 74.0, 'ER34 I/O Link ERROR'),
            (707.4, 202.0, '<1> Check the cable connections to devices of group xx.'),
            (707.4, 398.0, 'An I/O device communication error occurred on the slave side.'),
        ]
        pmc_rows = mi.parse_fanuc_pmc_alarm_pages([(1309, pmc_frags)], 'fanuc_31ib', 'B-64513EN')
        self.assertEqual(len(pmc_rows), 1)
        self.assertEqual(pmc_rows[0][1], 'ER34')
        self.assertIn('cable connections', pmc_rows[0][6])
        self.assertIn('slave side', pmc_rows[0][5])

        # PMC System Relays R9000..R9499 allowed, regular R relays ignored
        self.assertEqual(manuals_db.canonical_signal('fanuc_31ib', 'R9091.5'), ['R9091.5', 'R9091'])
        self.assertEqual(manuals_db.canonical_signal('fanuc_31ib', 'R100.0'), [])


class LookupAndIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.pdf_f = self.root / 'Manuals' / 'Fanuc' / 'B-64485EN.pdf'
        self.pdf_f.parent.mkdir(parents=True)
        self.pdf_f.write_bytes(b'%PDF-1.4\n')
        self.db = self.root / 'app' / 'data' / manuals_db.NAME
        manuals_db.write_db(
            [
                ('B-64485EN', 'fanuc_31ib', 'FANUC 31i-B Maintenance Manual', 'B-64485EN.pdf', 'Fanuc/B-64485EN.pdf', str(self.pdf_f), 1084, '2026-12-30T00:00:00'),
                ('DAsl', 'siemens_840dsl', 'SINUMERIK 840D sl Diagnostics Manual', 'DAsl.pdf', 'Siemens/DAsl.pdf', str(self.root / 'missing.pdf'), 1488, '2026-12-30T00:00:00'),
                ('LIS2sl', 'siemens_840dsl', 'SINUMERIK 840D sl Interface Signals', 'LIS2sl.pdf', 'Siemens/LIS2sl.pdf', str(self.root / 'missing2.pdf'), 842, '2026-12-30T00:00:00'),
                ('S120', 'siemens_840dsl', 'SINAMICS S120 List Manual', 'S120.pdf', 'Siemens/S120.pdf', str(self.root / 'missing3.pdf'), 3342, '2026-12-30T00:00:00'),
            ],
            [
                ('fanuc_31ib', 'SV0401', '401', 'SV', 'SERVO ALARM: V READY OFF', 'Servo amplifier ready signal is OFF.', 'Check MCC and servo power.', 'B-64485EN', 873),
                ('siemens_840dsl', '3000', '3000', 'NC', 'Emergency stop', 'Emergency stop request at DB10.DBX56.1.', 'Release E-stop and press RESET.', 'DAsl', 25),
                ('siemens_840dsl', 'F07403', '7403', 'S120', 'Lower DC link voltage threshold reached', 'DC link dropped.', 'Check infeed.', 'S120', 2800),
            ],
            [
                ('fanuc_31ib', 'G8.4', '*ESP', 'Emergency stop signal', 'PMC -> CNC', 'B-64485EN', 574),
                ('fanuc_31ib', 'F0.5', 'OP', 'Automatic operation signal', 'CNC -> PMC', 'B-64485EN', 580),
                ('siemens_840dsl', 'DB10.DBX56.1', '', 'Emergency stop', 'PLC -> NC', 'LIS2sl', 752),
                ('siemens_840dsl', 'DB21-30.DBX7.1', '', 'NC Start', 'PLC -> NC', 'LIS2sl', 781),
                ('siemens_840dsl', 'DB31-61.DBX2.1', '', 'Controller enable', 'PLC -> NC', 'LIS2sl', 801),
            ],
            self.db,
        )

    def test_lookups_and_canonicalization(self):
        # Fanuc alarm shorthand & exact
        self.assertEqual(manuals_db.lookup_alarm('fanuc_31ib', 'SV0401', self.db)[0]['page'], 873)
        self.assertEqual(manuals_db.lookup_alarm('fanuc_31ib', 'SV401', self.db)[0]['code'], 'SV0401')
        self.assertEqual(manuals_db.lookup_alarm('fanuc_31ib', '401', self.db)[0]['code'], 'SV0401')
        # Siemens 840D sl & SINAMICS 20xxxx <-> F0xxxx mapping
        self.assertEqual(manuals_db.lookup_alarm('siemens_840dsl', '3000', self.db)[0]['page'], 25)
        self.assertEqual(manuals_db.lookup_alarm('siemens_840dsl', '207403', self.db)[0]['code'], 'F07403')
        self.assertEqual(manuals_db.lookup_alarm('siemens_840dsl', 'F7403', self.db)[0]['code'], 'F07403')
        # Search by keyword
        self.assertEqual(manuals_db.search_alarms('fanuc_31ib', 'READY OFF', self.db)[0]['code'], 'SV0401')
        # Signals
        self.assertEqual(manuals_db.lookup_signal('fanuc_31ib', 'G008#4', self.db)['symbol'], '*ESP')
        self.assertEqual(manuals_db.lookup_signal('siemens_840dsl', 'DB23.DBX7.1', self.db)['name'], 'NC Start')
        self.assertEqual(manuals_db.lookup_signal('siemens_840dsl', 'DB45.DBX2.1', self.db)['name'], 'Controller enable')
        self.assertIsNone(manuals_db.lookup_signal('siemens_840dsl', 'DB126.DBX0.0', self.db))
        # Portable PDF resolution
        m = manuals_db.manual_by_id('B-64485EN', self.db)
        self.assertEqual(manuals_db.resolve_pdf(m, self.db), self.pdf_f)

    def test_summary_comments_theme_and_export(self):
        p = self.root / 'ladder.txt'
        p.write_text('%@2\nA0.1 ALM0401\n%@3\nN1: RD F0.5\nAND.NOT G8.4\nSET A0.1\n%@4\nA0.1 401 Servo V-ready off\n%', encoding='utf-8')
        d = compile_project([p], 'SV39027')
        d['manuals_db'] = str(self.db)
        s = concise(d, d['alarms'][0], matching_transfers, transfers)
        self.assertIn('MANUFACTURER MANUAL', s)
        self.assertIn('SV0401', s)
        self.assertIn('Manual [B-64485EN] page 873', s)
        self.assertIn('MANUAL SIGNAL: *ESP — Emergency stop signal', s)
        # Theme tags manual link
        tags = {(n, tag): s.split('\n')[n - 1][a:b] for n, a, b, tag in summary_tags(s)}
        self.assertIn('Manual [B-64485EN] page 873', tags.values())
        # Signal info & Comments fallback
        info = signal_info(d, 'F0.5')
        self.assertIn('Automatic operation signal', info)
        self.assertIn('Manual [B-64485EN] page 580', info)
        self.assertEqual(Comments(d).documented('F0.5'), 'Automatic operation signal (manual)')
        # PLC-only machine gets NO 840D/Fanuc manual cross-reference
        d_plc = dict(d, machine='SV39033', origin='Siemens')
        self.assertNotIn('MANUFACTURER MANUAL', concise(d_plc, d_plc['alarms'][0], matching_transfers, transfers))
        # Android export_manuals writes valid JS
        written = app_export.export_manuals(self.root / 'android_out', self.db)
        self.assertEqual(len(written), 2)
        js = (self.root / 'android_out' / 'manuals_fanuc_31ib.js').read_text(encoding='utf-8')
        payload = json.loads(js[len('BARROS.manuals('):-2])
        self.assertEqual(payload['alarms'][0][0], 'SV0401')

    def test_portable_copies_manuals_db_and_optional_pdfs(self):
        code = self.root / 'code'
        py = self.root / 'py'
        for f in ('code/diagnostics.py', 'code/manuals_db.py', 'code/manuals_import.py', 'code/vendor/v.py', 'py/pythonw.exe', 'py/python3.dll', 'py/DLLs/a', 'py/Lib/os.py', 'py/tcl/a'):
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).write_text('x')
        db = code / 'data' / 'barros_machines.sqlite3'
        machine_db.write_db([(('SV39027', 'OP30.1', 'MAG', 'Fanuc', 0, 0, 0, 0, '', '', b''), [], [], [])], db)
        # Put manuals DB alongside machine DB
        mdb = code / 'data' / manuals_db.NAME
        mdb.write_bytes(self.db.read_bytes())
        target, _ = make_portable.build(self.root, code, py, db, include_manuals=True)
        have = {f.relative_to(target).as_posix() for f in target.rglob('*') if f.is_file()}
        self.assertIn('app/manuals_db.py', have)
        self.assertNotIn('app/manuals_import.py', have)
        self.assertIn('app/data/barros_manuals.sqlite3', have)
        self.assertIn('Manuals/Fanuc/B-64485EN.pdf', have)


if __name__ == '__main__':
    unittest.main()
