"""Read-only rung schematic for a deliberately bounded FANUC subset."""
import re, textwrap
from collections import defaultdict
from summary_view import symbol_parts, alarm_name, plc_name
from system_bits import system_label, SYSTEM_BITS, ADDRESS
from signal_comments import Comments
from nc_alarms import signal_text

# Functional instructions drawn as a box (FANUC names, or as exported)
SUB_BOX={'200':'EQB  (equal)','NEB':'NEB  (not equal)','EQB':'EQB  (equal)'}
CELL_W,CELL_H=184,164      # one contact: address and symbol above the wire, comment below
COMMENT_CHARS,COMMENT_LINES=27,4
NOT_SIGNAL=re.compile(r"[-+]?[\d.]+(?:e[-+]?\d+)?|(?:\d+(?:H|MS|M|S))+|(?:S5T|T|L|W|DW|B|C|P|D|2)#.*|'.*|.*[ ?].*|[-+]?inf|nan",re.S)      # constants and unknown operands of a box

def addresses_of(expr):
    if expr is None or expr[0] in ('timer','const'):return []
    if expr[0]=='func':return [p for p in expr[2] if not NOT_SIGNAL.fullmatch(p)]
    return [expr[1]] if expr[0]=='contact' else [a for x in expr[1] for a in addresses_of(x)]

def wrap_comment(text):
    lines=textwrap.wrap(text,COMMENT_CHARS)
    if len(lines)>COMMENT_LINES:lines=lines[:COMMENT_LINES];lines[-1]=lines[-1][:COMMENT_CHARS-1]+'…'
    return '\n'.join(lines)

def parse_rung(record):
    """Parse exact local instructions; reject unknown topology or side effects.
    Output branches with PUSH/POP (one level) are drawn as one common condition plus a
    series condition per output branch."""
    commands=record['commands']; expr=None; stack=[]; coils=[]; timer=None
    base=None; extra=None; pushed=False; branched=False
    i=0
    def combine(kind,a,b):
        if a is None or b is None:raise ValueError('incomplete contact logic')
        children=[]
        for v in (a,b):
            children.extend(v[1] if v[0]==kind else [v])
        return (kind,children)
    def address(arg):
        m=re.fullmatch(r'([A-Z]{1,2})(\d+)\.([0-7])',arg)
        if not m:raise ValueError('unsupported address')
        return m[1]+str(int(m[2]))+'.'+m[3]
    while i<len(commands):
        command=commands[i];i+=1
        tokens=command['text'].upper().split()
        op=tokens[0];arg=tokens[1] if len(tokens)==2 else ''
        if op in {'SUB'} and arg in {'69','72'}:continue   # label / end of subprogram: no logic
        if op=='SUB' and arg=='71':   # start of the next subprogram (and its P number): no logic
            if i<len(commands) and re.fullmatch(r'P\d+',commands[i]['text'].strip(),re.I):i+=1
            continue
        if branched and op in {'AND','AND.NOT'}:
            if timer:raise ValueError('timer inside output branch')
            extra=('contact',address(arg),'.NOT' in op) if extra is None else combine('series',extra,('contact',address(arg),'.NOT' in op))
            continue
        if op=='PUSH' and len(tokens)==1:
            if pushed or expr is None or stack:raise ValueError('unsupported nested branch')
            branched=True;pushed=True;extra=None;continue
        if op=='POP' and len(tokens)==1:
            if not pushed:raise ValueError('POP without PUSH')
            pushed=False;extra=None;continue
        if branched and op not in {'SET','RST','WRT','WRT.NOT'}:raise ValueError('unsupported instruction inside output branch: '+command['text'])
        if op in {'RD','RD.NOT','RD.STK','RD.STK.NOT','RD.NOT.STK','AND','AND.NOT','OR','OR.NOT'}:
            if coils or timer:raise ValueError('contacts after output/timer')
            a=('contact',address(arg),'.NOT' in op)
            if op.startswith('RD'):
                if '.STK' in op:
                    if expr is None:raise ValueError('empty stack input')
                    stack.append(expr)
                elif expr is not None:raise ValueError('multiple independent rungs in network')
                expr=a
            else:expr=combine('series' if op.startswith('AND') else 'parallel',expr,a)
        elif op in {'AND.STK','OR.STK'} and len(tokens)==1:
            if not stack or coils or timer:raise ValueError('unsupported stack arrangement')
            expr=combine('series' if op=='AND.STK' else 'parallel',stack.pop(),expr)
        elif op=='SUB' and arg=='24':
            if timer or coils or stack or not expr or i+1>=len(commands):
                raise ValueError('unsupported timer arrangement')
            params=[commands[i+j]['text'] for j in range(2)];i+=2
            if not all(re.fullmatch(r'\d+',v) for v in params):raise ValueError('unsupported timer parameters')
            timer=('timer',params[0],params[1])
        elif op=='SUB' and arg in SUB_BOX:
            if timer or coils or stack or not expr:raise ValueError('unsupported comparison arrangement')
            params=[]
            while i<len(commands) and re.fullmatch(r'[-+]?\d+|[A-Z]{1,2}\d+(\.[0-7])?',commands[i]['text'].strip(),re.I):params.append(commands[i]['text'].strip().upper());i+=1
            if len(params)!=2:raise ValueError('unsupported comparison parameters')
            timer=('func',SUB_BOX[arg],params)
        elif op in {'SET','RST','WRT','WRT.NOT'}:
            if not expr or stack:raise ValueError('unresolved output condition')
            coils.append({'address':address(arg),'op':op,'line':command['line'],'extra':extra})
        else:raise ValueError('unsupported instruction: '+command['text'])
    if expr is None or not coils or stack or pushed:raise ValueError('no complete graphic rung')
    if timer:expr=combine('series',expr,timer)
    return {'expr':expr,'coils':coils}

