#!/usr/bin/env python3
"""Fenster "Konfiguration" des CANtrix: alles, was zu einer Konfiguration gehört, in einem Fenster.

Registerkarten: Datenbasen (DatabasePage aus CAN_Databases), CAN-Traces (TracePage aus CAN_Traces),
Panels (PanelPage), Plugins (PluginPage aus CAN_Plugins) und Quellen (SourcesPage: Eingänge der
Live-Aufzeichnung mit ihren Einstellungsdialogen). Änderungen gehen sofort an den Analyzer, in die
Konfigurationsdatei kommen sie erst mit "Konfiguration speichern".

Das Fenster arbeitet direkt mit dem Analyzer (app, AnalyserApp in CANtrix.py): Einträge, Rückrufe
(set_databases, set_traces, set_plugins, open_panel, open_window, remove_panel, save_config, configure_*)
und Texte (panel_rows, source_rows, config_title).

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import os
import tkinter as tk
from tkinter import ttk

from CAN_Common import C, Theme, apply_appearance
from CAN_Databases import DatabasePage
from CAN_Language import set_text, tr
from CAN_Plugins import PluginPage
from CAN_Traces import TracePage
from CAN_TraceViewer import trace_channels

# Registerkarten: Schlüssel, Beschriftung (deutsch, über tr)
TABS = (('databases', 'Datenbasen'), ('traces', 'CAN-Traces'), ('panels', 'Panels'), ('plugins', 'Plugins'),
        ('sources', 'Quellen'))


class PanelPage(object):
    """Page "Panels": the panels of the configuration, also those without an open window."""

    COLUMNS = (('file', 'Datei', 200), ('content', 'Inhalt', 260), ('window', 'Fenster', 110), ('path', 'Pfad', 320))

    def __init__(self, parent, window, theme, status, app):
        self.window = window
        self.status = status
        self.app = app
        body = self.frame = tk.Frame(parent, background=C.APP_BG, padx=12, pady=12)
        pane, _ = theme.pane(body, tr('Panels der Konfiguration'))
        pane.pack(fill=tk.BOTH, expand=True)
        frame = ttk.Frame(pane, padding=(4, 0, 0, 4))
        frame.pack(fill=tk.BOTH, expand=True)
        buttons = ttk.Frame(frame, padding=(8, 10, 8, 8))
        buttons.pack(side=tk.BOTTOM, fill=tk.X)
        tree = self.tree = ttk.Treeview(frame, columns=[c[0] for c in self.COLUMNS], show='headings',
                                        selectmode='browse', height=5)
        for key, title, width in self.COLUMNS:
            tree.heading(key, text=tr(title), anchor=tk.W)
            tree.column(key, width=width, minwidth=50, anchor=tk.W, stretch=key in ('content', 'path'))
        tree.tag_configure('closed', foreground=C.MUTED)
        scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        tree.bind('<<TreeviewSelect>>', lambda event: self._update_buttons())
        tree.bind('<Double-1>', lambda event: self.open_selected())
        ttk.Button(buttons, text=tr('Hinzufügen…'), style='Accent.TButton',
                   command=lambda: app.open_panel(self.window)).pack(side=tk.LEFT)
        self.open_button = ttk.Button(buttons, text=tr('Fenster öffnen'), command=self.open_selected)
        self.open_button.pack(side=tk.LEFT, padx=6)
        self.remove_button = ttk.Button(buttons, text=tr('Entfernen'), command=self.remove_selected)
        self.remove_button.pack(side=tk.LEFT)
        self.refresh()

    def hint(self):
        set_text(self.status, 'Ein geschlossenes Panel-Fenster bleibt in der Konfiguration; "Entfernen" nimmt es heraus.')

    def _selected(self):
        selection = self.tree.selection()
        return selection[0] if selection else None

    def _update_buttons(self):
        state = ['!disabled'] if self._selected() else ['disabled']
        self.open_button.state(state)
        self.remove_button.state(state)

    def refresh(self):
        selected = self._selected()
        tree = self.tree
        tree.delete(*tree.get_children())
        for key, path, info, is_open in self.app.panel_rows():
            tree.insert('', tk.END, iid=key, tags=() if is_open else ('closed',), values=(
                os.path.basename(path), info, tr('Offen') if is_open else tr('Geschlossen'), path))
        if selected and tree.exists(selected):
            tree.selection_set(selected)
        self._update_buttons()

    def open_selected(self):
        key = self._selected()
        if key:
            self.app.open_window(key)
            self.refresh()

    def remove_selected(self):
        key = self._selected()
        if key and self.app.remove_panel(key):
            set_text(self.status, 'Panel entfernt: %s', self.tree.set(key, 'file') if self.tree.exists(key) else key)
            self.refresh()

    def language_changed(self):
        self.refresh()


class SourcesPage(object):
    """Page "Quellen": the inputs of the live recording, each with its current setting and its dialog."""

    def __init__(self, parent, window, theme, status, app):
        self.window = window
        self.status = status
        self.app = app
        self.theme = theme
        body = self.frame = tk.Frame(parent, background=C.APP_BG, padx=12, pady=12)
        pane, _ = theme.pane(body, tr('Eingänge der Live-Aufzeichnung'))
        pane.pack(fill=tk.X, anchor=tk.N)
        self.grid = ttk.Frame(pane, padding=(16, 8, 16, 16))
        self.grid.pack(fill=tk.X)
        self.grid.columnconfigure(1, weight=1)
        tk.Label(body, text=tr('Vector I/O, Shelly The Pill und TRACE32 gehören zur Konfiguration, das CAN-Interface '
                               'gilt für alle Konfigurationen.'),
                 background=C.APP_BG, foreground=C.MUTED, font=theme.font_axis).pack(anchor=tk.W, pady=(8, 0))
        self.values = []
        self.refresh()

    def hint(self):
        set_text(self.status, 'Quellen der Live-Aufzeichnung: CAN-Interface, Vector I/O, Shelly The Pill, TRACE32')

    def refresh(self):
        rows = self.app.source_rows()
        if len(rows) != len(self.values):  # first time: one row per source
            for child in self.grid.winfo_children():
                child.destroy()
            self.values = []
            for index, (title, _text, command) in enumerate(rows):
                ttk.Label(self.grid, text=tr(title), font=self.theme.font_title).grid(
                    row=index, column=0, sticky=tk.W, padx=(0, 16), pady=6)
                value = tk.StringVar()
                ttk.Label(self.grid, textvariable=value, foreground=C.MUTED).grid(row=index, column=1, sticky=tk.W)
                ttk.Button(self.grid, text=tr('Einstellen…'), command=command).grid(row=index, column=2,
                                                                                  sticky=tk.E, padx=(12, 0))
                self.values.append(value)
        for value, (_title, text, _command) in zip(self.values, rows):
            if value.get() != text:
                value.set(text)

    def language_changed(self):
        self.refresh()


class ConfigWindow(object):
    """Window "Konfiguration" with one tab per part of the configuration. app: the analyser."""

    def __init__(self, app, tab='databases'):
        self.app = app
        window = self.window = tk.Toplevel(app.root)
        apply_appearance(window)
        window.title('CANtrix – ' + tr('Konfiguration'))
        theme = self.theme = Theme(window)
        self.status = tk.StringVar()
        self.subtitle = tk.StringVar(value=app.config_title())
        theme.header(window, tr('Konfiguration'), subtitle_variable=self.subtitle)
        theme.footer(window, self.status)

        body = tk.Frame(window, background=C.APP_BG)
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=(12, 0))
        bar = tk.Frame(window, background=C.APP_BG)
        bar.pack(side=tk.BOTTOM, fill=tk.X, padx=24, pady=(0, 12))
        ttk.Button(bar, text=tr('Schließen'), command=self.close).pack(side=tk.RIGHT)
        ttk.Button(bar, text=tr('Konfiguration speichern'), style='Accent.TButton',
                   command=app.save_config).pack(side=tk.RIGHT, padx=6)
        tk.Label(bar, text=tr('Änderungen gelten sofort und kommen mit "Konfiguration speichern" in die Datei.'),
                 background=C.APP_BG, foreground=C.MUTED, font=theme.font_axis).pack(side=tk.LEFT)

        notebook = self.notebook = ttk.Notebook(body)
        notebook.pack(fill=tk.BOTH, expand=True)
        self.databases = DatabasePage(
            notebook, window, theme, self.status, app.database_entries, app.set_databases,
            channels=lambda: trace_channels(app.trace['frames']) if app.trace else [],
            info=app._database_info, initial_dir=app._initial_dir(app.database_path))
        self.traces = TracePage(notebook, window, theme, self.status, app.trace_entries, app.set_traces,
                                info=app._trace_info, initial_dir=app._initial_dir(app.trace_path))
        self.panels = PanelPage(notebook, window, theme, self.status, app)
        self.plugins = PluginPage(notebook, window, theme, self.status, app.plugins, app.set_plugins)
        self.sources = SourcesPage(notebook, window, theme, self.status, app)
        for key, title in TABS:
            notebook.add(self.page(key).frame, text=tr(title))
        notebook.bind('<<NotebookTabChanged>>', self._tab_changed)
        # After a settings dialog (Quellen) the window gets the focus back: show the new settings.
        window.bind('<FocusIn>', lambda event: self.sources.refresh())
        window.protocol('WM_DELETE_WINDOW', self.close)
        app.attach_menu(window)
        self.show(tab)
        # Size from what the content needs, so nothing is cut off (fonts differ between systems).
        window.update_idletasks()
        width, height = max(920, window.winfo_reqwidth()), max(620, window.winfo_reqheight())
        window.geometry('%dx%d' % (width, height))
        window.minsize(min(width, 700), min(height, 520))

    def page(self, key):
        return getattr(self, key)

    def exists(self):
        try:
            return bool(self.window.winfo_exists())
        except tk.TclError:
            return False

    def show(self, tab=None):
        """Bring the window to the front, optionally with one of the tabs (TABS) selected."""
        if tab is not None:
            self.notebook.select(self.page(tab).frame)
            self.page(tab).hint()
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def _tab_changed(self, _event=None):
        for key, _title in TABS:
            if str(self.page(key).frame) == self.notebook.select():
                if key in ('panels', 'sources'):
                    self.page(key).refresh()
                self.page(key).hint()

    def reload(self):
        """Entries of another configuration (after loading or starting a new one)."""
        app = self.app
        self.databases.reload(app.database_entries)
        self.traces.reload(app.trace_entries)
        self.plugins.reload(app.plugins)
        self.refresh()

    def update_info(self):
        """Files were read: columns "Inhalt" of databases and traces."""
        self.databases.update_info()
        self.traces.update_info()

    def refresh(self):
        """Panels, sources and the name of the configuration (with * for unsaved changes)."""
        self.panels.refresh()
        self.sources.refresh()
        self.set_title(self.app.config_title())

    def set_title(self, text):
        if self.subtitle.get() != text:
            self.subtitle.set(text)

    def language_changed(self):
        for key, title in TABS:
            self.notebook.tab(self.page(key).frame, text=tr(title))
        for key, _title in TABS:
            self.page(key).language_changed()
        self.set_title(self.app.config_title())
        self._tab_changed()

    def close(self):
        self.window.destroy()
