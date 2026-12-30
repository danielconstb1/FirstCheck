"""Colors, fonts and ttk styles of the window; formatting of the technician summary. Same look as the Android app (android/www/style.css)."""
import json, os, re

FONT, NUM = 'Segoe UI', 'Bahnschrift'      # NUM: big numbers and codes
COLORS = (('Blue', '#4db8ff', '#0b5c94'), ('Yellow', '#ffd000', '#6e5700'), ('Green', '#35e0a1', '#00663f'), ('Orange', '#ff8a3d', '#964200'), ('Violet', '#b69cff', '#5a3fb0'))      # name, color, the same as text on a light page
MODES = {'Dark': dict(PAGE='#000000', NAVY='#10151d', NAVY_LIGHT='#1a212c', SURFACE='#121924', LINE='#2c3644', ZEBRA='#151b25', INK='#ffffff', MUTED='#c3cad6', RED='#ffc04d', TAG='#f3f5f7', TAGINK='#0b1016', OFF='#7d8998', BUTTON='#1f2835', BAR='#3a4657'),
         'Light': dict(PAGE='#e6ebf1', NAVY='#ffffff', NAVY_LIGHT='#e6ebf1', SURFACE='#ffffff', LINE='#c9d2dd', ZEBRA='#f3f6f9', INK='#0c131c', MUTED='#48566a', RED='#8a5200', TAG='#0c131c', TAGINK='#ffffff', OFF='#8793a1', BUTTON='#d3dbe4', BAR='#b4c0cd')}
ON = '#00131f'      # text on the accent color
# the ladder is drawn in ink for paper and PDF; on the dark window the same marks are light
DARK_LADDER = {'#20252b': '#e8edf5', '#a12429': '#ff8f8f', '#536170': '#b3bfcd', '#1f4e79': '#9fd2ff', '#f2f5f7': '#1a212c', 'black': '#ffffff', '#000000': '#ffffff'}
look = {'color': 'Blue', 'mode': 'Dark'}

def _path():
    from user_comments import FOLDER
    return FOLDER / 'my_look.json'

def use(color=None, mode=None):
    """Sets the colors of this module; unknown names keep the present ones."""
    if color in [c[0] for c in COLORS]: look['color'] = color
    if mode in MODES: look['mode'] = mode
    name, accent, dark = next(c for c in COLORS if c[0] == look['color'])
    globals().update(MODES[look['mode']], ACCENT=accent, LINK=accent if look['mode'] == 'Dark' else dark, SELECT=_mix(accent, MODES[look['mode']]['SURFACE'], .25))

def _mix(a, b, part): return '#' + ''.join(f'{round(int(a[i:i + 2], 16) * part + int(b[i:i + 2], 16) * (1 - part)):02x}' for i in (1, 3, 5))

def load():
    try: kept = json.loads(_path().read_text(encoding='utf-8')); use(kept.get('color'), kept.get('mode'))
    except (OSError, ValueError, AttributeError): use()

def save(color=None, mode=None):
    use(color, mode)
    try: p = _path(); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(look), encoding='utf-8')
    except OSError: pass      # the look lasts until the program closes
use()

def title_bar(window):
    """Dark title bar on Windows 10 and 11; anything else keeps its own."""
    try:
        import ctypes
        window.update_idletasks(); on = ctypes.c_int(look['mode'] == 'Dark')
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.windll.user32.GetParent(window.winfo_id()), 20, ctypes.byref(on), 4)
    except (ImportError, AttributeError, OSError): pass

