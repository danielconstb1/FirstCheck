"""Conservative, static individual alarm-use evidence (not a live/proven unused flag).
Bulk export reads and recognizable shared zero-initialization patterns are not
individual alarm activations. Other possible indirect writes keep an alarm visible.
"""
import re
from collections import defaultdict

ALWAYS_OFF=('R9091.0','Z91.0')      # Z = the same system area in the extended 31i-B PMC
ALWAYS_ON=('R9091.1','Z91.1')

def byte_address(s):
    m=re.fullmatch(r'([A-Z]{1,2})(\d+)(?:\.[0-7])?',s.upper())
    return (m[1],int(m[2])) if m else None

def xm_direction(f,records):
    # B-63983EN/01 §4.5.7, exact basic mnemonic controls RW/RST/ACT.
    rec=records.get((f['file'],f['net'],f['line']))
    if not rec:return None
    cmds=[c['text'].upper().split() for c in rec['commands'] if c['line']<f['line']]
    if len(cmds)!=3 or [p[0] for p in cmds]!=['RD','RD.STK','RD.STK'] or any(len(p)!=2 for p in cmds):return None
    if cmds[0][1] in ALWAYS_OFF:return 'read'
    if cmds[0][1] in ALWAYS_ON:return 'write'
    return None

class AlarmUsage:
    def __init__(self,data,refs,ranges,copy_reads):
        self.complete=bool(data.get('network_records'))
        self.native={a['address'] for a in data.get('alarms',[]) if re.fullmatch(r'A\d+\.[0-7]',a['address'])}
        self.refs=refs; self.ranges=ranges; self.copy_reads=set(copy_reads)
        self.shared_clear=set();self.indirect=[];self.clear_evidence=[]
        self.records={}
        functions=data.get('functions',[])
        for r in data.get('network_records',[]):
            for c in r['commands']:
                if c['text'].upper().split()[:2]==['SUB','35']:
                    self.records[r['file'],r['net'],c['line']]=r
        # Exact NUMEB literal zero initialization and known read-only use of that byte.
        initializers=defaultdict(list); allowed_reads=set(self.copy_reads)
        for f in functions:
            p=[v['value'].upper() for v in f['params']]
            if f['code']=='40' and len(p)==3 and p[0] in ('1','2','4') and p[1]=='0' and not f.get('input_partial',True) and f.get('condition') in ALWAYS_ON:
                base=byte_address(p[2])
                if base and '.' not in p[2]:
                    for off in range(int(p[0])):
                        initializers[base[0]+str(base[1]+off)].append(f)
            if f['code']=='32':
                # COMPB compares operands, not a writer.
                allowed_reads.update((f['file'],v['line']) for v in f['params'])
            if f['code']=='35' and len(p)==5:
                direction=xm_direction(f,self.records)
                if direction=='write':allowed_reads.add((f['file'],f['params'][3]['line']))
                elif direction=='read':allowed_reads.add((f['file'],f['params'][2]['line']))
        def zero_source(src,f):
            inits=[z for z in initializers[src] if z['file']==f['file'] and z['line']<f['line']]
            if not inits:return None
            known={(z['file'],z['params'][2]['line']) for z in inits}|allowed_reads
            source_refs=refs.get(src,[])+[r for b in range(8) for r in refs.get(src+'.'+str(b),[])]
            if any(r['kind']!='read' and (r['file'],r['line']) not in known for r in source_refs):return None
            a,n=byte_address(src)
            if any(t['dst_area']==a and t['dst_base']<=n<t['dst_base']+t['count'] for t in ranges):return None
            return inits[0]
        normalized_copy={(t['function']['file'],t['function']['line']) for t in ranges}
        for f in functions:
            p=[v['value'].upper() for v in f['params']]
            if (f['file'],f['line']) in normalized_copy:continue
            if f['code']=='35' and len(p)==5 and p[0]=='1':
                base=byte_address(p[2]);direction=xm_direction(f,self.records)
                if base and base[0]=='A' and '.' not in p[2] and not any((byte_address(v) or ('',0))[0]=='A' for v in (p[1],p[3],p[4])):
                    key=(f['file'],f['params'][2]['line'])
                    if direction=='read':
                        self.copy_reads.add(key)
                        continue
                    init=zero_source(p[3],f) if direction=='write' and byte_address(p[3]) and '.' not in p[3] else None
                    if init:
                        self.shared_clear.add(key)
                        self.clear_evidence.append((f,init,base[1]))
                        continue
                    # Runtime-indexed destination may reach more than the first byte.
                    self.indirect.append(base[1])
                    continue
            # Unsupported function touching an A byte: possible range or write.
            # COMPB and explicitly decoded reads are not potential writes.
            if f['code']=='32':
                self.copy_reads.update((f['file'],v['line']) for v in f['params'])
                continue
            for v in f['params']:
                m=byte_address(v['value'])
                if m and m[0]=='A' and '.' not in v['value']:self.indirect.append(m[1])
    def possible_indirect(self,a):
        addr=byte_address(a)
        return bool(addr and addr[0]=='A' and any(addr[1]>=start for start in self.indirect))
    def unused(self,a):
        if a not in self.native or not self.complete:return False
        base=a.split('.')[0];addr=byte_address(a)
        if not addr or self.possible_indirect(a):return False
        # Any individual contact, set, reset, or unresolved bit reference is relevant.
        if self.refs.get(a):return False
        # Allow only decoded collective reads and recognizable shared clear parameters.
        if any((r['file'],r['line']) not in self.copy_reads|self.shared_clear for r in self.refs.get(base,[])):return False
        return True
    def explanation(self,a):
        if not self.unused(a):return ''
        out=['UNUSED (STATIC) — no individual alarm-bit reference or recognized activation in this export.',
             'Collective transfers and shared clear routines are not evidence that this specific alarm is implemented.',
             'Hidden from the alarm list. Indirect/external writes and live state are not proven absent.']
        for f,z,start in self.clear_evidence:
            if byte_address(a)[1]>=start:
                out.append(f"Shared indexed-clear pattern: {f['net']} ({f['file']}:{f['line']}), literal-zero initialization: {z['net']} ({z['file']}:{z['line']}). Runtime index/range not established.")
        return '\n'.join(out)
