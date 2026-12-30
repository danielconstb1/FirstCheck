"""Build the offline manufacturer manuals cross-reference index (data/barros_manuals.sqlite3).

    python manuals_import.py [manuals_root] [output_db]

Reads local PDFs from D:\\Manuals (read-only) using vendored pypdf and writes:
  - NC / System / Drive alarm codes -> title, cause, remedy, manual file, PDF page
  - NC<->PLC / PMC interface signals (Fanuc G/F; Siemens DB10, DB11, DB18, DB19, DB21-DB30, DB31-DB61) -> signal name, symbol, direction, manual file, PDF page
"""
import logging, os, re, sys, time
from datetime import datetime
from pathlib import Path

_VENDOR = Path(__file__).with_name('vendor')
if _VENDOR.is_dir() and str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

import manuals_db

# Catalog of known manuals relative to manuals_root (D:\Manuals).
# Order matters: earlier manuals take precedence when duplicate codes exist (INSERT OR IGNORE).
CATALOG = [
    # FANUC 31i-A
    {
        'id': 'B-63945EN',
        'controller': 'fanuc_31ia',
        'title': 'FANUC 31i-A Maintenance Manual (B-63945EN/04)',
        'rel': 'Fanuc/B-63945EN_04_09.pdf',
        'alt': 'Fanuc/Maintanance_Manual_31A_B-63945EN_04_08.pdf',
        'kind': 'fanuc_alarms',
    },
    {
        'id': 'B-63947EN',
        'controller': 'fanuc_31ia',
        'title': 'FANUC 31i-A Operation & Maintenance Handbook (B-63947EN/01)',
        'rel': 'Fanuc/Operantion_and_Maintanance_Handbook_31A_B-63947EN_01_03.pdf',
        'alt': 'FANUC PDF/B-63947EN_01_03.pdf',
        'kind': 'fanuc_handbook',
    },
    # FANUC 31i-B
    {
        'id': 'B-64485EN',
        'controller': 'fanuc_31ib',
        'title': 'FANUC 31i-B Maintenance Manual (B-64485EN/03)',
        'rel': 'Fanuc/B-64485EN_03_05.pdf',
        'alt': 'Fanuc/Maintanance_Manual_31B_B-64485EN_03_03.pdf',
        'kind': 'fanuc_alarms',
    },
    {
        'id': 'B-64487EN',
        'controller': 'fanuc_31ib',
        'title': 'FANUC 31i-B Operation & Maintenance Handbook (B-64487EN/08)',
        'rel': 'Fanuc/Operation_and_Maintanace_Handbook_31B_B-64487EN_08.pdf',
        'alt': 'FANUC PDF/B-64487EN_08.pdf',
        'kind': 'fanuc_handbook',
    },
    # FANUC Servo / Spindle Amplifier & Parameter Manuals (apply to 31i-A & 31i-B)
    {
        'id': 'B-65515EN',
        'controller': 'fanuc_31ib',
        'controllers': ('fanuc_31ia', 'fanuc_31ib'),
        'title': 'FANUC Servo/Spindle Amplifier Maintenance Manual (B-65515EN/01)',
        'rel': 'Fanuc/B-65515EN_01_07.pdf',
        'kind': 'fanuc_amp',
    },
    {
        'id': 'B-65270EN',
        'controller': 'fanuc_31ib',
        'controllers': ('fanuc_31ia', 'fanuc_31ib'),
        'title': 'FANUC AC Servo Motor αi/βi Parameter Manual (B-65270EN/08)',
        'rel': 'Fanuc/B-65270EN_08.pdf',
        'kind': 'fanuc_servo_param',
    },
    {
        'id': 'B-65285EN',
        'controller': 'fanuc_31ia',
        'controllers': ('fanuc_31ia', 'fanuc_31ib'),
        'title': 'FANUC αi Series Servo/Spindle Amplifier Maintenance Manual (B-65285EN/04)',
        'rel': 'Fanuc/B-65285EN_04_10.pdf',
        'kind': 'fanuc_ai_amp',
    },
    {
        'id': 'B-65280EN',
        'controller': 'fanuc_31ib',
        'controllers': ('fanuc_31ia', 'fanuc_31ib'),
        'title': 'FANUC AC Spindle Motor αi/βi Parameter Manual (B-65280EN/06)',
        'rel': 'Fanuc/B-65280EN_06.pdf',
        'kind': 'fanuc_spindle_param',
    },
    {
        'id': 'B-64513EN',
        'controller': 'fanuc_31ib',
        'title': 'FANUC 31i-B PMC Programming Manual (B-64513EN/01)',
        'rel': 'Fanuc/B-64513EN_01.pdf',
        'kind': 'fanuc_pmc',
    },
    # SIEMENS SINUMERIK 840D sl / SINAMICS S120
    {
        'id': 'DAsl',
        'controller': 'siemens_840dsl',
        'title': 'SINUMERIK 840D sl Diagnostics Manual (10/2015)',
        'rel': 'DocOnCd V4.7 SP4/data/tomcat/webapps/NCCOM04/data/DAsl_1015_en_en-US_109481516.pdf',
        'kind': 'siemens_da',
    },
    {
        'id': 'LIS2sl',
        'controller': 'siemens_840dsl',
        'title': 'SINUMERIK 840D sl NC Variable & Interface Signals (LIS2sl, 10/2015)',
        'rel': 'DocOnCd V4.7 SP4/data/tomcat/webapps/NCCOM04/data/LIS2sl_1015_en_109481500.pdf',
        'kind': 'siemens_lis2',
    },
    {
        'id': 'S120',
        'controller': 'siemens_840dsl',
        'title': 'SINAMICS S120/S150 List Manual (06/2020)',
        'rel': 'Siemens Manual/S120_S150_list_man_0620_en-US.pdf',
        'alt': 'DocOnCd V4.7 SP4/data/tomcat/webapps/NCCOM04/data/S120_S150_List_Manual_LH1_0414_eng_99682911.pdf',
        'kind': 'siemens_s120',
    },
]


def load_pypdf():
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    import pypdf
    return pypdf


def clean_text(text, max_len=600):
    """Collapse PDF line breaks, soft hyphens, and excess whitespace into readable English text."""
    if not text:
        return ''
    s = text.replace('\u00ad', '').replace('\u2010\n', '').replace('-\n', '')
    s = re.sub(r'©\s*MyFANUC\b[^\n]*', '', s)
    s = re.sub(r'\b[A-Za-z0-9+/]{32,}={0,2}\b', '', s)
    s = re.sub(r'\s+', ' ', s).strip()
    if max_len and len(s) > max_len:
        cut = s[:max_len]
        dot = cut.rfind('. ')
        s = (cut[:dot + 1] if dot > max_len // 2 else cut.rstrip() + '...')
    return s


def page_fragments(page):
    """Extract positioned text fragments as [(y, x, text)] from one pypdf page."""
    frags = []
    def visit(text, cm, tm, font, size):
        t = text.strip()
        if not t:
            return
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        frags.append((round(y, 1), round(x, 1), t))
    page.extract_text(visitor_text=visit)
    return frags


def _group_rows(frags, tol=3.0):
    """Group (y, x, text) fragments into visual rows top-to-bottom."""
    rows = []
    for y, x, t in sorted(frags, key=lambda f: (-f[0], f[1])):
        if rows and abs(rows[-1][0] - y) <= tol:
            rows[-1][1].append((x, t))
        else:
            rows.append([y, [(x, t)]])
    for r in rows:
        r[1].sort(key=lambda it: it[0])
    return rows


# ---------------------------------------------------------------------------
# FANUC alarm parser (Maintenance Manual Appendix A & Handbook Chapter 8)
# ---------------------------------------------------------------------------

FANUC_SUBSECTION = [
    (re.compile(r'^(?:\(\d+\)|8\.1\.1)\s+.*(?:\(PS\s+alarm\)|Alarms on program and operation)', re.I), 'PS'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.2)\s+.*(?:\(SW\s+alarm\)|Parameter writing alarm)', re.I), 'SW'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.3)\s+.*(?:\(SV\s+alarm\)|Servo alarms)', re.I), 'SV'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.4)\s+.*(?:\(OT\s+alarm\)|Overtravel alarms)', re.I), 'OT'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.5)\s+.*(?:\(IO\s+alarm\)|Memory file alarms)', re.I), 'IO'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.6)\s+.*(?:\(PW\s+alarm\)|Alarms requiring power to be turned off)', re.I), 'PW'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.7)\s+.*(?:\(SP\s+alarm\)|Spindle alarms)', re.I), 'SP'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.8)\s+.*(?:\(OH\s+alarm\)|Overheat alarms)', re.I), 'OH'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.9)\s+.*(?:\(DS\s+alarm\)|Other alarms)', re.I), 'DS'),
    (re.compile(r'^(?:\(\d+\)|8\.1\.10)\s+.*(?:\(IE\s+alarm\)|Malfunction prevention)', re.I), 'IE'),
    (re.compile(r'^(?:A\.2\.1|8\.5)\b', re.I), 'PMC'),
    (re.compile(r'^A\.2\.2\b', re.I), 'PMC_SYS'),
    (re.compile(r'^A\.2\.3\b', re.I), 'SKIP'),
    (re.compile(r'^A\.2\.4\b', re.I), 'SKIP'),
    (re.compile(r'^(?:A\.3|8\.2)\s+ALARM LIST\s*\(\s*SERIAL SPINDLE', re.I), 'SP'),
    (re.compile(r'^(?:A\.4|8\.3|8\.7)\b', re.I), 'SKIP'),
]

