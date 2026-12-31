"""Curated shop-floor maintenance procedures, strict machine/controller mappings, and contextual alarm links.

Read-only reference summaries extracted from verified shop-floor instructions.
Lightweight diagram PDFs are optional and bundled only in firstcheck-web-full.zip.
"""
import os
import re
from pathlib import Path

MANUALS_ROOT = Path(r'D:\Manuals')

PROCEDURES = (
    # --- GROB / SINUMERIK 840D sl / SINAMICS S120 (CH3) ---
    {
        'id': 'grob-encoder-reference',
        'title': 'Absolute Encoder Referencing (840D sl / S120)',
        'category': 'Encoder & Reference',
        'summary': 'Operator-assisted absolute encoder adjustment (MD34200, MD34100, MD34210) and Safety Integrated confirmation on GROB 840D sl machines.',
        'when': 'After replacing an absolute encoder or motor, or when an axis reports an unreferenced motor/direct encoder (e.g. 600100, 25000, 27000, 27035).',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': [
                '25000', '25001', '25020', '25021', '25022',
                '27000', '27001', '27035', '27100',
                '231100', '231110', '231150', '231806',
                'F31100', 'F31110', 'F31150', 'F31806',
                '510313', '520313', '530313', '540313',
                '600715', '702201', '702355', '703024', '703040',
            ],
            'code_regex': r'^60\d{2}00$',
            'keywords': [
                'motorgivaren ej refererad',
                'motorgivare är inte refererad',
                'motorgivaren är inte refererad',
                'axlar ej refererade',
                'inte refererad på det direkta mätsystemet',
                'md34210',
                'not safely referenced',
                'hardware fault of active encoder',
            ],
        },
        'safety': [
            'Before referencing Bosch-Rexroth, Kessler, or linear motors after replacement, first (1) read in the analog encoder serial number and (2) determine the commutation offset angle.',
            'Lock out the main switch with a padlock before hardware exchange and wait for drive DC-link discharge (Siemens: ~4 min up to 600 V; linear-motor capacitors: up to 30 min).',
            'Support/lock vertical axes mechanically before removing drives or encoders. A Safety Integrated function test is mandatory after hardware replacement.',
        ],
        'prerequisites': [
            'NC, PLC, and Drive (ASCII) backup saved with no tools in spindle or grippers.',
            'NC axis data sheet for the exact reference position value (e.g. 2 mm feeler gauge air gap for ZM cover on G704).',
            'Manufacturer / Service access level set on SINUMERIK Operate HMI.',
        ],
        'steps': [
            'After hardware replacement and power-on, press softkey "Confirm SI HW" (only shown when checksum differences are detected) and confirm both prompts with OK. Wait until "Waiting for drive / motor module" clears.',
            'Power-cycle the main switch (OFF for ~10 seconds, then ON).',
            'Deactivate Safety Integrated user agreement (uncheck "Agreement") for the affected axis so position/SI-position mismatch does not trip Machine On.',
            'Lock safety doors, press Machine On, and verify MD34200 $MA_ENC_REFP_MODE[n] = 0 (operator-assisted calibration). If compensation is active, temporarily set MD32700 = 0.',
            'In JOG mode (use HT8 handheld terminal in Operating Mode 2 if door access is needed), slowly move the axis from a consistent direction to the exact physical datum from the NC axis data sheet (e.g. ZM cover 2 mm air gap).',
            'Enter the datum coordinate value from the NC axis data sheet into MD34100 $MA_REFP_SET_POS[n] and confirm.',
            'Set MD34210 $MA_ENC_REFP_STATE[n] = 1, confirm, and perform NCK Reset (or set MD active / RESET as required).',
            'Set feed override to 0%. Select JOG + REF mode, select the axis on the main control panel, and press the "+" or "-" traverse key (matching MD34010 approach direction). The axis will not physically move.',
            'Verify the axis position display updates to the MD34100 value and MD34210[n] automatically jumps from 1 to 2 (calibrated). Re-enable MD32700 = 1 if deactivated.',
            'Re-verify the physical datum (e.g. open/close ZM cover and recheck 2 mm gap). Confirm actual position and SI position match, then re-check the "Agreement" box.',
        ],
        'verification': [
            'Open SI checksums, select the axis, inspect MD36998[1] ("Detail"), and record/attach the SI checksum to the repair report.',
            'Perform the required Safety Integrated function test and traverse the axis carefully to home position.',
        ],
        'source': 'P1_Exchange Absolute encoder with adjustment_Scania_eng.pdf + Siemens 840D S120 Encoder Reference.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\02_Grob_Documents\Instruction practical\P1_Exchange Absolute encoder with adjustment_Scania_eng.pdf',
    },
    {
        'id': 'grob-replace-encoder',
        'title': 'GROB Encoder & Motor Replacement Datum Guide',
        'category': 'Encoder & Reference',
        'summary': 'Covers external absolute, B-axis RCN 226, incremental, 2-encoder motor systems, Q-axis magazine, and physical datum points for X/Y/Z/A/B/ZM/Q/tool-changer axes.',
        'when': 'Replacing an external incremental/absolute encoder, a motor on a 1- or 2-encoder system, or verifying axis datum measurement points.',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': [
                '25000', '25001', '25010', '25011', '25020', '25021',
                '231100', '231110', '231150', '231806',
                'F31100', 'F31110', 'F31150', 'F31806',
                '600100', '600700', '600715',
            ],
            'code_regex': r'^60\d{2}00$',
            'keywords': [
                'hardware fault of active encoder',
                'hardware fault of passive encoder',
                'pollution of measuring system',
                'zero mark monitoring',
                'motorgivaren ej refererad',
            ],
        },
        'safety': [
            'Drive modules retain hazardous voltage for ~4 min after power-off (Siemens up to 600 V; Bosch up to 750 V); capacitor modules up to 30 min.',
            'Unreferenced axes traverse at reduced torque. Save NCK, PLC, and Drive (ASCII) backups after every replacement.',
        ],
        'prerequisites': [
            'Dial indicator, parallel gauge block, depth gauge, precision spirit level, or reference ring depending on the axis.',
            'Machine index plate / NC axis data sheet for exact datum dimensions.',
        ],
        'steps': [
            '2-encoder system (motor replaced, external encoder intact): For incremental motor encoder, no adjustment is needed. For absolute motor encoder, set MD34210[1] = 2 so the motor encoder aligns to the external encoder after NCK reset or referencing.',
            'External incremental encoder: Reference in JOG + REF ("+" or "-" without releasing), record actual position, traverse to mechanical datum, calculate difference vs datum, record old MD34090, enter new shift in MD34090 + RESET, re-reference and verify.',
            'External absolute encoder (non-B-axis) or Q-axis motor (1-encoder): Check MD34200 = 0 and MD30240 = 4, set MD32700 = 0 (if used), jog to datum, set MD34100 + activate + RESET, set MD34210[0] = 1 + RESET, set override = 0%, press JOG/REF "+" or "-" until MD34210 = 2, restore MD32700 = 1. For Q-axis, test tool change at slow speed.',
            'B-axis absolute encoder (RCN 226): Accept serial number (p10=4 → p440=1 → p10=0 → Save DO → OFF/ON), run Diagnosis → Confirm SI HW, determine commutation angle (p1990=1 → Machine On → check p431 → Save DO before OFF/ON), then test 360° power draw.',
            'Physical datum references: X/Y = center of reference bushing (dial indicator); Z = spindle-to-bushing distance (gauge block); A = reference surface 0°; B = locating pins 0°; ZM = spindle front edge flush with cover; Q/E = center of magazine pocket with reference ring; YW/ZW/XW = headed dowel/pin distances per sign.',
        ],
        'verification': [
            'Confirm axis moves in the right direction, reaches home position cleanly, and shows referenced status.',
            'Run a fresh NC, PLC, and Drive (ASCII) data backup.',
        ],
        'source': 'GROB_Replace_Encoder_Absolut_Incremental_eng.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\02_Grob_Documents\Instruction GROB\GROB_Replace_Encoder_Absolut_Incremental_eng.pdf',
    },
    {
        'id': 'grob-analog-encoder-serial',
        'title': 'Read In Serial Number for Analog Absolute Encoder (Bosch / Kessler)',
        'category': 'Encoder & Reference',
        'summary': 'Accept a new analog absolute encoder serial number (p10, p440 / MD34230) on Bosch-Rexroth, Kessler, or linear-motor axes.',
        'when': 'Immediately after replacing a motor or analog absolute encoder on Bosch-Rexroth/Kessler/linear-motor axes (A-, B-, ZSPI-, or linear drives), or on "Hardware fault of active encoder" (25000).',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': ['25000', '25001', '231150', '231806', 'F31150', 'F31806', '27035'],
            'keywords': ['hardware fault of active encoder', 'encoder serial number', 'md34230'],
        },
        'safety': [
            'Mandatory Step 1 before commutation offset angle determination and reference point setting on Bosch-Rexroth, Kessler, and linear-motor axes.',
            'A Safety Integrated function test is mandatory after encoder or motor exchange.',
        ],
        'prerequisites': [
            'Manufacturer/Service access level active on SINUMERIK Operate HMI.',
        ],
        'steps': [
            'On SINUMERIK Operate HMI, open Commissioning → Machine data → Drive MD.',
            'Use "Drive +" / "Drive -" to select the affected axis drive object.',
            'Set drive parameter p10 = 4 (encoder commissioning / installation ON).',
            'Set drive parameter p440 = 1 (accept new encoder serial number into MD34230 $MA_ENC_SERIAL_NUMBER).',
            'Set drive parameter p10 = 0 (encoder commissioning OFF).',
            'Save the drive object: Commissioning → Store/reset → Store → Current drive object.',
            'Proceed to "Determine Commutation Offset Angle" (p1990/p431) and then "Absolute Encoder Referencing".',
        ],
        'verification': [
            'Confirm "Hardware fault of active encoder" clears after drive save and restart.',
        ],
        'source': 'P3_Read in serial number for analog absolute encoder_Bosch_Kessler_eng.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\02_Grob_Documents\Instruction practical\P3_Read in serial number for analog absolute encoder_Bosch_Kessler_eng.pdf',
    },
    {
        'id': 'grob-commutation-offset',
        'title': 'Determine Commutation Offset Angle (Bosch / Kessler / Linear Motors)',
        'category': 'Encoder & Reference',
        'summary': 'Run SINAMICS S120 rotor position / commutation angle identification (p1990 → p431) after encoder or motor replacement.',
        'when': 'Required Step 2 after replacing an absolute encoder or motor on Bosch-Rexroth, Kessler, or linear motors (X/Y/Z/A/B), or on drive identification alarms (207990, F07990, F07410).',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': ['25000', '207990', 'F07990', 'A07991', 'F07980', 'F07410'],
            'keywords': ['commutation', 'motor data identification', 'rotor position'],
        },
        'safety': [
            'Without a valid commutation angle, the axis loses torque or can make uncontrolled movements at maximum current.',
            'For linear motors (X, Y, Z): BEFORE starting, reduce drive current limit p640[0..2] to 10% and reduce axis speed MD36200[0..2] to 2000 mm/min.',
            'Exact required order after replacement: (1) Read in encoder serial number → (2) Determine commutation offset angle → (3) Reference point setting.',
        ],
        'prerequisites': [
            'Analog encoder serial number already accepted (if applicable).',
            'Axis mechanically free to make small rotor identification pulses.',
        ],
        'steps': [
            'Open Commissioning → Machine data → Axis MD and select the target axis.',
            'Ensure MD34210[0] = 0 (if it is 2, set to 0 and run NCK Reset (po); confirm warm start and wait until "Waiting for drives" clears). Rotor identification will not run while MD34210[0] is 2.',
            'Switch to Drive MD and note down the current value of p431 (commutation offset angle).',
            'Set drive parameter p1990 = 1 (determine encoder commutation angle offset).',
            'Switch Machine On. The motor makes a brief noise and the test stop starts after ~15 seconds; p1990 returns to 0 and p431 updates to the new angle.',
            'For linear drives, repeat identification at start, middle, and end of travel and enter the average value into p431.',
            'Switch Machine Off, then immediately save the drive object: Commissioning → Store/reset → Store → Current drive object. Wait until storage completes.',
            'Restore original p640 and MD36200 limits (if reduced for linear motors), set MD34210[0] = 2 (or proceed directly to Reference Point Setting), and execute Reset (po).',
        ],
        'verification': [
            'Confirm p431 holds the stored value after power cycle and test-run the axis at low override while checking motor current/power consumption.',
        ],
        'source': 'P4_Determine commutation offset angle_eng.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\02_Grob_Documents\Instruction practical\P4_Determine commutation offset angle_eng.pdf',
    },
    {
        'id': 'grob-spindle-0-adjust',
        'title': 'Adjust Spindle 0° Reference Position After Spindle Change (G704)',
        'category': 'Spindle & Tooling',
        'summary': 'Align motorized spindle 0° orientation using the zero-degree tool and precision spirit level and store the offset in MD34090[0].',
        'when': 'Mandatory after replacing a motorized milling spindle on GROB machines before executing any tool change.',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': ['25020', '25021'],
            'keywords': ['spindel 0', 'spindle orientation', 'md34090'],
        },
        'safety': [
            'NEVER execute a tool change before completing the 0° spindle adjustment — severe crash risk!',
            'Do NOT clamp the zero-degree tool reversed by 180° (groove sizes differ; wrong insertion leaves a ~4 mm gap and destroys the spindle collet clamp).',
            'Enable "Spindle stop – reaction at open gate = 1" so the spindle stays regulated with the door open and the precision spirit level cannot fall.',
        ],
        'prerequisites': [
            'Spindle data sheet with collet clamp settings entered (in JOG with password active).',
            'Zero-degree reference tool and precision spirit level.',
        ],
        'steps': [
            'Open the Spindle axis view, set reference point offset MD34090[0] = 0, and confirm. Allow the control to reboot, then press Machine On once "Switch on media" appears.',
            'In MDA or AUTO mode, move axes to home position.',
            'Unlock the safety door, switch to Operating Mode 2, and jog the Z-axis in minus direction until it is over the rotary table.',
            'Unclamp the spindle collet (only possible with work-area door open), insert the zero-degree tool in the correct groove orientation, and clamp.',
            'In GROB HMI Pre-setting, set "Spindle stop – reaction at open gate" = 1 so the spindle remains held in regulated mode.',
            'Manually/JOG rotate the spindle until the zero-degree tool is horizontal with the alignment notch at the 2-o-clock position (viewed from machine front).',
            'Place the precision spirit level on the zero-degree tool. Using the HT8 handheld terminal in JOG mode (small increments), jog the spindle until the spirit level reads dead level.',
            'Record the displayed spindle position from the axis overview and remove the spirit level.',
            'Open Spindle axis MD, enter the recorded spindle position into MD34090[0], and confirm. Wait for control reboot and press Machine On.',
            'In JOG mode, turn the spindle by at least one full revolution to reference it, then command 0° and verify the alignment notch sits at 2 o-clock and level.',
        ],
        'verification': [
            'Verify spindle clamping force: HSK63 min 10 kN (normal 11–20 kN, new 17–20 kN); HSK100 min 35 kN (normal 36–50 kN, new 44–50 kN).',
            'Remove the zero-degree tool and run a slow, supervised test tool change.',
        ],
        'source': 'P6_Adjustment Spindle 0 degree position_Scania_V2_eng.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\02_Grob_Documents\Instruction practical\P6_Adjustment Spindle 0 degree position_Scania_V2_eng.pdf',
    },
    {
        'id': 'grob-chip-in-spindle',
        'title': 'GROB Chip-in-Spindle (SiS / C-i-S) Calibration',
        'category': 'Spindle & Tooling',
        'summary': 'Calibrate the SiS-READ chip-in-spindle detection unit with the HSK calibration tool after spindle/sensor service or C-i-S faults.',
        'when': 'After commissioning or replacing a motorized spindle or SiS-READ unit, or on recurring C-i-S / Chip-in-Spindle alarms (510311, 701032–701044, 702732–702747).',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': [
                '510311',
                '701032', '701033', '701034', '701035', '701036',
                '701040', '701041', '701042', '701043', '701044',
                '702732', '702733', '702734', '702735', '702736', '702737', '702738', '702739',
                '702740', '702741', '702742', '702743', '702744', '702745', '702746', '702747',
                '704848', '704849', '704850', '704851', '704852', '704853', '704854', '704855',
                '706130', '706134',
            ],
            'keywords': ['c-i-s', 'chip-in-spindle', 'spån i spindel', 'sis-read'],
        },
        'safety': [
            'Do NOT rotate or change the spindle shaft position after cleaning and positioning — any movement distorts the calibration result.',
            'On system machines, never switch to Automatic mode with a manually loaded calibration tool still in the spindle ("Physical tool in spindle present without data").',
        ],
        'prerequisites': [
            'Calibration tool: HSK-A 63 BM-MSP-WKZ63-1 (GROB 3069643) or HSK-A 100 BM-MSP-WKZ100-1 (GROB 3069654), plus lint-free wipe.',
            'Machine at operating temperature, in home position, spindle empty, radial runout within tolerance, SiS system active.',
        ],
        'steps': [
            'Position axes for manual spindle loading (on system machines, remove side panels in tool-change area if needed) and select Manual mode.',
            'Via side function keys, set "Chip-in-Spindle … Monitoring" → Off.',
            'Select "Spindle … Pliers" → Clamp (even if drawbar is already unclamped).',
            'Select "Tool Change Position: Spindle …" → Position.',
            'Select "Spindle … Pliers" → Release.',
            'Unlock and open the work-area / loading door. Thoroughly clean both abutment and taper surfaces of the spindle shaft and calibration tool with a lint-free wipe without turning the spindle.',
            'Insert the calibration tool into the spindle manually and clamp it via the machine control.',
            'Press side function key "Calibration Value Chip-in-Spindle 1" (or Spindle 2). Verify status changes to "accepted" and message "Chip-in-Spindle 1/2 calibration performed" appears.',
            'If calibration fails: hold tool by hand, unclamp, re-clean taper/abutment and repeat steps 6–8. If it still fails, inspect cabling/plugs between spindle, SiS-READ unit, and electrical cabinet.',
            'Final steps: hold calibration tool, unclamp and remove it, close spindle collet clamp, refit side panels, close & lock safety door, turn "Chip-in-Spindle … Monitoring" → On, and switch to Mode 1 (Automatic).',
        ],
        'verification': [
            'Confirm "Chip-in-Spindle 1/2 calibration performed" clears in Automatic mode and no C-i-S fault returns on the next tool change.',
        ],
        'source': 'GROB_Chip-in-Spindle detection_calibration_Gxx5_Gx51_eng.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\02_Grob_Documents\Instruction GROB\GROB_Chip-in-Spindle detection_calibration_Gxx5_Gx51_eng.pdf',
    },
    {
        'id': 'grob-tool-breakage',
        'title': 'Tool Breakage Detection (BK Mikro 9) Probe Arm & Address Setup',
        'category': 'Spindle & Tooling',
        'summary': 'Install/balance the GROB tool-breakage sensing needle and set the BK Mikro 9 PROFIBUS address after replacement.',
        'when': 'After replacing a bent/broken stylus needle, scanning head, or BK Mikro 9 controller, or on tool-breakage faults (510221, 510230, 704433–704445).',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': [
                '510221', '510230',
                '702336', '702337', '702338', '702339',
                '704433', '704437', '704441', '704445',
            ],
            'keywords': ['verktygsbrott', 'brottkontroll', 'tool breakage', 'bk mikro'],
        },
        'safety': [
            'Perform the machine safety shutdown procedure before working inside the tool magazine area.',
            'All tool lengths MUST be relearned after replacing the sensing needle or scanning head (tolerance threshold is ±0.3 mm).',
        ],
        'prerequisites': [
            'Hex keys SW 1.5 and SW 2.5 with torque driver (0.6 Nm / 1.2 Nm) and mechanical probe drawing.',
            'For BK Mikro 9 unit replacement: laptop with USB cable and "BK MIKRO9" software.',
        ],
        'steps': [
            'BK Mikro 9 controller replacement only: connect laptop via USB, open "BK MIKRO9" software, set ONLY the PROFIBUS address (all other parameters are loaded by the PLC at startup), then briefly cycle 24 V power so the new address takes effect.',
            'Probe arm replacement: insert the sensing needle into the scanning head support and set needle length according to the mechanical drawing.',
            'Install the counterweight assembly and adjust counterweights until the articulated probe arm is evenly balanced.',
            'Tighten the counterweight grub screw to 0.6 Nm (SW 1.5) and secure the sensing needle in the support to 1.2 Nm (SW 2.5).',
            'Rotate the scanning head so the shortest tool (100 mm) can be measured, and set the internal mechanical stop so a theoretical 90 mm tool could still be reached.',
            'Check alignment with both the shortest and longest tools: the tool tip must strike the center of the bottom quadrant of the contact plate.',
            'Tighten the scanning head support locking screws.',
            'Relearn all tool lengths in tool management before returning to production.',
        ],
        'verification': [
            'Verify scanning head returns cleanly to its mechanical stop in home position and run a test tool-length check.',
        ],
        'source': 'P8_GROB_Tool breakage detection device_eng.pdf + P2_BK Mikro 9 Adress setting_eng.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\02_Grob_Documents\Instruction practical\P8_GROB_Tool breakage detection device_eng.pdf',
    },
    {
        'id': 'grob-840dsl-backup',
        'title': 'SINUMERIK 840D sl Data Backup (NC, PLC, Drive ASCII, GUD)',
        'category': 'Backup & Recovery',
        'summary': 'Create complete series-setup archives (NC, PLC, Drive ASCII, Version, GUD, Setting Data) on GROB 840D sl machines.',
        'when': 'Before or after any parameter change, encoder/motor/spindle replacement, NCU battery warning (2100), or preventive maintenance.',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': ['2100'],
            'keywords': ['nck battery', 'data backup', 'archive'],
        },
        'safety': [
            'ALWAYS save Drive data (DP) in ASCII format — if ASCII save fails, check the drive bus connection before proceeding.',
            'Remove the workpiece, move axes to home position, and unload any clamped tool from the spindle before backing up.',
        ],
        'prerequisites': [
            'Manufacturer access level: Select menu → Setup → Password → Set password ("SUNRISE") or insert the authorized EKS key.',
            'File naming format: GMxxxx_yy_zz_<TYPE>_YYMMDD.arc (types: NC, PLC, DP, HMI, GUD).',
        ],
        'steps': [
            'Set Manufacturer access level (password or EKS key) and verify NC user/manufacturer cycles, definitions, and programs are up to date.',
            'Open Select menu → Setup → arrow next to GROB logo → Setup archive → Create setup archive → OK.',
            'NC archive: select "NC data", check "With compensation data" and "Compile cycles" (if available), choose Archive/manufacturer folder, name GMxxxx_yy_zz_NC_YYMMDD.arc, and confirm.',
            'PLC archive: select "PLC data", choose storage location, name GMxxxx_yy_zz_PLC_YYMMDD.arc, and confirm.',
            'Drive archive (DP): select "Drive data" (ASCII format!), choose storage location, name GMxxxx_yy_zz_DP_YYMMDD.arc, and confirm. (Archive HMI data → "All" if required.)',
            'Version & config: open Diagnostics → Version → CNC software → Save → save GMxxxx_yy_zz_config.xml and GMxxxx_yy_zz_version.txt.',
            'GUD user data: open Setup → System data → NC data → NC active data → User data → select "User data complete" → Archive → Generate archive (ARC punched tape format) → name GMxxxx_yy_zz_GUD_YYMMDD.arc.',
            'Setting data (up to Development Stage 5; Dev Stage 6+ includes it in NC archive): open GROB HMI → Maintenance → Service → Setting → enter "1" in "Save setting data".',
        ],
        'verification': [
            'Confirm all .arc, .xml, and .txt files exist in Archive/manufacturer or System data and copy them to your backup storage.',
        ],
        'source': 'GROB_840Dsl_SINUMERIK_Data backup_v1.1_eng.pdf',
        'pdf_rel': None,
    },
    {
        'id': 'grob-ncu-eboot',
        'title': 'Emergency Boot System (Eboot USB) for SINUMERIK 840D sl NCU',
        'category': 'Backup & Recovery',
        'summary': 'Create and boot the Siemens Linux Emergency Boot (Eboot) USB stick on NCU port X125 for NCU recovery and service tasks.',
        'when': 'When the SINUMERIK 840D sl NCU fails to boot normally or requires CF-card / NCU service recovery (e.g. 2000, 300000, 300500).',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['GROB'],
            'controllers': ['siemens_840dsl'],
            'label': 'GROB · SINUMERIK 840D sl (CH3)',
        },
        'match': {
            'codes': ['2000', '2100', '300000', '300500'],
            'keywords': ['emergency boot', 'ncu'],
        },
        'safety': [
            'Always power OFF the NCU completely before inserting or removing the Emergency Boot USB stick on port X125.',
            'Double-check the USB drive letter before running installdisk — writing to the wrong drive will destroy its data.',
        ],
        'prerequisites': [
            'Siemens USB stick (6ES7648-0DC60-0AA0 recommended) and PC/PG with Administrator rights.',
            'Files from Emergency Boot System package: installdisk.exe and linuxbase.img (or MCIS RCS Commander + linuxbase-resiz.img).',
        ],
        'steps': [
            'Option A (Command Prompt): copy installdisk.exe and linuxbase.img to PC/PG, plug in the USB stick, note its drive letter (e.g. H:), open an elevated Command Prompt in that folder, and run: installdisk --verbose --blocksize 1m linuxbase.img h:',
            'Option B (RCS Commander): open RCS Commander → File → Write file system image → select linuxbase-resiz.img → choose the USB drive letter → click Write.',
            'Safely remove the USB stick from the PC/PG.',
            'Verify the NCU is powered OFF, then insert the Eboot USB stick into NCU USB port X125.',
            'Power ON the NCU and allow it to boot from the Eboot stick.',
            'Wait until all NCU LEDs light up statically, RDY is green, and the 7-segment display goes dark — the graphic service menu is ready.',
            'After completing service tasks, remove the USB stick and reboot the NCU normally.',
        ],
        'verification': [
            'Confirm the NCU boots cleanly to normal RUN state after removing the Eboot stick.',
        ],
        'source': '2.06_Emergency_Boot_System_NCU_04.70.47.00_eng.pdf',
        'pdf_rel': r'Grob\GROB electrical maintenance training CW48_2022 GM5124\01_Training_documents_PDF\2.06_Emergency_Boot_System_NCU_04.70.47.00_eng.pdf',
    },

    # --- FANUC (CH2 — MAG & GSA) ---
    {
        'id': 'fanuc-encoder-zero',
        'title': 'FANUC Absolute Encoder (APC) Zero Point Referencing (Param 1815)',
        'category': 'Encoder & Reference',
        'summary': 'Reset and re-establish an axis zero reference point via Parameter 1815 (APC bit 5 / APZ bit 4) after battery loss or encoder/motor service.',
        'when': 'On FANUC APC battery or reference alarms (DS0300, DS0306–DS0309, SV0301–SV0307, 700209, 700338, 700832–700847) after replacing batteries or an encoder.',
        'applies': {
            'sectors': ['CH2'],
            'controllers': ['fanuc_31ia', 'fanuc_31ib'],
            'label': 'FANUC 31i-A / 31i-B · MAG & GSA (CH2)',
        },
        'match': {
            'codes': [
                'DS0300', 'DS0306', 'DS0307', 'DS0308', 'DS0309',
                'SV0301', 'SV0302', 'SV0303', 'SV0304', 'SV0305', 'SV0306', 'SV0307',
                'PS0301', 'PS0302', 'PS0304',
                '700209', '700232', '700338', '700505',
                '700832', '700833', '700834', '700835', '700836', '700837', '700838', '700839',
                '700840', '700841', '700842', '700843', '700844', '700845', '700846', '700847',
            ],
            'keywords': [
                'apc alarm',
                'batteri alarm mätsystem',
                'battery voltage 0',
                'battery low',
                'need ref return',
                'ej refererad',
                'zero return',
            ],
        },
        'safety': [
            'If a battery warning (DS0307/DS0308, 700209, 700505) appears while the machine is ON, replace the batteries with power ON to avoid losing machine zero.',
            'Always restore PARAMETER WRITE = 0 when finished. Verify physical alignment carefully before resuming automatic machining.',
        ],
        'prerequisites': [
            'Affected axis identified and new APC battery / encoder installed.',
            'Reference alignment marks or fixture gauge accessible for the axis.',
        ],
        'steps': [
            'Enable parameter write: press [OFFSET SETTING] → softkey [SETTING] → set PARAMETER WRITE = 1 (ignore the SW0100 warning alarm).',
            'Navigate to [SYSTEM] → [PARAMETER] → type 1815 → press [NO. SRH].',
            'For the faulted axis, verify bit 5 (APC) = 1. Set bit 4 (APZ) = 0 (even if already 0, overwrite it with 0).',
            'Power OFF the machine completely and power ON again to clear the encoder error buffer.',
            'In JOG or Handle mode, move the axis at least one full motor revolution (typically 5–10 mm depending on screw pitch) so the CNC reads the motor Z-phase zero pulse.',
            'Manually jog/handle the axis to the exact physical "Machine Zero" position aligned with the reference marks or fixture.',
            'With the axis stationary at Machine Zero, open Parameter 1815 and change bit 4 (APZ) from 0 to 1. (If the CNC blocks changing APZ directly, use the sequence: APC=0 → APZ=1 → APC=1.)',
            'When "Power must be off" (PW0000) appears, do NOT change anything else. Switch main power OFF, wait 10 seconds, and power ON again.',
            'Return to [OFFSET SETTING] → [SETTING] and set PARAMETER WRITE = 0.',
        ],
        'verification': [
            'Confirm DS0300 / unreferenced axis alarms are cleared and verify machine coordinates against known reference marks.',
        ],
        'source': 'PulsgivareFanucNoll 1.docx',
        'pdf_rel': None,
    },
    {
        'id': 'fanuc-mag-b-axis-ref',
        'title': 'MAG Machine B-Axis Reference Alignment (Param 1240 & 1815)',
        'category': 'Encoder & Reference',
        'summary': 'Mechanically align the rotary B-axis (B1/B2) with a dial indicator and set reference via Parameters 1240 and 1815 APZ on CH2 MAG machines.',
        'when': 'After B-axis encoder/motor work, crash recovery, or B1/B2 unreferenced / rotary-table positioning alarms (700844, 700845, 701514, DS0300).',
        'applies': {
            'sectors': ['CH2'],
            'kinds': ['MAG'],
            'controllers': ['fanuc_31ia', 'fanuc_31ib'],
            'label': 'MAG · FANUC 31i-A / 31i-B (CH2)',
        },
        'match': {
            'codes': ['DS0300', 'DS0306', 'DS0307', 'DS0308', '700209', '700844', '700845', '701514'],
            'keywords': ['axel b1 ej refererad', 'axel b2 ej refererad', 'rundbord b axel'],
        },
        'safety': [
            'Ensure the portal is clear of the machine interference zone before jogging A- and B-axes.',
            'Remove the dial indicator from the spindle before running any machine cycle.',
        ],
        'prerequisites': [
            'Spirit level (machine pass) and spindle-mounted dial indicator.',
            'PARAMETER WRITE = 1 enabled for Parameter 1815.',
        ],
        'steps': [
            'Position the A1 axis to a 90° angle.',
            'Visually synchronize B1 and B2 and use a spirit level to set a rough 0° position on the reference axis.',
            'Mount a dial indicator in the spindle and place the stylus on the clean, flat reference surface of the B-axis.',
            'Traverse the X-axis across the B-axis surface and fine-adjust B-axis rotation until the dial indicator reads flat (zero runout across travel).',
            'Check and confirm the reference coordinate value for the B-axis in Parameter 1240.',
            'Open Parameter 1815 for the B-axis and toggle bit 4 (APZ) to 0, then to 1 (power-cycle if prompted by PW0000).',
            'Reset PARAMETER WRITE = 0 and remove the dial indicator.',
        ],
        'verification': [
            'Confirm B-axis shows referenced and verify machined/measured part geometry is within tolerance.',
        ],
        'source': 'Reference of the B Axel on MAG machine.docx',
        'pdf_rel': None,
    },
    {
        'id': 'fanuc-backup-cmt',
        'title': 'FANUC CNC Backup (CNC Data Management Tool & Memory Card / SRAM)',
        'category': 'Backup & Recovery',
        'summary': 'Back up FANUC CNC files over Ethernet using CNC Data Management Tool (CH2 PG) or locally to a CF Memory Card including PMC1, DCSPMC, and SRAM.',
        'when': 'Before parameter/ladder work, battery replacement (700232, 700505), or memory/file-system faults (IO1001, IO1030, PW0016).',
        'applies': {
            'sectors': ['CH2'],
            'controllers': ['fanuc_31ia', 'fanuc_31ib'],
            'label': 'FANUC 31i-A / 31i-B · MAG & GSA (CH2)',
        },
        'match': {
            'codes': ['700232', '700505', 'IO1001', 'IO1030', 'PW0016'],
            'keywords': ['nc batterilarm', 'cnc batteri alarm', 'sram', 'backup'],
        },
        'safety': [
            'For SRAM backup via the MTSW rotary switch (0 → F), ALWAYS return MTSW from F back to 0 while power is OFF before returning the machine to production.',
            'Turn off machine media before starting Ethernet transfers.',
        ],
        'prerequisites': [
            'Method A (PC): CH2 PG laptop with "CNC Data Management Tool" and Ethernet connection in the machine IP subnet.',
            'Method B (CF Card): CompactFlash memory card + PCMCIA adapter in operator panel slot; machine in EDIT mode.',
        ],
        'steps': [
            'Method A — CNC Data Management Tool (Ethernet): Turn off machine media and open "CNC Data Management Tool" on the CH2 PG.',
            'Click "REFERENCE(R)" and select the destination folder (e.g. C:\\Input_Output), select direction "CNC->PC", and open Setting → Communication setting.',
            'Enter the machine IP address and click "Test" — result must be "OK". (If "NG", verify PC IP is in the same subnet or restart the CNC communication port.)',
            'Tick the file types to copy, click "Show list", select the files, and click "Transfer from CNC (R)". Wait until finished and archive files on the server.',
            'Method B — Memory Card (PMC1 & DCSPMC): Switch machine to EDIT mode, insert CF card, press F21 "CNC System" → navigate to "PMC MAINTE" → open "I/O+".',
            'Select PMC1, MEMORY CARD, WRITE, and SEQUENCE PROGRAM → highlight FILE NAME → press F6 "NEW NAME" → press F2 "EXEC". Repeat for PARAMETER, MESSAGE, TRACE SETTING, and I/O CONFIGURATION.',
            'Switch KIND OF DATA from PMC1 to DCSPMC and repeat the backup for SEQUENCE PROGRAM, PARAMETER, MESSAGE, TRACE SETTING, and I/O CONFIGURATION. Verify saved files with F4 "LIST".',
            'Method B — SRAM Backup: Power OFF machine → turn PMC rotary switch MTSW from 0 to F → Power ON.',
            'Select "SRAM" → TAB to "Settings" → Enter → TAB to "..." → choose "Storage Card2" → OK → confirm "Backup SRAM and ATA_PROG data OK?" with YES → wait for COMPLETE → Close.',
            'At "SYSTEM SERVICE MENU" press 0 + Enter to reboot to start screen → Power OFF machine → return MTSW from F to 0 → Power ON → copy CF card files to server.',
        ],
        'verification': [
            'Verify the transferred files / CF card listing are non-empty and archived safely on the server.',
        ],
        'source': 'Instruktion FANUC Backup vid CNC Management Tool.pdf + InstruktionminneskortbackupFanucutgåva1.pdf',
        'pdf_rel': None,
    },

    # --- BAYER LEAK TEST (CH2) ---
    {
        'id': 'bayer-dlp-backup',
        'title': 'Bayer Leak Test (DLP) Parameter Backup & Restore via DLPLOG',
        'category': 'Calibration & Leak Test',
        'summary': 'Receive (.DLP backup) and send (.DLP restore) DialogLeckProzessor parameters between the Bayer DLP unit and DLPLOG on the PG3 laptop.',
        'when': 'Before/after replacing or servicing a Bayer DLP leak-test controller, or when investigating DLP faults (702638–702641, 702644–702647, 702658–702659).',
        'applies': {
            'sectors': ['CH2'],
            'kinds': ['BAYER'],
            'label': 'Bayer Leak Test · SV39040 & SV39044 (CH2)',
        },
        'match': {
            'codes': [
                '702638', '702639', '702640', '702641',
                '702644', '702645', '702646', '702647',
                '702658', '702659',
            ],
            'keywords': ['dlp', 'läckagetest', 'läckagesökning', 'leak test'],
        },
        'safety': [
            'DLPLOG will NOT open unless the USB license dongle is physically plugged into PG3 AND connected to the Windows XP VMware guest.',
            'Always save a fresh backup (.DLP) before restoring or changing parameters on a DLP unit.',
        ],
        'prerequisites': [
            'PG3 laptop from the CH2 cabinet running the Windows XP VMware virtual machine with DLPLOG.',
            'USB license dongle connected to PG3 and attached inside VMware (Host → Guest), plus serial cable on COM1.',
        ],
        'steps': [
            'Setup: Plug the USB license dongle into PG3, start the Windows XP VMware VM, connect the USB dongle to the Guest VM, and open DLPLOG.',
            'Receive (Backup DLP → PC): In DLPLOG click File → "Parameters to be received by the DLP", enter a filename (e.g. backup_machine.DLP), click Open, select COM1, and click OK. PC now waits for data.',
            'On the DLP unit: turn the key to INMATNING (Input) → HUVUDMENY → select 4: DATASAEKRING → select 1: SKRIV UT DATA → press F1 (Start). Wait for the DLPLOG progress bar to finish.',
            'Send (Restore PC → DLP): On the DLP unit turn the key to INMATNING → HUVUDMENY → select 4: DATASAEKRING → select 2: LAES IN DATA. DLP now waits to receive.',
            'In DLPLOG click File → "Parameters to be sent to the DLP", select the .DLP file, click Open, select COM1, and click OK.',
            'Press F1 (Start) on the DLP unit to begin pulling parameters from the PC and wait until "Sending data..." completes.',
        ],
        'verification': [
            'Return the DLP key from INMATNING back to Automatic mode and verify the DLP-not-in-automatic alarm clears.',
        ],
        'source': 'Instruction Bayer Leak Test DLP.pdf',
        'pdf_rel': r'Bayer\Instruction Bayer Leak Test DLP.pdf',
    },

    # --- ECOCLEAN JUMO pH METER (CH3) ---
    {
        'id': 'ecoclean-jumo-ph',
        'title': 'Ecoclean JUMO pH Probe Two-Point Calibration',
        'category': 'Calibration & Leak Test',
        'summary': 'Perform a two-point pH 7.00 / pH 4.00 calibration on the Ecoclean JUMO AQUIS touch meter and evaluate green/yellow/red probe health.',
        'when': 'During scheduled washer maintenance, erratic pH readings, after probe replacement, or on pH measurement alarms (e.g. 1378).',
        'applies': {
            'sectors': ['CH3'],
            'kinds': ['Ecoclean'],
            'label': 'Ecoclean Washers · OP90 & OP120 (CH3)',
        },
        'match': {
            'codes': ['1378'],
            'keywords': ['ph-värde', 'ph-sond', 'jumo', 'bg40_8', 'bg40_5'],
        },
        'safety': [
            'Always disconnect the probe cable BEFORE unscrewing the pH probe so the cable is not twisted or damaged.',
            'Handle JUMO cleaning solution and buffer solutions with appropriate eye/hand protection.',
        ],
        'prerequisites': [
            '17 mm wrench, JUMO probe cleaning liquid, clean lint-free cloth.',
            'Buffer solution 1 (pH 7.00) and Buffer solution 2 (pH 4.00) at 20°C.',
            'Spare pH probe if replacement is needed: Maximo item 20116497.',
        ],
        'steps': [
            'On the JUMO AQUIS touch display, tap "Device menu" → "Logon/Logoff" → Logon → Master ID input → enter password 9200.',
            'Open "Calibration" → select "Analysis inp 1" (OP120: -BG40_8 Post-wash / Eftertvätt) or "Analysis inp 2" (-BG40_5 Wash / Tvätt) → select "Two-point calibration".',
            'Confirm saved calibration settings: buffer temperature 20°C, Buffer 1 = pH 7.00, Buffer 2 = pH 4.00.',
            'Open the protective cover at the pH probe connection, unplug the connector, and unscrew the pH probe with a 17 mm wrench.',
            'Remove the probe, clean it thoroughly with JUMO cleaning liquid, wipe dry with a cloth, and reconnect the cable.',
            'Immerse the probe in Buffer 1 (pH 7.00), wait until the reading stabilizes, and press OK.',
            'Remove the probe, clean again with JUMO cleaning liquid, and wipe dry.',
            'Immerse the probe in Buffer 2 (pH 4.00), wait until the reading stabilizes, and press OK.',
            'Evaluate result: GREEN = press OK then Accept values to save. YELLOW = re-clean and repeat once; if still yellow, press OK → Accept values. RED = re-clean and repeat; if still red, replace the pH probe (Maximo 20116497) and recalibrate until GREEN.',
        ],
        'verification': [
            'Reinstall the pH probe securely, close the connector cover, log off the JUMO menu, and verify stable live pH readings.',
        ],
        'source': 'Instruktion Kalibrering JUMO pH mätare.pdf',
        'pdf_rel': r'Ecoclean\Instruktion Kalibrering JUMO pH mätare.pdf',
    },

    # --- KEYENCE CAMERA OP130 MARPOSS (CH3) ---
    {
        'id': 'keyence-op130-camera',
        'title': 'Keyence XG-X Robot Vision Camera Calibration (OP130)',
        'category': 'Calibration & Leak Test',
        'summary': 'Calibrate the Keyence XG-X robot vision camera and Tool Center Calculation against the ABB IRC5 robot on OP130 Marposs.',
        'when': 'After camera lens/mount disturbance, robot/gripper realignment, or Keyence XG-X vision faults on OP130 (e.g. Communication [53] / [181]).',
        'applies': {
            'sectors': ['CH3'],
            'machines': ['SV94548', 'SV94551'],
            'label': 'OP130 Marposs · SV94548 & SV94551 (CH3)',
        },
        'match': {
            'codes': ['M L1 - Communication [53]', 'M L1 - Communication [181]'],
            'keywords': ['keyence xg-x', 'robot vision', 'keyence vision', 'keyence kamera'],
        },
        'safety': [
            'Keep clear of the ABB robot motion envelope during automatic calibration and Tool Center Calculation paths.',
            'Always switch the Keyence XG-X controller back to RUN mode when calibration completes.',
        ],
        'prerequisites': [
            'Single sleeve prepared in the buffer rack.',
            'Access to E9066 cabinet PC ("XG-X VisionTerminal Ver.3.0.exe") and ABB IRC5 teach pendant.',
        ],
        'steps': [
            'Move the ABB robot to Home position and place a single sleeve in the buffer rack.',
            'On the robot controller, select T_ROB1/Custom/testingMasterManuale and move the robot to position pMasterVisionePhoto.',
            'Select program T_ROB1/Custom/z_AvviaComunicazioneKEYENCE.',
            'On the E9066 PC (electrical cabinet), open "XG-X VisionTerminal Ver.3.0.exe" → click "Add connection" → "Search for Connection / Controllers" → Search → select the controller → Apply.',
            'Open the "Operation" tab → click "Connect all" → double-click "Remote Desktop" → left-click the screen to switch the Keyence controller to Setup mode.',
            'Click "Cont. TRG" (bottom-left) and adjust the sleeve in the buffer rack until it is perfectly centered in the camera image.',
            'Ensure robot program z_AvviaComunicazioneKEYENCE is RUNNING. In Keyence menu open Option → Robot Settings → Connection → click "Check Robot Operation Validity" and verify connection succeeds.',
            'Open Option → Robot Settings → Calibration → select the most recent calibration program → click Edit → Auto calibration tab → click "Start position Settings" → Clear → "Get current Value" → Register → close window.',
            'Click "Reset" to clear previous calibration data, then click "Calibration" to execute the calibration path. Verify a green "+" appears centered on the sleeve at every position (if not, check camera focus/aperture or re-center sleeve).',
            'When Calibration succeeds, click "Tool Center Calc." and wait for completion message. Switch the Keyence controller back to Run mode.',
        ],
        'verification': [
            'Confirm Keyence controller is in Run mode with no communication fault and verify normal sleeve pick/vision recognition.',
        ],
        'source': 'Calibration Keyence Camera Procedure_ScaniaOP130_v00.pdf',
        'pdf_rel': r'Keyence\Calibration Keyence Camera Procedure_ScaniaOP130_v00.pdf',
    },
)


