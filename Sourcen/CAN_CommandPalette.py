#!/usr/bin/env python3
"""Befehlssuche des CANtrix (Cmd/Ctrl+K): findet jeden Eintrag des Hauptmenüs nach seinem Text.

Die Befehle werden bei jedem Öffnen aus der Menüleiste gelesen (`menu_commands`), damit Sprache,
Plugins, zuletzt verwendete Konfigurationen und der Zustand (ausgegraut, Häkchen) stimmen.
Ausgeführt wird über `Menu.invoke`, also genau wie ein Klick ins Menü.

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import tkinter as tk
from tkinter import ttk

from CAN_Common import C, Theme, apply_appearance, attach_dialog
from CAN_Language import set_text, tr

SEPARATOR = ' › '
CHECK = '✓'


def menu_commands(menubar, skip=()):
    """All executable entries of a menu bar: dicts with label, path (menus above), accelerator, enabled,
    checked, menu and index (for Menu.invoke). Labels in skip are left out."""
    commands = []

    def walk(menu, path):
        post = str(menu.cget('postcommand'))
        if post:  # menus built when opened (e.g. Messung > Trigger)
            menu.tk.call(post)
        last = menu.index(tk.END)
        if last is None:
            return
        for index in range(last + 1):
            kind = menu.type(index)
            if kind in ('separator', 'tearoff'):
                continue
            label = str(menu.entrycget(index, 'label'))
            enabled = str(menu.entrycget(index, 'state')) != tk.DISABLED
            if kind == 'cascade':
                name = str(menu.entrycget(index, 'menu'))
                if name:
                    walk(menu.nametowidget(name), path + [label])
                continue
            if label in skip:
                continue
            checked = False
            variable = str(menu.entrycget(index, 'variable')) if kind in ('checkbutton', 'radiobutton') else ''
            if variable:
                try:
                    value = menu.getvar(variable)
                except tk.TclError:
                    value = None
                if kind == 'checkbutton':
                    checked = str(value) == str(menu.entrycget(index, 'onvalue'))
                else:
                    checked = str(value) == str(menu.entrycget(index, 'value'))
            commands.append({'label': label, 'path': SEPARATOR.join(path), 'accelerator':
                             str(menu.entrycget(index, 'accelerator') or ''), 'enabled': enabled,
                             'checked': checked, 'menu': menu, 'index': index})

    walk(menubar, [])
    return commands


def matches(commands, query):
    """Commands whose label or menu path contain every word of the query, best first: label starts with the
    query, then a word of the label starts with it, then the rest; the menu order otherwise."""
    words = [word for word in query.lower().replace('…', ' ').split() if word]
    if not words:
        return list(commands)
    ranked = []
    for order, command in enumerate(commands):
        label = command['label'].lower()
        text = label + ' ' + command['path'].lower()
        if not all(word in text for word in words):
            continue
        first = words[0]
        if label.startswith(first):
            rank = 0
        elif any(part.startswith(first) for part in label.replace('>', ' ').split()):
            rank = 1
        elif all(word in label for word in words):
            rank = 2
        else:
            rank = 3
        ranked.append((rank, order, command))
    return [command for _rank, _order, command in sorted(ranked, key=lambda item: item[:2])]


class CommandPalette(object):
    """Small window: search field and the matching menu commands. Enter or double-click runs the selected
    one, Escape closes. on_close() is called when the window goes away."""

    def __init__(self, parent, menubar, skip=(), on_close=None):
        self.commands = menu_commands(menubar, skip)
        self.shown = []
        self.on_close = on_close
        window = self.window = tk.Toplevel(parent)
        apply_appearance(window)
        window.title(tr('Befehl suchen'))
        window.configure(background=C.APP_BG)
        attach_dialog(window, parent)
        theme = Theme(window)
        body = tk.Frame(window, background=C.APP_BG, padx=12, pady=12)
        body.pack(fill=tk.BOTH, expand=True)
        self.query = tk.StringVar()
        entry = self.entry = ttk.Entry(body, textvariable=self.query, font=theme.font_text)
        entry.pack(fill=tk.X)
        self.hint = tk.StringVar()
        tk.Label(body, textvariable=self.hint, background=C.APP_BG, foreground=C.MUTED, font=theme.font_axis,
                 anchor=tk.W).pack(fill=tk.X, pady=(4, 6))
        frame = ttk.Frame(body)
        frame.pack(fill=tk.BOTH, expand=True)
        tree = self.tree = ttk.Treeview(frame, columns=('path', 'key'), show='tree', selectmode='browse', height=12)
        tree.column('#0', width=280, stretch=True)
        tree.column('path', width=220, stretch=True)
        tree.column('key', width=80, stretch=False, anchor=tk.E)
        tree.tag_configure('disabled', foreground=C.SUBTLE)
        scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.query.trace_add('write', lambda *args: self.render())
        for sequence in ('<Down>', '<Up>', '<Next>', '<Prior>'):
            entry.bind(sequence, self.move)
        for widget in (entry, tree):
            widget.bind('<Return>', lambda event: self.run())
            widget.bind('<KP_Enter>', lambda event: self.run())
        tree.bind('<Double-Button-1>', lambda event: self.run())
        window.bind('<Escape>', lambda event: self.close())
        window.protocol('WM_DELETE_WINDOW', self.close)
        self.render()
        self._place(parent)
        entry.focus_set()

    def _place(self, parent):
        """Centred in the upper third of the window it was called from."""
        window = self.window
        window.update_idletasks()
        top = parent.winfo_toplevel()
        x = top.winfo_rootx() + (top.winfo_width() - window.winfo_reqwidth()) // 2
        y = top.winfo_rooty() + max(40, top.winfo_height() // 6)
        window.geometry('+%d+%d' % (max(0, x), max(0, y)))
        window.lift()
        window.focus_force()

    def render(self):
        tree = self.tree
        tree.delete(*tree.get_children())
        self.shown = matches(self.commands, self.query.get())
        for number, command in enumerate(self.shown):
            label = command['label'] + ('  ' + CHECK if command['checked'] else '')
            tree.insert('', tk.END, iid=str(number), text=label, values=(command['path'], command['accelerator']),
                        tags=() if command['enabled'] else ('disabled',))
        if self.shown:
            tree.selection_set('0')
            tree.see('0')
            set_text(self.hint, 'Enter: ausführen · Pfeiltasten: wählen · Esc: schließen')
        else:
            set_text(self.hint, 'Kein Befehl gefunden')

    def move(self, event):
        if not self.shown:
            return 'break'
        selection = self.tree.selection()
        current = int(selection[0]) if selection else 0
        step = {'Down': 1, 'Up': -1, 'Next': 10, 'Prior': -10}.get(event.keysym, 0)
        target = min(max(current + step, 0), len(self.shown) - 1)
        self.tree.selection_set(str(target))
        self.tree.see(str(target))
        return 'break'

    def run(self):
        selection = self.tree.selection()
        if not selection:
            return
        command = self.shown[int(selection[0])]
        if not command['enabled']:
            set_text(self.hint, '„%s“ ist zurzeit nicht verfügbar.', command['label'])
            return
        menu, index = command['menu'], command['index']
        self.close()
        menu.after_idle(lambda: menu.invoke(index))

    def close(self):
        try:
            self.window.destroy()
        except tk.TclError:
            pass
        if self.on_close is not None:
            self.on_close()