FANUC_CODE_RE = re.compile(
    r'^(?:(PS|BG|SR|SW|SV|OT|IO|PW|SP|OH|DS|IE)(\d{3,4})|(ER|WN)(\d{2})|(\d{4}))(?:\s+(.*))?$'
)
FANUC_TITLE_DESC_SPLIT = re.compile(
    r'^([A-Z0-9_ :/\-().,*+#&\'"]{3,}?)\s+((?:[A-Z][a-z]|A\s+[a-z]|I\s+[a-z]|1\)|1\.|\(1\)|-\s+[A-Z]).*)$'
)
FANUC_REMEDY_START = re.compile(
    r'(?:^|(?<=[.!?])\s+)'
    r'(?=(?:Check|Modify|Correct|Replace|Confirm|Verify|Turn\s+off|Turn\s+on|Set\b|Change|Reprogram|Perform|'
    r'Clear|Contact|Reduce|Remove|Consult|Improve|Eliminate|Investigate|Reset|Execute|Specify|Review|Inspect|'
    r'Adjust|Ensure|Use\b|Reconnect|Delete|Please\b|Either\b|Refer\s+to|See\s+(?:Section|Chapter|the|parameter|DGN)|'
    r'Release|Separate|Make\s+sure|Do\s+not\b|Take\s+(?:appropriate|necessary|the\s+action)|Be\s+sure\s+to|'
    r'Press\b|Select\b|Enter\b|Switch\b|Power\s+(?:off|on)|Restart|Cancel\b|Move\b|Disable|Enable|Return\b|'
    r'Input\b|Output\b|Mount\b|Install|Tighten|Clean|Close\b|Open\b|Stop\b|Start\b|Divide|Increase|Decrease|'
    r'Limit\b|Keep\b|Avoid|Retry|After\s+(?:checking|correcting|modifying|replacing|turning|setting|canceling|completing)|'
    r'To\s+(?:clear|cancel|release|reset|perform|enable|avoid|prevent|suppress|recover|resume|restore|continue)|'
    r'The\s+[\w\s\-]{1,40}\s+can\s+be\s+(?:suppressed|canceled|cleared|reset|released|avoided)|'
    r'When\s+this\s+alarm\s+occurs|If\s+this\s+alarm\s+(?:occurs|is\s+issued|persists|recurs))\b)',
    re.I,
)


def _split_fanuc_cause_remedy(desc):
    """Split a Fanuc alarm description into (cause, remedy) wherever an action/remedy sentence begins."""
    s = clean_text(desc, 950)
    if not s:
        return '', ''
    # Prefer a remedy sentence after a cause sentence; if the whole text starts with a remedy verb, keep cause empty or brief.
    for m in FANUC_REMEDY_START.finditer(s):
        pos = m.start()
        if pos > 15:
            return clean_text(s[:pos], 500), clean_text(s[pos:], 550)
    # Check if the entire description is itself an imperative remedy (e.g. "Turn off power and check...")
    if FANUC_REMEDY_START.match(s):
        return '', clean_text(s, 550)
    return clean_text(s, 550), ''


def parse_fanuc_alarm_pages(pages_frags, controller, manual_id):
    """Parse Fanuc alarm list pages [(page_no, frags)] -> list of alarm_refs tuples."""
    entries = []
    seen = set()
    category = 'PS'
    mode = 'cnc'  # 'cnc' | 'spindle' | 'pmc'
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        code = cur['code']
        if code not in seen:
            seen.add(code)
            title = clean_text(' '.join(cur['title']), 180)
            if cur['mode'] == 'spindle':
                cause = clean_text(' '.join(cur['desc']), 500)
                remedy = clean_text(' '.join(cur['remedy']), 500)
            elif cur['mode'] == 'pmc':
                cause = clean_text(' '.join(cur['desc']), 500)
                remedy = clean_text(' '.join(cur['remedy']), 500)
            else:
                cause, remedy = _split_fanuc_cause_remedy(' '.join(cur['desc']))
            num_m = re.search(r'(\d+)$', code)
            code_num = str(int(num_m.group(1))) if num_m else code
            if title or cause or remedy:
                entries.append((controller, code, code_num, cur['cat'], title, cause, remedy, manual_id, cur['page']))
        cur = None

    for page_no, frags in pages_frags:
        if not frags:
            continue
        rows = _group_rows(frags, tol=3.5)
        # Skip running headers/footers (top/bottom margins)
        y_vals = [r[0] for r in rows]
        if not y_vals:
            continue
        y_top = max(y_vals)
        y_bot = min(y_vals)
        # Detect column layout on this page from table header if present
        desc_x = 260.0
        rem_x = 250.0
        sp_desc_x = 380.0
        for y, items in rows:
            line = ' '.join(t for _, t in items)
            if 'Faulty location' in line and 'Description' in line:
                mode = 'spindle'
                for x, t in items:
                    if 'Faulty' in t:
                        rem_x = x - 8
                    elif 'Description' in t:
                        sp_desc_x = x - 8
                break
            if 'Faulty location/corrective action' in line or ('Alarm number' in line and 'Contents' in line):
                mode = 'pmc'
                break
            if ('Number' in line or 'No.' in line) and 'Message' in line and 'Description' in line:
                mode = 'cnc'
                for x, t in items:
                    if 'Description' in t and x > 180:
                        desc_x = x - 12
                break

        # Detect if this page is a mini-TOC listing many subsections; ignore subsection switches on it.
        sub_hits_on_page = sum(
            1 for _, items in rows
            for pat, _ in FANUC_SUBSECTION
            if len(' '.join(t for _, t in items).strip()) < 110 and pat.search(' '.join(t for _, t in items).strip())
        )
        toc_like_page = sub_hits_on_page >= 4

        for y, items in rows:
            line = ' '.join(t for _, t in items).strip()
            if not line:
                continue
            # Skip running page header/footer lines
            if y >= y_top - 4 and ('APPENDIX' in line or 'B-6394' in line or 'B-6448' in line or 'ALARM LIST' in line):
                continue
            if re.fullmatch(r'-?\s*\d{1,4}\s*-?', line):
                continue
            if re.match(r'^B-6[34]\d{3}EN/\d+', line):
                continue
            if re.match(r'^(Number|No\.)\s+Message\s+Description$', line):
                continue
            if 'Faulty location' in line and ('Description' in line or 'Contents' in line):
                continue
            # Ignore TOC-style dotted lines
            if '.....' in line:
                continue

            # Check subsection change
            sub_hit = None
            if not toc_like_page:
                for pat, cat in FANUC_SUBSECTION:
                    if pat.search(line) and len(line) < 110:
                        sub_hit = cat
                        break
            if sub_hit:
                flush()
                category = sub_hit
                if sub_hit == 'PMC':
                    mode = 'pmc'
                elif sub_hit == 'SP' and 'SERIAL SPINDLE' in line.upper():
                    mode = 'spindle'
                elif sub_hit not in ('SKIP', 'PMC_SYS'):
                    mode = 'cnc'
                continue

            if category in ('SKIP', 'PMC_SYS'):
                continue

            # Check if left-most column starts a new alarm code
            first_x, first_t = items[0]
            m = FANUC_CODE_RE.match(first_t) if first_x < 180 else None
            if m:
                pref, num, pmc_pref, pmc_num, bare_num, rest = m.groups()
                if pref:
                    code = f'{pref}{int(num):04d}'
                    cat = pref
                elif pmc_pref:
                    code = f'{pmc_pref}{pmc_num}'
                    cat = 'PMC'
                elif bare_num:
                    if category in ('PS', 'SW', 'SV', 'OT', 'IO', 'PW', 'SP', 'OH', 'DS', 'IE'):
                        code = f'{category}{bare_num}'
                        cat = category
                    else:
                        code = bare_num
                        cat = category
                else:
                    code = ''
                    cat = category

                if code:
                    flush()
                    cur = {'code': code, 'cat': cat, 'mode': mode, 'page': page_no, 'title': [], 'desc': [], 'remedy': []}
                    if rest:
                        if mode == 'cnc':
                            m_split = FANUC_TITLE_DESC_SPLIT.match(rest)
                            if m_split:
                                cur['title'].append(m_split.group(1).strip())
                                cur['desc'].append(m_split.group(2).strip())
                            else:
                                cur['title'].append(rest)
                        else:
                            cur['title'].append(rest)
                    for x, t in items[1:]:
                        if mode == 'spindle':
                            if x >= sp_desc_x:
                                cur['desc'].append(t)
                            elif x >= rem_x:
                                cur['remedy'].append(t)
                            elif x < 210:
                                cur['title'].append(t)
                            else:
                                rm = re.match(r'^[0-9A-F]{2}\s+(.+)$', t)
                                if rm:
                                    cur['remedy'].append(rm.group(1))
                        elif mode == 'pmc':
                            if x >= 340:
                                cur['desc'].append(t)
                            elif x >= 200:
                                cur['remedy'].append(t)
                            else:
                                cur['title'].append(t)
                        else:
                            if x >= desc_x:
                                cur['desc'].append(t)
                            else:
                                m_split = FANUC_TITLE_DESC_SPLIT.match(t)
                                if m_split:
                                    cur['title'].append(m_split.group(1).strip())
                                    cur['desc'].append(m_split.group(2).strip())
                                else:
                                    cur['title'].append(t)
                    continue

            # Continuation row of current alarm
            if cur is not None:
                for x, t in items:
                    if mode == 'spindle':
                        if x >= sp_desc_x:
                            cur['desc'].append(t)
                        elif x >= rem_x:
                            cur['remedy'].append(t)
                        elif x < 210:
                            cur['title'].append(t)
                    elif mode == 'pmc':
                        if x >= 340:
                            cur['desc'].append(t)
                        elif x >= 200:
                            cur['remedy'].append(t)
                        else:
                            cur['title'].append(t)
                    else:
                        if x >= desc_x:
                            cur['desc'].append(t)
                        elif x < desc_x - 10 and len(cur['title']) < 4:
                            # Continuation of multi-line uppercase message title
                            if t.isupper() or re.fullmatch(r'[A-Z0-9 :/\-().,*+#&\']+', t):
                                cur['title'].append(t)
                            else:
                                cur['desc'].append(t)
                        else:
                            cur['desc'].append(t)

    flush()
    return entries


