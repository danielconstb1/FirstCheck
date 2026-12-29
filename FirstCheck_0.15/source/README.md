# FirstCheck v0.14
Before 2026-12-28 the program was called Barros Industrial Diagnostics (Windows) and Barros Viewer (Android). Name and version are written in `product.py`.

Prototype for offline FANUC PMC alarm mapping. No network, no AI and no CNC write functions.

## Run on Windows
1. Extract the ZIP.
2. Install Python 3.10+ with the Python launcher and Tkinter, if not installed.
3. Double-click Start_FirstCheck.cmd (or run `python diagnostics.py`).
4. Click Demo to load the fictional example. Select alarm 1001 to see the source coil and dependencies.
5. Click Import FANUC, select the text exports for ONE machine / PMC only, and enter its identifier.

## Export from FANUC LADDER-III
Work on an authorized offline copy of the project, not the production control.
Open the copied project and look for Tool > Mnemonic Convert (menu label may vary).
Choose the complete / All format, Full Options if available, with ladder, message, symbol/comment, net numbers and net comments. The FANUC manual B-66234EN, chapter 6, documents the text format:
https://manualzz.com/doc/22297277/fanuc-fapt-ladder-iii-software-operator-s-manual
If exported as separate text files, select them together. Do not mix different PMC paths.
The prototype recognizes sections %@2 (symbols), %@3 (ladder), %@4 (messages). Plain mnemonic text without section markers is also accepted as ladder.
No direct .LAD or binary .000 import.

## Local database
In the graphical interface, each imported machine revision is saved to:
%USERPROFILE%\BarrosIndustrialDiagnostics\diagnostics.sqlite3
Every revision is keyed by hashes of source files and can be reopened under Saved projects.
JSON export is optional. Database and JSON contain program information; keep them on an authorized device.

## CLI and tests
```
python diagnostics.py demo_fanuc.txt --alarm 1001
python diagnostics.py demo_fanuc.txt --db demo.sqlite3 --json demo.json
python -m unittest -v
```

## Scope and limitations
- Tested by importing one real 31i-A MEM-B/EXI mnemonic export; semantic verification against the original LADDER-III project and Windows GUI testing remain pending.
- Simple contact and coil operations (RD, AND, OR, NOT, WRT), explicit exported net labels, address normalization, static backward references, multiple writers and cycles.
- Expressions describe local instruction sequences only, not full scan execution or proof of activation. Branch stacks (RD.STK, AND.STK, OR.STK, PUSH/POP) and fixed on-delay TMRB (SUB 24) are supported for the recognized formats. Other SUB instructions are grouped with parameters and marked unresolved; addressing through data/words, conditional calls/jumps, SET/RST latch state, live timer states, indirect writes, multi-path and external CNC signals require further work. Unsupported references and import warnings are shown; missing warnings do not establish full coverage.
- May not recognize message encodings, localized formats, symbolic messages or multiline records. Alarm number is extracted only from a leading numeric message prefix; otherwise displayed blank.
- No synthetic net number substituted for a missing original. File line is an export text line, not necessarily the rung number.
- NEVER use diagnostic results to bypass safety interlocks or as evidence that a machine is safe to operate. Validate against the original software and approved procedures.
- Conversion log FLMNE.TXT is ignored; select the mnemonic file, regardless of extension. No third-party source incorporated in this release; previously identified repositories are future integration candidates.
- Siemens STEP 7 (SIMATIC Manager) in sector CH2: SV39033 (Lehnert), SV39038 and SV39043 (Viverk), SV39040 and SV39044 (Bayer), built with the Fanuc machines by Build_Database.cmd; see "Siemens machines of CH2" below.
- Siemens STEP 7 (SIMATIC Manager): 41 GROB machines, sector CH3, built by Build_CH3.cmd. Protected blocks are not decoded.
- Siemens TIA Portal V15.1: 10 machines of sector CH3 (Ecoclean, Jenoptik, Zeiss, Marposs), read from an Openness export; see "TIA Portal machines" below.
- The prototype is read-only with respect to source files and machines. It does create a local database.
- GUI code is included but has not been run on Windows in this environment.

## Pilot validation
Compare against LADDER-III for 2–3 known alarms:
1. Compare exact message number/address and exported net or instruction.
2. Check all direct writers, and references for each intermediate memory.
3. Verify which dependencies are correctly identified and record every unknown instruction.
4. Check a latched alarm, a timer-based alarm, and an alarm with multiple conditions.
5. Share only a synthetic or authorized sanitized snippet if changes are needed. Do not upload confidential machine programs externally.

## v0.3 changes
- Branch stack interpretation and TMRB with fixed preset.
- Direct activation / unresolved status in alarm list.
- Explicit SET and RST labels; no claim about present latch state.
- Grouped SUB blocks and their parameters, separate from decoded basic instructions.
- No proprietary source or derived machine database is included in the ZIP.

## v0.3 — signals independent of alarm memory area
- Alarm messages: the FANUC message list, or the alarm bits of a Siemens machine; not an exhaustive HMI list.
- Alarm-like signals: heuristic candidates based on symbol/comment (not verified alarm codes).
- All signals: search any indexed PMC address or symbol, including R, D (where present), F, G, X, Y.
- HMI mapped alarms: import a manually validated comma-separated CSV with headers number,message,address. Example included uses fictional data. This manual CSV option is not itself a native HMI project parser; see v0.4 below.
- Static byte transfers: MOVN (SUB 45), MOVB (43), MOVW (44), MOVD (47) with simple direct addresses. A query on a destination bit traces the corresponding source bit and shows the transfer's enable condition. Source bit query shows possible downstream copies. Scan order, indirect/overlapping writes and external HMI behavior are not inferred.
- To upgrade existing saved data, reimport the original mnemonic using v0.3.
- Search results capped at 1500 rows; narrow the query. On real projects, use the symbol or address from the HMI.
- Manual references: FANUC B-63983EN/02 section 4.5 (byte transfers). Other SUB semantics not assumed.

