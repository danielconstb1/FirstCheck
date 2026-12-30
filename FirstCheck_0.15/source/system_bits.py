"""Documented FANUC PMC system relays (31i-A B-63945EN/02 §7.2.5; Z = the same area in the extended 31i-B PMC).
Static system semantics, never a live observation or machine safety determination.
"""
import re
from collections import defaultdict
from usage_index import AlarmUsage

SYSTEM_BITS = {
    'R9091.0': ('ALWAYS OFF', False),
    'R9091.1': ('ALWAYS ON', True),
    'R9091.5': ('CLOCK 200 ms', None),
    'R9091.6': ('CLOCK 1 s', None),
    'Z91.0': ('ALWAYS OFF', False),
    'Z91.1': ('ALWAYS ON', True),
}

FANUC_SYSTEM_BITS = dict(SYSTEM_BITS)
# R10.0, DB2.DBX554.0, T505, FC32#name (local signal of a Siemens block), DB126.Groups[2].Fault (TIA Portal)
ADDRESS = r"(?:DB\d+\.DBX\d+\.[0-7](?!\d)|[A-Z]{1,2}\d+\.[0-7]|(?:OB|FB|FC|SFB|SFC)\d+(?:/\w+(?:\.\d+)?)?#[^\s()\[\]{}]+(?:[\[{][-\d,]+[\]}][^\s()\[\]{}]*)*|DB\d+(?:\.(?!DB[XBWD]\d)[^\W\d]\w*(?:[\[{][-\d,]+[\]}])?)+|[TC]\d+)"
CONSTANT_COMMENT = re.compile(r'always\s+logical\s+([01])|immer\s+logisch\s+([01])|always\s+(on|off)\b', re.I)

def load_project_constants(data):
    """Reset to the documented FANUC relays, then add bits that the project itself documents
    as constant in the symbol comment (e.g. MAG mXsHigh 'always logical 1'). Per loaded project."""
    SYSTEM_BITS.clear(); SYSTEM_BITS.update(FANUC_SYSTEM_BITS)
    for a,detail in (data or {}).get('symbols',{}).items():
        if a in SYSTEM_BITS or not re.fullmatch(r'[A-Z]{1,2}\d+\.[0-7]',a): continue
        m=CONSTANT_COMMENT.search(detail)
        if m:
            v=m.group(1) or m.group(2) or m.group(3)
            on=v in ('1','on','ON','On')
            SYSTEM_BITS[a]=('ALWAYS ON' if on else 'ALWAYS OFF', on, 'project')
    for a,on in (data or {}).get('constants',{}).items(): SYSTEM_BITS[a]=('ALWAYS ON' if on else 'ALWAYS OFF', on, 'program')
    return SYSTEM_BITS

def is_project_constant(address):
    return len(SYSTEM_BITS.get(address,()))>2

def system_label(address, original=''):
    if address not in SYSTEM_BITS:
        return original
    name=SYSTEM_BITS[address][0]
    return name+({'project':' (per symbol comment)','program':' (the program always gives it this value)'}[SYSTEM_BITS[address][2]] if is_project_constant(address) else ' (system)') + (' | '+original if original else '')

def constant_condition(expression):
    """A three-valued evaluation of the supported exported expression grammar.
    True/False only for a proven local constant; None for variable/unknown.
    A disabled on-delay cannot request activation; an enabled timer is not always ON.
    Reject unrecognized syntax rather than guessing.
    """
    expression=re.sub(r'(?<=\w)\[(-?\d+(?:,-?\d+)*)\]',r'{\1}',expression)      # index of a TIA name: Motion[33]
    expression=re.sub(r'\[[^\[\]]*\]','[]',expression)      # Siemens comparison or timer: value not known
    tokens=re.findall(r'\s*(TMRB|timer|preset|enable|ms|AND|OR|NOT|NEVER|ALWAYS|\[\]|'+ADDRESS+r'|\d+|[(),=])',expression)
    if ''.join(tokens)!=re.sub(r'\s+','',expression):
        return None
    i=0
    def take(t=None):
        nonlocal i
        if i>=len(tokens) or (t is not None and tokens[i]!=t):
            raise ValueError('invalid condition')
        v=tokens[i]; i+=1
        return v
    def peek():
        return tokens[i] if i<len(tokens) else None
    def atom():
        t=take()
        if t=='NOT':
            v=atom();return None if v is None else not v
        if t=='(':
            v=expr();take(')');return v
        if t=='TMRB':
            take('(');take('timer');take('=')
            if not take().isdigit():raise ValueError()
            take(',');take('preset');take('=')
            if not take().isdigit():raise ValueError()
            take('ms');take(',');take('enable');take('=')
            v=expr();take(')')
            return False if v is False else None
        if t in ('NEVER','ALWAYS'):return t=='ALWAYS'
        if t=='[]':return None
        if not re.fullmatch(ADDRESS,t):raise ValueError()
        return SYSTEM_BITS.get(t,('',None))[1]
    def and_expr():
        v=atom()
        while peek()=='AND':
            take();w=atom()
            v=False if v is False or w is False else True if v is True and w is True else None
        return v
    def expr():
        v=and_expr()
        while peek()=='OR':
            take();w=and_expr()
            v=True if v is True or w is True else False if v is False and w is False else None
        return v
    try:
        result=expr()
        return result if i==len(tokens) else None
    except (ValueError,RecursionError):
        return None