def applies_to(proc, machine='', kind='', sector='', controller=''):
    """Strict machine/controller/sector check for a procedure."""
    ap = proc.get('applies') or {}
    sec = (sector or '').strip().upper()
    m = (machine or '').strip().upper()
    k = (kind or '').strip().upper()
    c = (controller or '').strip().lower()

    sectors = [s.upper() for s in ap.get('sectors') or ()]
    if sectors and sec and sec not in sectors:
        return False

    machines = [x.upper() for x in ap.get('machines') or ()]
    if machines:
        return bool(m and m in machines)

    kinds = [x.upper() for x in ap.get('kinds') or ()]
    controllers = [x.lower() for x in ap.get('controllers') or ()]
    if kinds:
        if k not in kinds:
            return False
        if controllers and c and c not in controllers:
            return False
        return True
    if controllers:
        return bool(c and c in controllers)
    return bool(sectors and sec in sectors)


def for_machine(machine='', kind='', sector='', controller=''):
    """Procedures strictly applicable to one machine."""
    return [p for p in PROCEDURES if applies_to(p, machine=machine, kind=kind, sector=sector, controller=controller)]


def for_sector(sector=''):
    """Procedures applicable to a plant sector (CH2 or CH3)."""
    sec = (sector or '').strip().upper()
    if not sec:
        return list(PROCEDURES)
    return [p for p in PROCEDURES if sec in [s.upper() for s in (p.get('applies') or {}).get('sectors') or ()]]