## v0.4 — FANUC PICTURE import (offline)
1. Import the mnemonic for the specific machine.
2. Click **Import PICTURE** and choose the extracted PICTURE project root, containing SymbolFile.csv, XML screen forms and the VtsData/*.msgxml files (subfolders supported).
3. In FANUC PICTURE, read File > Project > Setting > Collection of history. Do not change the settings. Transcribe ONLY enabled BitIF blocks as comma-separated block=start-symbol-or-bit-address:bit-count (example for a fictional machine: 1=ALARMSTART:512,4=MSGSTART:512). Leave empty for direct screen mappings only; global history mappings without a start/count remain unresolved. Use the actual project settings, not the example.
4. Search under HMI mapped alarms by display code, message, translated text or bit address. The source screen, bit index, message table row, upstream native PMC message(s), and ladder reference(s) appear in the detail pane.
5. Verify the HMI texts and PMC logic correspond to the same machine and revision. A mapped address is NOT a validated diagnosis; every PICTURE address is labeled unverified. Dynamic interlocks (rdcursor), native CNC alarms, NumberIF and binary project configuration are not decoded. The current importer requires XML message tables rather than the original StringData TSV files.

CLI example:
    python diagnostics.py mnemonic.txt --picture HMI_folder --history-blocks "1=ALARMSTART:512,4=MSGSTART:512" --alarm 123456

The project settings are transcribed manually; no machine-specific bases are embedded.
This package has been tested on one provided real export with 1024 HMI message rows and 19 automated tests. Windows UI execution remains to be validated. Imported machine data stays in the local SQLite database. No real machine data included in package.

## v0.5 — Technician summary
- Default view shows the actual alarm symbol/comment, activation network and export line, timer, direct Boolean condition, and direct signals to investigate. The state labels describe the **alarm-triggering conditions**, not normal or live signal states.
- The Full trace tab preserves recursive engineering references including resets, cycles, unknown instructions and transfers. It is no longer the default output.
- Search by native message number, A-bit address, ALM symbol or its A-prefixed alias (e.g. A0001). No byte-address alias is inferred. HMI rows remain separately marked unverified.
- CLI: `--alarm A0001` gives the summary; add `--detail` to include full trace.
- A compound OR expression is not presented as individually required signal states.
- Tested against the supplied project and 23 automated tests; GUI still requires Windows test. No live data or proof of physical cause; this is offline code evidence.

## v0.6 — Subprogram location and Ladder graphic
- Reimport your original mnemonic (older saved DB revisions lack raw network records and SP/SPE scope).
- The technician summary adds the actual FANUC subprogram label from SUB 71 (SP) and SUB 72 (SPE), including its exported symbol when present. No Siemens FB number is invented. Unidentified/main scope is shown as such.
- The separate **Ladder graphic** tab shows a reconstructed static network with direct contacts (including normally closed), simple series/parallel paths, supported stack AND/OR, fixed TMRB and output coils. Selected alarm outputs are red; red is NOT a monitored signal state.
- Drawings are based on the original instruction sequence, not generated from natural-language guesses. Unsupported instructions, unrecognized addresses, incomplete expressions and multiple independent rungs in a network are explicitly not drawn. Horizontal/vertical scrollbars accommodate large networks. The technician summary and Full trace remain available.
- Graphics are supplemental evidence, not the original vendor diagram or a PLC simulator. Do not use them to bypass interlocks or confirm machine safety.
- 28 automated tests including canvas drawing calls, scope boundaries and unsupported-logic fallback. Actual Windows graphical interface still needs a test.

## v0.6.1 — Persistent inspection tab
- Selecting another alarm updates all three views without switching the active tab. Ladder graphic, Technician summary and Full trace remain selected during alarm navigation.
- Opening a different project or displaying import warnings still opens the summary.
- No parser or database changes; projects already imported with v0.6 do not need to be imported again.

## v0.7 — FANUC system relay definitions and status filter
- Preserve imported symbol/comment data; enrich labels in the ladder, summary, full trace and signal search/list with documented FANUC system relay names (B-63945EN/02 §7.2.5): R9091.0 ALWAYS OFF, R9091.1 ALWAYS ON, R9091.5 CLOCK 200 ms, R9091.6 CLOCK 1 s. These are system definitions, not live values. Clock bits are time-varying.
- All statuses / Direct / Disabled by logic / Unresolved / Byte copy / Unverified / System bit dropdown works together with search and list mode. Result count includes matching entries beyond the 1500 display cap. The selected inspection tab stays open.
- Disabled by logic: all recognized activation writers evaluate to false under documented constant semantics, no recognized incoming copy and no unresolved exact/byte reference (decoded copy-source reads excluded). Local conditions include series, parallel, negation and supported fixed on-delay timers; a variable/unknown condition is never treated as false simply because it contains an OFF contact.
- Direct retains the recognized writer meaning, not proof of a currently active or reachable alarm. A partial or unsupported expression cannot establish a blocked writer; a second non-blocked writer prevents a disabled classification. HMI PICTURE mappings stay Unverified.
- Per-network summary identifies blocked local requests and labels other conditions as reference only. No system relay is presented as a physical fault. Offline analysis cannot establish global control flow, indirect writes, current state or safe operation.
- No DB schema or import engine changes. Reopen your existing v0.6/v0.6.1 projects; status is calculated at load time.

## v0.8 — Individual alarm usage
- Default status filter **In use** hides Unused and Disabled by logic; all statuses and the individual filters remain available. No messages, symbols, references or DB records are deleted.
- Unused is a **static candidate**, not proof the bit can never be set. Requires a native A-bit message with no individual bit reference, no incoming decoded copy, and no unresolved possible byte write. Older projects without raw networks remain Unresolved.
- Outgoing MOVN/MOVB/MOVW/MOVD copies are collective or byte read references, not activation. Known COMPB reads and a narrow indexed XMOVB pattern (1-byte, explicit RW, table address, preceding NUMEB zero initialization and no conflicting recognized source-byte references) are distinguished from unknown indirect writes. See FANUC B-63983EN/01 §4.5.7; runtime table indices, control flow, overlapping unsupported writes and external writes are not proven.
- Any individual contact, output/reset, unknown bit reference, or potentially activating indirect write keeps the alarm visible (unless its activation is already classified Disabled by logic). The Unused filter displays the reason and, when detected, shared reset evidence in summary/full trace. HMI mapping uncertainty is preserved.
- Works with existing v0.6 and later saved projects. No reimport or schema change.

## v0.8.1 — Mixed text encoding
- Mnemonic files that mix UTF-8 and ANSI (Windows-1252) comments are decoded line by line, so umlauts such as ZURÜCK no longer appear as "ZURÃœCK".
- Reimport the mnemonic to fix saved projects; parser and database schema are otherwise unchanged.

## v0.9 — Electrical drawing (schematic) import
Links ladder signals to the physical device: sensor/valve tag, cable, I/O module, drawing sheet and PDF page.

1. Open or import the machine ladder first.
2. Click **Import schematic** and select either:
   - the machine's electrical drawing PDF with an EPLAN **ADRESSLISTA** (tested: FIBRO GSA SV-39042, loading portal OP80, 384 addresses), or
   - a CSV for any other manufacturer, with header `address,module,device,sheet,text,pdf_page` (only `address` required; `,` or `;` separator).
3. In the Technician summary, every signal with a drawing entry gets a `FIELD:` line, for example
   `FIELD: STOPP 2 STÄNGD VK31 | -B1381.1, module -AI1381, cable -WB1381.1 | sheet 323.2 (PDF page 166)`.
4. **Open drawing** opens the PDF in the browser at the page of the first field signal of the selected alarm.
5. Channels marked RESERV in the drawing are flagged: "no physical device on this channel; this condition may never occur".

Requirements: PDF reading needs `pypdf` (`py -m pip install pypdf`). Without it, use the CSV import.
The importer checks how many drawing addresses are used in the loaded ladder and warns when none match (wrong machine).
Not supported yet: drawings without an address list (e.g. MAG, one sheet per I/O byte) and scanned PDFs. Use the CSV import for those.
The drawing is a static document: confirm its revision matches the machine. Device tags are read from the module sheet when printed with the same number as the address (e.g. -B1381.1 for R1381.1); otherwise only the module is shown.

## v0.10 — Symbolic mnemonic (MAG / function blocks) and HMI alarm texts
**Import FANUC** now also reads *symbolic* LADDER-III exports (e.g. MAG, 31i-A PMC MEM-C with function blocks, sections %@2-D / %@3-D). Detected automatically.
- Operands are resolved from the address in the export comment (`;<R100.0 >`).
- Local symbols without a fixed address (`;<R >`) get a virtual address `VLn.b`, labelled "[local, no fixed address]". They are traceable inside this program but cannot be monitored on the CNC by that address.
- No net numbers are exported in this format. A rung is identified by its original export line: `@84791` = rung that starts at line 84791.
- Function-block bodies are exported in section %@3-0 only for some blocks; the others are in the vendor libraries (.FLL). FB outputs appear as `FB OUTPUT <type>.<arg>` writes, partial, depending on the FB inputs.
- Edge contacts (RDPT, RDNT, ANDPT...) are treated as level contacts and listed in Import warnings.
- Alarm numbers: symbols whose comment starts with a 6-digit number (MAG: `OVAlarm0001 '700200 ...'`, `vVOpMess...`) are listed as alarms. Matched to the HMI by number, not by address arithmetic.
- ANSI exports can cut comments at characters such as å/ä/ö and glue the next instruction to the same line. Those are split back (reported in warnings). Lines lost inside the cut cannot be recovered and show up as "stack underflow" warnings: re-export with a Unicode/UTF-8 encoding if LADDER-III offers it.

**Import alarm texts**: select FANUC PICTURE message tables (`*.msgxml`, from the PICTURE project VtsData folder). Texts are matched to alarms by message number; Swedish (sheet 2ND) is shown first, all languages in the summary.

Tested with the MAG OP80 PMC1 export (V04, 21 848 symbols, 1 021 numbered messages, 403 with activation found) and MachineAlarm.msgxml (512 alarms, all matched).

## v0.10.1
- Functional instructions with two control inputs (e.g. NUME after RD + RD.STK) consume the branch stack; rung detection fixed (MAG OP80: 3 660 rungs, 0 stack warnings with the re-exported file).

## v0.11 — Ladder graphic for output branches
- PUSH/POP output branches (one level) are drawn: common condition, then each branch condition once with its outputs in parallel.
- End/start of subprogram (SPE, SP + P number) and labels inside a rung no longer block the drawing.
- Local symbols (virtual VL addresses) are shown by name, marked "(local)".
- MAG OP80 PMC1: 388 of 419 directly activated alarms/messages drawn (was 271). Still shown as text only: nested branches, RD.STK inside an output branch, timers inside a branch.

## v0.11.1
- Bits documented as constant in their own symbol comment ("always logical 1/0", "Immer logisch 1/0", e.g. MAG mXsHigh E0.1 / mXsLow E0.0) are treated like the FANUC ALWAYS ON/OFF relays for the loaded project only: labelled "per symbol comment", never listed as a signal to check, and used for "Disabled by logic".

## v0.11.2 — "Not referenced" status
- A bit is **Not referenced** when no instruction in the ladder uses it, its byte is not used by any instruction either (except a start-up NUMEB clear with constant 0), and no decoded copy or possible indirect write reaches it. This matches an empty LADDER-III cross-reference.
- Hidden from the default "In use" filter, selectable in the status filter, never deleted. The summary explains it may still be written by a vendor FB library or the HMI.
- Symbolic exports: direct address parameters written as %R6446 are now recognised.
- MAG OP80 PMC1: 566 messages Not referenced (e.g. 700203–700205 = R6446.4–.6, confirmed empty in LADDER-III cross-reference), 417 Direct, 36 Unresolved (used but no writer found), 2 Disabled by logic.

## v0.12 — Technician view: direct activations only
Decision (Daniel, 2026-12-21): the tool is a shortcut. If the alarm's activation is found, the technician uses it; if not, the alarm is diagnosed the normal way.
- The list opens filtered on **Direct** (activation found in the ladder). Other statuses stay available in the filter.
- **Not referenced** is now bit-level only: no instruction uses the bit. Byte-wide use (copies, clears, indirect access) is ignored, so such alarms are hidden even if a byte copy could set them.
- MAG OP80 PMC1: 417 Direct shown; 592 Not referenced, 10 Unresolved (bit read but never written), 2 Disabled by logic hidden.
- Portal OP80 (FIBRO): 180 Direct shown (A-bit "Unused" analysis unchanged).

## v0.12.1 — Swedish letters lost in the export
LADDER-III ANSI exports replace å/ä/ö by "�" (U+FFFD). Two fixes, in this order of trust:
1. **Import alarm texts** (*.msgxml): the HMI's own texts replace the alarm text (exact, preferred).
2. Automatic repair for everything else (symbol comments, messages not in the msgxml): each lost letter is restored only when one known Swedish word clearly fits (longest known word around the letter; the machine's own HMI words first, then the bundled list `sv_words.txt`, from wordfreq, data CC-BY-SA 4.0). Ambiguous words (e.g. "K�r": kör/kår/kär) are left unchanged. Original export text stays in `raw_message`; repaired alarms say so in the summary.
- Validation on MAG OP80 against the msgxml texts (without using them): 654 letters correct, 3 wrong, 78 left unchanged.
- MAG OP80 Direct alarms still with "�": 85 of 417 without msgxml, 32 with msgxml.

## v0.13 — Drawing I/O list (MAG and FIBRO), bundled pypdf
- **pypdf is bundled** in `vendor/` (pypdf 6.17.0, BSD-3-Clause, see vendor/pypdf_LICENSE.txt). Import schematic works without pip. Python 3.9 or newer.
- **Import schematic** now reads two drawing types automatically:
  - FIBRO GSA / EPLAN with **ADRESSLISTA** (drawing address = ladder address).
  - **MAG**: one sheet per I/O byte ("Ingång 1X100.0 - 1X100.7", "Utgång 1Y…"): address, device tag, text, sheet and PDF page. Use the digital PDF (…_SW.PDF); scanned PDFs have no text.
- Drawing addresses are linked to ladder addresses only by rules the ladder itself proves (shown as "How it was linked"):
  - `1X`/`1Y` used directly in the ladder (I/O Link, FSSB) → same X/Y address.
  - PROFIBUS inputs → the ladder's own copy of the DP input area (MAG: FC156 copies R1300→R100 and R1400→R200, so 1X100.0 → R100.0).
  - PROFIBUS outputs → R(1000+byte) only when an output symbol (q…) exists there (MAG: 1Y100.2 → R1100.2 qLedMaOff).
  - `3X`/`3Y` (other PMC path / DCS) and channels with no ladder address are listed as "not in ladder".
- New list mode **Inputs / Outputs (drawing)** (opens automatically after the import): one row per channel. Selecting it shows device, sheet, PDF page, ladder symbol and comment, how it was linked, and the alarms that use the signal (directly or through one relay). **Open drawing** opens that PDF page.
- Warnings: channels marked RESERV in the drawing but used in the ladder (drawing outdated or unwired output); drawing text vs ladder comment shown together to confirm the link.
- Alarm summaries show `FIELD:` lines for linked signals, and "DEVICE NAMED IN THE ALARM TEXT" when the alarm text contains a device tag found in the drawing (e.g. +CC-KC12).
- Symbolic exports: instruction parameters written as symbols (DP_INPUT_100 ;<R1300>) were read as instructions; fixed. Byte copies decoded on MAG OP80: 24 → 183.
- Results: MAG OP80 SV-39041: 544 channels read (17 s), 327 linked (236 used in the ladder), 19 RESERV-but-used warnings. FIBRO portal SV-39042: 384 channels, unchanged.

## v0.13.1 — Text repair per language, drawing for nested branches
- Lost letters are restored per comment language: first symbol comment Swedish (å ä ö), second German (ä ö ü ß, `de_words.txt`). Whole-word letter combinations are scored together; `sv_machine_terms.txt` (inläsningsspärr, kör, upplåst, mätslid…) breaks ties. Edit that file to add plant terms.
- Validation MAG OP80 against the msgxml texts: Swedish 717 correct, 0 real errors; German 365 correct, 8 wrong. Direct alarms with "�": 0. Symbol comments with "�": 874 → 31.
- After **Import alarm texts**, the list and the alarm symbols show the HMI text (exact letters) instead of the ladder comment.
- **Ladder graphic** for rungs with nested branches (RD.STK inside an output branch): the selected output is drawn with its complete exported condition, marked SIMPLIFIED (other outputs of that rung omitted). MAG OP80: 414 of 417 direct alarms drawn (386 full, 28 simplified).

## v0.14 — "Inputs / Outputs" tab and better letter repair
**New tab: Inputs / Outputs (drawing)** (next to "Alarms"; opens after Import schematic)
- One row per drawing channel, in natural order (1X8.0 … 1X100.0 … 3Y9.7): drawing address, ladder address, device, drawing text, ladder symbol, sheet, PDF page, number of alarms that use it, note.
- Filters: search (address, device, text, symbol), All / Inputs / Outputs, "Only used in ladder", "Only warnings".
- Warnings are only: "RESERV in drawing, used in ladder" and "wired, not found in ladder" (MAG OP80: 19 + 1). Reserve channels and other PMC / DCS channels are labelled but not warnings.
- Selecting a row shows the detail and the alarms that use the signal. **Go to selected alarm** (or double-click the alarm) opens it in the Alarms tab. Double-click a channel or **Open drawing page** opens the PDF at that page.
- **Export I/O list (CSV)**: the rows currently shown, semicolon separated, UTF-8 for Excel; for printing or taking to the machine.

**Letter repair**
- Language detected per comment from its own words (module prefixes like "MED:" ignored), not only by column.
- The project's own intact words and, after Import alarm texts, the HMI words are used to break ties (för / får, Kühler / Köhler, füllen / fällen); German 3-letter compound endings (…tür) accepted.
- MAG OP80: symbol comments with "�" 874 → 31 after import, → 1 after Import alarm texts (the remaining one has a spelling error in the machine program itself: "v�xlinsposition").

GUI tested headless (Xvfb, Python 3.12/Tk 8.6) through: Import FANUC → Import alarm texts → Import schematic → select channel → Go to alarm → Export CSV → Only warnings.

## Alarms from the HMI table (MAG ladders without texts), 2026-12-22
Some MAG ladders (SV39021, SV39022, SV39023, SV39024, SV90426) have the alarm bits but no number or text in the symbol comments, so no alarm was listed.
- **Import alarm texts**: select `MachineAlarm.msgxml` and `OPMessage.msgxml` together. Row N of the table is linked to the ladder symbol `OVAlarm<N>` (MachineAlarm) or `vVOpMess<N>` (OPMessage).
- Numbers already in the ladder always win; only bits without a number are added. The summary shows the table and row used.
- If a table contradicts any number in the ladder, it creates no alarms and a warning is shown. A ladder with no numbers at all has nothing to compare with: **the technician must pick the files of the right machine**.
- Validation: on the 8 MAG machines with texts in the ladder, the row link gives the same number for every alarm (0 differences).

## Ready-made machine database, 2026-12-22
The program opens with all machines ready: choose the machine at the top. No import needed.
- `data/barros_machines.sqlite3`: ladder, HMI alarm texts and electrical drawing of each `SVnnnnn_*` folder. Opened read-only. Tables: `machines`, `sources` (file + SHA-256), `alarms`, `io`, all with `origin` (Fanuc today).
- `Build_Database.cmd` (`machine_db.py`) rebuilds it (about 1 minute) after a file in a machine folder changes. Source folders are only read; the old database stays if the build fails.
- A drawing is used only if its title block names the machine. SV39020 folder: `SV39020.pdf` belongs to SV39025 and is skipped; `SV3920_1.PDF` is used.
- The PDFs stay in the machine folders: **Open drawing** needs them there.
- Manual imports are under **Advanced**.
- Drawing reader: rotated Ghostscript copies (SV90426, SV90427) are read; MAG channel texts now include the third and fourth lines, which were cut before ("BKS 1 Filter" -> "BKS 1 Filter inte smutsigt").

## Ladder graphic for every directly activated alarm, with signal comments, 2026-12-22
All 6 905 directly activated alarms of the 19 machines are drawn (before: about 250 alarms per OP20 MAG machine and 1-29 in other machines had no graphic).
- **Message blocks opened**: MAG FC712/713/714 calls are shown as an ordinary rung. The block body exported in section %@3-0 proves "alarm bit = EN [AND MSG_Enable]"; blocks that do not prove it stay partial. The title names the block.
- **Constants**: a parameter `0` was read as address Z91.0 when the project has a symbol called "0"; fixed (timers of OP30/40/50).
- Comparisons (NEB, EQB = SUB 200) are drawn as a box; outputs of a block used as a contact are named `Instance.OUTPUT`.
- **Comment below each signal** (`signal_comments.py`), first one found: alarm text, ladder comment, drawing text + device, comment of a sister machine with the same symbol name and address when all agree (marked "≈ SVnnnnn"), or how the ladder makes the signal ("= ..."; "internal relay, see N..."). Nothing is guessed.
- When there is no ladder, the tab says why (bit not used in the program, only read or reset).

## Technician's own signal comments, 2026-12-22
Double-click (or right-click) a signal in the Ladder graphic to write a comment; it is shown with "✎", ahead of any other text, in the graphic and in the Technician summary. It can apply to one machine or to all machines of the same type (GSA / MAG); the machine's own text wins.
Stored in `data/my_comments.json` (`user_comments.py`), separate from the ready database, so `Build_Database.cmd` never touches it. Copy this file to back up or to share the comments. Nothing is written to the PLC or to the source files.

## Alarm list, relay navigation, check list, PDF and portable folder, 2026-12-22
- **Alarms the program can never raise are not listed**, under any filter: always false, or not used by any instruction. An exact search (number or address) says why. Z91.0 / Z91.1 (31i-B system area, same as R9091.0 / .1) now count as constants; this hides 1,095 GSA alarms that were shown as Direct. The indexed clear of the A area (XMOVB) is proven to write only zeros before an alarm is called always false.
- **Ladder graphic**: the alarm name is the title. Click a signal to open the network that makes it, `< Back` returns; a field signal shows its device and drawing page. Double-click or right-click writes a comment.
- **WHAT TO CHECK** at the top of the summary (`check_list.py`): field devices from the drawing, devices named in the alarm text first, then nearest to the alarm; up to 3 relays back; relays set in more than 4 places are not followed.
- **Save PDF** (`pdf_export.py`): summary, ladder and the relays opened from the alarm.
- **Portable folder**: `Build_Portable.cmd` (`make_portable.py`) creates `FirstCheck_Portable` in the root with Python, program, database and drawings. A new build keeps the comments written in the copy.

## New layout, 2026-12-22
`theme.py` holds every color, font and ttk style. Header with machine, drawing and PDF; alarm name always visible above the tabs; summary with headings, bold device names and clickable `PDF page N`; ladder zoom (`-`, `+`, `Fit`, Ctrl + wheel), fitted to the window by default; mouse wheel scrolls (Shift = sideways); Ctrl+F goes to the search box.

## Android viewer, 2026-12-22
- `Build_Android.cmd` (`build_android.py`) creates two APK files in `FirstCheck_Android` in the root: `FirstCheck.apk` (data only) and `FirstCheck_with_drawings.apk` (the same app plus the electrical drawings). Installing one replaces the other. Android 7.0 or newer.
- View only: alarms, summary with WHAT TO CHECK, ladder with comments and relay navigation, inputs/outputs. No Advanced menu, no import, no comment editing. The app has no permissions, so no internet access.
- `app_export.py` writes the data of each machine from the ready database with the same functions as the PC program. The pages are in `android/www`, the Android part in `android/src`. After a new database or new signal comments, build again and install over the old app.
- Tools in `_android_tools` (JDK 17, Android platform 34, build-tools 34). `_android_key` holds the signing key and its password: keep a backup, updates must be signed with the same key. Do not share that folder.
- The check list no longer scans the whole program for every alarm, so opening an alarm on the PC is faster too.

## Machine names, search in all machines, technician notes, favorites, 2026-12-22
- **Names**: `machine_names.csv` (machine;name) holds the confirmed names. It wins over the text in the drawing, on the PC at once and in the Android app after the next `Build_Android.cmd`. A database rebuild does not change it. SV39041 = OP80.1, SV39025 = Portal 2 OP20.
- **Search all machines**: third tab on the PC (Ctrl+Shift+F) and the search field on the start page of the app. It also says in which machines the exact number is never raised.
- **Technician note**: button beside the alarm name on the PC. Stored in `data/my_alarm_notes.json`, shown first in the summary, in the PDF and in the app (read-only there, after a new build). Machines of the same type with the same alarm number and text also show it, with the name of the machine that wrote it.
- **Favorites and recent alarms** in the app: stored on that device only; they survive an app update.
- The Inputs / Outputs filter on the PC now uses the module of the drawing (-AI / -AQ): contactor outputs such as -K1320.0 were listed as inputs. Reserve channels of mixed -A modules are only in "All channels".

## Sensor position pictures (OP20 fixtures), 2026-12-22
- Tab "Sensor position" on the PC and "Position" in the app: the picture of the fixture with an orange circle around each sensor of the alarm. The summary (and its PDF) lists sensor, fixture and side.
- Source: `pictures/source_op20_fixtures.pdf` (made for OP20.1). `pictures/pictures.json` links drawing channels (1X121.0 = BE121.0) to a point of a picture; `sensor_pictures.py` reads it. An alarm gets a picture when its text names the sensor or its ladder logic uses the channel.
- Checked against the electrical drawings: SV39021 and SV39023 have all 30 sensors, SV39022 has 20 (none on side A) and shows a warning, SV39024 has none of them, so no picture is shown there although its alarm texts name these sensors.
- BE121.6 / BE121.7 and BE124.6 / BE124.7 are in opposite order in the source pictures of fixture 1 and 2: not corrected, shown as a caution. BE121.3 and BE124.3 are not in the pictures.

## Names for alarms that only say FAULT GENERAL, 2026-12-22
- 57 alarms on the six portals have no more text than "FAULT GENERAL" in the machine program. `alarm_hints.py` adds the first two signals of their ladder condition in [brackets] when the database is built, e.g. `2040 FAULT GENERAL [NOT SKYDDSDÖRR 4 STÄNGD, SKYDDSDÖRR 4 LOSSAD ...]`; "..." = more signals in the ladder.
- 29 of them get a name from the electrical drawing. The other 28 show only addresses: these signals have no name in the drawing (or are RESERV there).
- `raw_message` keeps the machine text and the summary says what the machine itself shows.
- Ladder graphic: an R signal that is neither in the drawing nor set in the ladder is commented "no name in the drawing, not set in this ladder".

## New look and Maximo shelves, 2026-12-28

- **Look**: dark or light, five colors (PC: "Colors" in the header; app: the round button on the start page). The alarm number is large, the message is shown in one language with the others one click away, "WHAT TO CHECK" comes first and the PLC details come after it. The ladder follows the dark window; PDF and print stay black on white.
- **Maximo**: each part shows its Maximo item number and the shelves in Södertälje, in the alarm, in the parts list and in the app. The parts search accepts the Maximo item number, and "Only with a shelf" hides the rest.
- **Rule** (`maximo_link.py`): order code and maker must both be the same. The same code of another maker is not shown. When the drawing does not name the maker, the part is marked "check before ordering". Obsolete items, repair items (`-R`) and closed shelves are left out.
- There is no quantity in stock in the Maximo catalog, and the program says so next to the date of the catalog.
- `Build_Maximo.cmd` reads the catalog of Maximo Search on this PC (read only) and makes `data/barros_maximo.sqlite3`. Update Maximo Search first, then run it, then build the portable copy, the exe and the APKs again.

## Spare parts, 2026-12-22
- **PC**: tab "Spare parts". Search by tag, order code or name (`BES516` also finds `BES-516`), filters Machine, Type of part and Place. A selected part shows every machine that has the same type and supplier, with the quantity. Double-click opens the drawing page; other buttons open the parts list page and copy the order code.
- **App**: tab "Parts" on the start page (all machines) and on each machine.
- Source: the parts list pages (Stycklista) of the 13 MAG electrical drawings. The six portal drawings have no parts list, and the tab says so. The list of SV39023 (OP20.3) is not complete in the drawing itself; the program shows a note (`NOTES` in `parts_db.py`).
- Everything is printed in the drawing except the type of part, which is added from the drawing name by the rules in `parts_db.py`. The list is as old as the drawing: compare the code with the part before ordering. Cable quantities may be metres.
- `Build_Parts.cmd` (`parts_db.py`, reader in `parts_import.py`) makes `data/barros_parts.sqlite3`. It is separate from the machine database. The build stops if the rows read are not the lines printed in the list.

### Order code in the alarm
- WHAT TO CHECK shows the order code, supplier and name of a device when the parts list has it (`alarm_parts.py`), on the PC, in Save PDF and in the app, where a tap on the code opens the parts list. A device that is only named in the alarm text gets its own line.
- Only certain matches: the full tag of the alarm text, or a tag that exists in one place of the machine. If the place in the text and in the list differ, nothing is shown. Cables, terminals and mounting parts are left out. No code does not mean that the part does not exist.

## TIA Portal machines (sector CH3), 2026-12-23
- **Source**: `CH3\SVnnnnn_TIA\Export` (blocks, types, tags and texts as XML/xlsx), made by `CH3\_tia_export\BarrosTiaExport.cs` on a copy of the project. It never saves, never goes online and never opens a protected block. `Export.zip` is the original of the unpacked folder.
- **Reader**: `tia_project.py` (export files), `tia_logic.py` (follows LAD, FBD, GRAPH, SCL and simple STL from the OBs), `tia_import.py` (alarms, texts, inputs/outputs), `tia_drawing.py` (drawings and parts lists of the four makers). `Build_CH3.cmd` reads GROB and TIA folders together.
- **Alarms** are the Bool bits, with a text, of the data block for alarms: `DB0126_MG_DIAGNOSTIC` (Marposs), `LTLL_Alarm` (Ecoclean, the number is the one in `-1-[2]`), `DB_Messages` (Jenoptik), `DB_Errors_and_Warnings` (Zeiss).
- **WHAT TO CHECK** leaves out the reset button and the contacts that only hold the alarm.
- **Protected panel block** (`LTLL_ManualControl`): it is not decoded. Its inputs are wired in the program that calls it, and the panel row has fields with the same names; that link is used and the network says "through LTLL_ManualControl, protected".
- **Row numbers** that no block writes (`DB_HMI_FUNCTIONS_ROWS_INDEX`) are taken from the start value in the project.
- **Not resolved** (PARTIAL): mostly `QBAD` of the safety modules, whose data blocks TIA Portal does not export.
- **Not compiled blocks**: TIA Portal refuses to export them. A machine with more than 10 % of such blocks is left out of the database and named at the start of the build. SV94551 had 113 of them, among them the alarm block. Its copy was compiled in TIA Portal in the VM (safety program included, 0 errors) and exported with `export_full.ps1`; now nothing is missing. The exporter arguments `compile blocks` (`export_blocks.ps1`) can compile the normal blocks of a copy in memory, but never the safety program.
- **OB1 not exported**: the reader starts at the blocks that no exported block calls and says so: "called when a block that was not exported calls it". No machine needs this now.
- **Where to find a signal in the PLC**: line `In TIA Portal: "LTLL_Alarm".Fault[434]`. Blocks with standard access also show the address (`DB140.DBX4.0`), calculated from the declaration. Optimized blocks (alarm blocks of Ecoclean and Marposs) have no DBX address. The search accepts the name and the address.
- **Measured positions**: an alarm that only compares the measured position of an axis has no sensor to list; WHAT TO CHECK names the axis instead.

## Siemens machines of CH2, 2026-12-23
- **Source**: folders `SVnnnnn_LEHNERT`, `_VIVERK`, `_BAYER` in the root: `SIMATIC` (copy of the project), `Schematic` (PDF), `Texts\PROJECT_n.hmi` (panel project, not for Bayer), `SOURCES.txt`.
- **Lehnert and Viverk**: number, text and alarm bit come from the WinCC flexible project (`hmi_texts.py`, a reader for the SQL Server file; no SQL Server is needed). Messages that compare a measured value with a limit have no alarm bit and are not in the list.
- **Bayer**: number = 700000 + bit number in DB126. The backup has no screen texts: the text is the title of the network that sets the bit, and the summary says so. Titles that are used many times get the names of their signals in [brackets]. Bits that are only written by byte transfers are not in the list (only directly activated bits are shown).
- **Protected blocks**: never opened. When an alarm is the result of a protected block, the program shows the signals that its caller gives to it.
- **Drawings**: `eplan_drawing.py`. The Viverk drawings are pictures: `Schematic\sheets.csv` (PDF page; sheet; title) was read once from the title blocks, the channel names come from the PLC program and are marked "name from the program". They have no parts list.
- **Names** (OP50 measuring, Intermediate washer, Final washer, Assembly + leak test) come from the title blocks; `machine_names.csv` wins.

## Android viewer with sectors, 2026-12-23
- The app has both sectors. It starts in the sector used last; the arrow at the top left goes back to the choice. Search, favorites, recent alarms and spare parts belong to the sector.
- `app_export.py` writes `index_CH2.js`, `parts_CH2.js` ... for each sector and one file for each machine. Repeated lines are stored once.
- TIA signals show their name (or DBX address), comparisons show the DBW/DBD address when the block has standard access, NC alarms say that there is no ladder.

## NC alarms with their PLC signals, 2026-12-23
- An alarm of the NC program (SETAL) shows the PLC signals that its conditions use, for example `DBI_Tooldata_inGrp11_21` = `DB209.DBX32.5`. The Ladder tab draws the networks that make these signals, on the PC and in the app. They are not the alarm itself.
- The link is read from the program: the calls of `FC21` (Funct 4 = PLC to NC) say which data block goes to which byte of `$A_DBB`. If the program does not say it, the definition of the NC is shown and no address is given.
- VALUES: numbers that the NC program defines itself and never changes. Positions that are set on the machine are only named, the backup does not have them.
- `s7_logic.py`: pointers built in the local memory for a copy call (`FC21`, `BLKMOV`) are followed. These constants are not used in conditions: a loop or a called block can change a local value later.

## One .exe file, 2026-12-24
- `Build_Exe.cmd` (`make_exe.py`) refreshes `FirstCheck_Portable` and packs it into `FirstCheck.exe` in the root folder: program, Python, databases and electrical drawings. It uses the C# compiler of Windows; nothing is downloaded.
- First start: the antivirus can check the file for about a minute before the window appears, then the program is unpacked to `%LOCALAPPDATA%\Barros_Industrial_Diagnostics\<build>` (about 850 MB, no administrator needed). Next starts take about a second.
- Comments and notes of the technician are in `my_data` in the same place. A newer exe keeps them and removes the older build.
- The exe has no digital signature. Windows or the company's antivirus can warn about it or block it; ask IT, do not work around it.

## Second alarm list of the GROB machines (DB126), 2026-12-25
- `DB126` (`DB_ALARM_SERVER`, 704000 and up in the machining centres) was not read before. `alarm_server.py` reads it, for example 704606 of SV94507.
- Bits set by an instruction are shown like the other alarms. Most bits are missing criteria of a function diagram: the program writes the criteria and gives the diagram data block and the number 126 to a protected block (`FC168`, `FC170`), which reports them. The protected block is never opened.
- The link is read from the diagram data block: `adress_in_alarmDB` (long lists: `adress_in_extend_alarmDB`) is the first byte of its criteria in DB126. Example: DB182 has 68, criterion 63 is DB182.DBX37.6, so the alarm is DB126.DBX75.6 = 704606. Without this field or without the call there is no link.
- The summary shows the criterion and its condition, the Ladder tab draws the network of the criterion. The logic of the protected block is not available.
- Criteria that the program always fulfils are hidden (always false). Texts without a link have the status `Not linked`: hidden, and the search by exact number says why. Empty and reserve texts are left out.
- Every text exists twice, as alarm and as operator message. The alarm shows the number of its message; the search in the alarm list of the machine finds both.
## Alarms made from whole bytes, words and panel texts, 2026-12-25
- All backups were compared with the database; about 1,000 alarms were hidden although the machine can raise them. They are in the list now:
- GROB, copied as a byte or word: conveyors, rotary tables and lifts (7502xx in DB126), code readers (7013xx), laser marking of SV94502. `s7_logic.py` follows the output of a called block, a local word (only when it has one source) and the own data block.
- GROB, error number that chooses the bit (7012xx, 7016xx in SV94508, 13, 29, 52): one alarm for each number, shown as `[number == n]`.
- GROB, safety diagram (754800 and up): the protected block FC1073 gives its result words to the program; the link to the criteria comes from its own comment ("criteria 1-32"). The logic of the block stays closed.
- TIA: a bit without a text in the data block takes the text of the panel (Zeiss SV94537/47, Marposs SV94551/53), only when the place is certain and the program uses the bit.
- Not listed: bits of DB126 without any text, reserves, and words with two possible sources.

## Conveyor alarms and alarms without a link, 2026-12-25
- A photo of the alarm history showed 752061 (SV94508, SV94513, SV94552), which the program hid. The open block of a conveyor gets the number 126 as a parameter (`DB_Fault`) and gives it to the protected block; `s7_logic.py` now carries the number into the called block. 2,671 alarms in 15 GROB machines got their link.
- `Not linked` alarms stay out of the lists, but the search by their exact number shows them, with the text, the devices named in it and the warning that no link was found (Windows and Android).

## Name, coverage and release, 2026-12-28
- The program is called FirstCheck on Windows and Android. The folder of the technician's notes, the database files and the Android package keep their first names, so an update finds the notes and Android accepts it.
- `Build_Release.cmd` (`release.py`) makes a complete release: tests, databases from the backups, coverage, portable folder, exe and both APKs. It stops at the first problem. `--keep-databases` skips the databases when only the program changed.
- `coverage.py` writes `FirstCheck_Release\coverage.html`: for every machine, how many alarms have their bit, are found only by exact number or never come, and the inputs, outputs and spare parts. It is compared with the last release alarm by alarm.
- When something was lost, the old databases come back and no program file is made. After checking the list, `--accept-losses` accepts it.
- `FirstCheck_Release\release.json` holds version, size and SHA-256 of the exe and the APKs.
