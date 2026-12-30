"""Comment of each signal for the ladder graphic, always with its origin. Nothing is guessed."""
import re
import manuals_db
from summary_view import symbol_parts, alarm_name
from system_bits import SYSTEM_BITS

NO_TEXT = ('', '[No message imported]', '[No text in the HMI table]')
MACHINE_TEXT = re.compile(r'Alarm\d|OpMess\d|^ALM\d', re.I)     # alarm texts differ from machine to machine

def share_comments(projects):
    """{machine: data} of one builder. Signals without comment get the one of a sister machine when symbol name and
    address are the same and every machine that has a comment for them says the same."""
    index = {}
    parts = {n: {a: symbol_parts(s) for a, s in d['symbols'].items()} for n, d in projects.items()}
    for n in sorted(parts):
        for a, (name, text) in parts[n].items():
            text = text.replace('\\n', ' ').strip()
            if name and text and not a.startswith('VL') and not MACHINE_TEXT.search(name): index.setdefault((name, a), {}).setdefault(text, n)
    for n, d in projects.items():
        found = {}
        for a, (name, text) in parts[n].items():
            v = index.get((name, a), {})
            if name and not text and len(v) == 1: found[a] = list(next(iter(v.items())))
        if found: d['sister_comments'] = found

class Comments:
    def __init__(self, data, copies=None):
        self.data = data; self.copies = copies or (lambda a: [])
        self.alarms = {a['address']: a for a in data.get('alarms', []) if a.get('message') not in NO_TEXT}
        self.writers = {}
        for r in data.get('refs', []):
            if r['kind'] == 'write': self.writers.setdefault(r['address'], []).append(r)

    def user(self, a):
        from user_comments import key
        mine = self.data.get('user_comments')
        return mine.get(key(self.data, a), '') if mine else ''

    def direct(self, a):
        """Text that belongs to this very signal. The technician's own comment comes first."""
        mine = self.user(a)
        return '✎ ' + mine if mine else self.documented(a)

    def documented(self, a):
        if a in SYSTEM_BITS: return ''            # the graphic already names system relays
        al = self.alarms.get(a)
        if al:
            return alarm_name(al)
        text = symbol_parts(self.data.get('symbols', {}).get(a, ''))[1].strip()
        if text == '[local, no fixed address]': text = ''
        field = self.data.get('schematic', {}).get(a) or {}
        if not text: text = field.get('text', '')
        if text and field.get('device'): text += ' ' + field['device']
        if not text: text = self.data.get('places', {}).get(a, '')
        if not text and a in self.data.get('sister_comments', {}):
            c, machine = self.data['sister_comments'][a]; text = f'{c} (≈ {machine})'
        if not text:
            ctrl = manuals_db.controller_for(self.data.get('machine', ''), self.data.get('kind', ''), self.data)
            sig = manuals_db.lookup_signal(ctrl, a, path=manuals_db.db_path_for(self.data)) if ctrl else None
            if sig: text = f"{sig['name']} (manual)"
        return text

    def _name(self, a):
        return self.direct(a).removeprefix('✎ ') or symbol_parts(self.data.get('symbols', {}).get(a, ''))[0] or (SYSTEM_BITS[a][0] if a in SYSTEM_BITS else a)

    def _describe(self, expr):
        if expr[0] not in ('contact', 'timer', 'series', 'parallel'): return ''
        if expr[0] == 'contact': return ('NOT ' if expr[2] else '') + self._name(expr[1])
        if expr[0] == 'timer': return ''
        return (' AND ' if expr[0] == 'series' else ' OR ').join(x for x in map(self._describe, expr[1]) if x)

    def origin(self, a):
        """For signals without any text: how the ladder makes them."""
        from ladder_view import parse_condition
        w = self.writers.get(a, [])
        if not w:
            src = [s for s in self.copies(a) if self.direct(s)]
            if len(src) == 1: return f'= copy of {src[0]}: {self.direct(src[0])}'
            unnamed = re.match(r'R\d', a) and self.data.get('schematic') and a not in self.data['schematic'] and not self.data.get('symbols', {}).get(a) and not self.copies(a)
            return 'no name in the drawing, not set in this ladder' if unnamed else ''
        if len(w) == 1 and w[0]['instruction'].split()[0] == 'WRT' and not w[0]['partial'] and len(w[0]['dependencies']) <= 2:
            try: expr = parse_condition(w[0]['condition'])
            except ValueError: pass
            else:
                timer = [x for x in expr[1] if x[0] == 'timer'] if expr[0] == 'series' else []
                return '= ' + (f'delay {timer[0][2]} ms: ' if timer else '') + self._describe(expr)
        nets = list(dict.fromkeys(r['net'] for r in w if r['net'] and not r['instruction'].startswith('RST')))
        return 'internal relay, see ' + ', '.join(nets[:2]) + (' …' if len(nets) > 2 else '') if nets else ''

    def get(self, a):
        return self.direct(a) or ('' if a in SYSTEM_BITS else self.origin(a))