def writer_blocked(writer):
    return bool(writer.get('blocked')) or not writer.get('partial',True) and constant_condition(writer.get('condition','')) is False

STATUS_OPTIONS=('In use','All statuses','Direct','Disabled by logic','Unresolved','Unused','Not referenced','Byte copy','Unverified','System bit','Not linked')

# Alarms that this program can never raise. Not listed under any filter; an exact search says why.
HIDDEN = {'Disabled by logic': 'disabled in this program (always false)',
          'Not referenced': 'not used by this program (no instruction uses this bit)',
          'Unused': 'not used by this program (no activation found)',
          'Not linked': 'in the alarm list of the machine, but no readable link in this program (it can be made inside a protected block): diagnose it the normal way'}
NOT_LINKED = 'Not linked'      # nobody can say that it never comes: the search by its exact number shows it
VISIBLE_STATUSES = tuple(s for s in STATUS_OPTIONS if s not in HIDDEN and s != 'All statuses')

class StatusIndex:
    """One index per loaded project; filter rows without re-scanning all references."""
    def __init__(self,data,matching_transfers,transfers):
        load_project_constants(data)
        self.data=data
        self.matching_transfers=matching_transfers
        self.ranges=list(transfers(data))
        # A decoded copy's source-byte parameter is a known read, not an unknown writer.
        self.copy_reads={(t['function']['file'], t['function']['params'][1 if t['function']['code']=='45' else 0]['line']) for t in self.ranges}
        self.refs=defaultdict(list)
        self.cache={}
        for ref in data['refs']:
            self.refs[ref['address']].append(ref)
        self.usage=AlarmUsage(data,self.refs,self.ranges,self.copy_reads)
        # NUMEB writing the constant 0 (start-up clear of an alarm area) can never activate a bit.
        self.zero_clears=set(self.usage.shared_clear)
        for f in data.get('functions',[]):
            if f.get('code')=='40' and len(f['params'])==3 and f['params'][1]['value'].strip()=='0':
                self.zero_clears.add((f['file'],f['params'][2]['line']))
    def byte_used(self,byte):
        return any((r['file'],r['line']) not in self.zero_clears for r in self.refs[byte])
    def status(self,row):
        if self.data.get('machine') == 'SV39021':
            from op20_checks import indirect_check
            if indirect_check(self.data, row):
                return 'Unverified'
        a=row['address']
        if row.get('nc'):return 'Direct'      # raised by a line of an NC program
        if row.get('picture_row') and a:
            return 'Unverified'
        if not a:return 'Unresolved'
        if a in SYSTEM_BITS:return 'System bit'
        if a in self.cache:
            state=self.cache[a]
            return 'Unresolved' if state=='Unused' and row.get('type')=='HMI mapping (user supplied)' else state
        writers=[r for r in self.refs[a] if r['kind']=='write' and not r['instruction'].startswith('RST')]
        copies=bool(next(self.matching_transfers(self.data,a,ranges=self.ranges),None))
        byte=a.split('.')[0]
        unknown=any(r['kind']=='unknown' and (r['file'],r['line']) not in self.usage.copy_reads|self.usage.shared_clear for r in self.refs[a]+(self.refs[byte] if a!=byte else []))
        if writers and all(writer_blocked(w) for w in writers) and not copies and not unknown and not self.usage.possible_indirect(a):
            state='Disabled by logic'
        elif writers:
            state='Direct'
        elif copies:
            state='Byte copy'
        elif row.get('server'):
            state='Not linked'      # DB126 of the GROB machines: see alarm_server.py
        elif self.usage.unused(a):
            state='Unused'
        elif '.' in a and not self.refs[a]:
            # Bit-level rule (as the LADDER-III cross-reference of the bit): byte-wide use is ignored.
            # Same rule as an empty LADDER-III cross-reference: no instruction uses this bit.
            state='Not referenced'
        else:
            state='Unresolved'
        self.cache[a]=state
        return 'Unresolved' if state=='Unused' and row.get('type')=='HMI mapping (user supplied)' else state

NOT_REFERENCED_NOTE=('NOT REFERENCED: no instruction in this ladder uses this bit '
    '(same result as an empty LADDER-III cross-reference of the bit). Byte-wide use (copies, clears, indirect access) is ignored. '
    'It may still be written by a byte copy, a vendor FB library or the HMI: diagnose this alarm the normal way. Hidden, not deleted.')

def status_matches(selected, actual):
    return selected=='All statuses' or (selected=='In use' and actual not in HIDDEN) or selected==actual
