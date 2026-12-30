"""FirstCheck — read-only offline prototype, Python 3.10+."""
import argparse, hashlib, json, os, re, sqlite3, csv, io
from pathlib import Path
from dataclasses import dataclass, asdict
from collections import defaultdict
from contextlib import closing
from picture_import import picture_rows, parse_blocks
from summary_view import concise, alarm_name, alarm_text, row_matches, symbol_parts, exact_match, signal_info
from ladder_view import candidates, draw_ladder
from system_bits import SYSTEM_BITS, system_label, StatusIndex, STATUS_OPTIONS, VISIBLE_STATUSES, HIDDEN, NOT_LINKED, status_matches, NOT_REFERENCED_NOTE
from schematic_import import import_schematic, map_to_ladder, describe as describe_field
import symbolic_import, machine_db, manuals_db, sectors, user_comments, alarm_notes, sensor_pictures, theme, product
import text_repair
from signal_comments import Comments
from pdf_export import alarm_pdf

BIT = re.compile(r'(?<![\w.])([A-Z]{1,2})(\d+)\.([0-7])(?![\w.])', re.I)
ADDR = re.compile(r'(?<![\w.])([A-Z]{1,2})(\d+)(?:\.([0-7]))?(?![\w.])', re.I)
NET = re.compile(r'^N(\d+)\s*:\s*(.*)$', re.I)
RUNG = re.compile(r'^@(\d+):$')  # symbolic exports: rung start at original line (no net number exported)
SECTION = re.compile(r'^%\s*@\s*([A-Z0-9]+(?:-[A-Z0-9]+)?)', re.I)
CONTACTS = {'RD','RD.NOT','AND','AND.NOT','OR','OR.NOT','RD.STK','RD.STK.NOT','RD.NOT.STK'}
WRITES = {'WRT','WRT.NOT','SET','RST'}
SUB_NAMES = {'23':'NUME','40':'NUMEB','24':'TMRB','32':'COMPB','35':'XMOVB','36':'ADDB','37':'SUBB','41':'DISPB','43':'MOVB','45':'MOVN','54':'TMRC','65':'CALL','66':'CALLU','68':'JMPB','69':'LBL','71':'SP','72':'SPE','73':'JMPC'}
def canon(s):
    m = ADDR.fullmatch(s.strip())
    if not m: return s.strip().upper()
    a,n,b=m.groups()
    return a.upper()+str(int(n))+('' if b is None else '.'+b)
def read_source(p):
    b=Path(p).read_bytes()
    if len(b)>40_000_000: raise ValueError('File exceeds 40 MB limit')
    if b.startswith((b'\xff\xfe',b'\xfe\xff')): return b.decode('utf-16'), b
    if b'\x00' in b: raise ValueError('Binary file or unsupported encoding; export text mnemonic.')
    try: return b.decode('utf-8-sig'), b
    except UnicodeDecodeError: pass
    # Mixed exports: some comments UTF-8, others ANSI. Decode each line separately.
    out=[]
    for line in b.split(b'\n'):
        try: out.append(line.decode('utf-8'))
        except UnicodeDecodeError:
            try: out.append(line.decode('cp1252'))
            except UnicodeDecodeError: out.append(line.decode('latin1'))
    text='\n'.join(out)
    return (text[1:] if text.startswith('\ufeff') else text), b
@dataclass
class Ref:
    address: str
    kind: str
    file: str
    line: int
    net: str
    instruction: str
    condition: str
    dependencies: list
    partial: bool
    source: str

def compile_project(paths, machine):
    refs=[]; alarms=[]; symbols={}; warnings=[]; files=[]; aliases={}; functions=[]; networks=set(); symbolic_extra={}
    lines=[]
    for p in paths:
        content,b=read_source(p)
        if content.lstrip().startswith('##### SYSTEM PARAMETER #####'):
            continue  # conversion log, not a project source
        name=Path(p).name
        if name in [f['name'] for f in files]: raise ValueError('Duplicate filename: '+name)
        files.append({'name':name,'sha256':hashlib.sha256(b).hexdigest()})
        if symbolic_import.is_symbolic(content):
            conv,extra=symbolic_import.convert(content)
            symbolic_extra[name]=extra
            warnings.extend(f'{name}: {w}' for w in extra['warnings'])
            lines.extend((name,i,sec,s,raw) for i,sec,s,raw in conv)
            continue
        has_sections=any(SECTION.match(l.strip()) for l in content.splitlines())
        sec=None if has_sections else '3'
        for i,raw in enumerate(content.splitlines(),1):
            s=raw.strip()
            m=SECTION.match(s)
            if m: sec=m.group(1).upper(); continue
            if s=='%': sec=None; continue
            if not s: continue
            lines.append((name,i,sec,s,raw))
    last=None
    for file,i,sec,s,raw in lines:
        if sec and sec.startswith('2'):
            m=BIT.match(s)
            if m:
                last=canon(m.group()); detail=s[m.end():].strip()
                symbols[last]=detail
                sym=detail.split()[0] if detail else ''
                if sym and not sym.startswith(("'",'"','$')):
                    aliases.setdefault(sym.upper(),set()).add(last)
            elif s.startswith('$') and last:
                symbols[last]+=' '+s
        elif sec and sec.startswith('4'):
            m=BIT.match(s)
            if m and m.group(1).upper()=='A':
                a=canon(m.group()); msg=s[m.end():].strip().strip('"').strip("'")
                num=re.match(r'^(\d{3,8})\b',msg)
                alarms.append({'address':a,'number':num.group(1) if num else '', 'message':msg.replace('@0A@',' / '),'raw_message':msg,'file':file,'line':i})
            else:
                warnings.append(f'{file}:{i}: unsupported message record; {s[:100]}')
    # Only unambiguous symbols are substituted.
    aliases={k:next(iter(v)) for k,v in aliases.items() if len(v)==1}
    net=''; expr=None; deps=[]; uncertain=True; prior_file=None; in_comment=False; stack=[]; current_sub=None
    network_records=[]; record=None; block=''; pending_sp=False; line_blocks={}
    for file,i,sec,s,raw in lines:
        if sec!='3': continue
        if file!=prior_file:
            net=''; expr=None; deps=[]; uncertain=True; prior_file=file; in_comment=False; stack=[]; current_sub=None
            record=None; block=''; pending_sp=False
        # Strip multiline net comments before looking for instructions.
        if in_comment:
            if '*)' not in s: continue
            s=s.split('*)',1)[1].strip(); in_comment=False
        s=s.split(';',1)[0].strip()
        while '(*' in s:
            left,right=s.split('(*',1)
            if '*)' in right: s=left+' '+right.split('*)',1)[1]
            else: s=left; in_comment=True; break
        s=s.split(';',1)[0].strip()
        if not s: continue
        m=NET.match(s) or RUNG.match(s)
        if m and RUNG.match(s):
            pending_sp=False
            net='@'+m.group(1); expr=None; deps=[]; uncertain=True; stack=[]; current_sub=None
            networks.add((file,net))
            record={'file':file,'net':net,'start_line':i,'block':block,'commands':[]}
            via=symbolic_extra.get(file,{}).get('blocks',{}).get(i)
            if via:record['via']=f'{via[0]} ({via[1]})'
            network_records.append(record)
            continue
        if m:
            if current_sub and current_sub['code']=='24' and len(current_sub['params'])!=2:
                warnings.append(f'{file}:{i}: TMRB parameter count not recognized')
            pending_sp=False
            net='N'+m.group(1); s=m.group(2).strip()
            expr=None; deps=[]; uncertain=True; stack=[]; current_sub=None
            networks.add((file,net))
            record={'file':file,'net':net,'start_line':i,'block':block,'commands':[]}
            network_records.append(record)
            if not s: continue
        # No synthetic net number: text line and exported N are separate.
        parts=s.upper().split(None,1); op=parts[0]; arg=parts[1].strip() if len(parts)>1 else ''
        if arg.startswith('NOT '): op+='.NOT'; arg=arg[4:].strip()
        a=canon(arg) if BIT.fullmatch(arg) else aliases.get(arg)
        hits=list(dict.fromkeys(canon(m.group()) for m in ADDR.finditer(arg if op in CONTACTS|WRITES else s)))
        if a and a not in hits: hits.append(a)
        # Explicit FANUC SP/SPE scope, independent of Boolean decoding.
        if pending_sp:
            if re.fullmatch(r'P\d+',s,re.I):
                sym=re.search(r';\s*\(([^)]*)\)',raw)
                block=s.upper()+(' — '+sym.group(1).strip() if sym and sym.group(1).strip() else '')
                if record is not None:record['block']=block
            pending_sp=False
        if op=='SUB' and arg=='71':
            block='';pending_sp=True
        elif op=='SUB' and arg=='72':
            block=''
        line_blocks[(file,i)]=block
        if record is not None:
            record['commands'].append({'line':i,'text':s,'source':raw})
        if op == 'SUB' and re.fullmatch(r'\d+|[A-Z][A-Z0-9_]*',arg):
            current_sub={'file':file,'line':i,'net':net,'code':arg,'name':SUB_NAMES.get(arg,''),'input_partial':uncertain or expr is None,'condition':expr or 'UNKNOWN','dependencies':list(dict.fromkeys(deps)),'params':[]}
            functions.append(current_sub)
            uncertain=True
            expr=f'UNKNOWN_AFTER_SUB_{arg}'
            if arg!='24': warnings.append(f'{file}:{i}: SUB {arg} {SUB_NAMES.get(arg, chr(32))} not interpreted (parameters grouped)')
            continue
        if current_sub is not None and (re.fullmatch(r'[+-]?\d+(?:\.\d+)?',s) or len(parts)==1 and ADDR.fullmatch(s)):
            current_sub['params'].append({'line':i,'value':s})
            for h in hits:
                refs.append(Ref(h,'unknown',file,i,net,'SUB '+current_sub['code']+' parameter '+s,'UNKNOWN',current_sub['dependencies'],True,raw))
            continue
        if current_sub and current_sub['code']=='24':
            pars=[p['value'] for p in current_sub['params']]
            if len(pars)==2 and all(p.isdigit() for p in pars):
                expr=f"TMRB(timer={pars[0]}, preset={pars[1]} ms, enable={current_sub['condition']})"
                deps=current_sub['dependencies']
                uncertain=current_sub['input_partial']
            else:
                warnings.append(f"{current_sub['file']}:{current_sub['line']}: unsupported TMRB parameter format")
        current_sub=None
        if op in {'PUSH','POP','AND.STK','OR.STK'}:
            if op=='PUSH':
                stack.append((expr,list(deps),uncertain))
            elif not stack:
                expr='UNKNOWN_STACK'; uncertain=True
                warnings.append(f'{file}:{i}: stack underflow {op}')
            else:
                old,olddeps,olduncertain=stack.pop()
                if op=='POP':
                    expr,deps,uncertain=old,olddeps,olduncertain
                else:
                    expr=f'({old or "UNKNOWN"} {op.split(".")[0]} {expr or "UNKNOWN"})'
                    deps=olddeps+deps; uncertain=olduncertain or uncertain or old is None
            continue
        if op in CONTACTS and a:
            atom=('NOT ' if '.NOT' in op else '')+a
            if op.startswith('RD'):
                if '.STK' in op: stack.append((expr,list(deps),uncertain))
                expr=atom; deps=[a]; uncertain=False
            else:
                if expr is None: uncertain=True
                expr=f'({expr or "UNKNOWN"} {op.split(".")[0]} {atom})'
                deps.append(a)
            refs.append(Ref(a,'read',file,i,net,s,'',[],False,raw))
        elif op in WRITES and a:
            cond=expr or 'UNKNOWN'
            if op=='WRT.NOT': cond='NOT ('+cond+')'
            refs.append(Ref(a,'write',file,i,net,s,cond,list(dict.fromkeys(deps)),uncertain or expr is None,raw))
        else:
            # No guesses about SUB parameters, stack, control flow or byte writes.
            uncertain=True
            for h in hits:
                refs.append(Ref(h,'unknown',file,i,net,s,'UNKNOWN',[],True,raw))
            if op not in {'END','END1','END2','END3'}:
                warnings.append(f'{file}:{i}: not interpreted: {s[:100]}')
    for fname,extra in symbolic_extra.items():
        for w in extra['fb_writes']:
            refs.append(Ref(w['address'],'write',fname,w['line'],'FB '+(w['instance'] or '?'),
                f"FB OUTPUT {w['type']}.{w['param']} (instance {w['instance']})",
                'FB_INTERNAL('+(' , '.join(w['deps']) or 'inputs not decoded')+')',w['deps'],True,w['raw']))
        # MAG style: HMI message number at the start of the symbol comment ("700200 Timeout ...").
        for a,detail in symbols.items():
            mm=re.match(r"^\S+\s+'(\d{6})\s+([^']*)'",detail)
            if mm and BIT.fullmatch(a):
                alarms.append({'address':a,'number':mm.group(1),'message':mm.group(2).strip(),'raw_message':detail,
                               'file':fname,'line':0,'source_kind':'symbol comment'})
    if not refs: raise ValueError('No address references recognized. Check mnemonic export format.')
    # ANSI exports lose å/ä/ö (U+FFFD). Restore only where a known Swedish word clearly fits.
    repaired=0
    if any('\ufffd' in v for v in symbols.values()):
        own=[v for v in symbols.values() if '\ufffd' not in v]
        vocab=text_repair.build_vocab(project_texts=own); vocabs={'sv':vocab,'de':text_repair.build_vocab(lang='de',project_texts=own)}
        for k,v in list(symbols.items()):
            if '\ufffd' in v:
                nv=text_repair.repair_symbol(v,vocabs); repaired+=nv!=v; symbols[k]=nv
        for a in alarms:
            if '\ufffd' in a.get('message',''):
                nm=text_repair.repair(a['message'],vocab)
                if nm!=a['message']:a['message']=nm;a['text_repaired']=True
        warnings.append(f'Text: {repaired} symbol comments had å/ä/ö lost by the export; restored where a known Swedish word fits, otherwise left as \ufffd.')
    # Incomplete coverage for cross-rung control flow: every result not validated.
    for a in sorted({r.address for r in refs if r.address.startswith('A') and '.' in r.address and r.kind=='write'}):
        if not any(x['address']==a for x in alarms):
            alarms.append({'address':a,'number':'','message':'[No message imported]','file':'','line':0})
    return dict(machine=machine,files=files,alarms=alarms,symbols=symbols,refs=[dict(asdict(r),block=line_blocks.get((r.file,r.line),'')) for r in refs],warnings=warnings,functions=[dict(f,block=line_blocks.get((f['file'],f['line']),'')) for f in functions],network_count=len(networks),network_records=network_records)