def parse_fanuc_troubleshooting_pages(pages_text):
    """Parse Fanuc Maintenance Manual Troubleshooting chapter (Ch. 10/11) -> {code: (cause, remedy, page)}."""
    sec_re = re.compile(r'^(?:\d+\.\d+\s+)?ALARM\s+((?:PS|SR|SV|DS|OH|OT|SP|PW)\d{4})(?:\s+TO\s+(?:PS|SR|SV|DS|OH|OT|SP|PW)?(\d{4}))?', re.I)
    out = {}
    cur_codes = []
    cur_page = 0
    section = 'cause'
    cause_lines, rem_lines = [], []

    def flush():
        if not cur_codes:
            return
        cause = clean_text(' '.join(cause_lines), 450)
        rem = clean_text(' '.join(rem_lines), 580)
        if not rem and cause:
            cause, rem = _split_fanuc_cause_remedy(cause)
        if rem or cause:
            for c in cur_codes:
                out[c] = (cause, rem, cur_page)

    for page_no, text in pages_text:
        if not text:
            continue
        for raw_line in text.splitlines():
            s = raw_line.strip()
            if not s or re.fullmatch(r'-?\s*\d{1,4}\s*-?', s) or 'TROUBLESHOOTING' in s and ('B-6394' in s or 'B-6448' in s):
                continue
            if '.....' in s:
                continue
            m = sec_re.match(s)
            if m:
                code1 = m.group(1).upper()
                # Consecutive ALARM headings share the same troubleshooting section (e.g. SV0462 + SV0463)
                if cur_codes and not cause_lines and not rem_lines:
                    cur_codes.append(code1)
                else:
                    flush()
                    cur_codes = [code1]
                    cur_page = page_no
                    section = 'cause'
                    cause_lines, rem_lines = [], []
                if m.group(2):
                    pref = code1[:2]
                    n1, n2 = int(code1[2:]), int(m.group(2))
                    if 0 < n2 - n1 <= 10:
                        for n in range(n1 + 1, n2 + 1):
                            cur_codes.append(f'{pref}{n:04d}')
                continue
            # Stop current alarm section on a new numbered section without ALARM
            if re.match(r'^\d+\.\d+(?:\.\d+)?\s+[A-Z]', s) and cur_codes:
                flush()
                cur_codes = []
                cause_lines, rem_lines = [], []
                continue
            if not cur_codes:
                continue
            low = s.lower()
            if low in ('countermeasures', 'countermeasure', 'check items', 'action', 'actions', 'remedy'):
                section = 'remedy'
                continue
            if low in ('causes and countermeasures', 'cause and countermeasure', 'causes'):
                section = 'both'
                continue
            if low.startswith('related parameter') or low.startswith('- example of connection'):
                section = 'skip'
                continue
            if section == 'skip':
                continue
            if section == 'remedy':
                rem_lines.append(s)
            elif section == 'both':
                if s.startswith(('•', '1 ', '2 ', '3 ', '(1)', '(2)')):
                    rem_lines.append(s)
                elif s.startswith('- ') and s not in ('- VRDY',):
                    section = 'remedy'
                    rem_lines.append(s)
                else:
                    cause_lines.append(s)
            else:
                cause_lines.append(s)
    flush()
    return out


def parse_fanuc_amp_troubleshooting_pages(pages_text, controllers, manual_id):
    """Parse FANUC B-65515EN Part II Section 4 (4.1/4.2/4.4 + 4.3 Servo Software & Notes 1-5) -> list of alarm_refs tuples."""
    hdr_re = re.compile(r'^4\.\d+\.\d+\s+(.+?)\(((?:(?:SV|SP)\d{4}(?:\s*,\s*)?)+)\)', re.I)
    s43_row_re = re.compile(r'^((?:SV|DS)\d{4})\s+(.*)$')
    note_hdr_re = re.compile(r'^Note\s+(\d+)\s*:\s*(.*)$', re.I)
    entries = []
    seen = set()
    cur = None
    mode = 'skip'
    in_43 = False
    s43_rows = []
    s43_cur = None
    notes = {}
    cur_note = None

    def flush():
        nonlocal cur
        if not cur:
            return
        title = clean_text(cur['title'], 140)
        cause = clean_text(' '.join(cur['meaning']), 450)
        remedy = clean_text(' '.join(cur['action']), 600)
        if not remedy and cause:
            cause, remedy = _split_fanuc_cause_remedy(cause)
        if cause or remedy:
            for code in cur['codes']:
                cat = code[:2]
                code_num = str(int(code[2:]))
                for ctrl in controllers:
                    k = (ctrl, code)
                    if k not in seen:
                        seen.add(k)
                        entries.append((ctrl, code, code_num, cat, title, cause, remedy, manual_id, cur['page']))
        cur = None

    def flush_43():
        nonlocal s43_cur, cur_note
        if s43_cur:
            s43_rows.append(s43_cur)
            s43_cur = None
        for item in s43_rows:
            code = item['code']
            cat = code[:2]
            code_num = str(int(code[2:]))
            raw_body = clean_text(' '.join(item['lines']), 600)
            note_refs = re.findall(r'See\s+Note\s+(\d+)', raw_body, re.I)
            raw_body = re.sub(r'→?\s*See\s+Note\s+\d+\.?', '', raw_body, flags=re.I).strip()
            cause, rem = _split_fanuc_cause_remedy(raw_body)
            note_texts = [clean_text(' '.join(notes[n]), 480) for n in note_refs if n in notes]
            if note_texts:
                rem = clean_text(' '.join([x for x in (rem, *note_texts) if x]), 600)
            if not cause and not rem:
                continue
            for ctrl in controllers:
                k = (ctrl, code)
                if k not in seen:
                    seen.add(k)
                    entries.append((ctrl, code, code_num, cat, item['title'], cause, rem, manual_id, item['page']))
        s43_rows.clear()
        notes.clear()
        cur_note = None

    for page_no, text in pages_text:
        if not text:
            continue
        for raw_line in text.splitlines():
            s = raw_line.strip()
            if not s or re.fullmatch(r'-?\s*\d{1,4}\s*-?', s):
                continue
            if s.startswith(('B-65515EN', '4. TROUBLESHOOTING', 'AND ACTION', 'TROUBLESHOOTING', 'FOR THE αi-B', '© MyFANUC')):
                continue
            if re.fullmatch(r'[A-Za-z0-9+/]{32,}={0,2}', s):
                continue

            if re.match(r'^4\.3\s+SERVO SOFTWARE', s, re.I):
                flush()
                in_43 = True
                continue
            if in_43:
                if re.match(r'^4\.4\s+', s):
                    flush_43()
                    in_43 = False
                    continue
                nm = note_hdr_re.match(s)
                if nm:
                    if s43_cur:
                        s43_rows.append(s43_cur)
                        s43_cur = None
                    cur_note = nm.group(1)
                    notes.setdefault(cur_note, [])
                    if nm.group(2).strip():
                        notes[cur_note].append(nm.group(2).strip())
                    continue
                if cur_note is not None:
                    notes[cur_note].append(s)
                    continue
                if s.startswith('No. Message Description') or s.startswith('The following table lists alarms'):
                    continue
                rm = s43_row_re.match(s)
                if rm:
                    if s43_cur:
                        s43_rows.append(s43_cur)
                    s43_cur = {'code': rm.group(1).upper(), 'title': rm.group(2).strip(), 'lines': [], 'page': page_no}
                elif s43_cur is not None:
                    s43_cur['lines'].append(s)
                continue

            m = hdr_re.match(s)
            if m:
                flush()
                codes = [c.upper() for c in re.findall(r'(?:SV|SP)\d{4}', m.group(2), re.I)]
                cur = {'codes': codes, 'title': m.group(1).strip(), 'meaning': [], 'action': [], 'page': page_no}
                mode = 'meaning'
                continue
            if cur is None:
                continue
            if re.match(r'^\(1\)\s*Meaning', s, re.I):
                mode = 'meaning'
                continue
            if re.match(r'^\(2\)\s*(?:Cause and troubleshooting|Action|Remedy|Troubleshooting)', s, re.I):
                mode = 'action'
                continue
            if mode == 'meaning' and (re.match(r'^\(a\)\s', s) or re.match(r'^\(1\)\s+If\s+this\s+alarm', s, re.I)):
                mode = 'action'
            if re.match(r'^4\.\d+\s+[A-Z]', s):
                flush()
                continue
            if mode == 'meaning':
                cur['meaning'].append(s)
            elif mode == 'action':
                cur['action'].append(s)
    if in_43:
        flush_43()
    flush()
    return entries


# ---------------------------------------------------------------------------
# FANUC Servo Parameter Manual (B-65270EN Sec. 4.2), αi Amp Spindle Alarms
# (B-65285EN Sec. 3.4), Spindle State Errors (B-65280EN App. D.2), and
# 31i-B PMC Alarms & System Relays (B-64513EN Ch. 12 / Sec. 2.2.4)
# ---------------------------------------------------------------------------

