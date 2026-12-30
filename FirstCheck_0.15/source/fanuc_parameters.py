"""Generate the private offline index from matching PDF editions (python fanuc_parameters.py)."""
import json
import re
from pathlib import Path
import manuals_db

INDEX = manuals_db.DB_PATH.with_name('fanuc_parameters.json')
BOOKS = {
    '31i-A': 'B-63950EN_04_02',
    '31i-B': 'B-64490EN_08',
    'AC Servo': 'B-65270EN_08',
    'AC Spindle': 'B-65280EN_06',
}


def clean(s):
    return ' '.join(s.split())


def definitions(pages, model):
    """Match definition blocks, including shared headings and continued bit descriptions."""
    lines = []
    for page, text in pages.items():
        if 'DESCRIPTION OF PARAMETERS' in text[:110]:
            lines.extend((page, clean(s)) for s in text.splitlines() if s.strip()
                         and not re.search(r'DESCRIPTION OF PARAMETERS|^- \d+ -', s))
    blocks = []
    for i, (_, s) in enumerate(lines):
        if not re.match(r'\[Data type\]', s, re.I):
            continue
        heads = []
        end = i
        for j in range(i-1, max(-1, i-15), -1):
            t = lines[j][1]
            if re.match(r'\[Data type\]|^#\d', t, re.I):
                break
            if t.startswith(('[', 'NOTE')):
                end = j
            match = re.fullmatch(r'(\d{4,5}) (.+)', t)
            if match:
                heads.append((j, *match.groups()))
                if j == 0 or not re.match(r'^(?:to\b|\d{4,5} )', lines[j-1][1]):
                    break
        if heads:
            blocks.append((heads[::-1], end, i))
    for k, (heads, end, i) in enumerate(blocks):
        stop = blocks[k+1][0][0][0] if k+1 < len(blocks) else len(lines)
        detail = ' '.join(t for _, t in lines[end:stop])
        for h, (j, number, title) in enumerate(heads):
            if len(heads) == 1 and end-j in (2, 3):
                title += ' ' + ' '.join(t for _, t in lines[j+1:end])
            yield number, title, detail[:1600], lines[j][0]
            if h and any(t.startswith('to') for _, t in lines[heads[h-1][0]+1:j]):
                _, low, first = heads[h-1]
                if int(number)-int(low) <= 128:
                    for n in range(int(low)+1, int(number)):
                        yield str(n), f'{low} to {number}: {first} / {title}', detail[:1600], lines[j][0]
            if len(heads) == 1 and 'bit' in lines[i][1].lower():
                for b in range(i+1, stop):
                    bit = re.match(r'#([0-7]) +([A-Z][A-Z0-9a-z]{1,10})\b(.*)', lines[b][1])
                    if bit and bit[2] in title:
                        desc = ' '.join(t for _, t in lines[b:min(stop,b+18)])
                        desc = re.split(r' #\d ', desc)[0]
                        yield number+'#'+bit[1], desc[:105], desc[:900], lines[b][0]
    # Compact servo name tables use one line per entry without data-type brackets.
    for page, s in lines:
        match = re.match(r'^(2\d{3}) (?:Word|Byte|Real|Bit|2-word) axis (.+)', s, re.I)
        if match:
            yield match[1], match[2], s, page


def drive_tables(pages, spindle):
    pattern = (r'^(?:3\d{3}|-) (?:4\d{3}|-) (4\d{3}(?:#[0-7])?) ([A-Za-z].+)'
               if spindle else r'^(2\d{3}(?:#[0-7])?) ([A-Za-z].+)')
    for page, text in pages.items():
        lines = [clean(s) for s in text.splitlines() if s.strip()]
        for i, line in enumerate(lines):
            match = re.match(pattern, line)
            if not match or re.match(r'^(?:is|to|and|or|for|in|of|are|can|with|when|at|as)\b', match[2], re.I):
                continue
            if re.search(r'(?: -?[0-9]+){4}|Unused [(]Set', line):
                continue
            if not spindle and '#7' in lines[i-1]:
                for t in lines[i+1:i+24]:
                    if re.match(r'^\d{4} |^#7', t):
                        break
                    bit = re.match(r'(\w+) *\(#([0-7])\)', t)
                    if bit and bit[1] in line:
                        yield match[1]+'#'+bit[2], t, t, page
            if len(match[2]) > 5 and re.search('[a-z]{2}', match[2]):
                yield match[1], match[2], line, page


def generate(read_pages, path=INDEX):
    from fanuc_checks import _CHECKS
    from collections import defaultdict
    links = defaultdict(set)
    for code, text in _CHECKS.items():
        for number in re.findall(r'(?<![#\w])\d{4,5}(?:#[0-7])?\b', text):
            links[number].add(code)
    rows = []
    for model, stem in BOOKS.items():
        pages = read_pages(stem)
        records = definitions(pages, model) if model.startswith('31') else drive_tables(pages, model == 'AC Spindle')
        seen = set()
        for number, name, detail, page in records:
            key = number, name.lower()
            if key in seen:
                continue
            seen.add(key)
            alarms = set(re.findall(r'\b(?:SV|SP|PS|DS|OT)\d{4}\b', detail))
            if model == '31i-A':
                alarms.update(links[number])
            rows.append([model, number, name, detail, stem.split('_')[0], page, ' '.join(sorted(alarms))])
        if not seen:
            raise ValueError('No definitions recognized in '+stem)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows, separators=(',', ':')), encoding='ascii')
    tmp.replace(path)


if __name__ == '__main__':
    import manuals_import
    import pypdf

    def read(stem):
        pdf = manuals_db.resolve_pdf({'rel_path': 'Fanuc/'+stem+'.pdf'})
        return {i: p.extract_text() for i, p in enumerate(pypdf.PdfReader(pdf).pages, 1)}

    generate(read)