def parse_condition(text):
    """Exported condition string -> drawing expression. Only exact syntax; no guessing."""
    tokens=re.findall(r'TMRB|timer|preset|enable|ms|AND|OR|NOT|'+ADDRESS+r'|\d+|[(),=]',text)
    if ''.join(tokens)!=re.sub(r'\s+','',text):raise ValueError('condition not drawable: '+text[:60])
    i=0
    def take(t=None):
        nonlocal i
        if i>=len(tokens) or (t and tokens[i]!=t):raise ValueError('condition not drawable')
        v=tokens[i];i+=1;return v
    def peek():return tokens[i] if i<len(tokens) else None
    def atom():
        t=take()
        if t=='NOT':
            v=atom()
            if v[0]!='contact':raise ValueError('negated group')
            return ('contact',v[1],not v[2])
        if t=='(':v=expr();take(')');return v
        if t=='TMRB':
            take('(');take('timer');take('=');n=take();take(',');take('preset');take('=');ms=take();take('ms');take(',');take('enable');take('=')
            en=expr();take(')');return ('series',[en,('timer',n,ms)])
        if re.fullmatch(ADDRESS,t):return ('contact',t,False)
        raise ValueError('condition not drawable')
    def flat(kind,items):
        out=[]
        for x in items:out.extend(x[1] if x[0]==kind else [x])
        return out[0] if len(out)==1 else (kind,out)
    def and_():
        v=[atom()]
        while peek()=='AND':take();v.append(atom())
        return flat('series',v)
    def expr():
        v=[and_()]
        while peek()=='OR':take();v.append(and_())
        return flat('parallel',v)
    e=expr()
    if i!=len(tokens):raise ValueError('condition not drawable')
    return e

class LadderIndex:
    """Shared lookups for drawing many signals of one project (candidates builds them for each call otherwise)."""
    def __init__(self,data,matching_transfers,transfers):
        self.ranges=list(transfers(data));self.refs=defaultdict(list);self.records=defaultdict(list)
        for r in data['refs']:self.refs[r['address']].append(r)
        for rec in data.get('network_records',[]):self.records[(rec['file'],rec['net'])].append(rec)
        self.comments=Comments(data,lambda a:[s for _,s in matching_transfers(data,a,ranges=self.ranges)])

def protected_note(refs):
    """Siemens: the signal is a result of a protected block; the caller only shows what goes into the block."""
    block=next((r['instruction'].split()[2] for r in refs if r.get('given')),'')
    return f'Result of {block}: protected block, its logic is not available. Below: the signals the program gives to it.' if block else ''