def parse_fanuc_servo_param_pages(pages_text, controllers, manual_id, sv417_page=None, app_d_page=None):
    """Parse B-65270EN Section 4.2 Servo Alarms (subsections (1)-(4), Actions 1-4, Supplementaries 1-6)."""
    row_re = re.compile(r'^((?:SV|DS)\d{4})\s+(.*)$')
    act_re = re.compile(r'^(Action|Supplementary)\s+(\d+)\s*:\s*(.*)$', re.I)
    entries = []
    seen = set()
    subsec = 1
    rows = []
    cur = None
    notes = {}  # (subsec, num) -> [lines]
    cur_note = None

    def flush_cur():
        nonlocal cur
        if cur:
            rows.append(cur)
            cur = None

    for page_no, text in pages_text:
        if not text:
            continue
        for raw_line in text.splitlines():
            s = raw_line.strip()
            if not s or re.fullmatch(r'-?\s*\d{1,4}\s*-?', s):
                continue
            if s.startswith(('B-65270EN', '4.αiS/', '4. αiS/', 'Number Message Description', 'CAUTION')):
                continue
            if re.match(r'^4\.3\s+', s):
                flush_cur()
                break
            sm = re.match(r'^\(([1-4])\)\s+(.+)$', s)
            if sm and any(k in sm.group(2).lower() for k in ('alarm', 'pulsecoder', 'illegal', 'other')):
                flush_cur()
                cur_note = None
                subsec = int(sm.group(1))
                continue
            am = act_re.match(s)
            if am:
                flush_cur()
                cur_note = (subsec, am.group(2))
                notes[cur_note] = [am.group(3).strip()] if am.group(3).strip() else []
                continue
            rm = row_re.match(s)
            if rm:
                flush_cur()
                cur_note = None
                code = rm.group(1).upper()
                rest = rm.group(2).strip()
                m_split = FANUC_TITLE_DESC_SPLIT.match(rest)
                title = m_split.group(1).strip() if m_split else rest
                body = [m_split.group(2).strip()] if m_split else []
                cur = {'code': code, 'title': [title], 'body': body, 'page': page_no, 'subsec': subsec}
                continue
            if cur_note is not None:
                if not s.startswith(('Parameter No.', 'Diagnosis No.', 'Checking position')):
                    notes[cur_note].append(s)
                continue
            if cur is not None:
                if not cur['body'] and (s.isupper() or re.fullmatch(r'[A-Z0-9 :/\-().,*+#&\']+', s)) and len(cur['title']) < 3:
                    cur['title'].append(s)
                else:
                    cur['body'].append(s)
    flush_cur()

    for item in rows:
        code = item['code']
        cat = code[:2]
        code_num = str(int(code[2:]))
        title = clean_text(' '.join(item['title']), 140)
        raw_body = clean_text(' '.join(item['body']), 650)
        refs = re.findall(r'See\s+(?:Supplementary|Action)\s+(\d+)', raw_body, re.I)
        cleaned_body = re.sub(r'→?\s*See\s+(?:Supplementary|Action)\s+\d+\.?', '', raw_body, flags=re.I).strip()
        cause, rem = _split_fanuc_cause_remedy(cleaned_body)
        note_parts = []
        for n in refs:
            # Skip Action 2 in subsec 1 ("refer to B-65285EN") so B-65515EN / B-65285EN hardware remedies take precedence
            if item['subsec'] == 1 and n == '2':
                continue
            txt = clean_text(' '.join(notes.get((item['subsec'], n), [])), 460)
            if txt:
                note_parts.append(txt)
        if note_parts:
            rem = clean_text(' '.join([x for x in (rem, *note_parts) if x]), 620)
        page = item['page']
        if code == 'SV0417':
            extra = (
                'Check Diagnosis No. 203 bit 4 (PRM): 0 = system software (check DGN 280: MOT#0 Param 2020, '
                'PLC#2 Param 2023, PLS#3 Param 2024, DIR#4 Param 2022, AXS#6 Param 1023); '
                '1 = servo software (check DGN 352 parameter error detail display; see Subsection 2.1.9).'
            )
            rem = clean_text(f'{rem} {extra}' if rem else extra, 620)
            if sv417_page:
                page = sv417_page
        elif code in ('SV0413', 'SV0415') and app_d_page:
            rem = clean_text(
                f'{rem} Check velocity feedback (rotary/linear detector) and detection-unit feedrate limits in Appendix D (p. {app_d_page}).',
                620,
            )
        if not cause and not rem:
            continue
        for ctrl in controllers:
            k = (ctrl, code)
            if k not in seen:
                seen.add(k)
                entries.append((ctrl, code, code_num, cat, title, cause, rem, manual_id, page))
    return entries


def _spindle_led_to_codes(token):
    """Map a 2-char FANUC αi spindle LED alarm code (e.g. '01', '27', 'b0', 'C9', 'd0', 'E1') to 30i/31i SP9xxx codes."""
    t = token.strip().upper()
    if t == '06':
        return ['SP9005', 'SP9006']
    if t == '07':
        return ['SP9006', 'SP9007']
    if re.fullmatch(r'\d{2}', t):
        return [f'SP90{t}']
    m = re.fullmatch(r'([BCDE])(\d)', t)
    if m:
        hi = {'B': 11, 'C': 12, 'D': 13, 'E': 14}[m.group(1)]
        return [f'SP{9000 + hi * 10 + int(m.group(2)):04d}']
    return []


def parse_fanuc_ai_spindle_pages(pages_text, controllers, manual_id):
    """Parse B-65285EN Section 3.4 Spindle Amplifier Troubleshooting (Alarm Code 01..E1) -> alarm_refs tuples."""
    hdr_re = re.compile(r'^3\.4\.\d+\s+Alarm\s+Codes?\s+(.+)$', re.I)
    entries = []
    seen = set()
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        cause = clean_text(' '.join(cur['cause']), 420)
        rem = clean_text(' '.join(cur['action']), 620)
        if not rem and cause:
            cause, rem = _split_fanuc_cause_remedy(cause)
        if rem or cause:
            for code in cur['codes']:
                code_num = str(int(code[2:]))
                for ctrl in controllers:
                    k = (ctrl, code)
                    if k not in seen:
                        seen.add(k)
                        entries.append((ctrl, code, code_num, 'SP', cur['title'], cause, rem, manual_id, cur['page']))
        cur = None

    for page_no, text in pages_text:
        if not text:
            continue
        for raw_line in text.splitlines():
            s = raw_line.strip()
            if not s or re.fullmatch(r'-?\s*\d{1,4}\s*-?', s):
                continue
            if s.startswith(('B-65285EN', '3.TROUBLESHOOTING', '3. TROUBLESHOOTING', 'TROUBLESHOOTING', 'AND ACTION', 'ACTION')):
                continue
            if re.match(r'^3\.5\s+', s):
                flush()
                return entries
            hm = hdr_re.match(s)
            if hm:
                flush()
                raw_codes = hm.group(1)
                tokens = re.findall(r'\b(?:\d{2}|[bBcCdDeE]\d)\b', raw_codes)
                codes = []
                for tok in tokens:
                    for c in _spindle_led_to_codes(tok):
                        if c not in codes:
                            codes.append(c)
                if codes:
                    cur = {
                        'codes': codes,
                        'title': f'SPINDLE AMPLIFIER ALARM (LED {raw_codes.strip()})',
                        'cause': [],
                        'action': [],
                        'in_action': False,
                        'page': page_no,
                    }
                continue
            if cur is None:
                continue
            if re.match(r'^\((?:1|a)\)\s', s) or re.match(r'^(?:Cause and troubleshooting|Action|Remedy)\b', s, re.I):
                cur['in_action'] = True
            if cur['in_action']:
                cur['action'].append(s)
            else:
                cur['cause'].append(s)
    flush()
    return entries


def parse_fanuc_spindle_state_pages(pages_frags, controllers, manual_id):
    """Parse B-65280EN Appendix D.2 List of Spindle State Errors (yellow LED 01..39+) -> alarm_refs tuples."""
    entries = []
    seen = set()
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        code = f"ERR{cur['ind']}"
        title = f"SPINDLE STATE ERROR {cur['ind']} (YELLOW LED {cur['ind']})"
        cause = clean_text(' '.join(cur['desc']), 520)
        rem = clean_text(' '.join(cur['action']), 520)
        if cause or rem:
            for ctrl in controllers:
                k = (ctrl, code)
                if k not in seen:
                    seen.add(k)
                    entries.append((ctrl, code, str(int(cur['ind'])), 'SP_STATE', title, cause, rem, manual_id, cur['page']))
        cur = None

    for page_no, frags in pages_frags:
        if not frags:
            continue
        rows = _group_rows(frags, tol=3.5)
        # In B-65280EN App. D.2, the 2-digit indication number is vertically centered in its row cell,
        # so its y sits midway through its Description/Action lines. Group rows into blocks around each indication.
        ind_y = []
        body_rows = []
        for y, items in rows:
            line = ' '.join(t for _, t in items).strip()
            if not line or 'B-65280EN' in line or 'APPENDIX' in line or 'D.2' in line or 'Indication Description' in line:
                continue
            if re.fullmatch(r'-\s*\d{1,4}\s*-', line):
                continue
            if line.startswith(('When a parameter is set incorrectly', 'error LED (yellow)', 'turned on, and an error', 'When the spindle motor malfunctions', 'amplifier indicator and take')):
                continue
            left_ind = None
            desc_parts, act_parts = [], []
            for x, t in items:
                if x < 105 and re.fullmatch(r'\d{2}', t):
                    left_ind = t
                elif 105 <= x < 320:
                    desc_parts.append(t)
                elif x >= 320:
                    act_parts.append(t)
            if left_ind:
                ind_y.append((y, left_ind))
            if desc_parts or act_parts:
                body_rows.append((y, ' '.join(desc_parts), ' '.join(act_parts)))
        if not ind_y:
            continue
        # Assign each body row to the nearest indication code by vertical distance (since codes are cell-centered)
        # Better: detect cell starts whenever desc starts a new sentence after a gap or assign to closest ind_y.
        ind_y.sort(key=lambda it: -it[0])
        buckets = [{'ind': ind, 'desc': [], 'action': [], 'page': page_no} for _, ind in ind_y]
        for y, d, a in body_rows:
            best = min(range(len(ind_y)), key=lambda i: abs(ind_y[i][0] - y))
            if d:
                buckets[best]['desc'].append(d)
            if a:
                buckets[best]['action'].append(a)
        for b in buckets:
            flush()
            cur = b
            flush()
    flush()
    return entries


def parse_fanuc_pmc_alarm_pages(pages_frags, controller, manual_id):
    """Parse B-64513EN Chapter 12 PMC Alarm Messages (3-column table: Alarm number | Action | Contents)."""
    code_re = re.compile(r'^((?:ER|WN)\d{2})\b\s*(.*)$')
    entries = []
    seen = set()
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        code = cur['code']
        if code not in seen:
            seen.add(code)
            title = clean_text(' '.join(cur['title']), 160)
            remedy = clean_text(' '.join(cur['action']), 580)
            cause = clean_text(' '.join(cur['contents']), 560)
            num_m = re.search(r'(\d+)$', code)
            code_num = str(int(num_m.group(1))) if num_m else code
            if title or cause or remedy:
                entries.append((controller, code, code_num, 'PMC', title, cause, remedy, manual_id, cur['page']))
        cur = None

    for page_no, frags in pages_frags:
        if not frags:
            continue
        rows = _group_rows(frags, tol=3.5)
        for y, items in rows:
            line = ' '.join(t for _, t in items).strip()
            if not line or 'B-64513EN' in line or 'PMC ALARM MESSAGES' in line:
                continue
            if re.fullmatch(r'-\s*\d{1,4}\s*-', line):
                continue
            if 'Alarm number' in line and 'Faulty location' in line:
                continue
            if re.match(r'^NOTE\b', line):
                flush()
                continue
            left_parts, act_parts, cont_parts = [], [], []
            for x, t in items:
                if x < 195:
                    left_parts.append(t)
                elif x < 385:
                    act_parts.append(t)
                else:
                    cont_parts.append(t)
            left_s = ' '.join(left_parts).strip()
            m = code_re.match(left_s) if left_s else None
            if m:
                flush()
                code = m.group(1).upper()
                rest_title = re.sub(r'^' + re.escape(code) + r'\s+', '', m.group(2).strip())
                cur = {
                    'code': code,
                    'title': [rest_title] if rest_title else [],
                    'action': act_parts,
                    'contents': cont_parts,
                    'page': page_no,
                }
                continue
            if cur is not None:
                if left_s and not re.fullmatch(r'\(Note\d+\)(?:\(Note\d+\))*', left_s):
                    cur['title'].append(left_s)
                if act_parts:
                    cur['action'].extend(act_parts)
                if cont_parts:
                    cur['contents'].extend(cont_parts)
    flush()
    return entries