def transfers(data):
    """Direct byte copies only; keep ranges compact, never infer indexed transfers."""
    for f in data.get('functions',[]):
        p=[v['value'].upper() for v in f['params']]
        code=f['code']
        if code=='45' and len(p)==3 and p[0].isdigit():
            count=int(p[0]); src,dst=p[1:]
        elif code in {'43','44','47'} and len(p)==2:
            count={'43':1,'44':2,'47':4}[code];src,dst=p
        else: continue
        sm,dm=ADDR.fullmatch(src),ADDR.fullmatch(dst)
        if not sm or not dm or sm.group(3) is not None or dm.group(3) is not None or not 1<=count<=9999:continue
        yield dict(function=f, count=count, src_area=sm.group(1), src_base=int(sm.group(2)),dst_area=dm.group(1),dst_base=int(dm.group(2)))

def matching_transfers(data,address, direction='destination',ranges=None):
    m=ADDR.fullmatch(canon(address))
    if not m:return
    area,n,bit=m.groups();n=int(n)
    for t in transfers(data) if ranges is None else ranges:
        dr=direction=='destination'; a,b=('dst','src') if dr else ('src','dst')
        off=n-t[a+'_base']
        if area==t[a+'_area'] and 0<=off<t['count']:
            other=t[b+'_area']+str(t[b+'_base']+off)+('' if bit is None else '.'+bit)
            yield t,other

def signal_rows(data, candidates_only=False):
    addresses=set(data['symbols']) | {r['address'] for r in data['refs']}
    for a in sorted(addresses):
        desc=data['symbols'].get(a,'')
        if candidates_only and not re.search(r'alarm|\balm\b|fault|error|fehler|stör|stoer|FLT',desc,re.I):
            continue
        yield {'address':a,'number':'','message':desc or '[No symbol/comment]','file':'','line':0,'type':'Signal candidate' if candidates_only else 'Signal'}

IO_MODE='Inputs / Outputs (drawing)'

def io_rows(data):
    """One row per drawing I/O channel, ladder address first when known."""
    rows=[]
    for a,e in data.get('schematic',{}).items():
        rows.append({'address':a,'number':e.get('drawing_address',a),'message':e.get('text',''),'file':'','line':0,'type':'Drawing I/O','io':e})
    for e in data.get('schematic_unmapped',[]):
        rows.append({'address':e['drawing_address'],'number':e['drawing_address'],'message':e.get('text',''),'file':'','line':0,'type':'Drawing I/O','io':e,'unmapped':True})
    def key(r):   # natural order: 1X8.0 < 1X10.0 < 1X100.0, inputs before outputs
        m=re.match(r'^(\d?)([A-Z]+)(\d+)\.?(\d?)$',r['number'])
        return (m.group(1),m.group(2),int(m.group(3)),int(m.group(4) or 0)) if m else ('9',r['number'],0,0)
    return sorted(rows,key=key)

def io_note(r):
    e=r['io']
    if r.get('unmapped'):
        path=e.get('path') or (re.match(r'^(\d)[XY]',e.get('drawing_address','')) or [None,None])[1]
        if path and path!='1':return 'other PMC / DCS'
        if e.get('reserve') or not e.get('text'):return 'reserve'
        return 'wired, not found in ladder'
    if e.get('reserve_but_used'):return 'RESERV in drawing, used in ladder'
    if e.get('reserve'):return 'reserve'
    if e.get('text_from')=='program':return 'name from the program'
    return ''

IO_WARNINGS=('RESERV in drawing, used in ladder','wired, not found in ladder')

def io_direction(number, e):
    """'I', 'O' or '' when the drawing does not say it (reserve channels of the mixed -A modules)."""
    if e.get('direction'): return 'I' if e['direction'] == 'input' else 'O'
    m = re.match(r'-A([IXQY])\d', e.get('module') or '') or re.match(r'\d?([XY])\d', number)
    if m: return 'I' if m.group(1) in 'IX' else 'O'
    m = re.match(r'-([BSYKHQ])\d', e.get('device') or '')
    return '' if not m else 'I' if m.group(1) in 'BS' else 'O'

def io_usage(data,classifier=None):
    """address -> alarms whose activation uses it (direct condition or one level deeper)."""
    writers={}
    for r in data['refs']:
        if r['kind']=='write' and r['instruction'].split()[0] in ('WRT','WRT.NOT','SET','RST','FB','COPY') or r['instruction'].startswith('FB OUTPUT'):
            if not r['instruction'].startswith('RST'):writers.setdefault(r['address'],[]).append(r)
    use={}
    for al in data['alarms']:
        if classifier is not None and classifier.status(al)!='Direct':continue
        seen=set();level1=set()
        for w in writers.get(al['address'],[]):level1.update(w['dependencies'])
        level2=set()
        for dep in level1:
            for w in writers.get(dep,[]):level2.update(w['dependencies'])
        for dep in level1|level2:
            if dep in seen:continue
            seen.add(dep);use.setdefault(dep,[]).append((al,dep in level1))
    return use

def io_summary(data,row,usage):
    e=row['io'];a=row['address']
    out=[f"{e.get('drawing_address',a)} | {e.get('text','') or '[no text in drawing]'}",'']
    out.append('DRAWING')
    out.append(f"  Device: {e.get('device') or '-'}   Module: {e.get('module') or '-'}")
    out.append(f"  Sheet: {e.get('sheet') or '-'}   PDF page: {e.get('pdf_page') or '-'}   File: {e.get('source','')}")
    if e.get('reserve'):out.append('  Marked RESERV in the drawing.')
    out.append('');out.append('LADDER')
    if row.get('unmapped'):
        out.append('  Not found in this ladder: '+e.get('rule',''))
    else:
        sym,comment=symbol_parts(data['symbols'].get(a,''))
        out.append(f"  Address: {a}   Symbol: {sym or '-'}")
        if comment:out.append('  Comment: '+comment)
        out.append('  How it was linked: '+e.get('rule',''))
        if e.get('reserve_but_used'):out.append('  WARNING: RESERV in the drawing but used in the ladder: drawing may be outdated, check the wiring.')
        if e.get('drawing_address')!=a and comment:out.append('  Check that drawing text and ladder comment describe the same signal.')
        reads=[r for r in data['refs'] if r['address']==a and r['kind']=='read']
        writes=[r for r in data['refs'] if r['address']==a and r['kind']=='write']
        out.append(f"  Used in {len(reads)} contacts, written by {len(writes)} instructions.")
        al=usage.get(a,[])
        out.append('');out.append(f'ALARMS THAT USE THIS SIGNAL ({len(al)})')
        for alarm,direct in sorted(al,key=lambda t:(not t[1],t[0].get('number',''))):
            out.append(f"  {alarm.get('number') or alarm['address']:8} {alarm['address']:8} {'direct' if direct else 'via one relay':14} {alarm.get('message','')[:70]}")
        if not al:out.append('  None with a direct activation found.')
    out.append('');out.append('OFFLINE: drawing and ladder are static documents; confirm the revision matches the machine.')
    return '\n'.join(out)

def add_hmi_csv(data,p):
    text,b=read_source(p)
    reader=csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or not {'number','message','address'}.issubset(reader.fieldnames):
        raise ValueError('CSV requires number,message,address headers (comma separated).')
    rows=[]
    for i,row in enumerate(reader,2):
        a=(row.get('address') or '').strip()
        if not BIT.fullmatch(a):raise ValueError(f'CSV line {i}: expected a PMC bit address, e.g. R10.0')
        rows.append({'number':(row.get('number') or '').strip(),'message':(row.get('message') or '').strip(),'address':canon(a),'file':Path(p).name,'line':i,'type':'HMI mapping (user supplied)'})
    d=dict(data);d['hmi_alarms']=rows;d['hmi_source']={'name':Path(p).name,'sha256':hashlib.sha256(b).hexdigest()};return d

def add_picture(data,directory,blocks=None):
    rows,source,warnings=picture_rows(directory,blocks)
    ranges=list(transfers(data)); native={a['address']:a for a in data['alarms']}
    active=defaultdict(list)
    for ref in data['refs']:
        if ref['kind']=='write' and not ref['instruction'].startswith('RST'):
            active[ref['address']].append(ref)
    for row in rows:
        a=row['address']
        if not a: continue
        parents=[src for _,src in matching_transfers(data,a,ranges=ranges)]
        row['upstream_copy_sources']=parents
        row['native_messages']=[native[src]['message'] for src in parents if src in native]
        row['activation_refs']=[{k:r[k] for k in ('file','line','net','instruction')} for addr in [a]+parents for r in active[addr]]
        if row['native_messages']:
            row['mapping_status'] += '; compare native message'
    d=dict(data)
    d['hmi_alarms']=rows
    d['hmi_source']=source
    d['warnings']=data['warnings']+warnings+['PICTURE addresses are static cross-references, not verified message meanings. Confirm machine and revision and compare actual messages before use.']
    return d

def add_schematic(data,path,reader=None):
    """Attach electrical drawing data (address list / CSV). Read-only; the PDF is never changed."""
    entries=import_schematic(path,reader)
    if not entries:raise ValueError('No addresses found in the drawing.')
    b=Path(path).read_bytes()
    mapped,unmapped=map_to_ladder(entries,data,transfers)
    used={r['address'] for r in data['refs']}
    for a,e in mapped.items():
        e['ladder_symbol']=data['symbols'].get(a,'')
        e['reserve_but_used']=bool(e.get('reserve') and a in used)
    d=dict(data);d['schematic']=mapped;d['schematic_unmapped']=unmapped
    d['schematic_source']={'name':Path(path).name,'path':str(Path(path).resolve()),'sha256':hashlib.sha256(b).hexdigest(),'entries':len(entries)}
    d['schematic_check']={'in_ladder':sum(a in used for a in mapped),'not_in_ladder':len(entries)-sum(a in used for a in mapped),'unmapped':len(unmapped)}
    return d