def matches_alarm(proc, code='', text=''):
    """True when a procedure is contextually relevant to an alarm code or message."""
    m = proc.get('match') or {}
    code_u = (code or '').strip().upper()
    if code_u:
        codes = {c.strip().upper() for c in m.get('codes') or ()}
        if code_u in codes:
            return True
        rx = m.get('code_regex')
        if rx and re.search(rx, code_u, re.I):
            return True
    blob = f'{code or ""} {text or ""}'.lower()
    if blob.strip():
        for kw in m.get('keywords') or ():
            if kw.lower() in blob:
                return True
    return False


def for_alarm(machine='', kind='', sector='', controller='', code='', text=''):
    """Contextually relevant procedures for a specific machine + alarm."""
    return [
        p for p in for_machine(machine=machine, kind=kind, sector=sector, controller=controller)
        if matches_alarm(p, code=code, text=text)
    ]


def resolve_pdf(proc, manuals_root=None):
    """Locate the curated diagram PDF on disk when available (for full offline packages only)."""
    rel = (proc.get('pdf_rel') or '').replace('\\', '/').lstrip('/')
    if not rel:
        return None
    if manuals_root is not None:
        c = Path(manuals_root) / rel
        return c if c.is_file() else None
    candidates = []
    env_root = os.environ.get('FIRSTCHECK_MANUALS_DIR')
    if env_root:
        candidates.append(Path(env_root) / rel)
    candidates.append(MANUALS_ROOT / rel)
    for c in candidates:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def curated_pdf_files(manuals_root=None):
    """Mapping of {procedure_id: Path} for curated diagram PDFs present on disk."""
    out = {}
    for p in PROCEDURES:
        pdf = resolve_pdf(p, manuals_root=manuals_root)
        if pdf is not None:
            out[p['id']] = pdf
    return out


def export_payload():
    """Clean, path-free list of procedures ready to serialize into data/procedures.js."""
    out = []
    for p in PROCEDURES:
        item = {
            'id': p['id'],
            'title': p['title'],
            'category': p['category'],
            'summary': p['summary'],
            'when': p['when'],
            'applies': p['applies'],
            'match': p['match'],
            'safety': list(p.get('safety') or ()),
            'prerequisites': list(p.get('prerequisites') or ()),
            'steps': list(p.get('steps') or ()),
            'verification': list(p.get('verification') or ()),
            'source': p['source'],
            'pdf': bool(p.get('pdf_rel')),
        }
        out.append(item)
    return out