def candidates(data,row,matching_transfers,transfers,index=None):
    addr=row['address']
    if not addr:return []
    if row.get('nc'):      # raised by the NC: the PLC signals that it uses
        index=index or LadderIndex(data,matching_transfers,transfers);out=[]
        for name,a in (row.get('nc_plc') or {}).items():
            for i in candidates(data,{'address':a},matching_transfers,transfers,index):
                if len(out)<30:out.append({**i,'where':f'PLC signal used by this NC alarm: {a} {signal_text(name,a,data["symbols"])}'})
        return out
    addresses={addr}
    index=index or LadderIndex(data,matching_transfers,transfers);records=index.records
    addresses.update(src for _,src in matching_transfers(data,addr,ranges=index.ranges))
    writers=[r for a in addresses for r in index.refs.get(a,[]) if r['kind']=='write' and not r['instruction'].startswith('RST')]
    if len(addresses)>1:writers.sort(key=lambda r:(r['file'],r['line']))
    note=protected_note(writers)
    if note:writers=[r for w in writers for a in (w['dependencies'] if w.get('given') else [w['address']]) for r in index.refs.get(a,[]) if r['kind']=='write' and (r is w or a!=w['address'])]
    result=[];seen=set();told=note
    for w in writers:
        same=[r for r in records.get((w['file'],w['net']),[]) if any(c['line']==w['line'] and c.get('address',w['address'])==w['address'] for c in r['commands'])]
        rec=next((r for r in same if r.get('graph') and any(c['address']==w['address'] for c in r['graph']['coils'])),same[0] if same else None)      # one call gives several signals on the same line
        if not rec:continue
        key=(rec['file'],rec['start_line'],rec['graph']['coils'][0]['address'] if rec.get('graph') else rec['commands'][0].get('address',''))
        if key in seen:continue
        seen.add(key)
        if rec.get('graph'):result.append({'record':rec,'graph':rec['graph'],'highlight':addresses})      # Siemens: drawn from the decoded program
        if rec.get('graph') and len(result)>=30:break
        if rec.get('graph'):continue
        target={r['line'] for r in writers if r['file']==rec['file'] and r['net']==rec['net']}
        try:
            graph=parse_rung(rec)
            if not any(x[0]=='func' for x in (graph['expr'][1] if graph['expr'][0]=='series' else [])) and any(r['partial'] for r in writers if r['file']==rec['file'] and r['line'] in target):raise ValueError('partial local expression')
            result.append({'record':rec,'graph':graph,'highlight':addresses})
        except ValueError as e:
            # Complex branch structure: draw only the selected output with its full exported condition.
            own=[r for r in writers if r['file']==rec['file'] and r['line'] in target and not r['partial']]
            drawn=False
            for w in own[:1]:
                try:
                    g={'expr':parse_condition(w['condition']),'coils':[{'address':w['address'],'op':w['instruction'].split()[0],'line':w['line'],'extra':None}]}
                    result.append({'record':rec,'graph':g,'highlight':addresses,'simplified':str(e)});drawn=True
                except ValueError:pass
            if not drawn:result.append({'record':rec,'error':str(e),'highlight':addresses})
        if len(result)>=30:break
    comments=index.comments
    if row.get('message') is not None:title=alarm_name(row)
    else:      # a relay opened from the alarm
        s=symbol_parts(data['symbols'].get(addr,''))[0];note=comments.get(addr)
        if plc_name(data,addr):s=''      # TIA: the address already is the name
        title=' '.join(x for x in ('' if addr.startswith('VL') else addr,s) if x)+(' | '+note if note else '')
    for item in result:
        item['title']=title;item['where']=told or plc_name(data,addr)
        if 'graph' not in item:continue
        g=item['graph'];used=addresses_of(g['expr'])+[a for c in g['coils'] for a in [c['address']]+addresses_of(c.get('extra'))]
        item['absolute']={a:x for a in used if (x:=data.get('absolute',{}).get(a))}
        item['comments']={a:comments.get(a) for a in dict.fromkeys(used)}
    return result