FANUC_PMC_SYSTEM_RELAYS = [
    # Official FANUC 31i-B PMC System Relays from B-64513EN/01 Section 2.2.4 (pp. 96-98)
    ('R9000', 'SYS_OP', 'Operation output register for functional instructions (ADDB/SUBB/MULB/DIVB/COMPB)', 'PMC System', 96),
    ('R9015.0', 'LAD_RUN', 'Ladder execution start signal (ON for first scan cycle at RUN)', 'PMC System', 98),
    ('R9015.1', 'LAD_STP', 'Ladder stop signal (referenced from ladder program)', 'PMC System', 98),
    ('R9091.0', 'OFF_SIG', 'System timer: Constantly OFF signal', 'PMC System', 97),
    ('R9091.1', 'ON_SIG', 'System timer: Constantly ON signal', 'PMC System', 97),
    ('R9091.5', 'CLK200', 'System timer: 200 msec cyclic pulse (104 ms ON / 96 ms OFF)', 'PMC System', 97),
    ('R9091.6', 'CLK1S', 'System timer: 1 sec cyclic pulse (504 ms ON / 496 ms OFF)', 'PMC System', 97),
    ('R9091', 'LAD_ST1', 'System timers & 1st/2nd/3rd ladder execution status signals', 'PMC System', 98),
    ('R9093', 'LAD_ST4', '4th/5th ladder execution status signals', 'PMC System', 98),
]


# ---------------------------------------------------------------------------
# FANUC G/F Signal List parser (Handbook Section 9.1.2)
# ---------------------------------------------------------------------------

FANUC_ADDR_TOKEN = re.compile(r'([GFXY])0*(\d+)(?:[.#]([0-7]))?', re.I)


def expand_fanuc_addresses(addr_text):
    """Expand Fanuc signal address expressions like 'G008#4', 'G018#0 to #3', 'G009.0 - G009.4', 'G010, G011' into canonical list."""
    s = addr_text.replace('\u2013', '-').replace('\u2014', '-').replace('~', '-').strip()
    if not s or '*' in s:
        return []
    out = []
    # 1) Same-byte bit range: G018#0 to #3  or  G009.0 - G009.4  or  G002.6 - G002.0
    m = re.fullmatch(r'([GF])0*(\d+)[.#]([0-7])\s*(?:to|-)\s*(?:[GF]0*(\d+))?[.#]?([0-7])', s, re.I)
    if m:
        area, b1, bit1, b2, bit2 = m.group(1).upper(), int(m.group(2)), int(m.group(3)), int(m.group(4) or m.group(2)), int(m.group(5))
        if b1 == b2:
            lo, hi = min(bit1, bit2), max(bit1, bit2)
            return [f'{area}{b1}.{bit}' for bit in range(lo, hi + 1)]
        # Multi-byte bit range (e.g. G047#0 to G048#1)
        if 0 < b2 - b1 <= 16:
            res = []
            for b in range(b1, b2 + 1):
                start_bit = bit1 if b == b1 else 0
                end_bit = bit2 if b == b2 else 7
                for bit in range(start_bit, end_bit + 1):
                    res.append(f'{area}{b}.{bit}')
            return res
    # 2) Byte range: G010 - G011 or F744 - F745
    m = re.fullmatch(r'([GF])0*(\d+)\s*(?:to|-)\s*[GF]0*(\d+)', s, re.I)
    if m:
        area, b1, b2 = m.group(1).upper(), int(m.group(2)), int(m.group(3))
        if 0 <= b2 - b1 <= 32:
            return [f'{area}{b}' for b in range(b1, b2 + 1)]
    # 3) Same-byte comma bit list: G014#0, #1 or G019.4, .5
    m = re.match(r'^([GF])0*(\d+)[.#]([0-7])((?:\s*,\s*[.#]?[0-7])+)$', s, re.I)
    if m:
        area, byte_n, first_bit, tail = m.group(1).upper(), int(m.group(2)), int(m.group(3)), m.group(4)
        bits = [first_bit] + [int(x) for x in re.findall(r'([0-7])', tail)]
        return [f'{area}{byte_n}.{bit}' for bit in dict.fromkeys(bits)]
    # 4) Explicit individual addresses in text (e.g. 'G010, G011' or 'G004#3')
    for m in FANUC_ADDR_TOKEN.finditer(s):
        area, byte_s, bit = m.group(1).upper(), m.group(2), m.group(3)
        if area not in ('G', 'F'):
            continue
        out.append(f'{area}{int(byte_s)}.{bit}' if bit is not None else f'{area}{int(byte_s)}')
    return list(dict.fromkeys(out))


FANUC_SIG_LINE = re.compile(
    r'^([GF]\d{3}(?:[.#][0-7])?(?:\s*(?:to|-|–|,)\s*(?:[GF]\d{3})?[.#]?[0-7])*)\s*(.*)$',
    re.I,
)
FANUC_TM_TAIL = re.compile(r'\s*(?:[○●\-]\s+[○●\-]|(?<=\s)(?:A\s*A|A\s*B|B\s*A|B\s*B|A\s*-|-\s*A|B\s*-|-\s*B))\s*$')
FANUC_SYM_TAIL = re.compile(
    r'^(.*?)\s+([*+\-]?[A-Z][A-Z0-9_#\-+*]{1,14}(?:\s*(?:to|-|–|,)\s*[*+\-]?[A-Z0-9_#\-+*]{1,14})*)\s*$'
)


def parse_fanuc_signal_text(pages_text, controller, manual_id):
    """Parse Fanuc Handbook Section 9.1.2 (List of Signals in Order of Addresses) from page text -> signal_refs tuples."""
    signals = []
    seen = set()
    in_section = False
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        addr_raw = re.sub(r'\s+', ' ', ' '.join(cur['addr'])).strip()
        body = clean_text(' '.join(cur['body']), 260)
        body = FANUC_TM_TAIL.sub('', body).strip()
        sym, name = '', body
        m_sym = FANUC_SYM_TAIL.match(body)
        if m_sym and m_sym.group(1).strip():
            name = m_sym.group(1).strip()
            sym = m_sym.group(2).strip()
        addrs = expand_fanuc_addresses(addr_raw)
        if addrs and (name or sym):
            for a in addrs:
                if a not in seen:
                    seen.add(a)
                    direction = 'PMC -> CNC' if a.startswith('G') else 'CNC -> PMC'
                    signals.append((controller, a, sym[:80], (name or sym)[:200], direction, manual_id, cur['page']))
        cur = None

    for page_no, text in pages_text:
        if not text:
            continue
        for raw_line in text.splitlines():
            s = raw_line.strip()
            if not s:
                continue
            if '9.1.2' in s and 'Order of Addresses' in s:
                in_section = True
                continue
            if 'Address' in s and 'Signal name' in s and 'Symbol' in s:
                in_section = True
                continue
            if '9.2' in s and 'LIST OF ADDRESSES' in s.upper():
                flush()
                return signals
            if not in_section:
                continue
            if 'SIGNAL LIST' in s or 'T: T series' in s or 'Available only with multi-path' in s:
                continue
            if re.match(r'^B-6[34]\d{3}EN', s) or re.fullmatch(r'\d{1,4}', s):
                continue

            # Ignore X/Y rows (only index CNC<->PMC G/F interface signals)
            if re.match(r'^[XY](?:\d{3}|\*\*\*)', s):
                flush()
                continue

            m = FANUC_SIG_LINE.match(s)
            if m:
                addr_part, rest = m.group(1).strip(), m.group(2).strip()
                # Continuation of a wrapped address range (previous line ended with '-' / '–' / 'to' / ',')
                if cur and re.search(r'(?:to|-|–|,)\s*$', ' '.join(cur['addr']).strip(), re.I) and not cur['body']:
                    cur['addr'].append(addr_part)
                    if rest:
                        cur['body'].append(rest)
                    continue
                flush()
                cur = {'addr': [addr_part], 'body': [rest] if rest else [], 'page': page_no}
                continue

            if cur is not None:
                # Continuation of wrapped bit range like '#6, #0, #1 ...' or 'to #7 ...'
                m_cont = re.match(r'^((?:to|-|–|,)?\s*[.#][0-7](?:\s*(?:to|-|–|,)\s*[.#]?[0-7])*)\s*(.*)$', s, re.I)
                if m_cont and not cur['body']:
                    cur['addr'].append(m_cont.group(1).strip())
                    if m_cont.group(2).strip():
                        cur['body'].append(m_cont.group(2).strip())
                else:
                    cur['body'].append(s)

    flush()
    return signals


def parse_fanuc_signal_pages(pages_frags, controller, manual_id):
    """Compatibility wrapper converting fragment pages [(page_no, frags)] to text lines for parse_fanuc_signal_text."""
    pages_text = []
    for page_no, frags in pages_frags:
        rows = _group_rows(frags, tol=2.8)
        pages_text.append((page_no, '\n'.join(' '.join(t for _, t in items) for _, items in rows)))
    return parse_fanuc_signal_text(pages_text, controller, manual_id)


# ---------------------------------------------------------------------------
# SIEMENS SINUMERIK 840D sl Diagnostics Manual parser (DAsl)
# ---------------------------------------------------------------------------