def apply(root):
    from tkinter import ttk
    load(); st = ttk.Style(root); st.theme_use('clam'); root.configure(background=PAGE)
    st.configure('.', background=PAGE, foreground=INK, font=(FONT, 10), bordercolor=LINE, lightcolor=PAGE, darkcolor=PAGE, troughcolor=PAGE, focuscolor=ACCENT, insertcolor=INK, selectbackground=ACCENT, selectforeground=ON)
    st.configure('Header.TFrame', background=NAVY); st.configure('Header.TLabel', background=NAVY, foreground=MUTED)
    st.configure('Title.Header.TLabel', foreground=INK, font=(NUM, 16, 'bold'))
    st.configure('Muted.TLabel', foreground=MUTED, font=(FONT, 10)); st.configure('Alert.TLabel', foreground=RED, font=(FONT, 10, 'bold'))
    st.configure('Card.TFrame', background=SURFACE); st.configure('Card.TLabel', background=SURFACE, foreground=MUTED)
    st.configure('Number.Card.TLabel', foreground=INK, font=(NUM, 36, 'bold')); st.configure('Code.Card.TLabel', foreground=INK, font=(NUM, 18, 'bold'))
    st.configure('Alarm.Card.TLabel', foreground=INK, font=(FONT, 13)); st.configure('Path.Card.TLabel', foreground=INK, font=(FONT, 10, 'bold'))
    st.configure('Status.TLabel', background=NAVY, foreground=MUTED, font=(FONT, 9))
    st.configure('TButton', background=BUTTON, foreground=INK, bordercolor=LINE, lightcolor=BUTTON, darkcolor=BUTTON, padding=(14, 8), relief='flat')
    st.map('TButton', background=[('disabled', PAGE), ('active', SELECT)], foreground=[('disabled', OFF)], lightcolor=[('active', SELECT)], darkcolor=[('active', SELECT)])
    for kind in ('TButton', 'TMenubutton'):
        st.configure('Header.' + kind, background=BUTTON, foreground=INK, bordercolor=LINE, lightcolor=BUTTON, darkcolor=BUTTON, arrowcolor=INK, padding=(12, 8), relief='flat')
        st.map('Header.' + kind, background=[('active', SELECT)], foreground=[('active', INK)])
    st.configure('Small.TButton', padding=(8, 4)); st.configure('On.Small.TButton', background=ACCENT, foreground=ON, bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT, font=(FONT, 10, 'bold'))
    st.map('On.Small.TButton', background=[('active', ACCENT)], foreground=[('active', ON)], lightcolor=[('active', ACCENT)], darkcolor=[('active', ACCENT)])
    st.configure('TCheckbutton', indicatorbackground=SURFACE, indicatorforeground=ON, padding=4); st.map('TCheckbutton', background=[('active', PAGE)], indicatorbackground=[('selected', ACCENT), ('active', SELECT)])
    st.configure('TPanedwindow', background=PAGE); st.configure('Sash', background=PAGE, bordercolor=PAGE, lightcolor=PAGE, sashthickness=8, gripcount=0)
    st.configure('TEntry', fieldbackground=SURFACE, foreground=INK, bordercolor=LINK, lightcolor=SURFACE, padding=10)
    st.map('TEntry', bordercolor=[('focus', ACCENT)], lightcolor=[('focus', ACCENT)])
    st.configure('TCombobox', fieldbackground=SURFACE, background=SURFACE, foreground=INK, bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE, arrowcolor=MUTED, padding=6)
    st.map('TCombobox', fieldbackground=[('readonly', SURFACE)], background=[('active', SELECT)], selectbackground=[('readonly', SURFACE)], selectforeground=[('readonly', INK)], bordercolor=[('focus', ACCENT)])
    for name, value in (('*TCombobox*Listbox.font', (FONT, 11)), ('*TCombobox*Listbox.background', SURFACE), ('*TCombobox*Listbox.foreground', INK), ('*TCombobox*Listbox.selectBackground', ACCENT), ('*TCombobox*Listbox.selectForeground', ON),
                        ('*Toplevel.background', PAGE), ('*Text.background', SURFACE), ('*Text.foreground', INK), ('*Text.insertBackground', INK), ('*Text.selectBackground', ACCENT), ('*Text.selectForeground', ON),
                        ('*Listbox.background', SURFACE), ('*Listbox.foreground', INK), ('*Menu.background', SURFACE), ('*Menu.foreground', INK), ('*Menu.activeBackground', ACCENT), ('*Menu.activeForeground', ON), ('*Menu.selectColor', INK), ('*Menu.font', (FONT, 11))):
        root.option_add(name, value)
    st.configure('TNotebook', background=PAGE, bordercolor=PAGE, lightcolor=PAGE, darkcolor=PAGE, tabmargins=(0, 0, 0, 8))
    st.configure('TNotebook.Tab', background=PAGE, foreground=MUTED, padding=(16, 8), font=(FONT, 11), bordercolor=PAGE, lightcolor=PAGE, darkcolor=PAGE)
    st.map('TNotebook.Tab', background=[('selected', ACCENT), ('active', SELECT)], foreground=[('selected', ON), ('active', INK)], font=[('selected', (FONT, 11, 'bold'))], padding=[('selected', (16, 8))], lightcolor=[('selected', ACCENT)], bordercolor=[('selected', ACCENT)], expand=[('selected', (0, 0, 0, 0))])
    st.configure('Treeview', background=SURFACE, fieldbackground=SURFACE, foreground=INK, rowheight=40, font=(FONT, 11), bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE)
    st.map('Treeview', background=[('selected', ACCENT)], foreground=[('selected', ON)])
    st.configure('Treeview.Heading', background=NAVY_LIGHT, foreground=MUTED, font=(FONT, 10), padding=(8, 8), relief='flat', bordercolor=LINE, lightcolor=NAVY_LIGHT, darkcolor=NAVY_LIGHT)
    st.map('Treeview.Heading', background=[('active', NAVY_LIGHT)])
    for side in ('Vertical', 'Horizontal'):
        st.configure(side + '.TScrollbar', background=BAR, troughcolor=PAGE, bordercolor=PAGE, lightcolor=BAR, darkcolor=BAR, arrowcolor=MUTED, gripcount=0)
        st.map(side + '.TScrollbar', background=[('active', OFF), ('disabled', PAGE)], lightcolor=[('disabled', PAGE)], darkcolor=[('disabled', PAGE)])
    title_bar(root)

