"""Offline FANUC manual search for the Windows viewer."""
import json
import re
import unicodedata
import tkinter as tk
from tkinter import ttk
from fanuc_parameters import INDEX
from siemens_parameters import INDEX as SIEMENS_INDEX


def normalize(s):
    s = unicodedata.normalize('NFD', s.lower()).encode('ascii', 'ignore').decode()
    s = re.sub(r'\b(velocidade|velocity)\b', 'speed', s)
    s = re.sub(r'\b(maxim[ao]|max|limite|limitation|limit)\b', 'maximum', s)
    return s.replace('corrente', 'current').replace('referencia', 'reference')


def search(index, query, model):
    terms = normalize(query).split()
    results = []
    exact = query.strip().lower()
    for row, title, body in index:
        if model and model != row[0]:
            continue
        if not all(t in body for t in terms):
            continue
        rank = 2 if all(t in title for t in terms) else 3
        code = row[1].lower()
        if code == exact or (exact.isdigit() and code in ('md' + exact, 'sd' + exact, 'p' + exact, 'r' + exact)):
            rank = 0
        elif 'maximum' in terms and any(t in terms and re.search(r'maximum (motor )?'+t+'|'+t+' maximum', title)
                                         for t in ('torque','speed')):
            rank = 1
        results.append((rank, row))
    return [r for _, r in sorted(results, key=lambda x:x[0])]


def _add_param_tab(main, open_manual, index_path, tab_title, choices, hint):
    if not index_path.exists():
        return
    frame = ttk.Frame(main, padding=12)
    main.add(frame, text=tab_title)
    bar = ttk.Frame(frame)
    bar.pack(fill='x')
    ttk.Label(bar, text=hint).pack(side='left')
    query = ttk.Entry(bar)
    query.pack(side='left', fill='x', expand=True, padx=8)
    model = ttk.Combobox(bar, state='readonly', values=choices)
    model.current(0)
    model.pack(side='left')
    status = ttk.Label(frame)
    status.pack(anchor='w')
    box = ttk.Frame(frame)
    box.pack(fill='both', expand=True)
    tree = ttk.Treeview(box, columns=('Manual','Parameter','Name'), show='headings', height=10)
    for col in tree['columns']:
        tree.heading(col, text=col)
        tree.column(col, width=120, stretch=col=='Name')
    scroll = ttk.Scrollbar(box, command=tree.yview)
    scroll.pack(side='right', fill='y')
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill='both', expand=True)
    detail = tk.Text(frame, height=8, wrap='word', state='disabled')
    detail.pack(fill='x', pady=8)
    button = ttk.Button(bar, text='Open manual', state='disabled')
    button.pack(side='right', padx=8)
    index, rows = [], []

    def show(event=None):
        detail.configure(state='normal')
        detail.delete('1.0','end')
        button.configure(state='disabled')
        if tree.selection():
            r = rows[int(tree.selection()[0])]
            detail.insert('end', f'{r[4]} | PDF page {r[5]} | {r[1]} | {r[2]}\n{r[3]}')
            if r[6]:
                detail.insert('end', '\nRelated alarms: '+r[6])
            button.configure(state='normal', command=lambda:open_manual(r[4],r[5]))
        detail.configure(state='disabled')

    def refresh(event=None):
        if main.select() != str(frame):
            return
        if not index:
            for r in json.loads(index_path.read_text()):
                index.append((r, normalize(' '.join(r[1:3])), normalize(' '.join(map(str,r)))))
        tree.delete(*tree.get_children())
        rows[:] = search(index, query.get(), model.get() if model.current() else '')
        status.configure(text=f'{len(rows)} references | Confirm model, axis and edition in the PDF before use.')
        for i, row in enumerate(rows):
            tree.insert('', 'end', iid=str(i), values=row[:3])
        show()

    main.bind('<<NotebookTabChanged>>', refresh, add='+')
    query.bind('<KeyRelease>', refresh)
    model.bind('<<ComboboxSelected>>', refresh)
    tree.bind('<<TreeviewSelect>>', show)


def add_tab(main, open_manual):
    _add_param_tab(main, open_manual, INDEX, 'FANUC parameters',
                   ['All manuals','31i-A','31i-B','AC Servo','AC Spindle'],
                   'Number, bit, alarm or keyword')
    _add_param_tab(main, open_manual, SIEMENS_INDEX, 'Siemens 840D',
                   ['All manuals','840D MD/SD','S120 Drive'],
                   'MD/SD, p/r, alarm or keyword')