def _msgxml_rows(path):
    import xml.etree.ElementTree as ET
    raw=Path(path).read_bytes()
    text=raw.decode('utf-16') if raw[:2] in (b'\xff\xfe',b'\xfe\xff') else raw.decode('utf-8-sig')
    for sheet in ET.fromstring(text).iter('Sheet'):
        for row in sheet.findall('Row'):yield sheet.get('name') or '?',row

def read_msgxml(path):
    """FANUC PICTURE message table (*.msgxml, UTF-16). Returns {message number: {sheet: text}}."""
    out={}
    for name,row in _msgxml_rows(path):
        msg=(row.findtext('Message') or '').strip()
        m=re.match(r'^(\d{4,8})\b\s*(.*)$',msg)
        if m and m.group(2).strip():
            out.setdefault(m.group(1),{})[name]=m.group(2).strip()
    return out

# MAG HMI tables: row N of the table is the bit named <prefix>N in the ladder (OVAlarm0001 = row 1).
HMI_TABLES={'machinealarm':'OVAlarm','opmessage':'vVOpMess'}
NO_HMI_TEXT='[No text in the HMI table]'

def _hmi_symbols(data,prefix):
    """{row number: address} for symbols named <prefix><digits> with a bit address."""
    out={}
    for a,s in data['symbols'].items():
        m=re.match(re.escape(prefix)+r'0*(\d+)(?=\s|$)',s)
        if m and BIT.fullmatch(a):out[int(m.group(1))]=a
    return out

def hmi_symbols_without_number(data):
    """How many MAG alarm/message bits exist in the ladder but have no alarm number yet."""
    known={a['address'] for a in data['alarms']}
    return sum(a not in known for prefix in HMI_TABLES.values() for a in _hmi_symbols(data,prefix).values())

def read_msgxml_rows(path):
    """Like read_msgxml, but by table row: {row number: (set of message numbers, {sheet: text})}."""
    out={}
    for name,row in _msgxml_rows(path):
        n=(row.findtext('Number') or '').strip()
        m=re.match(r'^(\d{4,8})\b\s*(.*)$',(row.findtext('Message') or '').strip())
        if not m or not n.isdigit():continue
        nums,langs=out.setdefault(int(n),(set(),{}))
        nums.add(m.group(1))
        if m.group(2).strip():langs[name]=m.group(2).strip()
    return out

def alarms_from_rows(data,paths,preferred):
    """Alarms for bits whose symbol has no number/text in the ladder. Returns (alarms, warnings).

    A table that contradicts even one number already present in the ladder is not used."""
    created=[]; warnings=[]; known={a['address']:a for a in data['alarms']}
    for p in paths:
        prefix=HMI_TABLES.get(Path(p).stem.lower())
        if not prefix:continue
        rows=read_msgxml_rows(p); symbols=_hmi_symbols(data,prefix)
        wrong=[n for n,a in symbols.items() if n in rows and known.get(a,{}).get('number') and known[a]['number'] not in rows[n][0]]
        if wrong:
            warnings.append(f'{Path(p).name}: {len(wrong)} numbers differ from the ladder (first: row {min(wrong)}). Table not used to create alarms. Wrong machine or revision?')
            continue
        for n,a in sorted(symbols.items()):
            if a in known or n not in rows:continue
            nums,langs=rows[n]
            if len(nums)!=1:
                warnings.append(f'{Path(p).name}: row {n} has different numbers per language ({", ".join(sorted(nums))}); skipped.');continue
            message=next((langs[k] for k in preferred if k in langs),next(iter(langs.values()),NO_HMI_TEXT))
            row={'address':a,'number':next(iter(nums)),'message':message,'raw_message':message,'file':Path(p).name,'line':n,'source_kind':'HMI table row'}
            if langs:row['translations']=dict(langs)
            known[a]=row; created.append(row)
    return created,warnings

def add_message_texts(data,paths,preferred=('2ND','ENG','3RD')):
    """HMI message table texts: replace alarm texts (by message number) and add MAG alarms that
    have no number in the ladder (by table row, see HMI_TABLES)."""
    table={}
    for p in paths:
        for num,langs in read_msgxml(p).items():table.setdefault(num,{}).update(langs)
    d=dict(data); alarms=[]; hit=0; symbols=dict(data['symbols']); d['symbols']=symbols
    vocab=text_repair.build_vocab(t for langs in table.values() for t in langs.values())
    for a in data['alarms']:
        a=dict(a); langs=table.get(a.get('number',''))
        if not langs and '\ufffd' in a.get('message',''):
            nm=text_repair.repair(a['message'],vocab)
            if nm!=a['message']:a['message']=nm;a['text_repaired']=True
        if langs:
            hit+=1
            a['translations']=langs
            a['message']=next((langs[k] for k in preferred if k in langs),next(iter(langs.values())))
            sym=symbols.get(a['address'],'')
            if sym and "'" in sym:   # symbol comment "NNNNNN text": use the HMI text (exact letters)
                name,rest=sym.split(' ',1) if ' ' in sym else (sym,'')
                m=re.match(r"'(\d{6})\s[^']*'(.*)$",rest)
                if m:symbols[a['address']]=f"{name} '{m.group(1)} {a['message']}'{m.group(2)}"
        alarms.append(a)
    created,notes=alarms_from_rows(data,paths,preferred)
    d['alarms']=alarms+created; d['warnings']=data['warnings']+notes
    # Second pass on symbol comments still missing letters, now with the HMI words (both languages).
    hmi_texts=[x for langs in table.values() for x in langs.values()]
    own=[v for v in symbols.values() if '\ufffd' not in v]
    vocabs={'sv':text_repair.build_vocab(hmi_texts,'sv',own),'de':text_repair.build_vocab(hmi_texts,'de',own)}
    for k,v in list(symbols.items()):
        if '\ufffd' in v:symbols[k]=text_repair.repair_symbol(v,vocabs)
    d['message_text_source']=[{'name':Path(p).name,'sha256':hashlib.sha256(Path(p).read_bytes()).hexdigest()} for p in paths]
    d['message_text_check']={'numbers_in_files':len(table),'matched':hit,'created':len(created)}
    return d

def describe_hmi(row):
    return ('\n'.join([row.get('mapping_status',''), 'History block: '+row.get('block',''),
      'Screen: '+', '.join(row.get('screen_evidence',[])),
      'Message row: '+str(row.get('picture_row',''))+' / Bit: '+str(row.get('bit','')),
      'Translations: '+str(row.get('translations',{})),
      'Native PMC message(s): '+' | '.join(row.get('native_messages',[])),
      'HMI and Ladder message meanings may differ — verify the machine/revision.'])+'\n\n') if 'picture_row' in row else ''

def diagnose(data,address,depth=7,limit=120):
    addr=canon(address); idx=defaultdict(list)
    for r in data['refs']: idx[r['address']].append(r)
    out=[]; count=0; ranges=list(transfers(data))
    def visit(a,level,path):
        nonlocal count
        pad='  '*level
        if count>=limit: return
        count+=1
        out.append(pad+a+'  '+data['symbols'].get(a,''))
        if a in SYSTEM_BITS:
            out.append(pad+'  System relay: '+system_label(a)+' (documented; not live).')
            return
        if a in path:
            out.append(pad+'  CYCLE / state feedback'); return
        if level>=depth:
            out.append(pad+'  Depth limit'); return
        writers=[r for r in idx[a] if r['kind']=='write']
        # Byte-level operations may affect a bit; unknown refs never assumed writers.
        byte=a.split('.')[0]
        unknown=[r for r in idx[a]+(idx[byte] if byte!=a else []) if r['kind']=='unknown']
        copies=list(matching_transfers(data,a,ranges=ranges))
        field=data.get('schematic',{}).get(a)
        if field:
            out.append(pad+'  FIELD I/O (drawing): '+describe_field(field))
        if not writers and not copies and not field:
            out.append(pad+'  No recognized writer (external signal or unsupported logic).')
        if len(writers)+len(copies)>1:
            out.append(pad+'  MULTIPLE WRITES: scan order not resolved.')
        for r in writers:
            out.append(pad+f"  {r['file']}:{r['line']} | {r['net'] or 'net not exported'} | {r['instruction']} | {r.get('block') or 'block not identified'}")
            op=r['instruction'].split()[0]
            label={'SET':'Set/latch request (not current state)','RST':'Reset request (not activation)'}.get(op,'Local Boolean expression')
            out.append(pad+'  '+('PARTIAL — ' if r['partial'] else '')+label+': '+r['condition'])
            for d in r['dependencies']: visit(d,level+1,path|{a})
        for t,src in copies:
            f=t['function']
            out.append(pad+f"  BYTE COPY {f['file']}:{f['line']} | {f['net']} | SUB {f['code']} {f['name']} | {a} ← {src} ({t['count']} bytes)")
            out.append(pad+'  '+('PARTIAL ' if f['input_partial'] else '')+'Copy enable: '+f['condition']+'; value may persist when copy is disabled')
            visit(src,level+1,path|{a})
            for dep in f['dependencies']:
                if dep!=src:visit(dep,level+1,path|{a})
        for r in unknown[:20]:
            out.append(pad+f"  UNRESOLVED reference {r['file']}:{r['line']} | {r['net'] or '-'} | {r['instruction']}")
    visit(addr,0,set())
    if count>=limit: out.append('Traversal limit reached.')
    reads=[r for r in idx[addr] if r['kind']=='read']
    out.append('\nDirect read references:')
    out.extend(f"{r['file']}:{r['line']} {r['net']} {r['instruction']}" for r in reads[:200])
    out.append('\nDirect copy destinations (potential consumers):')
    for t,dst in matching_transfers(data,addr,'source',ranges):
        f=t['function']
        out.append(f"{f['file']}:{f['line']} {f['net']} | {addr} → {dst} | SUB {f['code']} {f['name']}")
    return '\n'.join(out)

