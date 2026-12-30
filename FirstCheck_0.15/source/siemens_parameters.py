"""Generate the private offline Siemens 840D sl / S120 parameter index from LIS1sl (python siemens_parameters.py)."""
from collections import defaultdict
import json
import re
import sqlite3
import manuals_db

INDEX = manuals_db.DB_PATH.with_name('siemens_parameters.json')
MANUAL_ID = 'LIS1sl'
MANUAL_REL = 'DocOnCd V4.7 SP4/data/tomcat/webapps/NCCOM04/data/LIS1sl_1015_en_en-US_109481530.pdf'

_MD_HEAD = re.compile(r'^(\d{4,5}) ([A-Z][A-Z0-9_]{2,})\b(.*)$')
_MD_TYPE = re.compile(r'\s+(?:BOOLEAN|BYTE|DOUBLE|DWORD|SDWORD|STRING|UDWORD|WORD)\b.*$')
_DRIVE_HEAD = re.compile(r'^([pr]\d{4})(?:\[[^\]]*\])? (.+)$')


def clean(s):
    return ' '.join(s.split())


def md_sd_records(pages):
    """Extract SINUMERIK 840D sl Machine Data (MD) and Setting Data (SD) definitions."""
    lines = []
    for page, text in pages.items():
        for raw in text.splitlines():
            s = clean(raw)
            if s:
                lines.append((page, s))
    heads = []
    for i, (page, s) in enumerate(lines):
        m = _MD_HEAD.match(s)
        if not m:
            continue
        # Confirm it's a real MD/SD header by checking the nearby data-type or 'Description:' line.
        window = ' '.join(t for _, t in lines[i + 1:min(len(lines), i + 8)])
        if not (_MD_TYPE.search(window) or 'Description:' in window):
            continue
        heads.append((i, page, m.group(1), m.group(2)))
    for k, (i, page, num, sym) in enumerate(heads):
        stop = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        stop = min(stop, i + 45)
        prefix = 'SD' if 41000 <= int(num) <= 49999 else 'MD'
        code = f'{prefix}{num}'
        short = ''
        for _, t in lines[i + 1:min(stop, i + 5)]:
            if _MD_TYPE.search(t):
                short = _MD_TYPE.sub('', t).lstrip('- ').strip()
                break
        title = f'{sym} — {short}' if short else sym
        detail = ' '.join(t for _, t in lines[i + 1:stop])
        yield '840D MD/SD', code, title[:180], detail[:1600], page


def drive_records(pages):
    """Extract SINAMICS S120 p/r drive parameter definitions from LIS1sl."""
    lines = []
    for page, text in pages.items():
        for raw in text.splitlines():
            s = clean(raw)
            if s:
                lines.append((page, s))
    heads = []
    for i, (page, s) in enumerate(lines):
        m = _DRIVE_HEAD.match(s)
        if not m:
            continue
        title = m.group(2).strip()
        if len(title) < 4 or not re.search(r'[a-z]{2}', title):
            continue
        window = ' '.join(t for _, t in lines[i + 1:min(len(lines), i + 12)])
        if not any(k in window for k in ('Changeable:', 'Data type:', 'Description:', 'P group:', 'Access level:')):
            continue
        heads.append((i, page, m.group(1).lower(), title))
    for k, (i, page, code, title) in enumerate(heads):
        stop = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        stop = min(stop, i + 40)
        detail = ' '.join(t for _, t in lines[i + 1:stop])
        yield 'S120 Drive', code, title[:180], detail[:1600], page


def _alarm_links(db_path):
    links = defaultdict(set)
    if not db_path.exists():
        return links
    try:
        with sqlite3.connect(db_path) as db:
            rows = db.execute(
                "SELECT a.code, a.title, a.cause, a.remedy "
                "FROM manual_alarms a JOIN manuals m ON m.id = a.manual_id "
                "WHERE m.controller = 'siemens_840dsl'"
            ).fetchall()
    except sqlite3.Error:
        return links
    for code, title, cause, remedy in rows:
        blob = f'{title or ""} {cause or ""} {remedy or ""}'
        for ref in re.findall(r'\b(?:MD|SD)\d{4,5}\b|\b[pr]\d{4}\b', blob, re.I):
            key = ref.upper() if ref[:2].upper() in ('MD', 'SD') else ref.lower()
            links[key].add(str(code))
    return links


def generate(read_pages, path=INDEX, manuals_db_path=None):
    pages = read_pages()
    links = _alarm_links(manuals_db_path or manuals_db.DB_PATH)
    rows = []
    seen = set()
    for group, code, name, detail, page in list(md_sd_records(pages)) + list(drive_records(pages)):
        key = (group, code)
        if key in seen:
            continue
        seen.add(key)
        alarms = set(links.get(code, ()))
        alarms.update(re.findall(r'\b(?:Alarm|Fault)\s+(\d{4,6})\b', detail))
        rows.append([group, code, name, detail, MANUAL_ID, page, ' '.join(sorted(alarms))])
    if not seen:
        raise ValueError('No Siemens 840D / S120 parameter definitions recognized in ' + MANUAL_ID)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows, separators=(',', ':')), encoding='ascii')
    tmp.replace(path)
    return rows


if __name__ == '__main__':
    import sys
    vendor = manuals_db.DB_PATH.parents[1] / 'vendor'
    if vendor.is_dir() and str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    import pypdf

    def read():
        pdf = manuals_db.resolve_pdf({'rel_path': MANUAL_REL})
        if not pdf:
            raise FileNotFoundError(MANUAL_REL)
        return {i: p.extract_text() or '' for i, p in enumerate(pypdf.PdfReader(pdf).pages, 1)}

    rows = generate(read)
    print(f'Generated {len(rows)} Siemens 840D / S120 parameters -> {INDEX}')