SIEMENS_DA_START = re.compile(r'^(\d{4,6})\s+(.*)$')
SIEMENS_DA_SKIP_HEADERS = (
    'Diagnostics Manual', 'Alarms', 'NC alarms', 'Cycle alarms', 'HMI alarms',
    'SINAMICS alarms', 'Drive and I/O alarms', 'PLC alarms', 'System responses',
)
SIEMENS_DA_FIELD = re.compile(
    r'^(Parameters|Explanation|Cause|Reaction|Remedy|Programm\s*continuation|Program\s*continuation|Acknowledge|Message value|Drive object|Message class|Component|Definitions)\s*:\s*(.*)$',
    re.I,
)


def parse_siemens_da_pages(pages_text, controller, manual_id):
    """Parse SINUMERIK 840D sl Diagnostics Manual pages [(page_no, text)] -> list of alarm_refs tuples."""
    entries = []
    seen = set()
    category = 'NC'
    cur = None
    field = 'title'

    def flush():
        nonlocal cur
        if not cur:
            return
        code = cur['code']
        if code not in seen:
            seen.add(code)
            title = clean_text(' '.join(cur['title']), 200)
            cause = clean_text(' '.join(cur['cause']), 550)
            remedy_parts = []
            if cur['remedy']:
                remedy_parts.append(clean_text(' '.join(cur['remedy']), 480))
            if cur['cont']:
                cont = clean_text(' '.join(cur['cont']), 160)
                if cont and cont not in (remedy_parts[0] if remedy_parts else ''):
                    remedy_parts.append('Continuation: ' + cont)
            remedy = clean_text(' '.join(remedy_parts), 580)
            if title or cause or remedy:
                entries.append((controller, code, str(int(code)), cur['cat'], title, cause, remedy, manual_id, cur['page']))
        cur = None

    for page_no, text in pages_text:
        if not text:
            continue
        lines = text.splitlines()
        # Detect section from running header/footer on page
        for ln in lines[-6:] + lines[:3]:
            s = ln.strip()
            if s == 'NC alarms':
                category = 'NC'
            elif s == 'Cycle alarms':
                category = 'Cycle'
            elif s == 'HMI alarms':
                category = 'HMI'
            elif s == 'SINAMICS alarms':
                category = 'SINAMICS'
            elif s == 'Drive and I/O alarms':
                category = 'Drive'
            elif s == 'PLC alarms':
                category = 'PLC'
            elif s == 'System responses':
                flush()
                return entries

        i = 0
        while i < len(lines):
            raw = lines[i].strip()
            i += 1
            if not raw:
                continue
            if raw in SIEMENS_DA_SKIP_HEADERS or raw.startswith('Diagnostics Manual,'):
                continue
            if re.fullmatch(r'\d{1,4}\s+Diagnostics Manual.*', raw) or re.fullmatch(r'Diagnostics Manual.*\s+\d{1,4}', raw):
                continue
            if re.fullmatch(r'\d{1,4}', raw):
                continue

            # Handle wrapped 'Programm \n continuation:' label
            if raw in ('Programm', 'Program') and i < len(lines) and lines[i].strip().lower().startswith('continuation:'):
                raw = raw + ' ' + lines[i].strip()
                i += 1

            fm = SIEMENS_DA_FIELD.match(raw)
            if fm and cur is not None:
                key = fm.group(1).lower()
                val = fm.group(2).strip()
                if key in ('explanation', 'cause'):
                    field = 'cause'
                    if val:
                        cur['cause'].append(val)
                elif key == 'remedy':
                    field = 'remedy'
                    if val:
                        cur['remedy'].append(val)
                elif key.startswith('program') or key == 'acknowledge':
                    field = 'cont'
                    if val:
                        cur['cont'].append(val)
                else:
                    field = 'other'
                continue

            am = SIEMENS_DA_START.match(raw)
            if am:
                num_s, rest = am.group(1), am.group(2).strip()
                num = int(num_s)
                # Filter out page numbers or parameter values like '1000: ...' or '2015 ...'
                if num >= 1000 and rest and not re.match(r'^(?:[:=)]|(?:mm|ms|Hz|kHz|mA|V|A)(?:\s|$)|Diagnostics Manual)', rest):
                    # Confirm it looks like an alarm header (either has letters or '[Channel' or '<location>')
                    if re.search(r'[A-Za-z]{3,}', rest) and not re.match(r'^(?:and|or|to|of|in|for|with|the|is|are|was|were|be|been)\b', rest):
                        flush()
                        cur = {'code': str(num), 'cat': category, 'page': page_no, 'title': [rest], 'cause': [], 'remedy': [], 'cont': []}
                        field = 'title'
                        continue

            if cur is not None:
                if field == 'title' and len(cur['title']) < 2:
                    cur['title'].append(raw)
                elif field == 'cause':
                    cur['cause'].append(raw)
                elif field == 'remedy':
                    cur['remedy'].append(raw)
                elif field == 'cont':
                    cur['cont'].append(raw)

    flush()
    return entries


# ---------------------------------------------------------------------------
# SIEMENS SINAMICS S120 List Manual parser (Chapter 4.2 Faults and Alarms)
# ---------------------------------------------------------------------------

S120_START = re.compile(r'^([FANC]\d{5})\s+(?:\([^)]*\)\s+)?(.+)$')


def parse_s120_pages(pages_text, controller, manual_id):
    """Parse SINAMICS S120/S150 Chapter 4.2 Faults & Alarms pages [(page_no, text)] -> list of alarm_refs tuples."""
    entries = []
    seen = set()
    cur = None
    field = 'title'

    def flush():
        nonlocal cur
        if not cur:
            return
        code = cur['code']
        if code not in seen:
            seen.add(code)
            title = clean_text(' '.join(cur['title']), 200)
            cause = clean_text(' '.join(cur['cause']), 550)
            remedy = clean_text(' '.join(cur['remedy']), 550)
            code_num = str(int(code[1:]))
            if title or cause or remedy:
                entries.append((controller, code, code_num, 'S120', title, cause, remedy, manual_id, cur['page']))
        cur = None

    for page_no, text in pages_text:
        if not text:
            continue
        for raw_line in text.splitlines():
            raw = raw_line.strip()
            if not raw:
                continue
            if raw.startswith(('4 Faults and alarms', '4.2 List of faults and alarms', 'SINAMICS S120/S150')) or 'List Manual,' in raw:
                continue
            if raw.startswith('A Appendix') or raw.startswith('A.1 '):
                flush()
                return entries
            sm = S120_START.match(raw)
            if sm:
                flush()
                cur = {'code': sm.group(1), 'page': page_no, 'title': [sm.group(2).strip()], 'cause': [], 'remedy': []}
                field = 'title'
                continue
            if cur is None:
                continue
            fm = SIEMENS_DA_FIELD.match(raw)
            if fm:
                key = fm.group(1).lower()
                val = fm.group(2).strip()
                if key in ('cause', 'explanation'):
                    field = 'cause'
                    if val:
                        cur['cause'].append(val)
                elif key == 'remedy':
                    field = 'remedy'
                    if val:
                        cur['remedy'].append(val)
                else:
                    field = 'other'
                continue
            if field == 'cause':
                cur['cause'].append(raw)
            elif field == 'remedy':
                cur['remedy'].append(raw)

    flush()
    return entries


# ---------------------------------------------------------------------------
# SIEMENS 840D sl LIS2sl Interface Signal parser (coordinate-based 8-bit grid)
# ---------------------------------------------------------------------------

LIS2_DB_HEADER = re.compile(r'DB(10|11|18|19|20|71|72|73)\b|DB(21)\s*[-–]\s*DB(30)|DB(31)\s*[-–]\s*DB(61)', re.I)
LIS2_BYTE_ROW = re.compile(r'^DB([BWD])(\d+)$', re.I)


def _clean_lis2_signal(text):
    """Clean soft hyphens and manual cross-ref codes like /Z1-A2/ from a LIS2sl cell."""
    s = text.replace('\u00ad', '').replace('\u2010 ', '').replace('\u2010', '')
    s = re.sub(r'\s+', ' ', s).strip()
    # Join hyphenated line wraps like 'Emergen- cy' or 'Acknowl- edge'
    s = re.sub(r'([A-Za-z])-\s+([a-z])', r'\1\2', s)
    # Remove trailing manual cross-ref tags like /Z1-A2/ or /FB1/K1/ for readability
    s = re.sub(r'(?:\s*/[A-Z0-9,\s\-]+/?)+$', '', s).strip()
    s = re.sub(r'\s+', ' ', s).strip()
    return '' if s in ('', '-', '--', '---', 'Reserved') else s