def paint_ladder(canvas):
    """The colors of the window for a ladder that was just drawn."""
    if look['mode'] != 'Dark': return
    for i in canvas.find_all():
        for option in ('fill', 'outline'):
            try: color = canvas.itemcget(i, option)
            except Exception: continue      # this kind of item does not have it
            if color in DARK_LADDER: canvas.itemconfigure(i, **{option: DARK_LADDER[color]})

def shelf(parent, room, place):
    """One shelf, drawn like the tag on the rack."""
    import tkinter as tk
    box = tk.Frame(parent, background=TAG); tk.Frame(box, background=ACCENT, width=8).pack(side='left', fill='y')
    tk.Label(box, text=room, background=TAG, foreground=TAGINK, font=(NUM, 16, 'bold')).pack(anchor='w', padx=(10, 16), pady=(4, 0)); tk.Label(box, text=place, background=TAG, foreground=TAGINK, font=(FONT, 11)).pack(anchor='w', padx=(10, 16), pady=(0, 6))
    return box

def prepare_summary(widget, open_page, open_manual=None):
    """Tags of the summary. A click on 'PDF page N' opens that page of the drawing; 'Manual [ID] page N' opens the manual."""
    widget.configure(font=(FONT, 11), background=SURFACE, foreground=INK, relief='flat', borderwidth=0, padx=16, pady=8, spacing1=2, spacing3=2, cursor='arrow')
    widget.tag_configure('head', font=(FONT, 13, 'bold'), foreground=LINK, spacing1=16, spacing3=8)
    widget.tag_configure('title', font=(FONT, 13, 'bold')); widget.tag_configure('device', font=(NUM, 15, 'bold'), foreground=LINK)
    widget.tag_configure('check', background=ZEBRA, spacing1=10, spacing3=10, lmargin2=44)
    widget.tag_configure('mark', foreground=LINK, font=(NUM, 15, 'bold'))
    widget.tag_configure('marked', background=SELECT)
    widget.tag_bind('mark', '<Enter>', lambda _: widget.configure(cursor='hand2'))
    widget.tag_bind('mark', '<Leave>', lambda _: widget.configure(cursor='arrow'))
    widget.tag_configure('wrap', lmargin2=44); widget.tag_configure('quiet', foreground=MUTED, font=(FONT, 9))
    widget.tag_configure('maximo', lmargin1=26, lmargin2=26, spacing1=4, spacing3=8); widget.tag_configure('shelf', background=TAG, foreground=TAGINK, font=(NUM, 13, 'bold'))
    widget.tag_configure('page', foreground=LINK, underline=True)
    widget.tag_configure('manual', foreground=LINK, underline=True)
    widget.tag_bind('page', '<Enter>', lambda _: widget.configure(cursor='hand2')); widget.tag_bind('page', '<Leave>', lambda _: widget.configure(cursor='arrow'))
    widget.tag_bind('manual', '<Enter>', lambda _: widget.configure(cursor='hand2')); widget.tag_bind('manual', '<Leave>', lambda _: widget.configure(cursor='arrow'))
    def click(event):
        i = widget.index(f'@{event.x},{event.y}'); span = widget.tag_prevrange('page', i + '+1c')
        if span: open_page(int(widget.get(*span).split()[-1]))
    def click_manual(event):
        if not open_manual: return
        i = widget.index(f'@{event.x},{event.y}'); span = widget.tag_prevrange('manual', i + '+1c')
        if not span: return
        m = re.fullmatch(r'Manual \[([^\]]+)\] page (\d+)', widget.get(*span))
        if m: open_manual(m.group(1), int(m.group(2)))
    widget.tag_bind('page', '<Button-1>', click)
    widget.tag_bind('manual', '<Button-1>', click_manual)

