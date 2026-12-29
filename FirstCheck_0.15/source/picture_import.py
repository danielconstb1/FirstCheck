"""FANUC PICTURE XML bit-history importer, no machine communications."""
import csv
import hashlib
import io
import re
from collections import defaultdict
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree as ET

BIT_ADDRESS = re.compile(r"([A-Z]{1,2})(\d+)\.([0-7])", re.I)

def bit_offset(address, offset):
    m = BIT_ADDRESS.fullmatch(address.strip())
    if not m or offset < 0:
        raise ValueError("Expected PMC bit address and nonnegative offset")
    area, byte, bit = m.groups()
    n, b = divmod(int(bit) + offset, 8)
    return f"{area.upper()}{int(byte)+n}.{b}"

def parse_blocks(value):
    """Explicit, operator-transcribed Collection of history settings."""
    result = {}
    if not value:
        return result
    for entry in value.split(','):
        m = re.fullmatch(r'\s*([1-4])\s*=\s*([\w.]+)\s*:\s*(\d+)\s*', entry)
        if not m:
            raise ValueError("Block settings format: 1=StartSymbol:512")
        block, start, count = m.groups()
        if block in result or not 1 <= int(count) <= 512:
            raise ValueError("Duplicate block or invalid count (1–512)")
        result[block] = (start, int(count))
    return result

def picture_rows(directory, block_settings=None):
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError("Select the extracted FANUC PICTURE project directory")
    blocks = block_settings or {}
    files = defaultdict(list)
    for p in directory.rglob('*'):
        if p.is_file():
            files[p.name.casefold()].append(p)
    sources = {}
    warnings = []
    def pick(name):
        candidates = files.get(name.casefold(), [])
        if not candidates:
            raise ValueError(f"Missing PICTURE file: {name}")
        if len(candidates) > 1:
            raise ValueError(f"Ambiguous PICTURE filename: {name}")
        return candidates[0]
    def read(p):
        b = p.read_bytes()
        if len(b) > 40_000_000:
            raise ValueError(f"File too large: {p.name}")
        sources[str(p.relative_to(directory))] = hashlib.sha256(b).hexdigest()
        return b
    symbols = defaultdict(set)
    raw = read(pick('SymbolFile.csv'))
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'cp1252')
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 2 and BIT_ADDRESS.fullmatch(row[1].strip()):
            symbols[row[0].strip().upper()].add(bit_offset(row[1], 0))
    def resolve(start, symbolic):
        if not symbolic and BIT_ADDRESS.fullmatch(start):
            return bit_offset(start, 0)
        options = symbols.get(start.upper(), set())
        if len(options) != 1:
            raise ValueError(f"Unresolved or ambiguous symbol: {start}")
        return next(iter(options))
    declarations = defaultdict(list)
    for paths in files.values():
        for p in paths:
            if p.suffix.lower() != '.xml':
                continue
            root = ET.fromstring(read(p))
            if root.tag != 'FANUCPicture':
                continue
            for control in root.iter('FPHistory'):
                a = control.find('Action')
                if a is None or a.findtext('NoAction') == '1':
                    continue
                vts = a.findtext('VTS', '').strip()
                if not vts:
                    continue
                name = PureWindowsPath(vts).name
                block = a.findtext('BlockNum', '').strip()
                if a.findtext('BitIF') != '1' or a.findtext('NumIF') == '1':
                    warnings.append(f"{p.name}: unsupported number/non-bit history for {name}")
                    continue
                start = a.find("PMC[@Type='Start']")
                count = int(a.findtext('BitCount', '0'))
                if blocks and block not in blocks:
                    warnings.append(f'{p.name}: block {block} not in supplied enabled block list; skipped')
                    continue
                if block in blocks:
                    s, n = blocks[block]
                    if count and start is not None:
                        explicit_base = resolve((start.text or '').strip(), start.get('Symbol') == 'On')
                        if (explicit_base,count) != (resolve(s, not bool(BIT_ADDRESS.fullmatch(s))), n):
                            warnings.append(f"{p.name}: block {block} configuration disagrees with screen; {name} not mapped")
                            declarations[name].append((None,0,block,p.name,control.get('ObjectID','')))
                            continue
                    base = resolve(s, not bool(BIT_ADDRESS.fullmatch(s)))
                    count = n
                elif start is not None and 1 <= count <= 512:
                    base = resolve((start.text or '').strip(), start.get('Symbol') == 'On')
                else:
                    warnings.append(f"{p.name}: block {block} requires Collection of history settings for {name}")
                    base = None
                declarations[name].append((base,count,block,p.name,control.get('ObjectID','')))
    rows = []
    for name, decl in declarations.items():
        pairs = {(x[0],x[1],x[2]) for x in decl}
        if len(pairs) != 1 or None in {x[0] for x in decl}:
            warnings.append(f"{name}: history configuration missing or inconsistent; no address assigned")
            base,count,block = None,0,decl[0][2]
        else:
            base,count,block = next(iter(pairs))
        p = pick(name)
        root = ET.fromstring(read(p))
        by_row = defaultdict(dict)
        for sheet in root.findall('Sheet'):
            lang = sheet.get('name','')
            for r in sheet.findall('Row'):
                try:
                    number = int(r.findtext('Number',''))
                    bit = int(r.findtext('Bit',''))
                except ValueError:
                    continue
                key = (number,bit)
                by_row[key][lang] = (r.findtext('Message') or '').strip()
        for (number,bit), langs in sorted(by_row.items()):
            if bit < 0 or not any(langs.values()):
                continue
            nums = {m.group(1) for msg in langs.values() if (m:=re.match(r'^(\d{3,8})\b',msg))}
            display = next(iter(nums)) if len(nums)==1 else ''
            message = max(langs.values(),key=len)
            address = bit_offset(base,bit) if base and bit < count else ''
            rows.append(dict(number=display,message=message,address=address,file=p.name,line=number,
                             type='PICTURE candidate — validate versions',picture_row=number,bit=bit,
                             translations=langs,block=block,screen_evidence=[f"{x[3]} / {x[4]}" for x in decl],
                             mapping_status='Address mapped; versions unverified' if address else 'Unresolved history mapping'))
            if len(nums)>1:
                rows[-1]['mapping_status'] += '; conflicting display numbers'
    if not rows:
        raise ValueError("No supported FPHistory message rows found in selected folder")
    return rows, {'files':sources,'history_blocks':blocks},warnings