COMPARE=('==','<>','>=','<=','>','<')
BOX_CHARS=30
def box_lines(expr,symbols):
    """[(text, bold)] inside a Siemens box: 'value / >= / value', or the function and its operands. Long names are cut at '.', '_' or a capital."""
    def cut(s):
        out=[]
        while len(s)>BOX_CHARS:
            k=next((max(e) for p in (r'\.',r'[_ ]',r'[a-z0-9](?=[A-Z])') if (e:=[m.end() for m in re.finditer(p,s[:BOX_CHARS])if m.end()>BOX_CHARS//2])),BOX_CHARS);out.append(s[:k]);s=s[k:]
        return out+[s]
    def operand(p):
        name=symbol_parts(symbols.get(p,''))[0]
        if re.match(r'DB\d',p):name=name.partition('.')[2] or name
        return [(x,False) for v in ([name,p] if name else [p.partition('#')[2] or p] if '#' in p and re.match(r'(?:OB|S?FB|S?FC)\d',p) else [p]) for x in cut(v)]
    op,params=expr[1],expr[2]
    if op.replace('NOT ','') in COMPARE and len(params)==2:return operand(params[0])+[(op,True)]+operand(params[1])
    return [(x,True) for x in cut(op)]+[x for p in params for x in operand(p)]

HEAD_CHARS=27
TIA_NAME=re.compile(r'DB\d+\.(?!DB[XBWD]\d)')
def short_name(a,size=22):
    """'DB1200.Movements[83].Diagnostic.Movements_Status[1].Stuck' -> ('DB1200.Movements[83].\nDiagnostic.\nMovements_Status[1]', 'Stuck'): the end says what the signal is.
    The rest stands above it on up to three lines, broken at the dots."""
    names=a.split('.');k=len(names)-1
    while k>1 and len('.'.join(names[k-1:]))<=size:k-=1
    head='.'.join(names[:k]);tail='.'.join(names[k:])
    rows=['']
    for n in re.findall(r'[^.]+\.?',head):
        if rows[-1] and len(rows[-1]+n)>HEAD_CHARS:rows.append('')
        rows[-1]+=n
    if len(rows)>3:rows=[rows[0],'…',rows[-1]]
    return '\n'.join(x if len(x)<=HEAD_CHARS else x[:HEAD_CHARS-1]+'…' for x in rows),tail if len(tail)<=size else tail[:size-1]+'…'

def cell_height(a):
    """A signal with a long name needs more room above its wire."""
    return max(CELL_H,114+40*(short_name(a)[0].count('\n')+1)) if TIA_NAME.match(a) else CELL_H

def dimensions(expr,symbols={}):
    t=expr[0]
    if t=='contact':return (CELL_W,cell_height(expr[1]))
    if t=='func' and expr[1] not in SUB_BOX.values():
        return (CELL_W+56,max(CELL_H,16*len(box_lines(expr,symbols))+14+150))      # comment (4 lines) below the box, the wire in the middle
    if t in ('timer','func','const'):return (CELL_W,CELL_H)
    sizes=[dimensions(x,symbols) for x in expr[1]]
    if t=='series':return sum(w for w,h in sizes),max(h for w,h in sizes)
    return max(w for w,h in sizes)+44,sum(h for w,h in sizes)

def draw_ladder(canvas,items,symbols):
    """Tk Canvas; actual wire topology, no indication of live state."""
    canvas.delete('all')
    canvas.xview_moveto(0);canvas.yview_moveto(0)
    ink='#20252b';accent='#a12429';muted='#536170'
    def line(*coords,color=ink,width=2):
        canvas.create_line(*coords,fill=color,width=width)
    def text(x,y,msg,**kw):
        return canvas.create_text(x,y,text=msg,fill=kw.pop('fill',ink),font=kw.pop('font',('Segoe UI',10)),**kw)
    def below_text(item,default):
        """First free place under a text: its real height depends on the screen."""
        box=canvas.bbox(item) if hasattr(canvas,'bbox') else None
        try:return max(default,int(box[3])+1)
        except (TypeError,IndexError):return default
    comments={};absolute={};boxes=canvas.signal_boxes=[]      # (x0,y0,x1,y1,address) of every signal, for clicks
    def label(a,cx,mid,up,col=ink):
        """Address (and symbol) above the wire, comment below."""
        boxes.append((cx-CELL_W/2,mid-CELL_H/2,cx+CELL_W/2,mid+CELL_H/2,a))
        s,c=symbol_parts(symbols.get(a,''))
        if re.match(r'DB\d',a):s=s.partition('.')[2] or s      # the address already names the data block
        if a in SYSTEM_BITS:s=SYSTEM_BITS[a][0]+(' | '+s if s else '')
        if a.startswith('VL') or '#' in a:   # local symbol: virtual address, show the name instead
            text(cx,mid-up,(s if not TIA_NAME.match(s) else '') or a.partition('#')[2] or a,fill=col,font=('Consolas',10,'bold'),width=CELL_W-6);below='(local in '+a.split('#')[0]+')' if '#' in a else '(local)'
        elif TIA_NAME.match(a):
            head,tail=short_name(a);head=absolute.get(a,head);text(cx,mid-up,tail,fill=col,font=('Consolas',10,'bold'));text(cx,mid-up-9,head,fill=muted,font=('Segoe UI',9),anchor='s',justify='center');below=''
        else:
            text(cx,mid-up,a,fill=col,font=('Consolas',11,'bold'));below=''
            if s:text(cx,mid-up-17,s if len(s)<=26 else s[:25]+'…',fill=muted,font=('Segoe UI',9))
        note=wrap_comment(comments.get(a,'')) or below
        if note:text(cx,mid+22,note,fill='#1f4e79',font=('Segoe UI',9),anchor='n',justify='center')
    def render(expr,x,y):
        w,h=dimensions(expr,symbols);typ=expr[0];mid=y+h/2
        if typ=='contact':
            a=expr[1];cx=x+w/2
            line(x,mid,cx-13,mid);line(cx+13,mid,x+w,mid)
            line(cx-13,mid-15,cx-13,mid+15);line(cx+13,mid-15,cx+13,mid+15)
            if expr[2]:line(cx-19,mid+17,cx+19,mid-17)
            label(a,cx,mid,28)
        elif typ=='const':      # Siemens: no condition (or never)
            cx=x+w/2
            line(x,mid,x+w if expr[1] else cx-18,mid)
            if not expr[1]:line(cx+18,mid,x+w,mid)
            text(cx,mid-14,'ALWAYS' if expr[1] else 'NEVER',font=('Segoe UI',10,'bold'))
        elif typ=='timer':
            cx=x+w/2
            line(x,mid,cx-59,mid);line(cx+59,mid,x+w,mid)
            canvas.create_rectangle(cx-59,mid-26,cx+59,mid+26,outline=ink,width=2,fill='#f2f5f7')
            text(cx,mid-10,'TMRB '+expr[1]);text(cx,mid+11,expr[2]+' ms')
        elif typ=='func' and expr[1] not in SUB_BOX.values():
            cx=x+w/2;rows=box_lines(expr,symbols);half=(16*len(rows)+14)/2
            line(x,mid,cx-108,mid);line(cx+108,mid,x+w,mid)
            canvas.create_rectangle(cx-108,mid-half,cx+108,mid+half,outline=ink,width=2,fill='#f2f5f7')
            for k,(s,bold) in enumerate(rows):text(cx,mid-half+15+16*k,s,font=('Segoe UI',10,'bold') if bold else ('Segoe UI',9))
            note='\n'.join(x for x in ('  '.join(dict.fromkeys(absolute[p] for p in expr[2] if p in absolute)),wrap_comment(' / '.join(comments.get(p,'') for p in expr[2] if comments.get(p)))) if x)      # TIA: place in the PLC of the compared values
            if note:text(cx,mid+half+4,note,fill='#1f4e79',font=('Segoe UI',9),anchor='n',justify='center')
        elif typ=='func':
            cx=x+w/2
            line(x,mid,cx-80,mid);line(cx+80,mid,x+w,mid)
            canvas.create_rectangle(cx-80,mid-30,cx+80,mid+30,outline=ink,width=2,fill='#f2f5f7')
            text(cx,mid-15,expr[1],font=('Segoe UI',10,'bold'))
            text(cx,mid+10,'\n'.join((symbol_parts(symbols.get(p,''))[0]+' ' if symbols.get(p) else '')[:16]+p for p in expr[2]),font=('Segoe UI',9),justify='center',width=170)
            note=wrap_comment(' / '.join(comments.get(p,'') for p in expr[2] if comments.get(p)))
            if note:text(cx,mid+34,note,fill='#1f4e79',font=('Segoe UI',9),anchor='n',justify='center')
        elif typ=='series':
            xx=x
            for child in expr[1]:
                cw,ch=dimensions(child,symbols);render(child,xx,y+(h-ch)/2);xx+=cw
        elif typ=='parallel':
            start=x+22;end=x+w-22;yy=y;centers=[]
            for child in expr[1]:
                cw,ch=dimensions(child,symbols);cy=yy+ch/2;centers.append(cy)
                line(start,cy,start+(end-start-cw)/2,cy)
                render(child,start+(end-start-cw)/2,yy)
                line(start+(end-start+cw)/2,cy,end,cy);yy+=ch
            line(x,mid,start,mid);line(end,mid,x+w,mid)
            line(start,min(centers+[mid]),start,max(centers+[mid]));line(end,min(centers+[mid]),end,max(centers+[mid]))
    top=20;maxwidth=650
    if not items:text(20,20,'No diagram available. Use Technician summary / Full trace.',anchor='nw')
    for item in items:
        comments=item.get('comments',{});absolute=item.get('absolute',{});r=item['record'];title=f"{r.get('block') or 'Block not identified'}   |   {r['net']}   |   {r['file']}:{r['start_line']}"
        if r.get('via'):title+='   |   block '+r['via']
        if item.get('title'):
            rows=textwrap.wrap(item['title'],90,break_on_hyphens=False)[:3]
            top=below_text(text(28,top,'\n'.join(rows),anchor='nw',font=('Segoe UI',14,'bold')),top+5+25*len(rows))
            rows=textwrap.wrap(title,135,break_on_hyphens=False);title='\n'.join(rows)
            top=below_text(text(28,top,title,anchor='nw',fill=muted,font=('Segoe UI',10)),top+18*len(rows))+(0 if item.get('where') else 10)
            if item.get('where'):text(28,top,item['where'],anchor='nw',fill=muted,font=('Segoe UI',10));top+=28
        else:text(28,top,title,anchor='nw',font=('Segoe UI',12,'bold'));top+=34
        if 'error' in item:
            text(28,top,'Graphic unavailable: '+item['error']+'\nSee the textual diagnosis.',anchor='nw',width=600,fill=muted)
            top+=88;continue
        g=item['graph'];w,h=dimensions(g['expr'],symbols);coils=g['coils']
        groups=[]   # consecutive outputs that share the same branch condition are drawn once
        for coil in coils:
            if groups and groups[-1]['extra']==coil.get('extra'):groups[-1]['coils'].append(coil)
            else:groups.append({'extra':coil.get('extra'),'coils':[coil]})
        for gr in groups:
            eh=dimensions(gr['extra'],symbols)[1] if gr['extra'] else 0
            gr['step']=max(cell_height(c['address']) for c in gr['coils']);gr['h']=max(len(gr['coils'])*gr['step'],eh)
        xw=max([dimensions(gr['extra'],symbols)[0] for gr in groups if gr['extra']]+[0])
        height=max(h,sum(gr['h'] for gr in groups));base=top+height/2
        left=28;start=left+12;end=start+w;branch=end+28;cbar=branch+xw+(24 if xw else 0);right=cbar+180
        line(left,top+6,left,top+height-6,width=3);line(right,top+6,right,top+height-6,width=3)
        line(left,base,start,base);render(g['expr'],start,top+(height-h)/2);line(end,base,branch,base)
        y0=top+(height-sum(gr['h'] for gr in groups))/2;centers=[]
        for gr in groups:
            gy=y0+gr['h']/2;centers.append(gy)
            if gr['extra']:
                ew,eh=dimensions(gr['extra'],symbols);render(gr['extra'],branch,gy-eh/2);line(branch+ew,gy,cbar,gy)
            else:line(branch,gy,cbar,gy)
            ys=[y0+gr['h']/2-(len(gr['coils'])-1)*gr['step']/2+gr['step']*k for k in range(len(gr['coils']))]
            if len(ys)>1:line(cbar,min(ys),cbar,max(ys))
            for coil,cy in zip(gr['coils'],ys):
                cx=cbar+90;col=accent if coil['address'] in item['highlight'] else ink
                line(cbar,cy,cx-18,cy);line(cx+18,cy,right,cy)
                canvas.create_arc(cx-22,cy-21,cx+22,cy+21,start=120,extent=120,style='arc',outline=col,width=2)
                canvas.create_arc(cx-22,cy-21,cx+22,cy+21,start=-60,extent=120,style='arc',outline=col,width=2)
                mark={'SET':'S','RST':'R','WRT':'','WRT.NOT':'/','COPY':'='}[coil['op']]
                text(cx,cy,mark,fill=col,font=('Segoe UI',12,'bold'))
                label(coil['address'],cx,cy,31,col)
            y0+=gr['h']
        line(branch,min(centers+[base]),branch,max(centers+[base]))
        note='Red = selected alarm output; no live signal states.'+('  "=" output: copied together with its byte or word.' if any(c['op']=='COPY' for c in coils) else '')
        shown=''.join(comments.values())
        if '= ' in shown:note+='  "= ..." = calculated from the ladder (signal has no comment of its own).'
        if '(≈ ' in shown:note+='  "≈ SVnnnnn" = comment of the same symbol and address on another machine.'
        if item.get('simplified'):note='SIMPLIFIED: this rung has nested branches; only the selected output is drawn, with its complete condition. Other outputs of the rung are omitted. '+note
        text(left,top+height+24,note,anchor='nw',fill=muted,width=max(600,right-left))
        maxwidth=max(maxwidth,right+30);top+=height+81
    canvas.configure(scrollregion=(0,0,maxwidth,max(top,250)))
