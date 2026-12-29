"""Tab 'Spare parts': the parts list of the electrical drawings, with search and two filters. Uses only data/barros_parts.sqlite3."""
import tkinter as tk
from tkinter import ttk, messagebox
import machine_db, maximo_link, parts_db, theme

ALL_MACHINES, ALL_GROUPS, ALL_PLACES = 'All machines', 'All types', 'All places'
LIMIT = 2500      # more than the longest list of one machine
COLUMNS = (('tag', 'Tag', 150), ('qty', 'Qty', 45), ('name', 'Name (drawing)', 190), ('text', 'Description', 270), ('type', 'Type / order code', 210), ('supplier', 'Supplier', 170), ('maximo', 'Maximo item', 110), ('shelves', 'Shelves', 230), ('article', 'Article no.', 105), ('sheet', 'Sheet', 70), ('machine', 'Machine', 130))

def add_tab(root, main, machines, current, path=parts_db.DB_PATH, build='Build_Parts.cmd'):
    """machines: rows of machine_db.list_machines(); current(): the machine open in the program, or ''."""
    page = ttk.Frame(main); main.add(page, text='  Spare parts  ')
    names = {m['machine']: ' '.join(x for x in (m['operation'], m['machine']) if x) for m in machines}; by_name = {v: k for k, v in names.items()}
    parts = [None]; shown = []; places = {}; wait = [None]; last = [None]
    query = tk.StringVar(); machine = tk.StringVar(value=ALL_MACHINES); group = tk.StringVar(value=ALL_GROUPS); place = tk.StringVar(value=ALL_PLACES); count = tk.StringVar(); used = tk.StringVar(); shelved = tk.BooleanVar(value=False); stock = [({}, '')]
    bar = ttk.Frame(page, padding=(10, 10, 10, 4)); bar.pack(fill='x'); bar.columnconfigure(0, weight=1)
    for i, t in enumerate(('Search tag, order code, name or Maximo item', 'Machine', 'Type of part', 'Place')): ttk.Label(bar, text=t, style='Muted.TLabel').grid(row=0, column=i, sticky='w', padx=(0 if not i else 8, 0))
    entry = ttk.Entry(bar, textvariable=query, font=(theme.NUM, 16)); entry.grid(row=1, column=0, sticky='ew', pady=(3, 6))
    machine_box = ttk.Combobox(bar, textvariable=machine, state='readonly', width=24, height=22, values=[ALL_MACHINES] + list(by_name))
    group_box = ttk.Combobox(bar, textvariable=group, state='readonly', width=30, height=16); place_box = ttk.Combobox(bar, textvariable=place, state='readonly', width=30, height=22)
    for i, w in enumerate((machine_box, group_box, place_box), 1): w.grid(row=1, column=i, padx=(8, 0), pady=(3, 6), sticky='ew')
    ttk.Label(bar, textvariable=count, style='Muted.TLabel').grid(row=2, column=0, columnspan=3, sticky='w')
    ttk.Checkbutton(bar, text='Only with a shelf', variable=shelved, command=lambda: fill()).grid(row=2, column=3, sticky='w', padx=(8, 0))
    foot = ttk.Frame(page, padding=(10, 4, 10, 8)); foot.pack(side='bottom', fill='x'); buttons = ttk.Frame(foot); buttons.pack(fill='x')
    card = ttk.Frame(foot, style='Card.TFrame', padding=(16, 8)); card.pack(fill='x', pady=(0, 8), before=buttons)
    used_label = ttk.Label(foot, textvariable=used, padding=(0, 6, 0, 0), wraplength=1200); used_label.pack(anchor='w', fill='x'); foot.bind('<Configure>', lambda e: used_label.configure(wraplength=max(300, e.width - 30)))
    box = ttk.Frame(page, padding=(10, 4, 10, 0)); box.pack(fill='both', expand=True)
    tree = ttk.Treeview(box, columns=[c for c, _, _ in COLUMNS], show='headings', selectmode='browse')
    for c, h, w in COLUMNS: tree.heading(c, text=h, anchor='w'); tree.column(c, width=w, minwidth=40, stretch=c == 'text')
    scroll = ttk.Scrollbar(box, command=tree.yview); tree.configure(yscrollcommand=scroll.set); scroll.pack(side='right', fill='y'); tree.pack(fill='both', expand=True); tree.tag_configure('odd', background=theme.ZEBRA)

    def chosen(): return shown[int(tree.selection()[0])] if tree.selection() else None
    def fill():
        wait[0] = None
        if parts[0] is None: return
        m = by_name.get(machine.get(), ''); q = query.get().strip(); rows = parts[0]; own = [r for r in rows if r['machine'] == m] if m else rows
        inside = {parts_db.place_label(r['place']): r['place'] for r in own if r['place']}; places.clear(); places.update(inside)
        if place.get() not in places: place.set(ALL_PLACES)
        kinds = {r['grp'] for r in own}
        if group.get() not in kinds: group.set(ALL_GROUPS)
        group_box.configure(values=[ALL_GROUPS] + [g for g in parts_db.ORDER if g in kinds]); place_box.configure(values=[ALL_PLACES] + sorted(places))
        kind, at = '' if group.get() == ALL_GROUPS else group.get(), places.get(place.get(), ''); found = parts_db.search(own, q, '', kind, at)
        if q.isdigit() and len(q) > 4: have = {id(r) for r in found}; found += [r for r in parts_db.search(own, '', '', kind, at) if id(r) not in have and any(n.startswith(q) for n in r['maximo'].split(', '))]
        if shelved.get(): found = [r for r in found if r['shelves']]
        shown[:] = found[:LIMIT]
        tree.delete(*tree.get_children()); text = any(r['text'] for r in own); tree.configure(displaycolumns=[c for c, _, _ in COLUMNS if (c != 'machine' or not m) and (c != 'text' or text)]); tree.column('name', width=190 if text else 460, stretch=not text)      # some drawings have one column of text only; used.set(''); show_card(None)
        for i, r in enumerate(shown): tree.insert('', 'end', iid=str(i), values=[names.get(r['machine'], r['machine']) if c == 'machine' else r[c] for c, _, _ in COLUMNS], tags=('odd',) if i % 2 else ())
        if not rows: count.set('Parts database not found: run ' + build + '.')
        elif not own: count.set(f"{machine.get()}: the electrical drawing of this machine has no parts list. Choose another machine or 'All machines'.")
        else: count.set(f'{len(found)} of {len(own)} parts' + (f', first {LIMIT} shown: type more or use the filters' if len(found) > LIMIT else '') + ' | from the parts list of the electrical drawing | double-click opens the drawing' + (f'\n{parts_db.NOTES[m]}' if m in parts_db.NOTES else ''))
    def later(*_):
        if wait[0]: root.after_cancel(wait[0])
        wait[0] = root.after(200, fill)
    def show_card(r):
        for w in card.winfo_children(): w.destroy()
        if not r: ttk.Label(card, text='Select a part to see its Maximo item and shelves.', style='Card.TLabel').pack(anchor='w'); return
        items, sure = maximo_link.of(r, stock[0]); head = ttk.Frame(card, style='Card.TFrame'); head.pack(side='left', anchor='n', padx=(0, 24))
        ttk.Label(head, text=r['type'] or r['article'] or r['name'], style='Code.Card.TLabel').pack(anchor='w'); ttk.Label(head, text=', '.join(x for x in (r['name'], r['supplier']) if x), style='Alarm.Card.TLabel', wraplength=420).pack(anchor='w')
        ttk.Label(head, text=f'Shelves from Maximo, {stock[0][1]}; {maximo_link.NOTE}' if items else 'No Maximo item with the same order code and maker', style='Card.TLabel', wraplength=420).pack(anchor='w', pady=(4, 0))
        if not sure: ttk.Label(head, text=maximo_link.CHECK[0].upper() + maximo_link.CHECK[1:], style='Card.TLabel', foreground=theme.RED, wraplength=420).pack(anchor='w')
        for n, at in items[:3]:
            box = ttk.Frame(card, style='Card.TFrame'); box.pack(side='left', anchor='n', padx=(0, 24)); ttk.Label(box, text=f'Maximo {n}' + ('' if at else ', no shelf in Södertälje'), style='Alarm.Card.TLabel').grid(row=0, column=0, columnspan=5, sticky='w', pady=(0, 6))
            for i, (room, place_) in enumerate(at): theme.shelf(box, room, place_).grid(row=1 + i // 5, column=i % 5, padx=(0, 8), pady=(0, 6), sticky='nsew')
    show_card(None)
    def select(_=None):
        r = chosen()
        if not r: show_card(None); return used.set('')
        same = parts_db.same_part(parts[0], r)
        show_card(r)
        used.set(f"{r['type'] or r['article']}  is in:  " + '   |   '.join(f'{names.get(m, m)}: {n}' for m, n in same.items()) + '      (quantity in the parts lists)')
    def open_pdf(key):
        r = chosen()
        if not r: return messagebox.showinfo('Spare parts', 'Select a part in the list first.')
        from open_page import open_page
        p = parts_db.drawing(r['machine'], path)
        if not p: return messagebox.showerror('Drawing', f"The drawing of {r['machine']} was not found.")
        open_page(p, r[key] or r['list_page'])
    def copy():
        r = chosen()
        if not r: return messagebox.showinfo('Spare parts', 'Select a part in the list first.')
        text = r['type'] or r['article']; root.clipboard_clear(); root.clipboard_append(text); used.set(f'Copied: {text}')
    for t, f in (('Open drawing page', lambda: open_pdf('pdf_page')), ('Open parts list page', lambda: open_pdf('list_page')), ('Copy order code', copy)): ttk.Button(buttons, text=t, command=f).pack(side='left', padx=(0, 6))
    def enter(_=None):      # the list is read only when the tab is opened
        if main.select() != str(page): return
        if parts[0] is None:
            try:
                parts[0] = parts_db.load(path); stock[0] = maximo_link.load(path)
                for r in parts[0]: items = maximo_link.of(r, stock[0])[0]; r['maximo'] = ', '.join(n for n, _ in items); r['shelves'] = ' | '.join(' '.join(a) for _, at in items for a in at)
            except Exception as e: parts[0] = []; messagebox.showerror('Spare parts', str(e))
        now = current()
        if now != last[0]: last[0] = now; machine.set(names.get(now, ALL_MACHINES))
        fill(); entry.focus_set()
    main.bind('<<NotebookTabChanged>>', enter, add='+'); query.trace_add('write', later)
    for w in (machine_box, group_box, place_box): w.bind('<<ComboboxSelected>>', lambda _: fill())
    tree.bind('<<TreeviewSelect>>', select); tree.bind('<Double-1>', lambda e: open_pdf('pdf_page') if tree.identify_row(e.y) else None)
    return page
