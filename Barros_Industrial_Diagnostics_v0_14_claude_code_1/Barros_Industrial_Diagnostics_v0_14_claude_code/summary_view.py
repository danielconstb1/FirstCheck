"""Compact deterministic technician view; no inferred live state or AI."""
import re
from collections import defaultdict
from system_bits import SYSTEM_BITS, ADDRESS, system_label, writer_blocked, is_project_constant
from schematic_import import describe as describe_field
from check_list import check_lines, short_device
import manuals_db, nc_alarms, sensor_pictures
from alarm_server import NO_LINK

def symbol_parts(detail):
    symbol=detail.split()[0] if detail.strip() else ''
    comments=re.findall(r"'([^']*)'",detail)
    return symbol, next((v.strip() for v in comments if v.strip() and v.strip().casefold()!=symbol.casefold()),'')

def plc_name(data,a):
    """TIA Portal: where to find a signal of a data block in the PLC. Optimized blocks have no DBX address, only the name."""
    db,_,path=a.partition('.');name=data.get('db_names',{}).get(db)
    if not name or not path:return ''
    text='In TIA Portal: '+(data.get('tia_names',{}).get(a) or f'"{name}".{path}');dbx=data.get('absolute',{}).get(a)
    return text+(f'  =  {dbx}' if dbx else '  (optimized block: it has no DBX address)' if db in data.get('optimized',()) else '')

def alarm_text(row):
    """Message without the FANUC control codes (@0A@ = new line) and without its own number repeated."""
    text=re.sub(r'@(?:0A)+@',' ',row.get('message',''));number=re.escape(row.get('number','') or '\0')
    text=re.sub(rf'^\s*{number}\b\s*','',text);text=re.sub(rf'^NO\.\s*{number}\b\s*','',text)
    return ' '.join(text.split())

def alarm_name(row):return ' '.join(x for x in (row.get('number',''),alarm_text(row) or '[no text]') if x)

def search_text(data,row):
    addresses=[row['address']]+row.get('upstream_copy_sources',[])
    parts=[data.get('absolute',{}).get(row['address'],''),plc_name(data,row['address']).partition(': ')[2].partition('  ')[0],row['number'],re.sub(r'[\[\]]','',row['number']),row['address'],row['message'],*row.get('translations',{}).values(),row.get('twin',''),*dict.fromkeys(p['program'] for p in row.get('nc',()))]
    for a in addresses:
        symbol,comment=symbol_parts(data['symbols'].get(a,''))
        parts.extend((symbol,comment,system_label(a) if a in SYSTEM_BITS else ''))
        m=re.fullmatch(r'ALM(\d+)',symbol,re.I)
        if m: parts.append('A'+m.group(1))
    return ' '.join(parts).casefold()

def row_matches(data,row,query):
    q=query.strip().casefold()
    m=re.fullmatch(r'a0*(\d+)',q)
    if m:
        # A0295 notation is an ALM symbol alias, not a byte address.
        return any(re.match(r'ALM0*'+str(int(m.group(1)))+r'\b',data['symbols'].get(a,''),re.I)
                   for a in [row['address']]+row.get('upstream_copy_sources',[]))
    return q in search_text(data,row)

def exact_match(data,row,query):
    q=query.strip().casefold()
    return bool(q) and (q in (row['number'].casefold(),row['address'].casefold()) or bool(re.fullmatch(r'a0*\d+',q)) and row_matches(data,row,q))

def signal_info(data,a):
    """For a signal that no exported network makes: what it is and where it comes from."""
    sym,desc=symbol_parts(data['symbols'].get(a,''));field=data.get('schematic',{}).get(a)
    out=[' '.join(x for x in ('' if a.startswith('VL') else a,'' if plc_name(data,a) else sym) if x)]+([desc] if desc else [])+([plc_name(data,a)] if plc_name(data,a) else [])+['']
    given=next((r['given'] for r in data['refs'] if r['address']==a and r.get('given')),None)
    blocks=[r['instruction'] for r in data['refs'] if r['address']==a and r['kind']=='write' and r['instruction'].startswith('FB OUTPUT')]
    if a in SYSTEM_BITS:out.append(system_label(a)+': made by the PMC itself, not a field fault.')
    elif field:
        out+=['FIELD SIGNAL (electrical drawing)',describe_field(field)]
        if field.get('pdf_page'):out.append("Click 'Open drawing' to see this page.")
        if field.get('reserve'):out.append('RESERVE in the drawing: no physical device on this channel.')
    elif given:out+=['Result of a protected block: its logic is not available. The program gives these signals to it:']+[f'  {n} = {c}' for n,c in given]
    elif blocks:out+=['Made inside a function block; its logic is not in the exported program:']+blocks[:4]
    elif data.get('origin')=='Siemens':out.append(siemens_origin(a,data.get('tool')=='TIA Portal',not data.get('no_nc')))
    elif a.startswith('F'):out.append('Signal from the CNC (NC to PMC): check the CNC side.')
    elif a.startswith('X'):out.append('Input signal; this channel was not found in the drawing.')
    else:out.append('No instruction in this program turns this signal on (HMI, CNC, or a byte/word instruction).')
    ctrl=manuals_db.controller_for(data.get('machine',''),data.get('kind',''),data)
    sig_ref=manuals_db.lookup_signal(ctrl,a,path=manuals_db.db_path_for(data)) if ctrl else None
    if sig_ref:
        out+=['','MANUFACTURER MANUAL (interface signal)','  '+manuals_db.format_signal_line(sig_ref),"  Click 'Open manual' to see this page."]
    return '\n'.join(out)