def summary_tags(text):
    """[(line number, first column, last column, tag)] for a summary."""
    out = []
    for n, line in enumerate(text.split('\n'), 1):
        head = re.match(r'(?![A-Z]{1,2}\d)([A-Z][A-Z /\u2014-]{4,})(?=$| \(|:)', line)
        if n == 1: out.append((n, 0, len(line), 'title'))
        elif line.startswith(('OFFLINE', 'Drawing: ', 'Full trace contains', '  Shelves from Maximo')): out.append((n, 0, len(line), 'quiet'))
        elif head: out.append((n, 0, len(line), 'head'))
        elif line.startswith('      Maximo '):
            out.append((n, 0, len(line), 'maximo')); a = line.index(': ') + 2
            for place in line[a:].split(' | '):
                size = len(re.sub(r' \(the drawing .*', '', place)); out += [(n, a, a + size, 'shelf')] if ', ' in place else []; a += len(place) + 3
            continue
        elif line.startswith('  '): out.append((n, 0, len(line), 'wrap'))
        if line.startswith('  [ ] '):
            out.extend([(n, 0, len(line), 'check'), (n, 2, 5, 'mark')])
        m = re.match(r'  \[ \] ([^|]+)\|', line) or re.match(r'  (\S+) ', line)
        if m: out.append((n, m.start(1), m.end(1), 'device'))
        out += [(n, m.start(), m.end(), 'page') for m in re.finditer(r'PDF page \d+', line)]
        out += [(n, m.start(), m.end(), 'manual') for m in re.finditer(r'Manual \[[^\]]+\] page \d+', line)]
    return out

def style_summary(widget, text, reviewed=None, machine=''):
    if reviewed is None:
        reviewed = set()
    lines = text.split('\n')

    def paint(n):
        active = (machine, text, n) in reviewed
        widget.replace(f'{n}.2', f'{n}.5', '[x]' if active else '[ ]', ('check', 'mark'))
        if active:
            widget.tag_add('marked', f'{n}.0', f'{n}.end')
        else:
            widget.tag_remove('marked', f'{n}.0', f'{n}.end')

    def toggle(event):
        n = int(widget.index(f'@{event.x},{event.y}').split('.')[0])
        reviewed.symmetric_difference_update({(machine, text, n)})
        widget.configure(state='normal')
        try:
            paint(n)
        finally:
            widget.configure(state='disabled')
        return 'break'

    widget.tag_bind('mark', '<Button-1>', toggle)
    for n, line in enumerate(lines, 1):
        if line.startswith('  [ ] ') and (machine, text, n) in reviewed:
            paint(n)
    for n, a, b, tag in summary_tags(text): widget.tag_add(tag, f'{n}.{a}', f'{n}.{b}')