def parse_siemens_lis2_pages(pages_frags, controller, manual_id):
    """Parse LIS2sl Chapter 4 interface signal tables [(page_no, frags)] -> list of signal_refs tuples."""
    signals = []
    seen = set()
    active_db = None
    direction = ''

    for page_no, frags in pages_frags:
        if not frags:
            continue
        rows = _group_rows(frags, tol=3.0)
        # Split page into table sections whenever a new 'Bit 7 .. Bit 0' header appears
        tables = []
        cur_table = None
        for y, items in rows:
            line = ' '.join(t for _, t in items)
            # Track DB header & direction
            m_db = LIS2_DB_HEADER.search(line)
            if m_db and ('Table 4-' in line or 'Signals ' in line or re.match(r'^4\.\d', line) or re.match(r'^DB\d+', line)):
                if m_db.group(2):
                    active_db = 'DB21-30'
                elif m_db.group(4):
                    active_db = 'DB31-61'
                elif m_db.group(1):
                    active_db = f'DB{m_db.group(1)}'
                if 'PLC → NC' in line or 'to the NC' in line or 'to the channel' in line or 'to the axis' in line:
                    direction = 'PLC -> NC'
                elif 'NC → PLC' in line or 'from the NC' in line or 'from the channel' in line or 'from the axis' in line:
                    direction = 'NC -> PLC'
                elif 'PLC ←→ NC' in line or 'from/to' in line:
                    direction = 'PLC <-> NC'
            if 'Bit 7' in line and 'Bit 0' in line:
                bit_cols = {}
                for x, t in items:
                    bm = re.fullmatch(r'Bit\s*([0-7])', t)
                    if bm:
                        bit_cols[int(bm.group(1))] = x
                if len(bit_cols) == 8 and active_db:
                    cur_table = {'db': active_db, 'dir': direction, 'cols': bit_cols, 'rows': [], 'header_y': y}
                    tables.append(cur_table)
                continue
            if cur_table is not None:
                # Stop collecting if we hit a new section heading or page footer
                if re.match(r'^4\.\d+\.?\d*\s+DB', line) or 'Parameter Manual,' in line or line.startswith('Interface signals - overview'):
                    cur_table = None
                    continue
                cur_table['rows'].append((y, items))

        for tbl in tables:
            cols = tbl['cols']
            # Column left boundaries: sorted left-to-right (Bit 7 .. Bit 0)
            ordered = [(bit, cols[bit]) for bit in range(7, -1, -1)]
            byte_x_limit = ordered[0][1] - 12.0
            col_bounds = []
            for idx, (bit, cx) in enumerate(ordered):
                left = byte_x_limit if idx == 0 else (ordered[idx - 1][1] + cx) / 2.0 - 4.0
                right = (cx + ordered[idx + 1][1]) / 2.0 - 4.0 if idx < 7 else 9999.0
                col_bounds.append((bit, left, right))

            # Locate DBB/DBW/DBD byte anchors in the left column
            anchors = []
            for y, items in tbl['rows']:
                for x, t in items:
                    if x < byte_x_limit:
                        bm = LIS2_BYTE_ROW.fullmatch(t)
                        if bm:
                            anchors.append((y, bm.group(1).upper(), int(bm.group(2))))
            if not anchors:
                continue

            # For each byte anchor, collect all fragments in its vertical band
            anchors.sort(key=lambda a: -a[0])
            for idx, (ay, kind, byte_n) in enumerate(anchors):
                y_hi = ay + 12.0 if idx == 0 else (anchors[idx - 1][0] + ay) / 2.0
                # Actually in LIS2sl, DBB sits near the top of its cell band (with optional spanning header 8pt above)
                # Use the exact midpoint only when spanning headers don't overlap; safer: y_hi = ay + 9.0, y_lo = next_ay + 9.0
                y_hi = min(tbl['header_y'] - 6.0, ay + 9.5)
                if idx > 0:
                    y_hi = min(y_hi, anchors[idx - 1][0] - 2.0)
                y_lo = anchors[idx + 1][0] + 9.5 if idx + 1 < len(anchors) else -9999.0

                if kind in ('W', 'D'):
                    words = []
                    for y, items in tbl['rows']:
                        if y_lo < y <= y_hi:
                            for x, t in items:
                                if x >= byte_x_limit:
                                    words.append(t)
                    name = _clean_lis2_signal(' '.join(words))
                    addr = f"{tbl['db']}.DB{kind}{byte_n}"
                    if name and addr not in seen:
                        seen.add(addr)
                        signals.append((controller, addr, '', name, tbl['dir'], manual_id, page_no))
                    continue

                # DBB: collect text per bit column
                per_bit = {b: [] for b in range(8)}
                span_header = []
                for y, items in tbl['rows']:
                    if not (y_lo < y <= y_hi):
                        continue
                    # Spanning sub-header sits slightly above the DBB line (ay + 3 .. ay + 9.5)
                    if y > ay + 2.5 and len(items) == 1 and items[0][0] >= byte_x_limit:
                        span_header.append(items[0][1])
                        continue
                    for x, t in items:
                        if x < byte_x_limit:
                            continue
                        for bit, left, right in col_bounds:
                            if left <= x < right:
                                per_bit[bit].append(t)
                                break

                span_prefix = _clean_lis2_signal(' '.join(span_header))
                # Check if all fragments fell into a single wide label spanning the byte
                non_empty = [b for b in range(8) if _clean_lis2_signal(' '.join(per_bit[b]))]
                if not non_empty and span_prefix:
                    addr = f"{tbl['db']}.DBB{byte_n}"
                    if addr not in seen:
                        seen.add(addr)
                        signals.append((controller, addr, '', span_prefix, tbl['dir'], manual_id, page_no))
                    continue

                for bit in range(8):
                    cell = _clean_lis2_signal(' '.join(per_bit[bit]))
                    if not cell:
                        continue
                    # Combine short bit-index labels ('0'..'7', 'A'..'H', 'Plus', 'Minus') with spanning header only
                    if span_prefix and re.fullmatch(r'(?:[0-7A-H]|Plus|Minus|INC\w*)', cell) and span_prefix.lower() not in cell.lower():
                        full_name = f'{span_prefix}: {cell}'
                    else:
                        full_name = cell
                    addr = f"{tbl['db']}.DBX{byte_n}.{bit}"
                    if addr not in seen:
                        seen.add(addr)
                        signals.append((controller, addr, '', full_name, tbl['dir'], manual_id, page_no))

    return signals


# ---------------------------------------------------------------------------
# Page-range locators so we only read the relevant chapters of large PDFs
# ---------------------------------------------------------------------------

def _find_page_range(reader, start_marker, end_marker=None, step=15, search_start=0):
    """Quickly locate (start_idx, end_idx) 0-based page indices for a chapter by coarse probe + refinement."""
    n = len(reader.pages)
    start_idx = None
    for i in range(search_start, n, step):
        txt = reader.pages[i].extract_text() or ''
        if start_marker(txt):
            # Step back to find exact first page
            for j in range(max(search_start, i - step), i + 1):
                if start_marker(reader.pages[j].extract_text() or ''):
                    start_idx = j
                    break
            break
    if start_idx is None:
        # Fallback fine scan
        for i in range(search_start, n):
            if start_marker(reader.pages[i].extract_text() or ''):
                start_idx = i
                break
    if start_idx is None:
        return 0, 0
    if end_marker is None:
        return start_idx, n
    end_idx = n
    for i in range(start_idx + 1, n, step):
        txt = reader.pages[i].extract_text() or ''
        if end_marker(txt):
            for j in range(max(start_idx + 1, i - step), i + 1):
                if end_marker(reader.pages[j].extract_text() or ''):
                    end_idx = j
                    break
            break
    return start_idx, end_idx


def _open_pdf_reader(pdf_path):
    """Open a PDF via pypdf, decrypting standard empty-user-password PDFs when needed."""
    pypdf = load_pypdf()
    reader = pypdf.PdfReader(str(pdf_path))
    if reader.is_encrypted:
        reader.decrypt('')
    return reader