def siemens_origin(a,tia=False,nc=True):
    if re.fullmatch(r'\w*[BWD]\d+|DB\d+\.DB[BWD]\d+',a):return 'A number (byte, word or double word), not a single signal.'
    if '#' in a:return 'Local signal of the block '+a.split('#')[0]+'; it is made by an instruction that is not decoded, or given by the call.'
    if a[0]=='I':return 'Input signal; this channel was not found in the drawing (panel, network station or safety signal).'
    m=re.match(r'DB(\d+)\.',a)
    if tia:return 'No instruction found in this program turns this signal on (HMI, drive, another station, a protected block or an indirect address).'
    if m and nc and int(m[1]) in range(10,62):return 'Signal between NC and PLC (SINUMERIK interface): no instruction of this program turns it on, check the NC side.'
    return 'No instruction found in this program turns this signal on (HMI, '+('NC, ' if nc else '')+'another station, a protected block or an indirect address).'

_last=(None,0,None)
def refs_by_address(refs):
    """{address: references}; kept for the next alarm of the same machine."""
    global _last
    if _last[0] is not refs or _last[1]!=len(refs):
        idx=defaultdict(list)
        for r in refs:idx[r['address']].append(r)
        _last=(refs,len(refs),idx)
    return _last[2]

def concise(data,row,matching_transfers,transfers):
    if row.get('manual_alarm'):
        return manuals_db.format_manual_alarm_summary(row['manual_alarm'],data.get('machine',''))
    addr=row['address'];siemens=data.get('origin')=='Siemens'
    ctrl=manuals_db.controller_for(data.get('machine',''),data.get('kind',''),data)
    mdb=manuals_db.db_path_for(data)
    manual_entries=manuals_db.lookup_alarm(ctrl,row.get('number',''),path=mdb) if ctrl and row.get('number') else []
    if not addr:
        return 'NO CONFIRMED PMC ADDRESS\n'+row['message']+'\nCheck HMI history configuration.'
    if row.get('nc'):
        out=[alarm_name(row),'',f"Machine: {data['machine']}    NC alarm: {row['number']}"]
        if row.get('translations'):out.append('HMI text: '+' | '.join(f'{k}: {v}' for k,v in row['translations'].items()))
        notes=data.get('alarm_notes',{}).get(row['number'])
        if notes:out+=['','TECHNICIAN NOTES']+notes
        if manual_entries:out+=['']+manuals_db.format_alarm_lines(manual_entries)
        return '\n'.join(out+['']+nc_alarms.summary_lines(row,data['symbols'])+['','OFFLINE: static code evidence only. No live values. The NC programs are the copy of the backup; the machine can have a newer one.'])
    if addr in SYSTEM_BITS and not row.get('picture_row'):
        sym,desc=symbol_parts(data['symbols'].get(addr,''))
        if is_project_constant(addr):
            return f'{addr} | {system_label(addr,sym)}\n\nConstant bit as documented in its symbol comment (project convention, e.g. MAG Softbus).\nNot a physical input.\nOFFLINE: no live values.'
        return f'{addr} | {system_label(addr,sym)}\n\nFANUC PMC system relay (B-63945EN/02 §7.2.5).\nDefined by the PMC system, not a physical input.\nOFFLINE: documented behavior, no live values.'
    idx=refs_by_address(data['refs'])
    ranges=list(transfers(data))
    source_addrs=[addr]
    copies=list(matching_transfers(data,addr,ranges=ranges))
    for _,src in copies:
        if src not in source_addrs:source_addrs.append(src)
    primary=source_addrs[-1] if len(source_addrs)==2 else addr
    symbol,comment=symbol_parts(data['symbols'].get(primary,''))
    alias=re.fullmatch(r'ALM(\d+)',symbol,re.I)
    title=('A'+alias.group(1)+' | ' if alias else '')+(comment or symbol or row['message'])
    if row.get('translations'):title=row['number']+' | '+row['message']
    elif not comment and not alias and row['number']:title=alarm_name(row)
    first=title;result=[f"Machine: {data['machine']}    Alarm bit: {addr}"]
    if plc_name(data,addr):result.append(plc_name(data,addr))
    if row.get('picture_row'):
        result.extend(['HMI text: '+row['message'],
            'WARNING: HMI-to-Ladder meaning unverified; compare the original machine screen.',
            'PMC message: '+' | '.join(row.get('native_messages',[]))])
    elif row['number']:
        result.append({'symbol comment':'HMI message number (from symbol comment): ','HMI table row':'HMI message number (from HMI table): ','alarm DB':'Alarm number: ','message DB':'Operator message number: '}.get(row.get('source_kind'),'PMC message number: ')+row['number'])
        if row.get('source_kind')=='HMI table row':result.append(f"Link: ladder symbol {symbol} = row {row['line']} of {row['file']} (the ladder has no text for this bit)")
        if row.get('translations'):result.append('HMI text: '+' | '.join(f'{k}: {v}' for k,v in row['translations'].items()))
        elif row.get('text_repaired'):result.append('Text: å/ä/ö restored automatically (lost in the ladder export); import the HMI texts (*.msgxml) for the original.')
    result.extend(row.get('facts',[]))
    if row.get('hint') and row.get('facts'):result.append('Text in [brackets]: first signals of the condition; it is not in the title of the network.')
    elif row.get('hint'):result.append('Text in [brackets]: first signals of the ladder condition, names from the drawing. The machine shows only: '+alarm_text({**row,'message':row.get('raw_message','')}))
    notes=data.get('alarm_notes',{}).get(row['number'] or addr)
    # what to do comes first; how the alarm is made comes after it
    warned=[f for f in row.get('facts',[]) if f==NO_LINK];result=[r for r in result if r not in warned]
    manual_block=(manuals_db.format_alarm_lines(manual_entries)+['']) if manual_entries else []
    result=[first,'']+(['TECHNICIAN NOTES']+notes+[''] if notes else [])+(warned+[''] if warned else [])+check_lines(data,row,matching_transfers,ranges,refs=idx)+sensor_pictures.summary_lines(data,row,matching_transfers,ranges,idx)+manual_block+['ALARM DETAILS']+result+['','ACTIVATION — LADDER LOCATION']
    writers=[]
    for a in source_addrs:
        writers.extend(r for r in idx[a] if r['kind']=='write' and not r['instruction'].startswith('RST'))
    for t,src in copies:
        f=t['function'];result.append(f"Copy: {src} → {addr} | {f['net'] or '?'} | {f['file']}:{f['line']} | {f['name']}")
    if not writers:
        result.append('No direct activation writer recognized; inspect full references.')
        evidence=[r for a in source_addrs for r in idx[a] if r['kind'] in ('read','unknown','write')]
        if evidence:
            result.append('INDIVIDUAL REFERENCES (not proof of activation)')
            for r in evidence[:8]:
                result.append(f"  {r['kind'].upper()} | {r.get('block') or 'Block not identified'} | {r['net'] or '?'} | {r['file']}:{r['line']} | {r['instruction']}")
            if len(evidence)>8:result.append('More references in Full trace.')
    if len(writers)>1 or len(copies)>1:result.append('Multiple candidate writers/transfers; scan order not resolved.')
    for w in writers[:8]:
        result.extend(['Subprogram: '+(w.get('block') or 'Not identified (main/unknown; reimport older projects)'),f"{w['net'] or 'Network not exported'}  |  {w['file']}:{w['line']}  |  {w['instruction']}",''])
        expr=w['condition'];timer=re.fullmatch(r'TMRB\(timer=(\d+), preset=(\d+) ms, enable=(.*)\)',expr)
        if timer:
            result.append(f"Timer {timer[1]}: {timer[2]} ms ({int(timer[2])/1000:g} s)")
            expr=timer[3]
        result.append(('PARTIAL — ' if w['partial'] else '')+'Activation condition: '+expr)
        simple=not w['partial'] and bool(re.fullmatch(r'[A-Z0-9.()\s]+',expr)) and ' OR ' not in expr and 'UNKNOWN' not in expr and not re.search(r'NOT\s*\(',expr)
        pairs=[(a,'0' if n else '1') for n,a in re.findall(r'(?:(NOT)\s+)?(?<![\w.#])('+ADDRESS+r')(?!\w)',expr)]
        atoms=dict(pairs)
        simple=simple and len(set(pairs))==len(atoms)
        blocked=writer_blocked(w)
        if blocked:result.append('DISABLED BY LOGIC — this local activation is blocked by documented system constants; not a live alarm state.')
        if simple and timer and not blocked:
            result.append(f'Alarm request when the listed conditions persist for {int(timer[2])/1000:g} s.')
        result.append('CONDITIONS (reference only; local activation blocked)' if blocked else 'SIGNALS TO CHECK (alarm conditions, not normal/live values)' if simple else 'SIGNALS TO CHECK (evaluate complete expression)')
        for a in w['dependencies'][:16]:
            sym,desc=symbol_parts(data['symbols'].get(a,''))
            if sym.partition('.')[2]==a.partition('.')[2]:sym=sym.partition('.')[0]      # TIA: the address is the name; only the name of the data block is new
            if a in SYSTEM_BITS:
                result.append(f'  {a:<10} {system_label(a,sym)} — '+('the program always gives it this value' if siemens else 'constant by its symbol comment' if is_project_constant(a) else 'FANUC system relay')+', not a field fault (not live).')
                continue
            state='alarm when '+atoms[a] if simple and a in atoms and not blocked else ''
            result.append(f"  {a:<10} "+' | '.join(x for x in (state,sym+(' — '+desc if desc else '')) if x))
            mine=(data.get('user_comments') or {}).get(sym if a.startswith('VL') and sym else a)
            if mine:result.append('    ✎ '+mine)
            upstream=[r for r in idx[a] if r['kind']=='write' and not r['instruction'].startswith('RST')]
            field=data.get('schematic',{}).get(a)
            if upstream and '#' in a and upstream[0]['instruction'].startswith('FB OUTPUT'):
                result.append(f"    Made inside {upstream[0]['instruction'].split()[2]} (protected block, its logic is not available). Signals given to it: "+', '.join(f'{n} = {c}' for n,c in upstream[0].get('given',[])))
            elif upstream:
                result.append('    Writer: '+', '.join(f"{r.get('block') or 'Block not identified'} / {r['net'] or '?'} ({r['file']}:{r['line']})" for r in upstream[:3]))
            if field:
                result.append('    FIELD: '+describe_field(field))
                if field.get('reserve'):
                    result.append('    RESERVE in drawing: no physical device on this channel; this condition may never occur.')
            elif not upstream:
                result.append('    No direct writer recognized; field/indirect source not established.')
            if ctrl:
                sig_ref=manuals_db.lookup_signal(ctrl,a,path=mdb)
                if sig_ref:
                    result.append('    MANUAL SIGNAL: '+manuals_db.format_signal_line(sig_ref))
        if len(w['dependencies'])>16:result.append('  More conditions in Full trace.')
        result.append('')
    if len(writers)>8:result.append('More activation writers in Full trace.')
    if not row.get('picture_row'):
        dest=list(matching_transfers(data,addr,'source',ranges))
        if dest:
            result.append('HMI / COPY DESTINATIONS (address only)')
            for t,a in dest[:4]:
                f=t['function'];result.append(f"  {a} | {f['net']} | {f['file']}:{f['line']}")
                for h in data.get('hmi_alarms',[]):
                    if h['address']==a:
                        result.append(f"    HMI text: {h['message']} (unverified meaning)")
    if data.get('schematic_source'):
        tags=re.findall(r'-([0-9]*[A-Z]{1,4}[0-9][\w.]*)',row.get('message',''))
        found=[];tags={x.upper() for x in tags}
        for e in list(data.get('schematic',{}).values())+data.get('schematic_unmapped',[]):
            if short_device(e) in tags:found.append(e)
        if found:
            result.append('DEVICE NAMED IN THE ALARM TEXT (drawing)')
            for e in found[:4]:
                result.append(f"  {e['device']}  {e.get('drawing_address','')}  {e.get('text','')} | sheet {e.get('sheet','-')} (PDF page {e.get('pdf_page','-')})")
            if len(found)>4:result.append(f'  ... {len(found)-4} more channels with the same device tag')
        result.append('Drawing: '+data['schematic_source']['name']+' — confirm it matches this machine revision.')
    result.extend(['','OFFLINE: static code evidence only. No live values; verify in '+(data.get('tool','SIMATIC Manager')+'.' if siemens else 'LADDER-III.'),'Full trace contains additional interlocks, resets and unresolved instructions.'])
    return '\n'.join(result)