def save_db(data,p):
    with closing(sqlite3.connect(p)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY, machine TEXT, revision TEXT, payload TEXT, UNIQUE(machine,revision))')
        rev=hashlib.sha256(json.dumps({'files':data['files'],'hmi':data.get('hmi_source'),'schematic':data.get('schematic_source'),'texts':data.get('message_text_source'),'engine':'0.10'},sort_keys=True).encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO projects(machine,revision,payload) VALUES(?,?,?)',(data['machine'],rev,json.dumps(data,ensure_ascii=False)))
def load_db(p):
    with closing(sqlite3.connect(p)) as db:
        return [(i,m,r,json.loads(d)) for i,m,r,d in db.execute('SELECT id,machine,revision,payload FROM projects ORDER BY id DESC')]

NO_LADDER={
 'Not referenced':'NO LADDER: no instruction in this program uses this bit; the alarm is in the list, but the program does not activate it.',
 'Unused':'NO LADDER: no individual activation of this bit was found in the program.',
 'Unresolved':'NO LADDER: the program reads this bit, but no instruction turns it on (read or reset only).',
 'Byte copy':'NO LADDER of its own: the bit arrives by a byte copy; see Full trace.'}

SPEECH={'2ND':'SWE','3RD':'GER'}      # the FANUC HMI numbers its languages

def choose_sector():
    """First screen: which part of the plant. Returns the sector, or None when the window is closed."""
    ready=sectors.available()
    if len(ready)<2:return ready[0] if ready else sectors.SECTORS[0]
    import tkinter as tk
    from tkinter import ttk
    root=tk.Tk();root.title(f'{product.TITLE} | OFFLINE');root.resizable(False,False);theme.apply(root);picked=[None]
    head=ttk.Frame(root,style='Header.TFrame',padding=(22,16));head.pack(fill='x')
    ttk.Label(head,text=product.TITLE,style='Title.Header.TLabel').pack(anchor='w');ttk.Label(head,text='Read-only prototype | Not validated for production',style='Header.TLabel').pack(anchor='w')
    ttk.Label(root,text='Choose the sector',font=(theme.FONT,16,'bold')).pack(pady=(34,20))
    row=ttk.Frame(root);row.pack(padx=28,pady=(0,28))
    def pick(s):picked[0]=s;root.destroy()
    for i,s in enumerate(ready):
        n=len(machine_db.list_machines(s.db))
        b=tk.Button(row,text=f"{s.name}\n\n{s.title}\n{n} machine{'s' if n!=1 else ''}",command=lambda s=s:pick(s),width=30,height=7,wraplength=round(root.winfo_fpixels('3.1i')),font=(theme.NUM,14,'bold'),background=theme.NAVY_LIGHT,foreground=theme.INK,activebackground=theme.ACCENT,activeforeground=theme.ON,relief='flat',cursor='hand2')
        b.grid(row=0,column=i,padx=12);b.bind('<Return>',lambda _,s=s:pick(s))
        if not i:b.focus_set()
    ttk.Label(root,text=product.CREDIT,style='Muted.TLabel').pack(pady=(0,16))
    root.update_idletasks();root.geometry(f'+{max(0,(root.winfo_screenwidth()-root.winfo_reqwidth())//2)}+{max(0,(root.winfo_screenheight()-root.winfo_reqheight())//3)}')
    root.mainloop();return picked[0]

def gui():
    """Sector screen, then the program. 'Change sector' closes the program window and comes back here."""
    sector=resume=None
    while True:
        if resume is None:sector=choose_sector()
        if sector is None:return
        again=run_window(sector,resume) if resume else run_window(sector)
        if not again:return
        resume=again if isinstance(again,dict) else None

def run_window(sector,resume=None):
    """The program for one sector. Returns True when the user wants another sector, or what was open when the colors change."""
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox,simpledialog,font as tkfont
    import parts_view
    root=tk.Tk(); root.title(f'{product.TITLE} | OFFLINE'); root.geometry('1360x800')
    root.minsize(900,560)
    try:root.state('zoomed')
    except tk.TclError:pass
    data=None; selected=[]; classifier=None; current_page=[None]; current_manual=[None]; usage_cache=[None,None]
    db=Path.home()/ 'BarrosIndustrialDiagnostics' / 'diagnostics.sqlite3'
    db.parent.mkdir(exist_ok=True)
    theme.apply(root)
    bar=ttk.Frame(root,style='Header.TFrame',padding=(18,12)); bar.pack(fill='x')
    brand=ttk.Frame(bar,style='Header.TFrame'); brand.pack(side='left',padx=(0,16))
    ttk.Label(brand,text=product.TITLE,style='Title.Header.TLabel').pack(anchor='w')
    ttk.Label(brand,text='Read-only prototype | Not validated for production',style='Header.TLabel',font=('Segoe UI',9)).pack(anchor='w')
    tools=ttk.Frame(bar,style='Header.TFrame'); tools.pack(side='left',fill='x',expand=True)
    machines=machine_db.list_machines(sector.db);build='Build_Database.cmd' if sector is sectors.SECTORS[0] else f'Build_{sector.name}.cmd';again=[False]
    status=tk.StringVar(value=f'{len(machines)} machines ready. Select a machine above.' if machines else f'Machine database not found: run {build}.')
    machine=tk.StringVar()
    search=tk.StringVar(); mode=tk.StringVar(value='Alarm messages')
    current_row=[None]; nav=[]      # alarm shown; relays opened from it: [address, scroll position before]
    main=ttk.Notebook(root); main.pack(fill='both',expand=True,padx=14,pady=(10,8))
    alarm_page=ttk.Frame(main); io_page=ttk.Frame(main)
    main.add(alarm_page,text='  Alarms  '); main.add(io_page,text='  Inputs / Outputs (drawing)  ')
    all_page=ttk.Frame(main); main.add(all_page,text='  Search all machines  ')
    body=ttk.Panedwindow(alarm_page,orient='horizontal'); body.pack(fill='both',expand=True)
    left=ttk.Frame(body,padding=(10,10,6,8)); right=ttk.Frame(body,padding=(6,10,10,8)); body.add(left,weight=2); body.add(right,weight=5)
    ttk.Label(left,text='Search alarm number, message or address',style='Muted.TLabel').pack(anchor='w')
    search_entry=ttk.Entry(left,textvariable=search,font=(theme.NUM,16)); search_entry.pack(fill='x',pady=(3,8))
    filters=ttk.Frame(left); filters.pack(fill='x'); filters.columnconfigure((0,1),weight=1,uniform='f')
    ttk.Label(filters,text='List',style='Muted.TLabel').grid(row=0,column=0,sticky='w'); ttk.Label(filters,text='Activation status',style='Muted.TLabel').grid(row=0,column=1,sticky='w',padx=(8,0))
    modes=ttk.Combobox(filters,textvariable=mode,state='readonly',values=('Alarm messages','NC / System alarms (manual)','Alarm-like signals','All signals','HMI mapped alarms'))
    modes.grid(row=1,column=0,sticky='ew',pady=(3,8))
    status_filter=tk.StringVar(value='In use')
    status_combo=ttk.Combobox(filters,textvariable=status_filter,state='readonly',values=VISIBLE_STATUSES)
    status_combo.grid(row=1,column=1,sticky='ew',pady=(3,8),padx=(8,0))
    count_label=tk.StringVar(value='')
    ttk.Label(left,textvariable=count_label,style='Muted.TLabel').pack(anchor='w',pady=(0,4))
    hidden_note=tk.StringVar(value='')
    hidden_label=ttk.Label(left,textvariable=hidden_note,style='Alert.TLabel',wraplength=420)
    tree_box=ttk.Frame(left); tree_box.pack(fill='both',expand=True)
    tree=ttk.Treeview(tree_box,columns=('number','address','status','message'),show='headings',selectmode='browse')
    for c,w in [('number',74),('address',84 if sector is sectors.SECTORS[0] else 120),('status',120),('message',260)]: tree.heading(c,text=c.title(),anchor='w'); tree.column(c,width=w,minwidth=50,stretch=c=='message')
    tree_scroll=ttk.Scrollbar(tree_box,command=tree.yview); tree.configure(yscrollcommand=tree_scroll.set)
    tree_scroll.pack(side='right',fill='y'); tree.pack(side='left',fill='both',expand=True); tree.tag_configure('odd',background=theme.ZEBRA)
    def fit_columns(_=None):      # the message takes all the free width
        shown=[c for c in map(str,tree.cget('displaycolumns')) if c not in ('message','#all')]
        if tree.winfo_width()>100:tree.column('message',width=max(120,tree.winfo_width()-4-sum(tree.column(str(c),'width') for c in shown)))
    tree.bind('<Configure>',fit_columns)
    banner=ttk.Frame(right,style='Card.TFrame',padding=(16,8)); banner.pack(fill='x',pady=(0,8))
    alarm_number=tk.StringVar();number_label=ttk.Label(banner,textvariable=alarm_number,style='Number.Card.TLabel');language=['']
    speech=ttk.Frame(banner,style='Card.TFrame')
    alarm_title=tk.StringVar(value='Select a machine, then an alarm'); alarm_sub=tk.StringVar(value='')
    ttk.Button(banner,text='Technician note',style='Header.TButton',command=lambda:edit_note()).pack(side='right',anchor='n',padx=(12,0))
    title_label=ttk.Label(banner,textvariable=alarm_title,style='Alarm.Card.TLabel',wraplength=900); title_label.pack(anchor='w')
    sub_label=ttk.Label(banner,textvariable=alarm_sub,style='Card.TLabel');sub_label.pack(anchor='w')
    banner.bind('<Configure>',lambda e:title_label.configure(wraplength=max(300,e.width-190)))
    def show_title(a=None):
        """Big number and the message in one language; the other languages are one click away."""
        number_label.pack_forget();speech.pack_forget();[w.destroy() for w in speech.winfo_children()]
        if a is None:alarm_title.set('Select an alarm');return
        alarm_number.set(a['number'] or a['address']);number_label.pack(anchor='w',before=title_label)
        texts={SPEECH.get(k,k):v for k,v in (a.get('translations') or {}).items() if v};texts={k:v for k,v in texts.items() if not any(v!=o and v in o for o in texts.values())};name=alarm_name(a)
        if len(texts)<2:alarm_title.set(name[len(alarm_number.get()):].strip() if name.startswith(alarm_number.get()) else name);return
        buttons={}
        def say(k,keep=True):
            if keep:language[0]=k
            alarm_title.set(texts[k]);[b.configure(style='On.Small.TButton' if n==k else 'Small.TButton') for n,b in buttons.items()]
        for k in texts:buttons[k]=ttk.Button(speech,text=k,width=5,command=lambda k=k:say(k));buttons[k].pack(side='left',padx=(0,8))
        speech.pack(anchor='w',pady=(4,4),before=sub_label);say(language[0] if language[0] in texts else next(iter(texts)),False)
    tabs=ttk.Notebook(right);tabs.pack(fill='both',expand=True)
    def text_tab(name):
        pane=ttk.Frame(tabs);tabs.add(pane,text=name)
        widget=tk.Text(pane,wrap='word',font=('Consolas',10),state='disabled',relief='flat',borderwidth=0,padx=14,pady=10,background=theme.SURFACE,foreground=theme.INK)
        scroll=ttk.Scrollbar(pane,command=widget.yview);widget.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');widget.pack(fill='both',expand=True)
        return pane,widget
    summary_tab,output=text_tab('Technician summary')
    detail_tab,detail=text_tab('Full trace')
    ladder_tab=ttk.Frame(tabs);tabs.insert(1,ladder_tab,text='Ladder graphic')
    ladder_note=tk.StringVar(value='Select an alarm to view its activation network.')
    ladder_bar=ttk.Frame(ladder_tab,style='Card.TFrame',padding=(10,8,10,2));ladder_bar.pack(fill='x')
    back_button=ttk.Button(ladder_bar,text='< Back',state='disabled',style='Small.TButton');back_button.pack(side='left')
    zoom=[None];zoom_text=tk.StringVar(value='Fit')      # None = fit to the width of the window
    ttk.Button(ladder_bar,text='Fit',width=4,style='Small.TButton',command=lambda:set_zoom(None)).pack(side='right')
    ttk.Button(ladder_bar,text='+',width=3,style='Small.TButton',command=lambda:step_zoom(1.15)).pack(side='right',padx=4)
    ttk.Label(ladder_bar,textvariable=zoom_text,style='Card.TLabel',width=6,anchor='center').pack(side='right')
    ttk.Button(ladder_bar,text='-',width=3,style='Small.TButton',command=lambda:step_zoom(1/1.15)).pack(side='right',padx=4)
    ladder_path=tk.StringVar();ttk.Label(ladder_bar,textvariable=ladder_path,style='Path.Card.TLabel').pack(side='left',padx=10)
    note_label=ttk.Label(ladder_tab,textvariable=ladder_note,style='Card.TLabel',wraplength=900,padding=(12,2,12,6));note_label.pack(fill='x')
    ladder_tab.bind('<Configure>',lambda e:note_label.configure(wraplength=max(300,e.width-30)))
    ladder_canvas_frame=ttk.Frame(ladder_tab);ladder_canvas_frame.pack(fill='both',expand=True)
    ladder=tk.Canvas(ladder_canvas_frame,background=theme.SURFACE,highlightthickness=0)
    ly=ttk.Scrollbar(ladder_canvas_frame,orient='vertical',command=ladder.yview)
    lx=ttk.Scrollbar(ladder_canvas_frame,orient='horizontal',command=ladder.xview)
    ladder.configure(yscrollcommand=ly.set,xscrollcommand=lx.set)
    def machine_kind():
        return next((m['kind'] for m in machines if data and data.get('prebuilt') and m['machine']==data['machine']),'')
    def signal_at(event):
        x,y=ladder.canvasx(event.x),ladder.canvasy(event.y)
        return next((b[4] for b in getattr(ladder,'signal_boxes',[]) if b[0]<=x<=b[2] and b[1]<=y<=b[3]),None)
    def edit_comment(event):
        """Technician's own comment for the clicked signal. Stored by FirstCheck only, never in the PLC."""
        a=signal_at(event)
        if data is None or not a:return
        kind=machine_kind();name=data['machine'];k=user_comments.key(data,a)
        try:mine=user_comments.for_machine(name,kind).get(k,'');shared=user_comments.is_shared(name,kind,k)
        except (OSError,ValueError) as e:messagebox.showerror('Comment',str(e));return
        win=tk.Toplevel(root);win.title(f'Comment for {k} | {name}');win.transient(root);win.resizable(False,False)
        box=ttk.Frame(win,padding=14);box.pack(fill='both',expand=True)
        ttk.Label(box,text=k,font=('Consolas',13,'bold')).pack(anchor='w')
        original=Comments(data).documented(a)
        ttk.Label(box,text='Original text: '+(original or 'none'),wraplength=440).pack(anchor='w',pady=(2,8))
        entry=tk.Text(box,width=54,height=3,wrap='word',font=('Segoe UI',11));entry.insert('1.0',mine);entry.pack()
        everywhere=tk.BooleanVar(value=shared)
        if kind:ttk.Checkbutton(box,text=f'Use on all {kind} machines (only if the signal is the same on all of them)',variable=everywhere).pack(anchor='w',pady=6)
        ttk.Label(box,text='Stored in FirstCheck only. The PLC is not changed.').pack(anchor='w')
        def done(action):
            try:action();data['user_comments']=user_comments.for_machine(name,kind)
            except (OSError,ValueError) as e:messagebox.showerror('Comment',str(e),parent=win);return
            win.destroy();view=ladder.xview()[0],ladder.yview()[0];opened=list(nav);select();nav[:]=opened;show_ladder();ladder.xview_moveto(view[0]);ladder.yview_moveto(view[1])
        def store(_=None):done(lambda:user_comments.save(name,kind,k,entry.get('1.0','end'),everywhere.get()));return 'break'
        def erase():
            if shared and not messagebox.askyesno('Comment',f'This comment applies to all {kind} machines. Delete it on all of them?',parent=win):return
            done(lambda:user_comments.delete(name,kind,k))
        row=ttk.Frame(box);row.pack(fill='x',pady=(12,0))
        ttk.Button(row,text='Save',command=store).pack(side='right');ttk.Button(row,text='Cancel',command=win.destroy).pack(side='right',padx=6)
        if mine:ttk.Button(row,text='Delete comment',command=erase).pack(side='left')
        entry.bind('<Return>',store);win.bind('<Escape>',lambda _:win.destroy())
        win.geometry(f'+{root.winfo_rootx()+260}+{root.winfo_rooty()+200}');win.grab_set();entry.focus_set()
    def edit_note():
        """Technician's note for the alarm shown: real cause, part replaced. Stored by FirstCheck only."""
        a=current_row[0]
        if data is None or a is None:messagebox.showinfo('Technician note','Select an alarm first.');return
        kind=machine_kind();name=data['machine'];project=data
        try:mine=alarm_notes.get(name,a)
        except (OSError,ValueError) as e:messagebox.showerror('Technician note',str(e));return
        win=tk.Toplevel(root);win.title(f"Technician note | {name} {a['number'] or a['address']}");win.transient(root);win.minsize(480,300)
        box=ttk.Frame(win,padding=14);box.pack(fill='both',expand=True)
        ttk.Label(box,text=alarm_name(a),font=('Segoe UI',12,'bold'),wraplength=520).pack(anchor='w')
        ttk.Label(box,text='What was the real cause? What was cleaned, adjusted or replaced?').pack(anchor='w',pady=(2,8))
        row=ttk.Frame(box);row.pack(fill='x',side='bottom',pady=(12,0))
        ttk.Label(box,text='Stored in FirstCheck only. The PLC is not changed.'+(f' Other {kind} machines with the same alarm also show it, with the name of this machine.' if kind else ''),wraplength=520).pack(anchor='w',side='bottom',pady=(8,0))
        entry=tk.Text(box,width=64,height=9,wrap='word',font=('Segoe UI',11));entry.insert('1.0',mine);entry.pack(fill='both',expand=True)
        def done(text):
            try:alarm_notes.save(name,kind,a,text);notes=alarm_notes.for_machine(project,kind)
            except (OSError,ValueError) as e:messagebox.showerror('Technician note',str(e),parent=win);return
            project['alarm_notes']=notes;win.destroy()
            if data is not project or current_row[0] is not a:return
            opened=list(nav);chosen=tree.selection();select();nav[:]=opened;show_ladder()
            for i in chosen:tree.set(i,'message',('✎ ' if alarm_notes.key(a) in notes else '')+tree.set(i,'message').removeprefix('✎ '))
        def erase():
            if messagebox.askyesno('Technician note','Delete this note?',parent=win):done('')
        ttk.Button(row,text='Save',command=lambda:done(entry.get('1.0','end'))).pack(side='right');ttk.Button(row,text='Cancel',command=win.destroy).pack(side='right',padx=6)
        if mine:ttk.Button(row,text='Delete note',command=erase).pack(side='left')
        win.bind('<Control-Return>',lambda _:done(entry.get('1.0','end')));entry.bind('<Control-Return>',lambda _:(done(entry.get('1.0','end')),'break')[1]);win.bind('<Escape>',lambda _:win.destroy())
        win.geometry(f'+{root.winfo_rootx()+260}+{root.winfo_rooty()+160}');win.grab_set();entry.focus_set()
    def signal_name(a):return symbol_parts(data['symbols'].get(a,''))[0] or a if a.startswith('VL') else a
    def show_ladder():
        """Draws the selected alarm, or the relay opened from it."""
        row=current_row[0]
        if data is None or row is None:return
        a=nav[-1][0] if nav else row['address'];st=classifier.status(row)
        back_button.configure(state='normal' if nav else 'disabled')
        ladder_path.set('  >  '.join([alarm_name(row)[:70]]+[signal_name(n[0]) for n in nav]) if nav else '')
        try:
            items=candidates(data,{'address':a} if nav else row,matching_transfers,transfers)
            if nav:
                field=data.get('schematic',{}).get(a)
                if field:current_page[0]=field.get('pdf_page')
                ctrl=manuals_db.controller_for(data.get('machine',''),machine_kind(),data)
                sig_ref=manuals_db.lookup_signal(ctrl,a,path=manuals_db.db_path_for(data)) if ctrl else None
                if sig_ref:current_manual[0]=(sig_ref['manual_id'],sig_ref['page'])
                ladder_note.set(f'Where the program makes {signal_name(a)}. Click a signal to go further back.' if items else f'{signal_name(a)}: end of this path in the ladder.')
            elif row.get('manual_alarm'):
                m_entry=row['manual_alarm']
                ladder_note.set(f"Manufacturer manual alarm ({m_entry.get('category','NC')}): no PLC ladder network. Click 'Open manual' to view PDF page {m_entry['page']}.")
            elif row.get('nc'):ladder_note.set('Raised by an NC program. These are the PLC signals that it uses, not the alarm itself. Click a signal to open its network.' if items else 'Raised by an NC program: no PLC signal found for it. See Technician summary.')
            else:ladder_note.set('Ladder of the exported program, no live values. Click a signal to open its network. Double-click to write a comment (✎).' if items else NO_LADDER.get(st,'No graphic for this activation; see Technician summary and Full trace.'))
            draw_ladder(ladder,items,data['symbols']);theme.paint_ladder(ladder);scale_ladder()
            if nav and not items:
                ladder.delete('all');ladder.signal_boxes=[];ladder.create_text(30,30,text=signal_info(data,a),anchor='nw',width=620,font=('Segoe UI',12),fill=theme.INK)
        except Exception as exc:ladder_note.set('Graphic unavailable; textual diagnosis remains available: '+str(exc))
    def scale_ladder():
        area=[float(v) for v in str(ladder.cget('scrollregion')).split()];z=zoom[0] or min(1,max(.7,(ladder.winfo_width()-6)/area[2]))
        zoom_text.set(f'{z:.0%}')
        if abs(z-1)<.01:return
        ladder.scale('all',0,0,z,z);fonts={}
        for i in ladder.find_all():
            if ladder.type(i)!='text':continue
            spec=ladder.itemcget(i,'font')
            if spec not in fonts:
                f=tkfont.Font(root=root,font=spec).actual();fonts[spec]=(f['family'],max(5,round(f['size']*z)),f['weight'])
            ladder.itemconfigure(i,font=fonts[spec],width=float(ladder.itemcget(i,'width'))*z)
        ladder.signal_boxes=[tuple(v*z for v in b[:4])+(b[4],) for b in ladder.signal_boxes]
        ladder.configure(scrollregion=[v*z for v in area])
    def set_zoom(z):
        zoom[0]=z and min(2,max(.5,z));show_ladder()
    def step_zoom(f):set_zoom(int(zoom_text.get().rstrip('%') if zoom_text.get()!='Fit' else 100)/100*f)
    resize=[None,0]
    def on_resize(e):      # keep the drawing fitted when the window or the divider moves
        if zoom[0] is None and e.width!=resize[1]:
            resize[1]=e.width
            if resize[0]:root.after_cancel(resize[0])
            resize[0]=root.after(150,show_ladder)
    ladder.bind('<Configure>',on_resize)
    def on_wheel(e):
        n=-1 if e.delta>0 else 1
        if e.state&4:step_zoom(1.15 if n<0 else 1/1.15)
        else:(ladder.xview_scroll if e.state&1 else ladder.yview_scroll)(n*2,'units')
    ladder.bind('<MouseWheel>',on_wheel)
    def open_signal(a):
        click[0]=None
        if data is None or current_row[0] is None or a==(nav[-1][0] if nav else current_row[0]['address']):return
        nav.append((a,ladder.xview()[0],ladder.yview()[0],current_page[0]));show_ladder()
    def go_back():
        cancel_click()
        if not nav:return
        _,x,y,page=nav.pop();show_ladder();current_page[0]=page;ladder.xview_moveto(x);ladder.yview_moveto(y)
    click=[None]
    def cancel_click():
        if click[0]:root.after_cancel(click[0]);click[0]=None
    def on_click(event):      # wait: a double-click writes a comment instead
        cancel_click();a=signal_at(event)
        if a:click[0]=root.after(300,lambda:open_signal(a))
    def on_double(event):cancel_click();edit_comment(event)
    back_button.configure(command=go_back);ladder.bind('<Button-1>',on_click)
    ladder.bind('<Double-1>',on_double);ladder.bind('<Button-3>',edit_comment)
    ladder.bind('<Motion>',lambda e:ladder.configure(cursor='hand2' if signal_at(e) else ''))
    ly.pack(side='right',fill='y');lx.pack(side='bottom',fill='x');ladder.pack(fill='both',expand=True)

    # ---------------- Sensor position (picture of the fixture) ----------------
    position_tab=ttk.Frame(tabs);tabs.insert(2,position_tab,text='Sensor position');tabs.hide(position_tab)
    position_note=tk.StringVar();position_label=ttk.Label(position_tab,textvariable=position_note,style='Card.TLabel',wraplength=900,padding=(12,8));position_label.pack(fill='x')
    position_box=ttk.Frame(position_tab);position_box.pack(fill='both',expand=True)
    position=tk.Canvas(position_box,background=theme.SURFACE,highlightthickness=0);position_scroll=ttk.Scrollbar(position_box,command=position.yview);position.configure(yscrollcommand=position_scroll.set)
    position_scroll.pack(side='right',fill='y');position.pack(fill='both',expand=True);position_images={};position_pages=[[]]
    def draw_position(_=None):
        position.delete('all');y=8;width=position.winfo_width();height=position.winfo_height()
        size='_pc' if width>=880 and height>=(1 if len(position_pages[0])>1 else 760) else '_pc_small'
        for p in position_pages[0]:
            file=p['file']+size
            if file not in position_images:position_images[file]=tk.PhotoImage(master=root,file=str(sensor_pictures.FOLDER/(file+'.png')))
            image=position_images[file];w,h=image.width(),image.height();x=max(8,(width-w)//2)
            position.create_text(x+4,y,text=p['title']+':  '+', '.join(v[0] for v in p['sensors'].values()),anchor='nw',font=('Segoe UI',13,'bold'),fill=theme.INK);y+=32
            position.create_image(x,y,image=image,anchor='nw')
            for _,u,v in p['sensors'].values():
                cx,cy,r=x+u*w,y+v*h,w*.021
                position.create_oval(cx-r,cy-r,cx+r,cy+r,outline='#ffffff',width=7);position.create_oval(cx-r,cy-r,cx+r,cy+r,outline='#e87500',width=4)
            y+=h+18
        position.configure(scrollregion=(0,0,max(width,1),y))
    def show_position(row):
        try:pages,notes=sensor_pictures.for_alarm(data,row,matching_transfers,list(transfers(data))) if row else ([],[])
        except (OSError,ValueError) as e:pages,notes=[],['Picture unavailable: '+str(e)]
        position_pages[0]=pages;position_note.set('Orange circle = sensor of this alarm.  '+'  '.join(notes) if pages else ' '.join(notes) or 'No picture shows a sensor of this alarm.');position.yview_moveto(0)
        try:draw_position()
        except (OSError,tk.TclError) as e:position_note.set('Picture unavailable: '+str(e))
    position.bind('<Configure>',draw_position);position.bind('<MouseWheel>',lambda e:position.yview_scroll(-2 if e.delta>0 else 2,'units'))
    position_tab.bind('<Configure>',lambda e:position_label.configure(wraplength=max(300,e.width-30)))

    # ---------------- Inputs / Outputs page ----------------
    io_search=tk.StringVar(); io_kind=tk.StringVar(value='All channels'); io_used=tk.BooleanVar(value=False); io_warn=tk.BooleanVar(value=False)
    io_count=tk.StringVar(value='Import the electrical drawing (Import schematic) to fill this list.')
    io_bar=ttk.Frame(io_page,padding=(10,10,10,6)); io_bar.pack(fill='x')
    ttk.Label(io_bar,text='Search address / device / text').pack(side='left')
    ttk.Entry(io_bar,textvariable=io_search,width=28).pack(side='left',padx=6)
    ttk.Combobox(io_bar,textvariable=io_kind,state='readonly',width=16,values=('All channels','Inputs','Outputs')).pack(side='left',padx=6)
    ttk.Checkbutton(io_bar,text='Only used in ladder',variable=io_used).pack(side='left',padx=6)
    ttk.Checkbutton(io_bar,text='Only warnings',variable=io_warn).pack(side='left',padx=6)
    io_body=ttk.Panedwindow(io_page,orient='vertical'); io_body.pack(fill='both',expand=True,padx=10,pady=(0,8))
    io_top=ttk.Frame(io_body); io_bottom=ttk.Frame(io_body); io_body.add(io_top,weight=3); io_body.add(io_bottom,weight=2)
    ttk.Label(io_top,textvariable=io_count).pack(anchor='w')
    io_cols=[('drawing','Drawing',80),('ladder','Ladder',70),('device','Device',95 if sector is sectors.SECTORS[0] else 190),('text','Text (drawing)',300),('symbol','Ladder symbol',170),('sheet','Sheet',50),('page','PDF',45),('alarms','Alarms',55),('note','Note',230)]
    io_frame=ttk.Frame(io_top); io_frame.pack(fill='both',expand=True)
    io_tree=ttk.Treeview(io_frame,columns=[c for c,_,_ in io_cols],show='headings',selectmode='browse')
    for c,h,w in io_cols: io_tree.heading(c,text=h,anchor='w'); io_tree.column(c,width=w,stretch=(c=='text'))
    io_scroll=ttk.Scrollbar(io_frame,command=io_tree.yview); io_tree.configure(yscrollcommand=io_scroll.set)
    io_scroll.pack(side='right',fill='y'); io_tree.pack(fill='both',expand=True); io_tree.tag_configure('odd',background=theme.ZEBRA)
    io_detail_bar=ttk.Frame(io_bottom); io_detail_bar.pack(fill='x',pady=4)
    io_detail=tk.Text(io_bottom,wrap='word',font=('Consolas',10),state='disabled',height=10,relief='flat',padx=10,pady=8,background=theme.SURFACE,foreground=theme.INK)
    io_alarm_list=tk.Listbox(io_bottom,height=8,font=('Consolas',10),exportselection=False,relief='flat',highlightthickness=0,background=theme.SURFACE,foreground=theme.INK,selectbackground=theme.ACCENT,selectforeground=theme.ON,activestyle='none')
    io_rows_shown=[]; io_alarms_shown=[]

    reviewed = set()
    def write_text(widget,s):
        widget.configure(state='normal');widget.delete('1.0','end');widget.insert('end',s)
        if widget is output:theme.style_summary(output,s,reviewed,(data or {}).get('machine',''))
        widget.configure(state='disabled')
    def show(s, preserve_tab=False):
        show_title();alarm_sub.set('')
        cancel_click();nav.clear();current_row[0]=None;ladder_path.set('');back_button.configure(state='disabled')
        write_text(output,s);write_text(detail,'Select an alarm for full trace.');ladder.delete('all');ladder_note.set('Select an alarm to view its activation network.')
        show_position(None)
        if not preserve_tab:tabs.select(summary_tab)
    def filter_(*_):
        nonlocal selected
        tree.delete(*tree.get_children()); selected=[]
        tree.configure(displaycolumns=('number','message','address') if status_filter.get()=='Direct' else ('number','message','address','status'));fit_columns()
        show('Select an alarm from the filtered results.', preserve_tab=True)
        if data is None:return
        q=search.get().casefold()
        io=mode.get()==IO_MODE
        ctrl=manuals_db.controller_for(data.get('machine',''),machine_kind(),data)
        mdb=manuals_db.db_path_for(data)
        if mode.get()=='NC / System alarms (manual)':
            if not ctrl:
                count_label.set('No NC/controller manual applies to this PLC-only machine.')
                hidden_note.set(''); hidden_label.pack_forget(); return
            hits=manuals_db.search_alarms(ctrl,search.get(),path=mdb,limit=500)
            for e in hits:
                selected.append({'address':'','number':e['code'],'message':e['title'],'file':e['filename'],'line':e['page'],'manual_alarm':e})
                tree.insert('','end',iid=str(len(selected)-1),values=(e['code'],f"{e['manual_id']} p.{e['page']}",e['category'] or 'Manual',e['title']),tags=('odd',) if len(selected)%2==0 else ())
            count_label.set(f"{len(selected)} manual alarms ({manuals_db.controller_label(ctrl)})" if selected else 'No matching manual alarm. Build manuals database with Build_Manuals.cmd if needed.')
            hidden_note.set(''); hidden_label.pack_forget(); return
        rows=io_rows(data) if io else data['alarms'] if mode.get()=='Alarm messages' else data.get('hmi_alarms',[]) if mode.get()=='HMI mapped alarms' else signal_rows(data,mode.get()=='Alarm-like signals')
        total=0;hidden=[]
        for a in rows:
            if io:
                e=a['io']
                if q and q not in ' '.join([a['number'],a['address'],e.get('device',''),e.get('text',''),data['symbols'].get(a['address'],'')]).casefold():continue
                total+=1
                if len(selected)>=1500:continue
                selected.append(a)
                tag=e.get('device') or e.get('module') or ''
                if a.get('unmapped'):tag+=' (not in ladder)'
                elif e.get('reserve_but_used'):tag+=' (RESERV?)'
                tree.insert('', 'end',iid=str(len(selected)-1),values=(a['number'],'' if a.get('unmapped') else a['address'],tag,e.get('text','')),tags=('odd',) if len(selected)%2==0 else ())
                continue
            if row_matches(data,a,q):
                state=classifier.status(a)
                if not status_matches(status_filter.get(),state):
                    if exact_match(data,a,q):hidden.append(f"{a['number'] or a['address']}: "+HIDDEN.get(state,f"status {state}; choose 'In use' in the filter to see it"))
                    if state!=NOT_LINKED or not exact_match(data,a,q):continue
                total+=1
                if len(selected)>=4000:continue
                selected.append(a)
                sym,comment=symbol_parts(data['symbols'].get(a['address'],''))
                alias=re.fullmatch(r'ALM(\d+)',sym,re.I)
                code='A'+alias.group(1) if alias and not a.get('picture_row') else a['number']
                label=a['message'] if a.get('picture_row') or a.get('source_kind')=='symbol comment' else comment or alarm_text(a) or '[no text]'
                if a['address'] in SYSTEM_BITS and not a.get('picture_row'):label=system_label(a['address'],label)
                if alarm_notes.key(a) in data.get('alarm_notes',{}):label='✎ '+label
                tree.insert('', 'end',iid=str(len(selected)-1),values=(code,a['address'],state,label),tags=('odd',) if len(selected)%2==0 else ())
        # Also surface matching NC/System alarms from manufacturer manuals even if not in the PLC/PMC backup.
        if mode.get()=='Alarm messages' and ctrl and len(q.strip())>=2:
            m_hits=manuals_db.lookup_alarm(ctrl,q.strip(),path=mdb,limit=12)
            if not m_hits and total==0:
                m_hits=manuals_db.search_alarms(ctrl,q.strip(),path=mdb,limit=25)
            shown_nums={str(x.get('number','')).upper() for x in selected}
            for e in m_hits:
                if e['code'].upper() in shown_nums:continue
                total+=1
                selected.append({'address':'','number':e['code'],'message':e['title'],'file':e['filename'],'line':e['page'],'manual_alarm':e})
                tree.insert('','end',iid=str(len(selected)-1),values=(e['code'],f"{e['manual_id']} p.{e['page']}",'Manual (NC)',e['title']),tags=('odd',) if len(selected)%2==0 else ())
        count_label.set(f'{len(selected)} shown / {total} matching')
        hidden_note.set('\n'.join(hidden[:4]))
        if hidden:hidden_label.pack(anchor='w',pady=(0,6),before=tree_box)
        else:hidden_label.pack_forget()
    def io_usage_map():
        if usage_cache[0] is None or usage_cache[1] is not data:usage_cache[0]=io_usage(data,classifier);usage_cache[1]=data
        return usage_cache[0]
    def io_filter(*_):
        nonlocal io_rows_shown
        io_tree.delete(*io_tree.get_children()); io_rows_shown=[]
        write_text(io_detail,''); io_alarm_list.delete(0,'end')
        if data is None or not data.get('schematic'):
            io_count.set('Import the electrical drawing (Import schematic) to fill this list.');return
        use=io_usage_map(); q=io_search.get().casefold(); used={r['address'] for r in data['refs']}
        for r in io_rows(data):
            e=r['io']; d_addr=e.get('drawing_address',r['address'])
            if io_kind.get()!='All channels' and io_kind.get()[0]!=io_direction(d_addr,e):continue
            if io_used.get() and (r.get('unmapped') or r['address'] not in used):continue
            note=io_note(r)
            if io_warn.get() and note not in IO_WARNINGS:continue
            sym=symbol_parts(data['symbols'].get(r['address'],''))[0] if not r.get('unmapped') else ''
            text=' '.join([d_addr,r['address'],e.get('device',''),e.get('text',''),sym,data['symbols'].get(r['address'],'') if not r.get('unmapped') else '']).casefold()
            if q and q not in text:continue
            n=len(use.get(r['address'],[])) if not r.get('unmapped') else 0
            io_rows_shown.append(r)
            io_tree.insert('', 'end',iid=str(len(io_rows_shown)-1),values=(d_addr,'' if r.get('unmapped') else r['address'],e.get('device',''),e.get('text',''),sym,e.get('sheet',''),e.get('pdf_page') or '',n or '',note),tags=('odd',) if len(io_rows_shown)%2==0 else ())
        total=len(data.get('schematic',{}))+len(data.get('schematic_unmapped',[]))
        io_count.set(f"{len(io_rows_shown)} shown / {total} channels | drawing: {data.get('schematic_source',{}).get('name','')} | double-click a row to open the drawing page")
    def io_select(_=None):
        nonlocal io_alarms_shown
        if not io_tree.selection():return
        r=io_rows_shown[int(io_tree.selection()[0])]
        current_page[0]=r['io'].get('pdf_page')
        write_text(io_detail,io_summary(data,r,io_usage_map()))
        io_alarm_list.delete(0,'end'); io_alarms_shown=[]
        for al,direct in sorted(io_usage_map().get(r['address'],[]) if not r.get('unmapped') else [],key=lambda t:(not t[1],t[0].get('number',''))):
            io_alarms_shown.append(al)
            io_alarm_list.insert('end',f"{al.get('number') or al['address']:8} {'direct' if direct else 'via relay':10} {al.get('message','')[:90]}")
    def io_open(_=None):
        if io_tree.selection():io_select();open_drawing()
    def io_goto_alarm(_=None):
        if not io_alarm_list.curselection():
            messagebox.showinfo('Alarm','Select an alarm in the list first.');return
        al=io_alarms_shown[io_alarm_list.curselection()[0]]
        goto_alarm(al)
    def goto_alarm(al):
        main.select(alarm_page); mode.set('Alarm messages'); status_filter.set('In use'); search.set(al.get('number') or al['address']); filter_()
        for iid in tree.get_children():
            if selected[int(iid)] is al or selected[int(iid)]['address']==al['address']:
                tree.selection_set(iid); tree.see(iid); select(); break
    def io_export():
        if not io_rows_shown:
            messagebox.showinfo('Export','Nothing to export: import a drawing first.');return
        p=filedialog.asksaveasfilename(title='Save I/O list',defaultextension='.csv',initialfile=f"IO list {data['machine']}.csv",filetypes=[('CSV (Excel)','*.csv')])
        if not p:return
        use=io_usage_map()
        with open(p,'w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f,delimiter=';')
            w.writerow(['Drawing address','Ladder address','Device','Text (drawing)','Ladder symbol','Ladder comment','Sheet','PDF page','Alarms using it','Note','How linked'])
            for r in io_rows_shown:
                e=r['io'];sym,comment=symbol_parts(data['symbols'].get(r['address'],'')) if not r.get('unmapped') else ('','')
                al=use.get(r['address'],[]) if not r.get('unmapped') else []
                w.writerow([e.get('drawing_address',r['address']),'' if r.get('unmapped') else r['address'],e.get('device',''),e.get('text',''),sym,comment,e.get('sheet',''),e.get('pdf_page') or '',
                            ', '.join(a.get('number') or a['address'] for a,_ in al),io_note(r),e.get('rule','')])
        status.set(f'I/O list saved: {p}')
    ttk.Button(io_detail_bar,text='Open drawing page',command=io_open).pack(side='left')
    ttk.Button(io_detail_bar,text='Go to selected alarm',command=io_goto_alarm).pack(side='left',padx=6)
    ttk.Button(io_detail_bar,text='Export I/O list (CSV)',command=io_export).pack(side='left',padx=6)
    ttk.Label(io_detail_bar,text='Alarms that use this signal:').pack(side='left',padx=12)
    io_alarm_list.pack(side='right',fill='both',expand=True,padx=(6,0)); io_detail.pack(side='left',fill='both',expand=True)
    for v in (io_search,io_kind,io_used,io_warn):v.trace_add('write',io_filter)
    io_tree.bind('<<TreeviewSelect>>',io_select); io_tree.bind('<Double-1>',io_open); io_alarm_list.bind('<Double-1>',io_goto_alarm)

    # ---------------- Search in all machines ----------------
    all_search=tk.StringVar(); all_count=tk.StringVar(value='Type an alarm number, address or text to see which machines have it.'); all_hidden=tk.StringVar(); all_index=[None]; all_rows=[]; all_wait=[None]
    all_bar=ttk.Frame(all_page,padding=(10,10,10,4)); all_bar.pack(fill='x')
    ttk.Label(all_bar,text='Search alarm in all machines',style='Muted.TLabel').pack(anchor='w')
    all_entry=ttk.Entry(all_bar,textvariable=all_search,font=(theme.NUM,16),width=50); all_entry.pack(fill='x',pady=(6,8))
    ttk.Label(all_bar,textvariable=all_count,style='Muted.TLabel').pack(anchor='w')
    all_note=ttk.Label(all_bar,textvariable=all_hidden,style='Alert.TLabel',wraplength=1000)
    all_box=ttk.Frame(all_page,padding=(10,4,10,8)); all_box.pack(fill='both',expand=True)
    all_tree=ttk.Treeview(all_box,columns=('number','name','machine','address','message'),show='headings',selectmode='browse')
    for c,h,w in [('number','Number',100),('name','Name',150),('machine','Machine',110),('address','Address',100),('message','Message',700)]:all_tree.heading(c,text=h,anchor='w');all_tree.column(c,width=w,stretch=c=='message')
    all_scroll=ttk.Scrollbar(all_box,command=all_tree.yview); all_tree.configure(yscrollcommand=all_scroll.set)
    all_scroll.pack(side='right',fill='y'); all_tree.pack(fill='both',expand=True); all_tree.tag_configure('odd',background=theme.ZEBRA)
    def find_all():
        all_wait[0]=None
        if all_index[0] is None:all_index[0]=machine_db.alarm_index(sector.db)
        found,hidden=machine_db.find_alarms(all_index[0],all_search.get()); all_rows[:]=found[:1000]
        all_tree.delete(*all_tree.get_children())
        for i,a in enumerate(all_rows):all_tree.insert('','end',iid=str(i),values=(a['number'],a['name'],a['machine'],a['address'],a['text']),tags=('odd',) if i%2 else ())
        if not all_search.get().strip():all_count.set('Type an alarm number, address or text to see which machines have it.')
        else:all_count.set(f"{len(found)} alarms in {len({a['machine'] for a in found})} machines"+(', first 1000 shown' if len(found)>1000 else '')+(' | double-click to open' if found else ''))
        why={}
        for a in hidden:why.setdefault(HIDDEN[a['status']],[]).append(' '.join(x for x in (a['name'],a['machine']) if x))
        all_hidden.set('\n'.join(f"{all_search.get().strip()} {reason}: {', '.join(m)}" for reason,m in why.items()))
        if hidden:all_note.pack(anchor='w',pady=(4,0))
        else:all_note.pack_forget()
    def find_later(*_):
        if all_wait[0]:root.after_cancel(all_wait[0])
        all_wait[0]=root.after(200,find_all)
    def open_found(_=None):
        if not all_tree.selection():return
        a=all_rows[int(all_tree.selection()[0])]
        if not (data and data.get('prebuilt') and data['machine']==a['machine']):
            machine_box.current(next(i for i,m in enumerate(machines) if m['machine']==a['machine']))
            if not choose():return
        goto_alarm(a)
    all_search.trace_add('write',find_later); all_tree.bind('<Double-1>',open_found); all_tree.bind('<Return>',open_found)

    def activate(d):
        nonlocal data,classifier
        kind=next((m['kind'] for m in machines if d.get('prebuilt') and m['machine']==d['machine']),'')
        try:d['user_comments']=user_comments.for_machine(d['machine'],kind)
        except (OSError,ValueError) as e:d['user_comments']={};messagebox.showerror('Comments',str(e))
        try:d['alarm_notes']=alarm_notes.for_machine(d,kind)
        except (OSError,ValueError) as e:d['alarm_notes']={};messagebox.showerror('Technician notes',str(e))
        classifier=StatusIndex(d,matching_transfers,transfers)
        if sensor_pictures.for_machine(d['machine']):tabs.add(position_tab)
        else:tabs.hide(position_tab)
        tree.column('number',width=min(190,max(74,8*max((len(a['number']) for a in d['alarms']),default=0)+16)))
        data=d; mode.set('Alarm messages' if d['alarms'] else 'Alarm-like signals'); status_filter.set('Direct'); search.set(''); filter_(); io_filter()
        counts={s:0 for s in STATUS_OPTIONS[2:]}
        for a in d['alarms']: counts[classifier.status(a)]+=1
        status.set(f"{d['machine']} | {len(d['alarms'])} messages | {counts['Direct']} direct | {counts['Disabled by logic']} disabled | {counts['Unresolved']} unresolved | {counts['Unused']} unused | {counts['Not referenced']} not referenced | {len(d['warnings'])} unresolved records")
        show('Select an alarm.\n\nStatic evidence only. No live values. Net numbers shown only if exported.\n\nUnparsed instructions and possible writers must be checked in '+(d.get('tool','SIMATIC Manager')+'.' if d.get('origin')=='Siemens' else 'LADDER-III.'))
    def import_(demo=False):
        try:
            if demo: paths=[Path(__file__).parent/'demo_fanuc.txt']; name='SYNTHETIC DEMO'
            else:
                paths=filedialog.askopenfilenames(title='Select mnemonic, symbols and message text exports')
                if not paths:return
                name=simpledialog.askstring('Machine','Machine / PMC identifier',parent=root)
                if not name or not name.strip():return
            d=compile_project(paths,name.strip()); save_db(d,db); activate(d)
            missing=hmi_symbols_without_number(d)
            if missing and not d['alarms']:
                messagebox.showinfo('Alarm texts',f'This ladder has {missing} alarm/message bits without number or text.\n\nClick "Import alarm texts" and select MachineAlarm.msgxml and OPMessage.msgxml of this machine together (folder HMI\\VtsData).')
        except Exception as e:messagebox.showerror('Import failed',str(e))
    def stored():
        try:
            projects=load_db(db)
            if not projects: messagebox.showinfo('Projects','No saved projects');return
        except sqlite3.Error: messagebox.showinfo('Projects','No saved projects');return
        win=tk.Toplevel(root); win.title('Saved machine revisions')
        lb=tk.Listbox(win,width=80,height=15); lb.pack(fill='both',expand=True,padx=10,pady=10)
        for i,m,r,d in projects: lb.insert('end',f'{i} | {m} | {r[:12]}')
        def open_():
            if lb.curselection():activate(projects[lb.curselection()[0]][3]);machine.set('');root.title(f"{data['machine']} | {product.NAME} | OFFLINE");win.destroy()
        ttk.Button(win,text='Open',command=open_).pack(pady=8)
    def select(_=None):
        if not tree.selection():return
        i=int(tree.selection()[0])
        if not 0<=i<len(selected):return
        a=selected[i]
        if a.get('type')=='Drawing I/O':
            if usage_cache[0] is None or usage_cache[1] is not data:usage_cache[0]=io_usage(data,classifier);usage_cache[1]=data
            current_page[0]=a['io'].get('pdf_page')
            show(io_summary(data,a,usage_cache[0]),preserve_tab=True)
            return
        if a.get('manual_alarm'):
            m_entry=a['manual_alarm']
            summary=manuals_db.format_manual_alarm_summary(m_entry,data.get('machine',''))
            current_page[0]=None; current_manual[0]=(m_entry['manual_id'],m_entry['page'])
            show(summary, preserve_tab=True)
            current_row[0]=a;show_title(a)
            alarm_sub.set('   |   '.join(x for x in (data.get('machine',''),data.get('operation',''),manuals_db.controller_label(m_entry.get('controller','')),f"{m_entry['manual_id']} p.{m_entry['page']}") if x))
            show_ladder();show_position(None)
            write_text(detail,f"{m_entry['code']}  {m_entry['title']}\nCategory: {m_entry.get('category','')}\nManual: {m_entry['manual_title']}\nFile: {m_entry['filename']} (page {m_entry['page']})\n\nCause:\n{m_entry.get('cause') or '-'}\n\nRemedy:\n{m_entry.get('remedy') or '-'}")
            return
        summary=concise(data,a,matching_transfers,transfers)
        import re as _re
        pages=_re.findall(r'PDF page (\d+)',summary); current_page[0]=int(pages[0]) if pages else None
        mpages=_re.findall(r'Manual \[([^\]]+)\] page (\d+)',summary); current_manual[0]=(mpages[0][0],int(mpages[0][1])) if mpages else None
        st=classifier.status(a)
        unused_note=classifier.usage.explanation(a['address']) if st=='Unused' else NOT_REFERENCED_NOTE if st=='Not referenced' else ''
        if unused_note:summary=unused_note+'\n\n'+summary
        show(summary, preserve_tab=True)
        current_row[0]=a;show_title(a);alarm_sub.set('   |   '.join(x for x in (data.get('machine',''),data.get('operation',''),a['address'],st) if x));show_ladder();show_position(a)
        write_text(detail,(unused_note+'\n\n' if unused_note else '')+describe_hmi(a)+f"{a['number']}  {a['message']}\nAddress: {a['address']}\nSource message: {a['file']}:{a['line']}\n\nOFFLINE — local expressions only; scan order, calls and control flow not evaluated\n\n"+ ('Raised by the NC program, see Technician summary.' if a.get('nc') else diagnose(data,a['address']) if a['address'] else 'No confirmed PMC address.'))
    def hmi():
        if not data:return
        p=filedialog.askopenfilename(title='Select CSV: number,message,address',filetypes=[('CSV','*.csv')])
        if not p:return
        try:
            d=add_hmi_csv(data,p);save_db(d,db);activate(d);mode.set('HMI mapped alarms');filter_()
        except Exception as e:messagebox.showerror('HMI mapping failed',str(e))
    def picture():
        if not data:return
        folder=filedialog.askdirectory(title='Select FANUC PICTURE project folder')
        if not folder:return
        value=simpledialog.askstring('History block settings',
            'Transcribe ENABLED BitIF history blocks from Project Settings.\nFormat: 1=Symbol:512,4=Symbol:512\nLeave empty to use explicit screen mappings only.',parent=root)
        if value is None:return
        try:
            d=add_picture(data,folder,parse_blocks(value));save_db(d,db);activate(d);mode.set('HMI mapped alarms');filter_()
            status.set(f"{d['machine']} | {len(d['hmi_alarms'])} PICTURE rows | {sum(bool(r['address']) for r in d['hmi_alarms'])} mapped addresses | versions NOT validated")
        except Exception as e:messagebox.showerror('PICTURE import failed',str(e))
    def schematic():
        if not data:
            messagebox.showinfo('Schematic','Open or import the machine ladder first.');return
        p=filedialog.askopenfilename(title='Select the electrical drawing (PDF with address list) or a CSV',filetypes=[('Drawing','*.pdf *.PDF *.csv'),('All','*.*')])
        if not p:return
        try:
            root.config(cursor='watch');root.update()
            d=add_schematic(data,p);save_db(d,db);activate(d);main.select(io_page)
            c=d['schematic_check']
            status.set(f"{d['machine']} | drawing {d['schematic_source']['name']}: {len(d['schematic'])} linked to the ladder ({c['in_ladder']} used), {c['unmapped']} not in this ladder | check the drawing matches the machine")
            if c['in_ladder']==0:messagebox.showwarning('Schematic','None of the drawing addresses is used in this ladder. Wrong machine?')
        except Exception as e:messagebox.showerror('Schematic import failed',str(e))
        finally:root.config(cursor='')
    def texts():
        if not data:
            messagebox.showinfo('Alarm texts','Open or import the machine ladder first.');return
        ps=filedialog.askopenfilenames(title='Select FANUC PICTURE message tables (*.msgxml)',filetypes=[('PICTURE messages','*.msgxml'),('All','*.*')])
        if not ps:return
        try:
            before=data['warnings'];d=add_message_texts(data,ps);save_db(d,db);activate(d)
            c=d['message_text_check']
            status.set(f"{d['machine']} | alarm texts: {c['matched']} of {len(d['alarms'])} alarms matched by number, {c['created']} created from HMI table rows ({c['numbers_in_files']} numbers in files)")
            if d['warnings'][len(before):]:messagebox.showwarning('Alarm texts','Check that the files belong to this machine:\n\n'+'\n'.join(d['warnings'][len(before):][:5]))
        except Exception as e:messagebox.showerror('Alarm text import failed',str(e))
    def save_pdf():
        """Summary, ladder of the alarm and the relays opened from it, to take to the machine."""
        row=current_row[0]
        if data is None or row is None:messagebox.showinfo('Save PDF','Select an alarm first.');return
        name=re.sub(r'[^\w .-]','_',f"{data['machine']} {row['number'] or row['address']}")
        p=filedialog.asksaveasfilename(title='Save alarm as PDF',defaultextension='.pdf',initialfile=name+'.pdf',filetypes=[('PDF','*.pdf')])
        if not p:return
        try:
            items=candidates(data,row,matching_transfers,transfers);have={(i['record']['file'],i['record']['start_line']) for i in items}
            for n in nav:
                for i in candidates(data,{'address':n[0]},matching_transfers,transfers):
                    k=(i['record']['file'],i['record']['start_line'])
                    if k not in have:have.add(k);items.append(i)
            Path(p).write_bytes(alarm_pdf(f"{data['machine']} {data.get('operation','')} | {alarm_name(row)}"[:110],output.get('1.0','end').rstrip(),items,data['symbols']))
        except Exception as e:messagebox.showerror('Save PDF',str(e));return
        status.set(f'PDF saved: {p}')
        if hasattr(os,'startfile'):
            try:os.startfile(p)
            except OSError:pass
    def open_drawing():
        from open_page import open_page
        if not data or not data.get('schematic_source'):
            messagebox.showinfo('Drawing','Import a schematic first.');return
        src=Path(data['schematic_source'].get('path',''))
        if not src.exists():
            messagebox.showerror('Drawing','PDF not found at '+str(src)+'. Import the schematic again.');return
        page=current_page[0]
        open_page(src,page)
    def open_manual(manual_id=None,page=None):
        from open_page import open_page
        ref=(manual_id,page) if manual_id else current_manual[0]
        if not ref:
            messagebox.showinfo('Manual','Select an alarm or interface signal with a manufacturer manual reference first.');return
        mid,pg=ref
        m=manuals_db.manual_by_id(mid,manuals_db.db_path_for(data))
        pdf=manuals_db.resolve_pdf(m,manuals_db.db_path_for(data))
        if not pdf:
            where=m['rel_path'] if m else mid
            messagebox.showerror('Manual',f'Manual PDF not found ({where}). Keep the Manuals folder available or copy it alongside FirstCheck.');return
        open_page(pdf,pg)
    def warnings():
        if data:show('\n'.join(data['warnings']) or 'No unsupported records detected. This does NOT prove full program coverage.')
    def export():
        if not data:return
        p=filedialog.asksaveasfilename(defaultextension='.json',filetypes=[('JSON','*.json')])
        if p:Path(p).write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf-8')
    def choose(_=None):
        i=machine_box.current()
        if i<0:return
        m=machines[i]
        try:
            root.config(cursor='watch');root.update_idletasks()
            activate(machine_db.load_machine(m['machine'],sector.db));main.select(alarm_page)
            root.title(f"{machine_db.label(m)} | {product.NAME} | OFFLINE")
            status.set(f"{machine_db.label(m)} | {m['direct']} alarms the program can raise ({sum(classifier.status(a) in HIDDEN for a in data['alarms'])} never raised by it, hidden) | {m['channels']} inputs/outputs in the drawing, {m['channels_linked']} linked to the ladder"+(' | '+m['notes'].replace('\n',' | ') if m['notes'] else ''))
            return True
        except Exception as e:messagebox.showerror('Machine',f"Could not open {m['machine']}: {e}")
        finally:root.config(cursor='')
    if len(sectors.available())>1:
        def change():again[0]=True;root.destroy()
        ttk.Button(tools,text=f'{sector.name}  |  Change sector',command=change,style='Header.TButton').pack(side='left',padx=(0,12))
    ttk.Label(tools,text='Machine',style='Header.TLabel',font=('Segoe UI',10,'bold')).pack(side='left',padx=(3,8))
    machine_box=ttk.Combobox(tools,textvariable=machine,state='readonly',width=26,height=25,font=('Segoe UI',12),values=[machine_db.label(m) for m in machines])
    machine_box.pack(side='left',padx=3); machine_box.bind('<<ComboboxSelected>>',choose)
    ttk.Button(tools,text='Open drawing',command=open_drawing,style='Header.TButton').pack(side='left',padx=(16,8))
    ttk.Button(tools,text='Open manual',command=open_manual,style='Header.TButton').pack(side='left',padx=(0,8))
    ttk.Button(tools,text='Save PDF',command=save_pdf,style='Header.TButton').pack(side='left')
    def manual(fn):   # projects opened by hand: the machine box must not keep showing another machine
        def run():
            before=data; fn()
            if data is not before:machine.set('');root.title(f"{data['machine']} | {product.NAME} | OFFLINE")
        return run
    more=ttk.Menubutton(tools,text='Advanced',style='Header.TMenubutton'); menu=tk.Menu(more,tearoff=False); more['menu']=menu; more.pack(side='right',padx=3)
    def paint(color=None,mode_=None):      # the window opens again in the new colors, at the same alarm
        theme.save(color,mode_);row=current_row[0]
        again[0]={'machine':data['machine'] if data and data.get('prebuilt') else '','data':data if data and not data.get('prebuilt') else None,'alarm':row,'page':main.index(main.select())};root.destroy()
    colors=ttk.Menubutton(tools,text='Colors',style='Header.TMenubutton'); color_menu=tk.Menu(colors,tearoff=False); colors['menu']=color_menu; colors.pack(side='right',padx=(3,8))
    for m_ in theme.MODES:color_menu.add_command(label=m_+('   (now)' if theme.look['mode']==m_ else ''),command=lambda m_=m_:paint(None,m_))
    color_menu.add_separator()
    for c_,_,_ in theme.COLORS:color_menu.add_command(label=c_+('   (now)' if theme.look['color']==c_ else ''),command=lambda c_=c_:paint(c_))
    for label,fn in [('Import FANUC',manual(import_)),('Demo',manual(lambda:import_(True))),('Saved projects',stored),('Import HMI CSV',hmi),('Import PICTURE',picture),('Import schematic',schematic),('Import alarm texts',texts),('Import warnings',warnings),('Export JSON',export)]:
        menu.add_command(label=label,command=fn)
    ttk.Label(root,textvariable=status,style='Status.TLabel',padding=(16,6)).pack(fill='x',side='bottom',before=main)
    def open_page(n):current_page[0]=n;open_drawing()
    theme.prepare_summary(output,open_page,open_manual)
    root.bind('<Control-f>',lambda _:(main.select(alarm_page),search_entry.focus_set(),search_entry.select_range(0,'end')))
    root.bind('<Control-F>',lambda _:(main.select(all_page),all_entry.focus_set(),all_entry.select_range(0,'end')))
    import parameter_view
    parameter_view.add_tab(main,open_manual)
    parts_view.add_tab(root,main,machines,lambda:data['machine'] if data and data.get('prebuilt') else '',sector.parts,'Build_Parts.cmd' if sector is sectors.SECTORS[0] else build)
    def first_sash():
        if body.winfo_width()>200:body.sashpos(0,int(body.winfo_width()*.32))
        else:root.after(100,first_sash)
    root.after(100,first_sash)
    search.trace_add('write',filter_); modes.bind('<<ComboboxSelected>>',filter_); status_combo.bind('<<ComboboxSelected>>',filter_); tree.bind('<<TreeviewSelect>>',select)
    if resume:
        at=next((i for i,m in enumerate(machines) if m['machine']==resume['machine']),None)
        if resume['data']:activate(resume['data'])
        elif at is not None:machine_box.current(at);choose()
        if data and resume['alarm']:goto_alarm(resume['alarm'])
        main.select(resume['page'])
    root.mainloop();return again[0]

if __name__=='__main__':
    p=argparse.ArgumentParser(description='Offline FANUC mnemonic prototype')
    p.add_argument('files',nargs='*'); p.add_argument('--machine',default='Local test');p.add_argument('--alarm');p.add_argument('--detail',action='store_true');p.add_argument('--signal');p.add_argument('--hmi');p.add_argument('--picture');p.add_argument('--history-blocks',default='');p.add_argument('--json');p.add_argument('--db');p.add_argument('--schematic');p.add_argument('--texts',nargs='*');p.add_argument('--classic',action='store_true',help='Open the classic Tkinter desktop window')
    a=p.parse_args()
    if not a.files:
        if os.environ.pop('BARROS_NEW_BUILD','') and os.environ.get('BARROS_USER_DATA'):
            try:user_comments.take_shipped()
            except (OSError,ValueError):pass      # the window reports an unreadable file when a machine opens
        if not a.classic and (Path(__file__).with_name('www')/'index.html').is_file():
            import desktop_web
            desktop_web.run()
        else:
            gui()
    else:
        d=compile_project(a.files,a.machine)
        if a.hmi:d=add_hmi_csv(d,a.hmi)
        if a.picture:d=add_picture(d,a.picture,parse_blocks(a.history_blocks))
        if a.schematic:d=add_schematic(d,a.schematic)
        if a.texts:d=add_message_texts(d,a.texts)
        if a.db:save_db(d,a.db)
        if a.json:Path(a.json).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f"{len(d['alarms'])} messages/candidates, {len(d['refs'])} references, {len(d['warnings'])} warnings")
        if a.signal:print(diagnose(d,a.signal))
        elif a.alarm:
            matches=[x for x in d['alarms']+d.get('hmi_alarms',[]) if row_matches(d,x,a.alarm)]
            if not matches:print('No matching alarm')
            classifier=StatusIndex(d,matching_transfers,transfers)
            for x in matches:
                if classifier.status(x)=='Unused':print(classifier.usage.explanation(x['address']))
                print(concise(d,x,matching_transfers,transfers))
                if a.detail and x['address']:print(describe_hmi(x)+diagnose(d,x['address']))
        else:
            for x in d['alarms']:print(x['number'],x['address'],x['message'])