def _extract_manual(spec, pdf_path, manuals_root):
    """Parse one PDF manual according to its catalog spec. Returns (manual_row, alarms, signals)."""
    reader = _open_pdf_reader(pdf_path)
    total_pages = len(reader.pages)
    rel = pdf_path.relative_to(manuals_root).as_posix() if manuals_root in pdf_path.parents else pdf_path.name
    built_at = datetime.now().isoformat(timespec='seconds')
    manual_row = (spec['id'], spec['controller'], spec['title'], pdf_path.name, rel, str(pdf_path), total_pages, built_at)
    alarms, signals = [], []
    kind = spec['kind']

    if kind == 'fanuc_alarms':
        # Chapter 10/11 Troubleshooting (rich Countermeasures & Check items for key alarms)
        st, et = _find_page_range(
            reader,
            lambda t: 'TROUBLESHOOTING' in t.upper() and ('ALARM SR0085' in t.upper() or 'ALARM SV0401' in t.upper() or 'ALARM DS0300' in t.upper()),
            lambda t: ('APPENDIX' in t.upper() and 'ALARM LIST' in t.upper()) or 'SYSTEM ALARMS DETECTED BY HARDWARE' in t.upper() or 'MOTOR/DETECTOR/AMPLIFIER' in t.upper(),
            step=5,
            search_start=int(total_pages * 0.6),
        )
        trouble = {}
        if et > st:
            # Start a few pages earlier to catch SR0085/PS0090 if probe hit SV0401
            st = max(0, st - 8)
            trouble = parse_fanuc_troubleshooting_pages([(i + 1, reader.pages[i].extract_text() or '') for i in range(st, et)])

        # Appendix A Alarm List
        s, e = _find_page_range(
            reader,
            lambda t: ('APPENDIX' in t.upper() and 'ALARM LIST' in t.upper()) or ('A.1' in t and 'ALARM LIST' in t.upper() and 'Number' in t),
            lambda t: ('APPENDIX' in t.upper() and any(k in t.upper() for k in ('B. LIST', 'B LIST', 'C. BOOT', 'C.BOOT', 'LIST OF MAINTENANCE', 'LISTS OF UNITS'))),
            step=10,
            search_start=int(total_pages * 0.65),
        )
        if e > s:
            pages = [(i + 1, page_fragments(reader.pages[i])) for i in range(s, e)]
            alarms = parse_fanuc_alarm_pages(pages, spec['controller'], spec['id'])
        if trouble:
            enriched = []
            for row in alarms:
                ctrl, code, code_num, cat, title, cause, remedy, mid, pg = row
                if code in trouble:
                    t_cause, t_rem, t_pg = trouble[code]
                    if t_rem:
                        remedy = t_rem if not remedy else f'{remedy} {t_rem}'
                        pg = t_pg      # open directly on the Troubleshooting page instead of the 1-line Appendix table
                    if not cause and t_cause:
                        cause = t_cause
                    row = (ctrl, code, code_num, cat, title, cause, clean_text(remedy, 620), mid, pg)
                enriched.append(row)
            alarms = enriched

    elif kind == 'fanuc_amp':
        # B-65515EN Part II Section 4 (Servo / Power Supply / Spindle Amplifier Troubleshooting and Action)
        s, e = _find_page_range(
            reader,
            lambda t: '4.1.2' in t and 'SV0437' in t and '.....' not in t,
            lambda t: '5 REPLACEMENT' in t.upper() or 'PART III' in t.upper() or 'III. START-UP' in t.upper(),
            step=5,
            search_start=90,
        )
        if e > s:
            pages = [(i + 1, reader.pages[i].extract_text() or '') for i in range(s, e)]
            ctrls = spec.get('controllers') or (spec['controller'],)
            alarms = parse_fanuc_amp_troubleshooting_pages(pages, ctrls, spec['id'])

    elif kind == 'fanuc_servo_param':
        # B-65270EN Section 4.2 Servo Alarms + Subsection 2.1.9 (SV0417) + Appendix D (SV0413/SV0415 velocity limits)
        s42, e42 = _find_page_range(
            reader,
            lambda t: 'SV0011' in t and 'SV0012' in t and '.....' not in t,
            lambda t: ('4.3' in t and 'ADJUSTING PARAMETERS' in t.upper()) or '4.3.1' in t,
            step=1,
            search_start=135,
        )
        s219, _ = _find_page_range(
            reader,
            lambda t: '2.1.9' in t and 'Illegal Servo Parameter' in t and '.....' not in t,
            None,
            step=1,
            search_start=50,
        )
        sapp_d, _ = _find_page_range(
            reader,
            lambda t: 'VELOCITY LIMIT VALUES IN' in t.upper() and 'APPENDIX' in t.upper() and '.....' not in t,
            None,
            step=1,
            search_start=515,
        )
        if e42 > s42:
            pages = [(i + 1, reader.pages[i].extract_text() or '') for i in range(s42, e42)]
            ctrls = spec.get('controllers') or (spec['controller'],)
            alarms = parse_fanuc_servo_param_pages(
                pages, ctrls, spec['id'],
                sv417_page=(s219 + 1) if s219 else None,
                app_d_page=(sapp_d + 1) if sapp_d else None,
            )

    elif kind == 'fanuc_ai_amp':
        # B-65285EN Part II Section 3.4 Spindle Amplifier Troubleshooting (Alarm Code 01..E1)
        s, e = _find_page_range(
            reader,
            lambda t: ('3.4 SPINDLE AMPLIFIER' in t.upper() or ('3.4.1' in t and 'Alarm Code 01' in t)) and '.....' not in t,
            lambda t: '3.5' in t and 'SPINDLE AMPLIFIER' in t.upper() and '.....' not in t,
            step=1,
            search_start=95,
        )
        if e > s:
            pages = [(i + 1, reader.pages[i].extract_text() or '') for i in range(s, e)]
            ctrls = spec.get('controllers') or (spec['controller'],)
            alarms = parse_fanuc_ai_spindle_pages(pages, ctrls, spec['id'])

    elif kind == 'fanuc_spindle_param':
        # B-65280EN Appendix D.2 List of Spindle State Errors (yellow LED codes 01..39+)
        s, e = _find_page_range(
            reader,
            lambda t: 'D.2' in t and 'SPINDLE STATE ERRORS' in t.upper() and '.....' not in t,
            lambda t: 'E.TABLE OF I/O SIGNALS' in t.upper() or 'E TABLE OF I/O SIGNALS' in t.upper(),
            step=1,
            search_start=int(total_pages * 0.92),
        )
        if e > s:
            pages = [(i + 1, page_fragments(reader.pages[i])) for i in range(s, e)]
            ctrls = spec.get('controllers') or (spec['controller'],)
            alarms = parse_fanuc_spindle_state_pages(pages, ctrls, spec['id'])

    elif kind == 'fanuc_pmc':
        # B-64513EN Chapter 12 PMC Alarm Messages and Actions to Take + Section 2.2.4 System Relays
        s, e = _find_page_range(
            reader,
            lambda t: '12.1' in t and 'ALARM MESSAGE LIST' in t.upper() and '.....' not in t,
            lambda t: 'APPENDIX' in t.upper() and '.....' not in t,
            step=2,
            search_start=int(total_pages * 0.94),
        )
        if e > s:
            pages = [(i + 1, page_fragments(reader.pages[i])) for i in range(s, e)]
            alarms = parse_fanuc_pmc_alarm_pages(pages, spec['controller'], spec['id'])
        # Also register the official Section 2.2.4 PMC System Relays (R9000..R9093)
        for addr, sym, name, direction, pg in FANUC_PMC_SYSTEM_RELAYS:
            if pg <= total_pages:
                signals.append((spec['controller'], addr, sym, name, direction, spec['id'], pg))

    elif kind == 'fanuc_handbook':
        # Chapter 8 Alarm List (supplements Maintenance Manual) + Chapter 9.1.2 Signal List (G/F)
        s8, e8 = _find_page_range(
            reader,
            lambda t: '8 ALARM LIST' in t.upper() and ('No.' in t or '8.1' in t) and '.....' not in t,
            lambda t: ('9 SIGNAL LIST' in t.upper() or 'Symbol Signal name Address' in t) and '.....' not in t,
            step=7,
            search_start=int(total_pages * 0.4),
        )
        if e8 > s8:
            pages8 = [(i + 1, page_fragments(reader.pages[i])) for i in range(s8, e8)]
            alarms = parse_fanuc_alarm_pages(pages8, spec['controller'], spec['id'])
        s9, e9 = _find_page_range(
            reader,
            lambda t: 'Address Signal name Symbol' in t and '.....' not in t,
            lambda t: ('9.2' in t and 'LIST OF ADDRESSES' in t.upper()) or 'Bit number' in t,
            step=5,
            search_start=e8 if (e8 and e8 < total_pages - 10) else int(total_pages * 0.55),
        )
        if e9 > s9:
            pages9 = [(i + 1, reader.pages[i].extract_text() or '') for i in range(s9, e9)]
            signals = parse_fanuc_signal_text(pages9, spec['controller'], spec['id'])

    elif kind == 'siemens_da':
        # Chapters 3–8 (NC, Cycle, HMI, SINAMICS, Drive, PLC alarms)
        s, e = _find_page_range(
            reader,
            lambda t: ('\nNC alarms\n' in t or t.startswith('NC alarms\n') or '\n3 NC alarms' in t) and '.....' not in t,
            lambda t: '9 System responses' in t or '9.1 System reactions' in t,
            step=5,
            search_start=15,
        )
        if e > s:
            pages = [(i + 1, reader.pages[i].extract_text() or '') for i in range(s, e)]
            alarms = parse_siemens_da_pages(pages, spec['controller'], spec['id'])

    elif kind == 'siemens_lis2':
        # Chapter 4 Interface signals overview (DB10..DB73)
        s, e = _find_page_range(
            reader,
            lambda t: '4.6 Signals from/to the NC' in t and '.....' not in t,
            lambda t: '4.14 Signals from/to the machine control panel' in t or 'List of abbreviations' in t,
            step=5,
            search_start=int(total_pages * 0.8),
        )
        if e > s:
            pages = [(i + 1, page_fragments(reader.pages[i])) for i in range(s, e)]
            signals = parse_siemens_lis2_pages(pages, spec['controller'], spec['id'])

    elif kind == 'siemens_s120':
        # Chapter 4.2 List of faults and alarms
        s, e = _find_page_range(
            reader,
            lambda t: '4.2 List of faults and alarms' in t and '.....' not in t,
            lambda t: '\nA Appendix' in t or '\nA.1 ' in t,
            step=20,
            search_start=int(total_pages * 0.7),
        )
        if e > s:
            pages = [(i + 1, reader.pages[i].extract_text() or '') for i in range(s, e)]
            alarms = parse_s120_pages(pages, spec['controller'], spec['id'])

    return manual_row, alarms, signals


def build(manuals_root=manuals_db.MANUALS_ROOT, output_db=manuals_db.DB_PATH, catalog=CATALOG):
    """Build data/barros_manuals.sqlite3 from local PDF manuals. Read-only on manuals_root."""
    root = Path(manuals_root).resolve()
    if not root.is_dir():
        raise SystemExit(f'Manuals folder not found: {root}')
    manuals, alarms, signals = [], [], []
    missing = []
    t_all = time.time()
    for spec in catalog:
        pdf = root / spec['rel']
        alt = (root / spec['alt']) if spec.get('alt') else None
        if not pdf.is_file() and alt and alt.is_file():
            pdf, alt = alt, None
        if not pdf.is_file():
            missing.append(spec['rel'])
            continue
        t0 = time.time()
        try:
            m_row, a_rows, s_rows = _extract_manual(spec, pdf, root)
        except Exception as exc:
            if alt and alt.is_file():
                m_row, a_rows, s_rows = _extract_manual(spec, alt, root)
                pdf = alt
            else:
                print(f"  SKIP {spec['id']:10} ({pdf.name}): {exc}", flush=True)
                missing.append(spec['rel'])
                continue
        manuals.append(m_row)
        alarms.extend(a_rows)
        signals.extend(s_rows)
        print(
            f"  {spec['id']:10} ({spec['controller']:14}) alarms={len(a_rows):5} signals={len(s_rows):4} ({time.time() - t0:.1f}s) | {pdf.name}",
            flush=True,
        )
    if not manuals:
        raise SystemExit(f'No supported manuals found in {root}')
    # Enrich any alarm entry lacking a remedy using another manual for the same controller & code (e.g. B-65515EN),
    # pointing directly to the troubleshooting manual & page that contains the remedy.
    remedy_by_key = {}
    for row in alarms:
        ctrl, code, _, _, _, _, rem, mid, pg = row
        if rem and (ctrl, code) not in remedy_by_key:
            remedy_by_key[(ctrl, code)] = (rem, mid, pg)
    alarms = [
        (r[0], r[1], r[2], r[3], r[4], r[5],
         remedy_by_key[(r[0], r[1])][0],
         remedy_by_key[(r[0], r[1])][1],
         remedy_by_key[(r[0], r[1])][2])
        if not r[6] and (r[0], r[1]) in remedy_by_key else r
        for r in alarms
    ]
    out = manuals_db.write_db(manuals, alarms, signals, output_db)
    print(
        f"Manuals database ready: {out} ({out.stat().st_size / 1e6:.2f} MB) | "
        f"{len(manuals)} manuals, {len(alarms)} alarm refs, {len(signals)} signal refs in {time.time() - t_all:.1f}s",
        flush=True,
    )
    if missing:
        print('Skipped missing manuals: ' + ', '.join(missing), flush=True)
    return out, manuals, alarms, signals


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    root_arg = sys.argv[1] if len(sys.argv) > 1 else manuals_db.MANUALS_ROOT
    out_arg = sys.argv[2] if len(sys.argv) > 2 else manuals_db.DB_PATH
    build(root_arg, out_arg)
