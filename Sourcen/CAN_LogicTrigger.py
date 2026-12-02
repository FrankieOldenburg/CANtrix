#!/usr/bin/env python3
"""Trigger für Logic Analyzer und Oszilloskop: ein CAN-Signal oder eine Umgebungsvariable mit Bedingung startet
die Aufzeichnung (Logic Analyzer) bzw. führt einen Gerätebefehl aus (Oszilloskop: Single, Run, Stop, Force).

Einstellung (in den Fenstereinstellungen des Fensters als 'trigger'):
    {'target': 'sig:<Nachricht>/<Signal>' oder 'ev:<Name>', 'condition': '==' | '!=' | '<' | '>', 'value': Text,
     'action': Schlüssel der Aktion (nur Oszilloskop)}
Der Wert ist eine Zahl (Dezimalkomma erlaubt) oder ein Text der Wertetabelle des Signals bzw. der Variablen.
Bei Signalen wird mit dem physikalischen Wert verglichen, bei einem Text der Wertetabelle mit dem Rohwert.
Umgebungsvariablen mit nicht numerischem Wert (z. B. Gerätenamen) können nur mit == und != verglichen werden.

Ausgewertet werden die Live-Daten des CANtrix (CAN-Nachrichten der laufenden Aufzeichnung im Trace Viewer,
Werte von Umgebungsvariablen aus BLE Monitor und TRACE32). Trigger.check_frames/check_environment geben beim
ersten Treffer eine Beschreibung zurück, danach ist der Trigger nicht mehr scharf.

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import math

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ImportError:  # pragma: no cover
    tk = None

from CAN_Common import C, Theme, apply_appearance, attach_dialog, database_id, js_number, normalize_id
from CAN_Language import tr
from CAN_TraceViewer import Frame, SignalDecoder, fmt, natural_key

CONDITIONS = ('==', '!=', '<', '>')


def signal_target(message, signal):
    return 'sig:%s/%s' % (message['name'], signal['name'])


def env_target(name):
    return 'ev:' + name


def number(text):
    """Float of a text (decimal comma allowed, also hex 0x..), None if it is no finite number."""
    text = str(text if text is not None else '').strip().replace(',', '.')
    try:
        value = float(int(text, 16)) if text.lower().startswith('0x') else float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def target_text(target):
    """'Nachricht.Signal' or 'Variable' for the status line."""
    if target.startswith('sig:'):
        return target[4:].replace('/', '.', 1)
    return target[3:] if target.startswith('ev:') else target


def find_target(database, target):
    """('signal', message, signal) or ('env', name, variable) of a target in the database, None if missing.
    Environment variables need not be in the database (e.g. values of the BLE Monitor)."""
    database = database or {}
    if target.startswith('sig:') and '/' in target:
        message_name, signal_name = target[4:].split('/', 1)
        for message in database.get('messages') or ():
            if message.get('name') != message_name:
                continue
            for signal in message.get('signals') or ():
                if signal.get('name') == signal_name:
                    return 'signal', message, signal
        return None
    if target.startswith('ev:') and target[3:]:
        name = target[3:]
        return 'env', name, (database.get('environment') or {}).get(name) or {}
    return None


def value_texts(database, target):
    """Texts of the value table of a target (for the value field)."""
    found = find_target(database, target)
    if found is None:
        return []
    if found[0] == 'signal':
        items = [(js_number(item.get('value', '')), item.get('name', '')) for item in found[2].get('values') or ()]
    else:
        items = [(js_number(value), text) for value, text in (found[2].get('values') or {}).items()]
    return [text for value, text in sorted(items, key=lambda item: item[0] if math.isfinite(item[0]) else 0)
            if text]


def compare(left, condition, right):
    if isinstance(left, str) or isinstance(right, str):
        if condition in ('==', '!='):
            return (str(left) == str(right)) == (condition == '==')
        return False
    close = abs(left - right) <= 1e-9 * max(1.0, abs(left), abs(right))
    if condition == '==':
        return close
    if condition == '!=':
        return not close
    if condition == '<':
        return left < right and not close
    return left > right and not close


class Trigger(object):
    """A compiled trigger setting. Raises ValueError (translated text) for an unusable setting."""

    def __init__(self, setting, database):
        self.target = str(setting.get('target') or '')
        self.condition = setting.get('condition')
        if self.condition not in CONDITIONS:
            raise ValueError(tr('Ungültige Bedingung.'))
        found = find_target(database, self.target)
        if found is None:
            raise ValueError(tr('Das Signal "%s" ist nicht in der Datenbasis.') % target_text(self.target))
        self.kind = found[0]
        text = str(setting.get('value') or '').strip()
        if not text:
            raise ValueError(tr('Bitte einen Wert angeben.'))
        self.value_text = text
        self.raw = False  # compare the raw value (value of the value table) instead of the physical one
        value = number(text)
        if self.kind == 'signal':
            _, message, signal = found
            self.identifier = database_id(message)
            if self.identifier is None:
                raise ValueError(tr('Die Nachricht "%s" hat keine gültige ID.') % message['name'])
            self.decoder = SignalDecoder(signal)
            if not self.decoder.valid:
                raise ValueError(tr('Das Signal "%s" hat kein gültiges Bitlayout.') % signal['name'])
            if value is None:
                table = dict((item.get('name', ''), js_number(item.get('value', '')))
                             for item in signal.get('values') or ())
                if text not in table or not math.isfinite(table[text]):
                    raise ValueError(tr('"%s" ist weder eine Zahl noch ein Wert der Wertetabelle.') % text)
                value, self.raw = table[text], True
            self.value = value
        else:
            self.name = found[1]
            if value is None:
                table = dict((name, js_number(raw)) for raw, name in (found[2].get('values') or {}).items())
                if text in table and math.isfinite(table[text]):
                    value = table[text]
            # a text that is no number: compared as text (only == and !=)
            if value is None and self.condition not in ('==', '!='):
                raise ValueError(tr('Mit < und > lassen sich nur Zahlen vergleichen.'))
            self.value = value if value is not None else text

    def description(self):
        return '%s %s %s' % (target_text(self.target), self.condition, self.value_text)

    def check_frames(self, messages):
        """python-can messages of the live recording: text of the first hit, None without one."""
        if self.kind != 'signal':
            return None
        for message in messages or ():
            if getattr(message, 'is_error_frame', False) or normalize_id(message.arbitration_id) != self.identifier:
                continue
            frame = Frame(0.0, '', 'Rx', message.arbitration_id, '', bytes(message.data), 0)
            decoded = self.decoder.decode(frame)
            if decoded is None:
                continue
            current = float(decoded[0]) if self.raw else decoded[1]
            if math.isfinite(current) and compare(current, self.condition, self.value):
                return '%s = %s' % (target_text(self.target), decoded[2] or fmt(decoded[1]))
        return None

    def check_environment(self, samples):
        """{name: text} of live environment values: text of the hit, None without one."""
        if self.kind != 'env' or self.name not in (samples or {}):
            return None
        text = samples[self.name]
        current = number(text) if not isinstance(self.value, str) else str(text).strip()
        if current is None:
            return None
        if compare(current, self.condition, self.value):
            return '%s = %s' % (self.name, text)
        return None


def target_groups(database):
    """Groups for the selection: [(title, [(target, name)])], messages first, then environment variables."""
    groups = []
    for message in sorted((database or {}).get('messages') or (), key=lambda item: natural_key(item['name'])):
        signals = [(signal_target(message, signal), signal['name'])
                   for signal in sorted(message.get('signals') or (), key=lambda item: natural_key(item['name']))]
        if signals:
            identifier = database_id(message)
            title = message['name'] + (' (0x%X)' % identifier if identifier is not None else '')
            groups.append((title, signals))
    variables = sorted((database or {}).get('environment') or {}, key=natural_key)
    if variables:
        groups.append((tr('Umgebungsvariablen'), [(env_target(name), name) for name in variables]))
    return groups


if tk is not None:

    class TriggerDialog(object):
        """Choice of signal or environment variable, condition and value. on_arm(setting) arms the trigger,
        on_disarm() switches it off. hint: text about what the trigger does. actions: optional
        [(key, text)] for a choice of the action (setting 'action', e.g. the device command of the oscilloscope)."""

        def __init__(self, parent, database, setting, armed, on_arm, on_disarm, hint=None, actions=None):
            self.database = database
            self.on_arm, self.on_disarm = on_arm, on_disarm
            setting = setting or {}
            window = self.window = tk.Toplevel(parent)
            apply_appearance(window)
            window.title(tr('Trigger'))
            window.minsize(420, 420)
            attach_dialog(window, parent)
            theme = Theme(window)
            body = tk.Frame(window, background=C.APP_BG)
            body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            self.target = str(setting.get('target') or '')
            self.target_label = tk.StringVar(value=target_text(self.target) or tr('(keine Auswahl)'))
            self.condition = tk.StringVar(value=setting.get('condition') if setting.get('condition') in CONDITIONS
                                          else '==')
            self.value = tk.StringVar(value=str(setting.get('value') or ''))
            self.search = tk.StringVar()
            self.actions = list(actions or ())
            keys = [key for key, _ in self.actions]
            chosen = setting.get('action') if setting.get('action') in keys else (keys[0] if keys else None)
            self.action = tk.StringVar(value=dict(self.actions).get(chosen, ''))

            # bottom first: the list gets the rest of the height
            buttons = ttk.Frame(body)
            buttons.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))
            ttk.Button(buttons, text=tr('Scharf schalten'), style='Accent.TButton', command=self.apply).pack(
                side=tk.RIGHT)
            ttk.Button(buttons, text=tr('Abbrechen'), command=self.close).pack(side=tk.RIGHT, padx=(0, 6))
            off = ttk.Button(buttons, text=tr('Trigger aus'), command=self.disarm)
            off.pack(side=tk.LEFT)
            if not armed:
                off.state(['disabled'])
            if hint is None:
                hint = tr('Ausgewertet werden die Live-Daten (Datenquelle Live mit laufender Aufzeichnung, '
                          'BLE Monitor, TRACE32). Ist die Bedingung zum ersten Mal erfüllt, startet die '
                          'Aufzeichnung des Logic Analyzers.')
            ttk.Label(body, text=hint,
                      foreground=C.MUTED, wraplength=520, justify=tk.LEFT).pack(side=tk.BOTTOM, anchor=tk.W,
                                                                                pady=(10, 0))
            form = ttk.Frame(body)
            form.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))
            ttk.Label(form, text=tr('Auslöser:')).grid(row=0, column=0, sticky=tk.W, pady=2)
            ttk.Label(form, textvariable=self.target_label, font=theme.font_title).grid(
                row=0, column=1, columnspan=2, sticky=tk.W, padx=(8, 0), pady=2)
            ttk.Label(form, text=tr('Bedingung:')).grid(row=1, column=0, sticky=tk.W, pady=2)
            ttk.Combobox(form, textvariable=self.condition, values=CONDITIONS, state='readonly', width=4).grid(
                row=1, column=1, sticky=tk.W, padx=(8, 0), pady=2)
            self.value_box = ttk.Combobox(form, textvariable=self.value, width=24)
            self.value_box.grid(row=1, column=2, sticky=tk.EW, padx=(8, 0), pady=2)
            form.columnconfigure(2, weight=1)
            if self.actions:
                ttk.Label(form, text=tr('Aktion:')).grid(row=2, column=0, sticky=tk.W, pady=2)
                ttk.Combobox(form, textvariable=self.action, values=[text for _, text in self.actions],
                             state='readonly', width=28).grid(row=2, column=1, columnspan=2, sticky=tk.W,
                                                               padx=(8, 0), pady=2)

            card, bar = theme.pane(body, tr('Signal oder Umgebungsvariable'))
            card.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            search = ttk.Frame(card, padding=(12, 8, 12, 4))
            search.pack(fill=tk.X)
            ttk.Label(search, text=tr('Suchen:')).pack(side=tk.LEFT)
            entry = ttk.Entry(search, textvariable=self.search)
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))
            frame = ttk.Frame(card, padding=(4, 0, 0, 4))
            frame.pack(fill=tk.BOTH, expand=True)
            tree = self.tree = ttk.Treeview(frame, show='tree', selectmode='browse', height=12)
            scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=scroll.set)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scroll.pack(side=tk.RIGHT, fill=tk.Y)
            tree.bind('<<TreeviewSelect>>', self.on_select)
            self.groups = target_groups(database)
            self.search.trace_add('write', lambda *args: self.fill())
            self.fill()
            self._update_values()
            window.protocol('WM_DELETE_WINDOW', self.close)
            window.bind('<Escape>', lambda event: self.close())
            window.bind('<Return>', lambda event: self.apply())
            window.geometry('560x560')
            entry.focus_set()

        def fill(self):
            tree = self.tree
            tree.delete(*tree.get_children())
            query = self.search.get().strip().casefold()
            for index, (title, members) in enumerate(self.groups):
                shown = [(target, name) for target, name in members
                         if not query or query in name.casefold() or query in title.casefold()]
                if not shown:
                    continue
                group = 'group:%d' % index
                tree.insert('', tk.END, iid=group, text=title,
                            open=bool(query) or any(target == self.target for target, _ in shown))
                for target, name in shown:
                    tree.insert(group, tk.END, iid=target, text=name)
            if not self.groups:
                tree.insert('', tk.END, iid='__empty__', text=tr('Keine Datenbasis geladen.'))
            if self.target and tree.exists(self.target):
                tree.selection_set(self.target)
                tree.see(self.target)

        def on_select(self, event=None):
            selection = self.tree.selection()
            if not selection or selection[0].startswith('group:') or selection[0] == '__empty__':
                return
            if selection[0] != self.target:
                self.target = selection[0]
                self.target_label.set(target_text(self.target))
                self._update_values()

        def _update_values(self):
            self.value_box.configure(values=value_texts(self.database, self.target))

        def apply(self):
            setting = {'target': self.target, 'condition': self.condition.get(), 'value': self.value.get().strip()}
            if self.actions:
                setting['action'] = next((key for key, text in self.actions if text == self.action.get()),
                                         self.actions[0][0])
            if not self.target:
                messagebox.showerror(tr('Trigger'), tr('Bitte ein Signal oder eine Umgebungsvariable wählen.'),
                                     parent=self.window)
                return
            try:
                Trigger(setting, self.database)
            except ValueError as error:
                messagebox.showerror(tr('Trigger'), str(error), parent=self.window)
                return
            self.close()
            self.on_arm(setting)

        def disarm(self):
            self.close()
            self.on_disarm()

        def close(self):
            self.window.destroy()
