#!/usr/bin/env python3
"""Sprache der Oberfläche (Deutsch oder Englisch).

Die Texte stehen im Code auf Deutsch und werden mit tr() übersetzt; EN enthält die englischen
Übersetzungen (Schlüssel = deutscher Text, auch mit Platzhaltern wie %s). Texte, die schon
englisch sind (z. B. im Database Editor), bleiben unverändert und stehen nicht in EN.

Umschalten zur Laufzeit (set_language): wie beim Dark Mode werden die Fenster nicht neu aufgebaut,
sondern die Texte aller vorhandenen Widgets ersetzt (Beschriftungen, Menüeinträge, Tabellenköpfe,
Fenstertitel und Textvariablen). Formatierte Texte in Textvariablen (Statuszeilen) setzt man mit
set_text(), dann werden sie beim Umschalten neu formatiert. Inhalte, die die Fenster selbst
erzeugen (Tabellenzeilen, Grafiken, Textfelder), zeichnen sie danach in language_changed() neu.

Ohne gespeicherte Sprache gilt die Sprache des Betriebssystems (system_language): Deutsch, wenn das
System auf Deutsch steht, sonst Englisch (auch wenn sie sich nicht feststellen lässt).

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import locale
import os
import plistlib
import sys

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    tk = None

LANGUAGES = (('de', 'Deutsch'), ('en', 'English'))  # Menütexte bleiben in ihrer eigenen Sprache
FALLBACK_LANGUAGE = 'en'  # if the language of the system is unknown or not supported
SETTINGS_PATH = os.path.join(os.path.expanduser('~'), '.cantrix.json')  # same file as the analyser
MAC_PREFERENCES = os.path.join(os.path.expanduser('~'), 'Library', 'Preferences', '.GlobalPreferences.plist')


def _system_locale_names():
    """Preferred languages/locales of the operating system, most preferred first (e.g. ['de-DE', 'en-US'])."""
    names = []
    if sys.platform == 'darwin':
        try:  # the language list of the system settings; LANG is often missing or 'C' for GUI programs
            with open(MAC_PREFERENCES, 'rb') as handle:
                preferences = plistlib.load(handle)
            names.extend(str(name) for name in preferences.get('AppleLanguages') or [])
            if preferences.get('AppleLocale'):
                names.append(str(preferences['AppleLocale']))
        except Exception:  # missing or unreadable file
            pass
    elif sys.platform.startswith('win'):
        try:
            import ctypes
            language_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            names.append(locale.windows_locale.get(language_id, ''))
        except Exception:
            pass
    for variable in ('LC_ALL', 'LC_MESSAGES', 'LANG', 'LANGUAGE'):
        names.extend(os.environ.get(variable, '').split(':'))
    try:
        names.append(locale.getlocale()[0] or '')
    except (ValueError, TypeError):
        pass
    return [name for name in names if name and name.split('.')[0].upper() not in ('C', 'POSIX')]


def system_language():
    """'de' if the operating system's preferred language is German, otherwise 'en'."""
    names = _system_locale_names()
    if names and names[0].replace('-', '_').lower().split('_')[0] in ('de', 'german', 'deutsch'):
        return 'de'
    return FALLBACK_LANGUAGE


DEFAULT_LANGUAGE = system_language()  # used while no language is stored

_state = {'language': DEFAULT_LANGUAGE}
_texts = {}  # name of a Tk variable -> (template, args, shown text), see set_text


def language():
    return _state['language']


def normalize_language(code):
    return code if code in dict(LANGUAGES) else DEFAULT_LANGUAGE


def load_language(path=SETTINGS_PATH):
    """Use the language stored by the analyser ('language' in ~/.cantrix.json), e.g. for a viewer
    started on its own."""
    from CAN_Common import load_settings
    set_language(load_settings(path).get('language'))


def tr(text):
    """Text in the current language; text is the German original."""
    if _state['language'] == 'en':
        return EN.get(text, text)
    return text


def _render(template, args):
    # Arguments may be functions (e.g. a number formatted for the language), called at every rendering.
    args = tuple(arg() if callable(arg) else arg for arg in args)
    return tr(template) % args if args else tr(template)


def set_text(variable, template, *args):
    """Set a Tk variable to a translated, formatted text that follows a later language switch.
    An argument can be a function without parameters; it is called again after a switch."""
    text = _render(template, args)
    variable.set(text)
    _texts[str(variable)] = (template, args, text)


def set_language(code, root=None):
    """Switch the language. With root, all existing widgets of that Tk interpreter are translated."""
    old, new = _state['language'], normalize_language(code)
    _state['language'] = new
    if root is not None and old != new and tk is not None:
        _retranslate(root._root(), old, new)


def _mapping(old, new):
    if old == new:
        return {}
    if new == 'en':
        return dict((de, en) for de, en in EN.items() if de != en)
    return dict((en, de) for de, en in EN.items() if de != en)


def keep_language(window):
    """Window whose texts in the code are English (the Database Editor): left out of the normal switch,
    its texts are translated with DE instead (English text -> German); see etr()."""
    window._can_keep_language = True


def etr(text):
    """Text of the Database Editor (the English original) in the current language."""
    if _state['language'] == 'de':
        return DE.get(text, text)
    return text


def _english_mapping(new):
    if new == 'de':
        return dict(DE)
    return dict((de, en) for en, de in DE.items())


def _english_widgets(widget):
    for child in widget.winfo_children():
        if getattr(child, '_can_keep_language', False):
            yield child
            for grandchild in _all_below(child):
                yield grandchild
        else:
            for grandchild in _english_widgets(child):
                yield grandchild


def _all_below(widget):
    for child in widget.winfo_children():
        yield child
        for grandchild in _all_below(child):
            yield grandchild


def _translatable_widgets(widget):
    for child in widget.winfo_children():
        if getattr(child, '_can_keep_language', False):
            continue
        yield child
        for grandchild in _translatable_widgets(child):
            yield grandchild


def _retranslate(master, old, new):
    # Formatted texts first (set_text), then everything with a fixed text.
    for name, (template, args, shown) in list(_texts.items()):
        try:
            current = master.getvar(name)
        except tk.TclError:
            current = None
        if current != shown:  # variable gone or set to something else meanwhile
            del _texts[name]
            continue
        text = _render(template, args)
        master.setvar(name, text)
        _texts[name] = (template, args, text)
    mapping = _mapping(old, new)
    for widget in [master] + list(_translatable_widgets(master)):
        try:
            _retranslate_widget(widget, mapping)
        except tk.TclError:
            pass
    english = _english_mapping(new)
    for widget in _english_widgets(master):
        try:
            _retranslate_widget(widget, english)
            if isinstance(widget, ttk.Notebook):
                for tab in widget.tabs():
                    text = widget.tab(tab, 'text')
                    if text in english:
                        widget.tab(tab, text=english[text])
        except tk.TclError:
            pass


def _retranslate_widget(widget, mapping):
    if isinstance(widget, (tk.Tk, tk.Toplevel)):
        title = widget.title()
        if title in mapping:
            widget.title(mapping[title])
    if isinstance(widget, tk.Menu):
        end = widget.index(tk.END)
        for index in range(end + 1 if end is not None else 0):
            if widget.type(index) in ('command', 'cascade', 'checkbutton', 'radiobutton'):
                label = widget.entrycget(index, 'label')
                if label in mapping:
                    widget.entryconfigure(index, label=mapping[label])
        return
    if isinstance(widget, ttk.Treeview):
        for column in ('#0',) + tuple(widget.tk.splitlist(widget.cget('columns'))):
            text = widget.heading(column, 'text')
            if text in mapping:
                widget.heading(column, text=mapping[text])
        return
    if isinstance(widget, (tk.Entry, ttk.Entry, tk.Spinbox, tk.Text)):
        return  # user input is never translated
    keys = widget.keys()
    if 'textvariable' in keys:
        name = str(widget.cget('textvariable'))
        if name:
            value = widget.getvar(name)
            if value in mapping:
                widget.setvar(name, mapping[value])
            return
    if 'text' in keys:
        text = str(widget.cget('text'))
        if text in mapping:
            widget.configure(text=mapping[text])


# ---------------------------------------------------------------- Database Editor: German texts

DE = {
    'Start bit': 'Startbit',
    'Length': 'Länge',
    'Description': 'Beschreibung',
    'Values': 'Werte',
    'Factor': 'Faktor',
    'Unit': 'Einheit',
    'Calculation': 'Berechnung',
    'Receivers': 'Empfänger',
    'Data type': 'Datentyp',
    'Byte order': 'Byte-Reihenfolge',
    'Signedness': 'Vorzeichen',
    'Type': 'Typ',
    'Initial value': 'Startwert',
    'Access': 'Zugriff',
    'Access nodes': 'Zugriffsknoten',
    'Environment variables': 'Umgebungsvariablen',
    'Bus not specified': 'Bus nicht angegeben',
    'Line %d of the values must look like "0 = Off".': 'Zeile %d der Werte muss wie "0 = Aus" aussehen.',
    'Cancel': 'Abbrechen',
    'No database loaded. Open one in the CANtrix main window.': 'Keine Datenbasis geladen. Öffne eine im Hauptfenster des CANtrix.',
    'No database loaded': 'Keine Datenbasis geladen',
    'Only DBC files can be edited': 'Nur DBC-Dateien lassen sich bearbeiten',
    'Nothing to undo': 'Nichts rückgängig zu machen',
    'Nothing to redo': 'Nichts wiederherzustellen',
    'Select a message, signal or variable of a DBC file': 'Nachricht, Signal oder Variable einer DBC-Datei auswählen',
    'Select a message of a DBC file': 'Nachricht einer DBC-Datei auswählen',
    'Signals': 'Signale',
    'Save the changes to %s?': 'Änderungen an %s speichern?',
    'New': 'Neu',
    'Save': 'Speichern',
    'Load': 'Laden',
    'Load database': 'Datenbasis laden',
    'CAN database': 'CAN-Datenbasis',
    'Save as…': 'Speichern unter…',
    'Choose a file name ending in %s.': 'Wähle einen Dateinamen mit der Endung %s.',
    'Choose a different file name from the loaded databases.':
        'Wähle einen anderen Dateinamen als den der geladenen Datenbasen.',
    'Undo': 'Rückgängig',
    'Redo': 'Wiederholen',
    'Messages': 'Nachrichten',
    'Search': 'Suche',
    'Show differences only': 'Nur Unterschiede anzeigen',
    'Green: added\nRed: removed\nBlue: changed\n'
    'The file with the later modification timestamp is the newer version.':
        'Grün: hinzugefügt\nRot: entfernt\nBlau: geändert\n'
        'Die Datei mit dem jüngeren Änderungszeitstempel gilt als neuer Stand.',
    'Expand all': 'Alle aufklappen',
    'Collapse all': 'Alle zuklappen',
    'New message': 'Neue Nachricht',
    'New variable': 'Neue Variable',
    'Edit…': 'Bearbeiten…',
    'New signal': 'Neues Signal',
    'Duplicate': 'Duplizieren',
    'Delete': 'Löschen',
    'Cut': 'Ausschneiden',
    'Copy': 'Kopieren',
    'Paste': 'Einfügen',
    'Bit layout': 'Bitlayout',
    'Bus structure': 'Busstruktur',
    'Analyzing database…': 'Datenbasis wird analysiert…',
    'Could not load the database.': 'Die Datenbasis konnte nicht geladen werden.',
    'Loaded %s': '%s geladen',
    '   (channel %s)': '   (Kanal %s)',
    ' (channel %s)': ' (Kanal %s)',
    'CAN ID %s': 'CAN-ID %s',
    'Length %s bytes': 'Länge %s Bytes',
    'Receiver %s': 'Empfänger %s',
    '%d variables': '%d Variablen',
    'Environment variables are not part of a CAN message.': 'Umgebungsvariablen gehören nicht zu einer CAN-Nachricht.',
    'No bit length is available for this message.': 'Für diese Nachricht ist keine Bitlänge bekannt.',
    'unassigned': 'nicht belegt',
    '  (drag: move, Shift+drag: resize)': '  (Ziehen: verschieben, Umschalt+Ziehen: Größe ändern)',
    'The bus structure will appear after a database is loaded.': 'Die Busstruktur erscheint, sobald eine Datenbasis geladen ist.',
    'Unsaved changes: %s': 'Ungespeicherte Änderungen: %s',
    'No unsaved changes': 'Keine ungespeicherten Änderungen',
    '%d databases loaded: changes apply to the file of the selection': '%d Datenbasen geladen: Änderungen gelten für die Datei der Auswahl',
    'Read only: only DBC files can be edited': 'Schreibgeschützt: nur DBC-Dateien lassen sich bearbeiten',
    'Could not read %s: %s': '%s konnte nicht gelesen werden: %s',
    'The file could not be read.': 'Die Datei konnte nicht gelesen werden.',
    'Could not save: %s': 'Speichern fehlgeschlagen: %s',
    'Saved %s': '%s gespeichert',
    'New DBC file': 'Neue DBC-Datei',
    'All files': 'Alle Dateien',
    'Could not create the file: %s': 'Die Datei konnte nicht erstellt werden: %s',
    'Created %s': '%s erstellt',
    'Save a copy of %s': 'Kopie von %s speichern',
    'Saved a copy as %s': 'Kopie gespeichert als %s',
    'Length (bytes)': 'Länge (Bytes)',
    'Add': 'Hinzufügen',
    'Edit message %s': 'Nachricht %s bearbeiten',
    'Duplicate message %s': 'Nachricht %s duplizieren',
    'Decimal or 0x…; above 0x7FF the ID is an extended ID.': 'Dezimal oder 0x…; oberhalb von 0x7FF ist die ID eine Extended-ID.',
    'Name of the sending node; empty for none.': 'Name des sendenden Knotens; leer für keinen.',
    'Length (bits)': 'Länge (Bits)',
    'Least significant bit (Intel) or most significant bit (Motorola).': 'Niederwertigstes Bit (Intel) oder höchstwertiges Bit (Motorola).',
    'Names of the receiving nodes, separated by commas.': 'Namen der empfangenden Knoten, durch Kommas getrennt.',
    'Empty, M (multiplexer) or m<number> (e.g. m1).': 'Leer, M (Multiplexer) oder m<Zahl> (z. B. m1).',
    'One value per line, e.g. 0 = Off': 'Ein Wert pro Zeile, z. B. 0 = Aus',
    'New signal in %s': 'Neues Signal in %s',
    'Edit signal %s': 'Signal %s bearbeiten',
    'Duplicate signal %s': 'Signal %s duplizieren',
    'New environment variable': 'Neue Umgebungsvariable',
    'Edit variable %s': 'Variable %s bearbeiten',
    'Duplicate variable %s': 'Variable %s duplizieren',
    'Names of the nodes that may access the variable, separated by commas.': 'Namen der Knoten, die auf die Variable zugreifen dürfen, durch Kommas getrennt.',
    'Delete the message %s with its %d signals?': 'Die Nachricht %s mit ihren %d Signalen löschen?',
    'Delete the signal %s of the message %s?': 'Das Signal %s der Nachricht %s löschen?',
    'Delete the environment variable %s?': 'Die Umgebungsvariable %s löschen?',
    '%s messages · %s signals': '%s Nachrichten · %s Signale',
    ' · %s environment variables': ' · %s Umgebungsvariablen',
}

# ---------------------------------------------------------------- English texts

EN = {
    'Hallo! Ich bin Trixie, deine CAN-Koboldin.': 'Hi! I’m Trixie, your CAN gremlin.',
    'Live-Modus gestartet': 'Live mode started',
    'Trace-Modus aktiviert': 'Trace mode enabled',
    'Konfiguration wird geladen …': 'Loading configuration …',
    'Daten werden geladen …': 'Loading data …',
    'Huch! Beim Laden ist etwas schiefgelaufen.': 'Oops! Something went wrong while loading.',
    'Alles geladen. Die CAN-Welt ist bereit!': 'All loaded. The CAN world is ready!',
    'Konfiguration geladen. Trixie ist startklar!': 'Configuration loaded. Trixie is ready!',
    'Alles ruhig in der CAN-Galaxis!': 'All quiet in the CAN galaxy!',
    'Trixie anzeigen': 'Show Trixie',
    'Trixie fragen': 'Ask Trixie',
    'Trixie fragen…': 'Ask Trixie…',
    'Hallo! Ich bin Trixie. Klick auf meine Sprechblase, wenn du etwas wissen willst.':
        "Hi! I'm Trixie. Click my speech bubble if you want to know something.",
    'Was möchtest du wissen? Ich suche in der Hilfe und in den Menüs.':
        'What would you like to know? I search the help and the menus.',
    'Einleitung': 'Introduction',
    'In der Hilfe zeigen': 'Show in help',
    'Ausführen': 'Run',
    'Menü': 'Menu',
    'Zurzeit nicht verfügbar.': 'Not available at the moment.',
    'Enter: anzeigen bzw. ausführen · Pfeiltasten: wählen · Esc: schließen':
        'Enter: show or run · arrow keys: select · Esc: close',
    'Dazu habe ich nichts gefunden.': 'Nothing found for that.',
    'Zum Beispiel: „Wie nehme ich einen Trace auf?“': 'For example: "How do I record a trace?"',
    'Dazu finde ich nichts. Frag mich mit anderen Worten!': "I can't find anything. Try asking in other words!",
    'Das geht über das Menü: %s': 'You can do that in the menu: %s',
    'Schau mal in der Hilfe unter „%s“.': 'Have a look at "%s" in the help.',
    'Arbeitsordner': 'Work folder',
    'Arbeitsordner im Finder zeigen': 'Show work folder in Finder',
    'Arbeitsordner im Explorer zeigen': 'Show work folder in Explorer',
    'Arbeitsordner im Dateimanager zeigen': 'Show work folder in file manager',
    'Arbeitsordner wählen…': 'Choose work folder…',
    'Arbeitsordner wählen': 'Choose work folder',
    'Beispiele wiederherstellen': 'Restore examples',
    'Der Arbeitsordner fehlt: %s': 'The work folder is missing: %s',
    'Die Beispiele konnten nicht kopiert werden: %s': 'The examples could not be copied: %s',
    '%s Beispieldateien kopiert nach:\n%s': '%s example files copied to:\n%s',
    'Die Beispiele liegen im Projektordner:\n%s': 'The examples are in the project folder:\n%s',
    'Alle Beispiele sind schon vorhanden in:\n%s': 'All examples are already in:\n%s',
    'Der Ordner kann nicht benutzt werden: %s': 'The folder cannot be used: %s',
    'Neuer Arbeitsordner ab dem nächsten Start:\n%s': 'New work folder from the next start:\n%s',
    'Der Arbeitsordner konnte nicht angelegt werden: %s': 'The work folder could not be created: %s',
    '%s geöffnet. Ich halte hier die Stellung!': '%s is open. I’ll hold the fort!',
    '%s ist da. Jetzt wird gearbeitet!': '%s is here. Time to get to work!',
    'Signal „%s“ hinzugefügt. Das klingt nach einem guten Fang!': 'Signal “%s” added. Nice catch!',
    'Signal „%s“ ist an Bord. Willkommen im CAN-Team!': 'Signal “%s” is on board. Welcome to the CAN team!',
    'Botschaft „%s“ hinzugefügt. Der CAN-Bus hat Post!': 'Message “%s” added. The CAN bus has mail!',
    'Neue Botschaft „%s“! Ich sortiere schon mal die Bits.': 'New message “%s”! I’ll sort the bits.',
    'Datenbasis geladen. Ich habe jedes Bit gezählt. Fast jedes.': 'Database loaded. I counted every bit. Almost every one.',
    'Trace geladen. Zeitreise-Modus: bereit!': 'Trace loaded. Time travel mode: ready!',
    'Panel geladen. Jetzt sieht die CAN-Welt schick aus!': 'Panel loaded. The CAN world looks fancy now!',
    'Konfiguration gespeichert. Meine Arbeit hier ist für heute fast getan!': 'Configuration saved. My work here is almost done for today!',
    'Frische Konfiguration! Ein unbeschriebenes Bit-Abenteuer.': 'Fresh configuration! A brand-new bit adventure.',
    'Plugin „%s“ läuft. Ich drücke die Daumen aus sicherer Entfernung.': 'Plugin “%s” is running. I’m cheering from a safe distance.',
    'Aufzeichnung läuft. Ich lausche den Bits!': 'Recording is running. I’m listening to the bits!',
    'Aufzeichnung gestoppt. Die Bits dürfen kurz verschnaufen.': 'Recording stopped. The bits can catch their breath.',
    'Trace läuft. Ich reise mit Lichtgeschwindigkeit durch die Bits!': 'Trace is playing. I’m travelling through the bits at light speed!',
    'Zeitreise pausiert. Mir war sowieso schon schwindelig.': 'Time travel paused. I was getting dizzy anyway.',
    'Live-Modus gestartet. Ohren auf: Die Bits funken!': 'Live mode started. Ears up: the bits are talking!',
    'Trace-Modus aktiviert. Zeit für eine kleine Bit-Pause.': 'Trace mode enabled. Time for a little bit break.',
    'Datenbasen-Fenster wieder da. Ich suche die Bits!': 'Database window is back. I’m hunting for bits!',
    'Datenbasen-Fenster geöffnet. Wer findet die meisten Signale?': 'Database window opened. Who can find the most signals?',
    'Trace-Auswahl wieder geöffnet. Auf zur Zeitreise!': 'Trace selection is back. Let’s time travel!',
    'Trace-Auswahl geöffnet. Mal sehen, was die Botschaften erzählen.': 'Trace selection opened. Let’s see what the messages say.',
    # CANtrix.py: menu, toolbar, status
    'Bereit': 'Ready',
    'Signalwerte': 'Signal values',
    'Hexadezimal mit 0x eingeben, z. B. 0x1F': 'Enter hexadecimal with 0x, e.g. 0x1F',
    'Leere Nachricht': 'Empty message',
    'Nachrichten hinzugefügt: %s': 'Messages added: %s',
    'Nachrichten senden': 'Send messages',
    'Nachricht hinzufügen': 'Add message',
    'Zyklisches Senden beenden': 'Stop cyclic sending',
    'ID und Daten hexadezimal. Gesendet wird nur während der Aufzeichnung (Datenquelle Live, Start). Taste: Zeichen oder Name wie F5 oder space.':
        'ID and data in hexadecimal. Messages are only sent while recording (data source Live, Start). Key: a character or a name such as F5 or space.',
    'Keine Nachrichten. „Nachricht hinzufügen“ oder Rechtsklick auf eine Zeile der Trace-Tabelle.':
        'No messages. "Add message" or right click on a row of the trace table.',
    'Zyklisch': 'Cyclic',
    'Periode': 'Period',
    'Taste': 'Key',
    'Signale…': 'Signals…',
    'Senden': 'Send',
    'Nachricht hinzugefügt: 0x%s': 'Message added: 0x%s',
    'Für diese ID gibt es keine Signale in der Datenbasis.': 'The database has no signals for this ID.',
    'Ungültige Daten (hexadezimal, Bytes)': 'Invalid data (hexadecimal bytes)',
    'Ungültige ID (hexadezimal)': 'Invalid ID (hexadecimal)',
    'Gesendet: 0x%s (%s×)': 'Sent: 0x%s (%s×)',
    'Zum Generator hinzufügen': 'Add to generator',
    'Nicht verbunden: Aufzeichnung (Datenquelle Live) starten.': 'Not connected: start the recording (data source Live).',
    'Mehr als 8 Datenbytes brauchen CAN FD (Einstellungen > CAN-Interface…).':
        'More than 8 data bytes need CAN FD (Settings > CAN interface…).',
    'Senden fehlgeschlagen: %s': 'Sending failed: %s',
    'Senden nicht bestätigt: Kein anderer Teilnehmer quittiert die Nachricht (Verkabelung, Bitrate und Abschlusswiderstände prüfen).':
        'Sending not confirmed: no other node acknowledges the message (check wiring, bit rate and termination).',
    'Senden nicht bestätigt (%s).': 'Sending not confirmed (%s).',
    'Arbitrierung: %s': 'Arbitration: %s',
    'Datenphase: %s': 'Data phase: %s',
    'Fehlerzähler Senden %d, Empfangen %d': 'Error counters transmit %d, receive %d',
    'Form-Fehler': 'Form error',
    'ACK-Fehler': 'ACK error',
    'Bit1-Fehler': 'Bit1 error',
    'Bit0-Fehler': 'Bit0 error',
    'CRC-Fehler': 'CRC error',
    'Bus-Off': 'Bus off',
    'Error-Passive': 'Error passive',
    'Datei': 'File',
    'Neue Konfiguration': 'New configuration',
    'Konfiguration laden…': 'Load configuration…',
    'Konfiguration speichern': 'Save configuration',
    'Konfiguration speichern unter…': 'Save configuration as…',
    'Datenbasis öffnen…': 'Open database…',
    'CAN-Trace öffnen…': 'Open CAN trace…',
    'Beenden': 'Quit',
    'Ansicht': 'View',
    'Hauptfenster': 'Main window',
    'Sprache': 'Language',
    'Plugins konfigurieren…': 'Configure plugins…',
    'Einstellungen': 'Settings',
    'CAN-Kanal auswählen…': 'Select CAN channel…',
    'CAN-Kanal auswählen': 'Select CAN channel',
    'CAN-Kanal': 'CAN channel',
    'Kanal %s': 'Channel %s',
    'Alle Kanäle': 'All channels',
    ' · im Trace: %s': ' · in the trace: %s',
    'CAN-Kanal: %s': 'CAN channel: %s',
    'CAN-Kanal: alle Kanäle': 'CAN channel: all channels',
    'Der Trace Viewer zeigt nur die Frames dieses Kanals.': 'The Trace Viewer only shows the frames of this channel.',
    'Hilfe': 'Help',
    'Über CANtrix': 'About CANtrix',
    'Auf Update prüfen': 'Check for updates',
    'Es wurde keine veröffentlichte Version gefunden.': 'No published version was found.',
    'Die Prüfung ist fehlgeschlagen:\n%s': 'The check failed:\n%s',
    'Ein Update ist verfügbar: Version %s\n(installiert: %s)\n\nQuellen jetzt herunterladen?': 'An update is available: version %s\n(installed: %s)\n\nDownload the sources now?',
    'Quellen speichern unter…': 'Save sources as…',
    'Ein Update ist verfügbar: Version %s\n(installiert: %s)\n\nJetzt installieren und neu starten?': 'An update is available: version %s\n(installed: %s)\n\nInstall it now and restart?',
    'Update wird geladen …': 'Downloading update …',
    'Update fehlgeschlagen': 'Update failed',
    'Das Update ist fehlgeschlagen:\n%s': 'The update failed:\n%s',
    'Das Update wurde installiert. Das Programm startet neu.': 'The update was installed. The program will restart.',
    'Der Download ist fehlgeschlagen:\n%s': 'The download failed:\n%s',
    'Die Quellen wurden gespeichert:\n%s': 'The sources were saved:\n%s',
    'Das Programm ist auf dem neuesten Stand (Version %s).': 'The program is up to date (version %s).',
    'Status & Zusammenfassung': 'Status & summary',
    'Neue Konfiguration (%s+N)': 'New configuration (%s+N)',
    'Konfiguration laden… (%s+L)': 'Load configuration… (%s+L)',
    'Konfiguration speichern (%s+S)': 'Save configuration (%s+S)',
    'Datenbasis öffnen… (%s+D)': 'Open database… (%s+D)',
    'CAN-Trace öffnen… (%s+O)': 'Open CAN trace… (%s+O)',
    'Konfiguration': 'Configuration',
    'Datenbasis': 'Database',
    'Nachrichten': 'Messages',
    'Trace-Status': 'Trace status',
    'Trace-Ereignis': 'Trace event',
    'Hinweis': 'Note',
    'Keine': 'None',
    'Alle': 'All',
    'CAN Trace Viewer – Nachrichtenauswahl': 'CAN Trace Viewer – Message selection',
    'Nachrichtenauswahl': 'Message selection',
    'Nachrichten für die Trace-Tabelle auswählen': 'Select messages for the trace table',
    '%s von %s Nachrichten angezeigt': '%s of %s messages shown',
    'Wird geladen: %s': 'Loading: %s',
    'Nicht geladen': 'Not loaded',
    ' · bekommt den Trace': ' · receives the trace',
    ' · Skript fehlt': ' · script missing',
    '%s Nachrichten · %s Signale': '%s messages · %s signals',
    '%s Frames mit Datenbasis-Nachricht': '%s frames with a database message',
    '%s Status-/Ereigniszeilen': '%s status/event lines',
    'CANtrix-Konfiguration': 'CANtrix configuration',
    'Alle Dateien': 'All files',
    'Datenbasis öffnen': 'Open database',
    'CAN-Datenbasis': 'CAN database',
    'CAN-Trace öffnen': 'Open CAN trace',
    'CAN-Trace': 'CAN trace',
    'Lade %s…': 'Loading %s…',
    'Laden fehlgeschlagen: %s': 'Loading failed: %s',
    'Geladen: %s': 'Loaded: %s',
    'Der Trace Recorder benötigt python-can (%s).\n\nInstallation: pip3 install --user python-can':
        'The Trace Recorder needs python-can (%s).\n\nInstallation: pip3 install --user python-can',
    'Speichern fehlgeschlagen:\n%s': 'Saving failed:\n%s',
    'Konfiguration gespeichert: %s': 'Configuration saved: %s',
    'Konfiguration nicht gefunden:\n%s': 'Configuration not found:\n%s',
    'Die Datei ist keine CANtrix-Konfiguration.': 'The file is not a CANtrix configuration.',
    'Plugin-Skript nicht gefunden:\n%s': 'Plugin script not found:\n%s',
    'Das Plugin "%s" braucht einen Trace.\nBitte zuerst einen CAN-Trace öffnen.':
        'The plugin "%s" needs a trace.\nPlease open a CAN trace first.',
    'Die Argumente des Plugins sind ungültig (%s).': 'The arguments of the plugin are invalid (%s).',
    'Plugin gestartet: %s': 'Plugin started: %s',
    'Konfiguration laden': 'Load configuration',
    'Laden fehlgeschlagen:\n%s': 'Loading failed:\n%s',
    'Konfiguration geladen: %s': 'Configuration loaded: %s',
    'Nicht gefunden:\n%s': 'Not found:\n%s',
    'Fehler: tkinter ist in dieser Python-Installation nicht verfügbar.':
        'Error: tkinter is not available in this Python installation.',
    'CAN-Datenbasen und CAN-Traces analysieren.': 'Analyse CAN databases and CAN traces.',
    'Konfiguration (.canconfig), die beim Start geladen wird': 'Configuration (.canconfig) to load on start',
    'CAN-Datenbasis (DBC, ARXML, HTML)': 'CAN database (DBC, ARXML, HTML)',
    'CAN-Trace (ASC, TRC, LOG, TXT)': 'CAN trace (ASC, TRC, LOG, TXT)',

    # CAN_Plugins.py
    'Startet…': 'Starting…',
    'Abbrechen': 'Cancel',
    'Ausgabe': 'Output',
    '(Ordner: %s)': '(folder: %s)',
    'Start fehlgeschlagen: %s': 'Start failed: %s',
    'Start fehlgeschlagen': 'Start failed',
    'Läuft…': 'Running…',
    'Beendet mit Code %d': 'Finished with code %d',
    'Fertig': 'Done',
    'Beendet mit Fehler (Code %d)': 'Finished with error (code %d)',
    'Wird abgebrochen…': 'Cancelling…',
    'Das Plugin läuft noch. Abbrechen und Fenster schließen?':
        'The plugin is still running. Cancel it and close the window?',
    'Plugins sind Python-Skripte im Ordner %s': 'Plugins are Python scripts in the folder %s',
    'Neues Plugin': 'New plugin',
    'Plugin bearbeiten': 'Edit plugin',
    'Konfigurierte Plugins': 'Configured plugins',
    'Skript': 'Script',
    'Argumente': 'Arguments',
    'Auswählen…': 'Choose…',
    'Optional, z. B. --serve. Mit {trace} wird der Trace an dieser Stelle eingesetzt, sonst am Ende.':
        'Optional, e.g. --serve. {trace} is replaced by the trace, otherwise it is added at the end.',
    'Trace übergeben': 'Pass the trace',
    'Live-Modus': 'Live mode',
    'Ohne Trace': 'Without trace',
    'Modus': 'Mode',
    ' · Live-Modus': ' · live mode',
    'Im Live-Modus erhält das Plugin die Botschaften der Aufzeichnung und das Argument --live.':
        'In live mode the plugin receives the messages of the recording and the argument --live.',
    'Wartet auf Aufzeichnung…': 'Waiting for a recording…',
    'Live: empfängt Botschaften…': 'Live: receiving messages…',
    'Aufzeichnung beendet, Plugin schließt ab…': 'Recording ended, the plugin is finishing…',
    'Hinweis: Die ersten %d Botschaften der Aufzeichnung sind nicht mehr vorhanden.':
        'Note: the first %d messages of the recording are no longer available.',
    'Neu': 'New',
    'Entfernen': 'Remove',
    'Schließen': 'Close',
    'Hinzufügen': 'Add',
    'Übernehmen': 'Apply',
    'Plugin-Skripte auswählen': 'Choose plugin scripts',
    'Python-Skript': 'Python script',
    'Hinzugefügt: %s – Name, Argumente und Modus lassen sich hier ändern (Übernehmen).':
        'Added: %s – name, arguments and the mode can be changed here (Apply).',
    'Nicht hinzugefügt (nur .py-Dateien):\n%s': 'Not added (only .py files):\n%s',
    'Bitte ein Skript auswählen.': 'Please choose a script.',
    'Plugins müssen Python-Skripte (.py) sein.': 'Plugins must be Python scripts (.py).',
    'Skript nicht gefunden:\n%s': 'Script not found:\n%s',
    'Die Argumente sind ungültig (%s).': 'The arguments are invalid (%s).',
    'Plugin hinzugefügt: %s – Name, Argumente und Modus lassen sich jetzt noch ändern (Übernehmen).':
        'Plugin added: %s – name, arguments and the mode can still be changed now (Apply).',
    'Plugin geändert: %s': 'Plugin changed: %s',
    'Plugin entfernt: %s': 'Plugin removed: %s',

    # CAN_Info.py
    '%s konnte nicht gelesen werden:\n%s': '%s could not be read:\n%s',
    'Fehler beim Lesen von %s': 'Error reading %s',
    'Inhalt': 'Contents',
    'Speichern unter…': 'Save as…',
    'Trace speichern unter': 'Save trace as',
    'In Zwischenablage kopieren': 'Copy to clipboard',
    'Trace wird kopiert…': 'Copying trace…',
    'Trace in die Zwischenablage kopiert (%s Frames).': 'Trace copied to clipboard (%s frames).',
    'Kopieren fehlgeschlagen: %s': 'Copy failed: %s',
    'Wird gespeichert: %s': 'Saving: %s',
    'Trace gespeichert (%s, %s Frames): %s': 'Trace saved (%s, %s frames): %s',
    'Speichern fehlgeschlagen: %s': 'Saving failed: %s',
    'Unbekanntes Dateiformat: %s': 'Unknown file format: %s',
    'Kein Trace geladen.': 'No trace loaded.',

    # CAN_Databases.py (several databases)
    'Datenbasen': 'Databases',
    'Datenbasen…': 'Databases…',
    'Datenbasen… (%s+D)': 'Databases… (%s+D)',
    'Datenbasen: DBC, ARXML oder HTML-Message-Catalogue': 'Databases: DBC, ARXML or HTML message catalogue',
    'Geladene Datenbasen': 'Loaded databases',
    'Neue Datenbasis': 'New database',
    'Datenbasis bearbeiten': 'Edit database',
    'Pfad': 'Path',
    'Datei fehlt': 'File missing',
    'Bitte eine Datei auswählen.': 'Please choose a file.',
    'Datei nicht gefunden:\n%s': 'File not found:\n%s',
    'Datenbasen auswählen': 'Choose databases',
    'Datenbasen müssen DBC-, ARXML- oder HTML-Dateien sein:\n%s': 'Databases must be DBC, ARXML or HTML files:\n%s',
    'Diese Datenbasis ist für diesen Kanal schon vorhanden:\n%s':
        'This database is already there for this channel:\n%s',
    'Hinzugefügt: %s – der CAN-Kanal lässt sich hier ändern (Übernehmen).':
        'Added: %s – the CAN channel can be changed here (Apply).',
    'Mit CAN-Kanal gilt die Datenbasis nur für die Frames dieses Kanals und hat dort Vorrang; mit "Alle Kanäle" '
    'für alle Frames.':
        'With a CAN channel the database applies only to the frames of this channel and takes precedence there; '
        'with "All channels" to all frames.',
    'Datenbasis hinzugefügt: %s': 'Database added: %s',
    'Datenbasis geändert: %s': 'Database changed: %s',
    'Datenbasis entfernt: %s': 'Database removed: %s',
    ' · Kanal %s': ' · channel %s',
    ' · nicht geladen': ' · not loaded',
    'nicht geladen': 'not loaded',
    'wird geladen…': 'loading…',

    # CAN_Traces.py (several traces combined into one)
    'CAN-Traces': 'CAN traces',
    'CAN-Traces…': 'CAN traces…',
    'CAN-Traces… (%s+O)': 'CAN traces… (%s+O)',
    'Geladene Traces': 'Loaded traces',
    'Neuer Trace': 'New trace',
    'Trace bearbeiten': 'Edit trace',
    'CAN-Traces auswählen': 'Choose CAN traces',
    'Dieser Trace ist schon vorhanden:\n%s': 'This trace is already there:\n%s',
    'Die Traces werden über ihre Startzeit zu einem Trace zusammengeführt.':
        'The traces are combined into one trace by their start times.',
    'Traces mit Startzeit werden über die absolute Zeit ausgerichtet; ein Trace ohne Startzeit schließt an den '
    'vorherigen in der Liste an.':
        'Traces with a start time are aligned by the absolute time; a trace without a start time follows the '
        'previous one in the list.',
    'Hinzugefügt: %s': 'Added: %s',
    'Trace hinzugefügt: %s': 'Trace added: %s',
    'Trace geändert: %s': 'Trace changed: %s',
    'Trace entfernt: %s': 'Trace removed: %s',
    ' · ab %s s': ' · from %s s',
    'Zusammengeführt: %s Traces, Start %s': 'Combined: %s traces, start %s',
    'Der zusammengeführte Trace konnte nicht geschrieben werden:\n%s': 'The combined trace could not be written:\n%s',
    'CAN-Trace (ASC, BLF, MF4, TRC, LOG, CSV, PCAP, VSB …); mehrfach angeben für mehrere Traces, die zu einem '
    'zusammengeführt werden':
        'CAN trace (ASC, BLF, MF4, TRC, LOG, CSV, PCAP, VSB …); give it several times for several traces, which are '
        'combined into one',
    'CAN-Datenbasis (DBC, ARXML, HTML); mehrfach angeben für mehrere Datenbasen':
        'CAN database (DBC, ARXML, HTML); give it several times for several databases',
    'Uhrzeit': 'Time of day',
    'Beschreibung': 'Description',
    'CAN-Fehler': 'CAN errors',
    'Löschen': 'Clear',
    'Der gewählte Bereich enthält keine Frames.': 'The selected range contains no frames.',
    'Datenquelle Live – Klick: Trace': 'Data source Live – click: Trace',
    'Datenquelle Trace – Klick: Live': 'Data source Trace – click: Live',
    'Werkzeuge': 'Tools',
    'Messung': 'Measurement',
    'CAN-Interface…': 'CAN interface…',
    'Konfiguration bearbeiten…': 'Edit configuration…',
    'Quellen': 'Sources',
    'Panels der Konfiguration': 'Panels of the configuration',
    'Hinzufügen…': 'Add…',
    'Fenster öffnen': 'Open window',
    'Offen': 'Open',
    'Geschlossen': 'Closed',
    'Ein geschlossenes Panel-Fenster bleibt in der Konfiguration; "Entfernen" nimmt es heraus.':
        'A closed panel window stays in the configuration; "Remove" takes it out.',
    'Panel entfernt: %s': 'Panel removed: %s',
    'Eingänge der Live-Aufzeichnung': 'Inputs of the live recording',
    'Vector I/O, Shelly The Pill und TRACE32 gehören zur Konfiguration, das CAN-Interface gilt für alle '
    'Konfigurationen.': 'Vector I/O, Shelly The Pill and TRACE32 belong to the configuration, the CAN interface '
                       'applies to all configurations.',
    'Quellen der Live-Aufzeichnung: CAN-Interface, Vector I/O, Shelly The Pill, TRACE32':
        'Sources of the live recording: CAN interface, Vector I/O, Shelly The Pill, TRACE32',
    'Einstellen…': 'Configure…',
    'Änderungen gelten sofort und kommen mit "Konfiguration speichern" in die Datei.':
        'Changes apply right away and go into the file with "Save configuration".',
    'kein Port': 'no port',
    'Nicht eingerichtet': 'Not set up',
    '%s · Seriennummer %s · %s Ein-/Ausgänge': '%s · serial number %s · %s inputs/outputs',
    '%s · %s Eingänge': '%s · %s inputs',
    'Einstellungen im Trace Viewer': 'Settings in the Trace Viewer',
    'Keine Variablen': 'No variables',
    '%s · %s Elemente': '%s · %s elements',
    'Die Konfiguration „%s“ wurde geändert.\n\nÄnderungen speichern?':
        'The configuration “%s” was changed.\n\nSave the changes?',
    'TRACE32': 'TRACE32',
    'TRACE32-Variablen': 'TRACE32 variables',
    'TRACE32 Host': 'TRACE32 host',
    'TRACE32-Paket fehlt: lauterbach-trace32-rcl.': 'TRACE32 package is missing: lauterbach-trace32-rcl.',
    'TRACE32 Verbindung fehlgeschlagen: %s': 'TRACE32 connection failed: %s',
    'TRACE32 verbindet …': 'Connecting to TRACE32…',
    'TRACE32 verbunden (%s:%s), %d Variablen': 'TRACE32 connected (%s:%s), %d variables',
    'TRACE32 getrennt': 'TRACE32 disconnected',
    'Watch-Datei öffnen…': 'Open watch file…',
    'TRACE32-Datenbasis konnte nicht erstellt werden: %s': 'Could not create the TRACE32 database: %s',
    'Der gewählte Bereich enthält keine Daten.': 'The selected range contains no data.',
    'Umgebungsvariablen ohne CAN-Frames können nur als ASC gespeichert werden.':
        'Environment variables without CAN frames can only be saved as ASC.',
    'Keine VAR.ADDWATCH-Einträge gefunden.': 'No VAR.ADDWATCH entries found.',
    'Ungültige Symbolgröße: %s': 'Invalid symbol size: %s',
    'Skalar: %s | Array/Struktur: %s': 'Scalar: %s | Array/structure: %s',
    'Port': 'Port',
    'Intervall (ms)': 'Interval (ms)',
    'Variablen (eine pro Zeile oder mit Komma getrennt)': 'Variables (one per line or comma separated)',
    'Port und Intervall (mindestens 10 ms) müssen Zahlen sein.': 'Port and interval (at least 10 ms) must be numbers.',
    '%s CAN-Fehler (Error Frames)': '%s CAN errors (error frames)',
    'Digitale und analoge Signale': 'Digital and analog signals',
    'Umgebungsvariablen': 'Environment variables',
    'Zurücksetzen': 'Reset',
    'Der Trace enthält keine Startzeit, die absolute Zeit ist unbekannt.':
        'The trace contains no start time, the absolute time is unknown.',
    'Startzeit: %.3f s': 'Start time: %.3f s',
    'Endzeit: %.3f s': 'End time: %.3f s',

    # CAN_TraceViewer.py
    '%s s · %s := %s (Umgebungsvariable)': '%s s · %s := %s (environment variable)',
    'Keine CAN-Datenzeilen in "%s" erkannt. Unterstützt werden Vector ASC und BLF, ASAM MDF4, PCAN-View TRC, '
    'BUSMASTER, candump, SLCAN, CSV und PCAP/PCAPNG.':
        'No CAN data lines found in "%s". Supported are Vector ASC and BLF, ASAM MDF4, PCAN-View TRC, BUSMASTER, '
        'candump, SLCAN, CSV and PCAP/PCAPNG.',
    'Keine CAN-Frames in "%s" (%s) gefunden.': 'No CAN frames found in "%s" (%s).',
    'Die %s-Datei "%s" ist beschädigt (%s).': 'The %s file "%s" is damaged (%s).',

    # CAN_TraceFormats.py
    'Keine MDF-Datei.': 'Not an MDF file.',
    'Nur MDF 4 (.mf4) wird unterstützt, nicht MDF 3.': 'Only MDF 4 (.mf4) is supported, not MDF 3.',
    'Die MDF-Datei ist beschädigt (ungültiger Verweis auf Position %s).':
        'The MDF file is damaged (invalid link to position %s).',
    'Die PCAP-Datei enthält keine SocketCAN-Frames (Link-Typ %s).':
        'The PCAP file contains no SocketCAN frames (link type %s).',
    'Nicht unterstützte VSB-Version: %s.': 'Unsupported VSB version: %s.',
    'Keine python-can-Datenbank (%s).': 'Not a python-can database (%s).',
    'Die Trace-Datei ist größer als 200 MB.': 'The trace file is larger than 200 MB.',
    '%s Frames': '%s frames',
    '%s Werte': '%s values',
    '%s Variablen': '%s variables',
    '%s Nachrichten': '%s messages',
    '%s Frames · Kanal %s': '%s frames · channel %s',
    '%s Nachrichten · Kanal %s': '%s messages · channel %s',
    'Lade Dateien…': 'Loading files…',
    'Vollbild': 'Full screen',
    'Geteilte Ansicht': 'Split view',
    'Fixed-Position': 'Fixed-Position',
    'Doppelklick auf Nachricht: Signale · Doppelklick auf Signal oder Klick in Spalte „Grafik“: Grafik an/aus · '
    'Doppelklick in Spalte „Bemerkung“: bearbeiten':
        'Double-click a message: signals · Double-click a signal or click in the “Graph” column: graph on/off · '
        'Double-click in the “Remark” column: edit',
    'Bemerkung': 'Remark',
    'Bemerkungen': 'Remarks',
    'Bemerkung bearbeiten…': 'Edit remark…',
    'Bemerkung löschen': 'Delete remark',
    'Trigger': 'Trigger',
    'Trigger: Aufzeichnung starten, wenn ein CAN-Signal oder eine Umgebungsvariable eine Bedingung erfüllt…':
        'Trigger: start the recording when a CAN signal or an environment variable meets a condition…',
    'Trigger aus': 'Trigger off',
    'Trigger ausgeschaltet: %s': 'Trigger switched off: %s',
    'Warte auf Trigger: %s': 'Waiting for trigger: %s',
    'Getriggert (%s): Aufzeichnung wird gestartet …': 'Triggered (%s): starting the recording …',
    'Scharf schalten': 'Arm',
    'Aktion:': 'Action:',
    'Trigger…': 'Trigger…',
    '⚡ Trigger': '⚡ Trigger',
    'Warte auf Trigger: %s → %s': 'Waiting for trigger: %s → %s',
    'Getriggert (%s): %s ausgeführt.': 'Triggered (%s): %s executed.',
    'Getriggert (%s): Gerätebefehl wird gesendet …': 'Triggered (%s): sending the device command …',
    'Getriggert (%s), aber kein Oszilloskop verbunden.': 'Triggered (%s), but no oscilloscope is connected.',
    'Getriggert (%s), das Oszilloskop war aber beschäftigt.': 'Triggered (%s), but the oscilloscope was busy.',
    'Trigger: Gerätebefehl ausführen, wenn ein CAN-Signal oder eine Umgebungsvariable eine Bedingung erfüllt…':
        'Trigger: run a device command when a CAN signal or an environment variable meets a condition…',
    'Ausgewertet werden die Live-Daten (Datenquelle Live mit laufender Aufzeichnung, BLE Monitor, TRACE32). Ist '
    'die Bedingung zum ersten Mal erfüllt, führt das Oszilloskop die Aktion aus.':
        'The live data is evaluated (data source Live with a running recording, BLE Monitor, TRACE32). When the '
        'condition is met for the first time, the oscilloscope runs the action.',
    'Auslöser:': 'Trigger source:',
    'Bedingung:': 'Condition:',
    'Suchen:': 'Search:',
    'Signal oder Umgebungsvariable': 'Signal or environment variable',
    '(keine Auswahl)': '(nothing selected)',
    'Keine Datenbasis geladen.': 'No database loaded.',
    'Ausgewertet werden die Live-Daten (Datenquelle Live mit laufender Aufzeichnung, BLE Monitor, TRACE32). Ist '
    'die Bedingung zum ersten Mal erfüllt, startet die Aufzeichnung des Logic Analyzers.':
        'The live data is evaluated (data source Live with a running recording, BLE Monitor, TRACE32). When the '
        'condition is met for the first time, the Logic Analyzer starts recording.',
    'Bitte ein Signal oder eine Umgebungsvariable wählen.': 'Please choose a signal or an environment variable.',
    'Bitte einen Wert angeben.': 'Please enter a value.',
    'Ungültige Bedingung.': 'Invalid condition.',
    'Das Signal "%s" ist nicht in der Datenbasis.': 'The signal "%s" is not in the database.',
    'Die Nachricht "%s" hat keine gültige ID.': 'The message "%s" has no valid ID.',
    'Das Signal "%s" hat kein gültiges Bitlayout.': 'The signal "%s" has no valid bit layout.',
    '"%s" ist weder eine Zahl noch ein Wert der Wertetabelle.': '"%s" is neither a number nor a value of the value table.',
    'Mit < und > lassen sich nur Zahlen vergleichen.': 'Only numbers can be compared with < and >.',
    'Bemerkung gespeichert: %s': 'Remark saved: %s',
    'Bemerkungen nicht gespeichert: %s': 'Remarks not saved: %s',
    'Bemerkung geändert, sie wird mit „Speichern unter…“ gespeichert.':
        'Remark changed, it is saved with “Save as…”.',
    'Zeit [s]': 'Time [s]',
    'Kanal': 'Channel',
    'Nachricht': 'Message',
    'Daten': 'Data',
    'Anzahl': 'Count',
    'Grafik': 'Graph',
    'Einheit': 'Unit',
    'Signalauswahl': 'Signal selection',
    'CAN Graph Viewer – Signalauswahl': 'CAN Graph Viewer – Signal selection',
    'Signale für die Grafik auswählen': 'Select signals for the graph',
    'Signale': 'Signals',
    '%s von %s Signalen in der Grafik': '%s of %s signals in the graph',
    'Fenster': 'Window',
    'Klick: Cursor (mit 2. Cursor: der nähere) · Rechtsklick: Menü (Kopieren, 2. Cursor) · Mausrad und Ziehen: Zoom in der '
    'gewählten Achse · Shift+Mausrad: andere Achse':
        'Click: cursor (with 2nd cursor: the nearer one) · Right click: menu (copy, 2nd cursor) · Mouse wheel and drag: zoom '
        'the selected axis · Shift+mouse wheel: other axis',
    '2. Cursor': '2nd cursor',
    'Fehlerwerte rot hinterlegen': 'Highlight error values in red',
    'Werkzeuge: Generator, Logic Analyzer, BLE Monitor, Oszilloskop': 'Tools: Generator, Logic Analyzer, BLE Monitor, Oscilloscope',
    'CAN-Kanal für Trace Viewer und Panel Viewer': 'CAN channel for Trace Viewer and Panel Viewer',
    'Abspielen anhalten': 'Pause playback',
    'Trace abspielen': 'Play trace',
    'Spalten ▾': 'Columns ▾',
    'Zeilen ▾': 'Rows ▾',
    'TRACE32 (nur Live)': 'TRACE32 (live only)',
    'Aufzeichnung löschen': 'Clear recording',
    'Nur im Zustand Live (Datenquelle im Hauptfenster)': 'Only in the state Live (data source in the main window)',
    'Kein Trace zum Abspielen geladen (Datei > CAN-Traces…)': 'No trace loaded to play (File > CAN traces…)',
    'Der Scan läuft bereits': 'The scan is already running',
    'Kein Scan aktiv': 'No scan running',
    'Noch keine Pakete': 'No packets yet',
    'Bitte warten, es wird noch gearbeitet': 'Please wait, still working',
    'Nicht während der Aufzeichnung': 'Not while recording',
    'Keine Aufzeichnung aktiv': 'No recording running',
    'Noch keine Aufzeichnung geladen': 'No recording loaded yet',
    'Befehl suchen…': 'Find command…',
    'Befehl suchen': 'Find command',
    'Enter: ausführen · Pfeiltasten: wählen · Esc: schließen': 'Enter: run · arrow keys: select · Esc: close',
    'Kein Befehl gefunden': 'No command found',
    '„%s“ ist zurzeit nicht verfügbar.': '"%s" is not available at the moment.',
    'Erste Schritte': 'First steps',
    'Aktive Quellen': 'Active sources',
    '%s: scharf – %s': '%s: armed – %s',
    '%s: aus': '%s: off',
    '%s: Fenster geschlossen': '%s: window closed',
    'Alle Trigger ausschalten': 'Switch all triggers off',
    'Datenbasis hinzufügen': 'Add database',
    'DBC, ARXML oder HTML': 'DBC, ARXML or HTML',
    'Trace öffnen': 'Open trace',
    'ASC, BLF, MF4, TRC, candump und mehr': 'ASC, BLF, MF4, TRC, candump and more',
    'Demo-Konfiguration laden': 'Load demo configuration',
    'Beispiel mit Datenbasis, Trace und Panel': 'Example with database, trace and panel',
    'Tipp: %s+K sucht jeden Befehl, z. B. „Kanal“ oder „Dark Mode“.': 'Tip: %s+K finds every command, e.g. "channel" or "Dark Mode".',
    'Ansicht umbenennen…': 'Rename view…',
    'Ansicht umbenennen': 'Rename view',
    'Name der Ansicht (leer: nur die Nummer)': 'Name of the view (empty: number only)',
    'Zeitachse einpassen (Fit X)': 'Fit time axis (Fit X)',
    'Werteachse einpassen (Fit Y)': 'Fit value axis (Fit Y)',
    'Beide Achsen einpassen (Fit all)': 'Fit both axes (Fit all)',
    'Mausrad und Ziehen zoomen die Zeitachse': 'Mouse wheel and dragging zoom the time axis',
    'Mausrad und Ziehen zoomen die Werteachse': 'Mouse wheel and dragging zoom the value axis',
    'Bitte warten, es wird noch geladen…': 'Please wait, still loading…',
    '%s Datenbank-Nachrichten geladen': '%s database messages loaded',
    'Dateien geladen': 'Files loaded',
    '%s Trace-Frames analysiert': '%s trace frames analysed',
    'Keine passenden Trace-Nachrichten.': 'No matching trace messages.',
    'Keine passenden Datenbasis-Signale im Trace gefunden.': 'No matching database signals found in the trace.',
    'Lade Trace und Datenbasis.': 'Load a trace and a database.',
    'Keine Treffer.': 'No matches.',
    'Über „Signalauswahl“ Signale auswählen, um den Verlauf anzuzeigen':
        'Select signals with “Signal selection” to show their values',
    'Trace und Datenbasis laden': 'Load a trace and a database',
    'CAN-Traces mit einer CAN-Datenbasis analysieren.': 'Analyse CAN traces with a CAN database.',
    'Trace-Datei (ASC, TRC, LOG, TXT), die beim Start geladen wird': 'Trace file (ASC, TRC, LOG, TXT) to load on start',
    'CAN-Datenbasis (DBC, ARXML, HTML), die beim Start geladen wird':
        'CAN database (DBC, ARXML, HTML) to load on start',

    # CAN_TraceRecorder.py
    'Kein CAN-Interface': 'No CAN interface',
    'Läuft ohne CAN-Interface': 'Running without CAN interface',
    'Kein CAN-Interface eingestellt (Einstellungen > CAN-Interface…).': 'No CAN interface selected (Settings > CAN interface…).',
    'Kein CAN-Interface: aufgezeichnet werden nur Umgebungsvariablen (Shelly, BLE, TRACE32).': 'No CAN interface: only environment variables are recorded (Shelly, BLE, TRACE32).',
    'Ohne CAN-Interface zeichnet Start nur Umgebungsvariablen auf (Shelly The Pill, BLE Monitor, TRACE32).': 'Without a CAN interface, Start records only environment variables (Shelly The Pill, BLE Monitor, TRACE32).',
    'Typ': 'Type',
    'Datenquelle': 'Data source',
    'Panel Größe immer optimal': 'Always fit panel size',
    'Gedockte Ansicht': 'Docked view',
    'Verbindung fehlgeschlagen: %s': 'Connection failed: %s',
    'Gerät %s, ': 'device %s, ',
    'CAN FD (%s / %s Bit/s)': 'CAN FD (%s / %s bit/s)',
    'CAN %s Bit/s': 'CAN %s bit/s',
    'Verbunden: %sKanal %s, %s': 'Connected: %schannel %s, %s',
    'Empfang fehlgeschlagen: %s': 'Receiving failed: %s',
    'Getrennt': 'Disconnected',
    'Nicht verbunden': 'Not connected',
    'Verbindung': 'Connection',
    'Keine Sigrok-Datei (Eintrag "metadata" fehlt).': 'Not a Sigrok file (entry "metadata" is missing).',
    'Die Sigrok-Datei enthält keine Abtastrate.': 'The Sigrok file has no sample rate.',
    'Die Sigrok-Datei enthält keine Messdaten.': 'The Sigrok file contains no samples.',
    'Stuff-Fehler': 'Stuff error',
    'Stuff-Fehler (festes Stuff-Bit)': 'Stuff error (fixed stuff bit)',
    'Start of Frame': 'Start of frame',
    'Identifier: %d (0x%X)': 'Identifier: %d (0x%X)',
    'IDE: 0 (Standard-ID)': 'IDE: 0 (standard ID)',
    'IDE: 1 (Extended-ID)': 'IDE: 1 (extended ID)',
    'Full ID (29 Bit): %d (0x%X)': 'Full ID (29 bit): %d (0x%X)',
    'BRS: 1 (Datenphase schneller)': 'BRS: 1 (faster data phase)',
    'DLC: %d (%d Datenbytes)': 'DLC: %d (%d data bytes)',
    'Datenbyte %d: 0x%02X': 'Data byte %d: 0x%02X',
    'Stuff-Zähler: %d (Parität %d)': 'Stuff count: %d (parity %d)',
    'CRC-%d: 0x%X': 'CRC-%d: 0x%X',
    'CRC-15: 0x%X': 'CRC-15: 0x%X',
    'CRC-Delimiter': 'CRC delimiter',
    'Form-Fehler: CRC-Delimiter': 'Form error: CRC delimiter',
    'ACK-Slot: dominant (bestätigt)': 'ACK slot: dominant (acknowledged)',
    'ACK-Slot: rezessiv (nicht bestätigt)': 'ACK slot: recessive (not acknowledged)',
    'ACK-Delimiter': 'ACK delimiter',
    'Form-Fehler: ACK-Delimiter': 'Form error: ACK delimiter',
    'Form-Fehler: EOF': 'Form error: EOF',
    'End of Frame': 'End of frame',
    'Fehler': 'Error',
    'Die Abtastrate (%s MHz) ist für diese Bitrate zu niedrig (mindestens %d Abtastwerte je Bit).': 'The sample rate (%s MHz) is too low for this bit rate (at least %d samples per bit).',
    'Stuff-Bit': 'Stuff bit',
    'Bit': 'Bit',
    'Datenphase': 'data phase',
    'Signale aufzeichnen und anzeigen': 'Record and show signals',
    'Das Textfeld neben einem Kanal ist seine Bezeichnung.': 'The text field next to a channel is its label.',
    'Kanäle…': 'Channels…',
    'CAN-Kanal:': 'CAN channel:',
    'Kanalauswahl': 'Channel selection',
    'Analog': 'Analog',
    'Digital': 'Digital',
    'Analog: höchstens 400 / 240 / 160 kHz bei 1 / 2 / 3 Kanälen.': 'Analog: at most 400 / 240 / 160 kHz with 1 / 2 / 3 channels.',
    # Cursor im Logic Analyzer
    'Cursor A und B ein/aus (ziehen zum Verschieben, Rechtsklick zum Setzen)': 'Cursors A and B on/off (drag to move, right click to set)',
    'Cursor A hierher': 'Move cursor A here',
    'Cursor B hierher': 'Move cursor B here',
    'Cursor ausblenden': 'Hide cursors',
    # Export in den Trace (CAN_LogicExport.py, CAN_LogicAnalyzer.py)
    'Kanäle als Umgebungsvariablen in den Trace exportieren…': 'Export channels as environment variables to the trace…',
    'In den Trace exportieren': 'Export to the trace',
    'Kanäle → Umgebungsvariablen': 'Channels → environment variables',
    'Umgebungsvariable': 'Environment variable',
    'Bereich:': 'Range:',
    'Ganze Aufzeichnung': 'Whole recording',
    'Sichtbarer Bereich': 'Visible range',
    'Zwischen Cursor A und B': 'Between cursors A and B',
    'Analog: Mindeständerung (V):': 'Analog: minimum change (V):',
    'Messbeginn:': 'Start of measurement:',
    'aus der Aufzeichnung': 'from the recording',
    'geschätzt aus der Dateizeit': 'estimated from the file time',
    'Der Trace wird mit den CAN-Traces über den Messbeginn zusammengeführt.': 'The trace is combined with the CAN traces by the start of measurement.',
    'Exportieren': 'Export',
    'Ungültiger Name der Umgebungsvariable: "%s" (Buchstaben, Ziffern und _, höchstens 32 Zeichen, nicht mit einer Ziffer beginnen).': 'Invalid name of the environment variable: "%s" (letters, digits and _, at most 32 characters, not starting with a digit).',
    'Der Name "%s" ist doppelt.': 'The name "%s" is used twice.',
    'Die Mindeständerung muss eine Zahl ab 0 sein.': 'The minimum change must be a number from 0.',
    'Messbeginn bitte als TT.MM.JJJJ hh:mm:ss.mmm angeben.': 'Please enter the start of measurement as DD.MM.YYYY hh:mm:ss.mmm.',
    'Zu viele Werte für den Trace (über %s). Bitte einen kleineren Bereich wählen oder bei analogen Kanälen eine größere Mindeständerung.': 'Too many values for the trace (over %s). Please choose a smaller range or, for analog channels, a larger minimum change.',
    'Exportiere in den Trace …': 'Exporting to the trace …',
    'Export fehlgeschlagen: %s': 'Export failed: %s',
    '%s Werte exportiert: %s': '%s values exported: %s',
    'Exportiert:\n%s\n%s': 'Exported:\n%s\n%s',
    # Saleae Logic (CAN_Saleae.py, CAN_LogicAnalyzer.py)
    'Aufzeichnungen': 'Recordings',
    'Logic-2-Export (Saleae)': 'Logic 2 export (Saleae)',
    'Logic-2-Aufzeichnung (Saleae)': 'Logic 2 capture (Saleae)',
    'In der Logic-2-Aufzeichnung stehen keine Kanaldateien (meta.json Version %s, Inhalt: %s).': 'The Logic 2 capture contains no channel files (meta.json version %s, contents: %s).',
    'Nicht lesbar: %s': 'Not readable: %s',
    'Diese Kanäle fehlen: %s. Logic 2 war nicht erreichbar (%s).': 'These channels are missing: %s. Logic 2 could not be reached (%s).',
    'Bereich wählen': 'Choose range',
    'Die Aufzeichnung dauert %s s. Bei %s MHz passen höchstens %s s in den Speicher. Bitte den Bereich wählen, der geladen wird.': 'The recording lasts %s s. At %s MHz at most %s s fit into the memory. Please choose the range to be loaded.',
    'Überblick': 'Overview',
    'Start (s):': 'Start (s):',
    'Länge (s):': 'Length (s):',
    'Erste Flanke': 'First edge',
    'Anfang': 'Beginning',
    'Bereich laden': 'Load range',
    'Geladen wird %s s bis %s s.': 'Loaded: %s s to %s s.',
    'Uhrzeit: %s': 'Time of day: %s',
    'Laden abgebrochen: %s': 'Loading cancelled: %s',
    'Die Aufzeichnung ist zu lang für den Speicher: die ersten %s s ohne Flanken wurden übersprungen.': 'The recording is too long for the memory: the first %s s without transitions were skipped.',
    'Keine Aufzeichnung von Logic 2 (meta.json fehlt).': 'Not a Logic 2 capture (meta.json is missing).',
    'Keine Aufzeichnung von Logic 2: %s': 'Not a Logic 2 capture: %s',
    'Diese Logic-2-Aufzeichnung kann CANtrix nicht selbst lesen; über Logic 2 ging es auch nicht: %s': 'CANtrix cannot read this Logic 2 capture itself, and reading it through Logic 2 failed too: %s',
    'Die analogen Kanäle fehlen: sie lassen sich nur über Logic 2 lesen (%s).': 'The analog channels are missing: they can only be read through Logic 2 (%s).',
    'Schwelle (V):': 'Threshold (V):',
    'Jeder Eingang lässt sich gleichzeitig analog und digital aufzeichnen.': 'Every input can be recorded analog and digital at the same time.',
    'Das Gerät hat nur die Kanäle 0 bis %d.': 'The device has only the channels 0 to %d.',
    'Die CSV-Datei enthält keine Messdaten: %s': 'The CSV file contains no measurement data: %s',
    'Die CSV-Datei ist leer: %s': 'The CSV file is empty: %s',
    'Die Saleae-Datei enthält keine Messdaten.': 'The Saleae file contains no measurement data.',
    'Die Saleae-Datei ist unvollständig.': 'The Saleae file is incomplete.',
    'Für Saleae Logic fehlt das Paket logic2-automation (Installation: pip3 install --user logic2-automation). Dazu muss Logic 2 laufen und unter "Preferences" die Automation eingeschaltet sein.': 'Saleae Logic needs the package logic2-automation (installation: pip3 install --user logic2-automation). Logic 2 must also be running with automation enabled under "Preferences".',
    'Im Ordner liegen keine Saleae-Exportdateien (digital_N.bin, analog_N.bin).': 'The folder contains no Saleae export files (digital_N.bin, analog_N.bin).',
    'Kein Saleae-Gerät angeschlossen: aufgezeichnet wurde mit der Simulation von Logic 2.': 'No Saleae device connected: the recording was made with the simulation of Logic 2.',
    'Keine Saleae-Binärdatei: %s': 'Not a Saleae binary file: %s',
    'Keine Saleae-CSV-Datei (Spalte "Time [s]" fehlt): %s': 'Not a Saleae CSV file (column "Time [s]" missing): %s',
    'Keine Verbindung zu Logic 2 (%s). Logic 2 starten und unter "Preferences" die Automation einschalten (Port %d).': 'No connection to Logic 2 (%s). Start Logic 2 and enable automation under "Preferences" (port %d).',
    'Logic 2 bietet %s MHz für diese Kanäle nicht an; aufgezeichnet wurde mit %s MHz.': 'Logic 2 does not offer %s MHz for these channels; the recording was made with %s MHz.',
    'Logic 2 hat die Aufzeichnung abgelehnt: %s': 'Logic 2 rejected the recording: %s',
    'Logic 2 hat keine Messdaten exportiert.': 'Logic 2 exported no measurement data.',
    'Logic 2 meldet kein Logic 8, Logic Pro 8 oder Logic Pro 16.': 'Logic 2 reports no Logic 8, Logic Pro 8 or Logic Pro 16.',
    'Logic 2 meldet: %s': 'Logic 2 reports: %s',
    'Nicht unterstützte Version der Saleae-Binärdatei: %s': 'Unsupported version of the Saleae binary file: %s',
    'Es ist kein Kanal gewählt.': 'No channel is selected.',
    'Mit %d analogen Kanälen sind höchstens %d kHz möglich.': 'With %d analog channels at most %d kHz are possible.',
    'Die Firmware dieses sigrok-pico hat nur %d digitale und %d analoge Kanäle.': 'The firmware of this sigrok-pico has only %d digital and %d analog channels.',
    '%s: %s Abtastwerte, %s MHz, %s': '%s: %s samples, %s MHz, %s',
    'Anschluss:': 'Port:',
    'Für den sigrok-pico fehlt pyserial (Installation: pip3 install --user pyserial).': 'pyserial is missing for the sigrok-pico (install: pip3 install --user pyserial).',
    'Der sigrok-pico hat das Kommando "%s" nicht angenommen.': 'The sigrok-pico did not accept the command "%s".',
    'Auf diesem Anschluss antwortet kein sigrok-pico.': 'No sigrok-pico answers on this port.',
    'Kein Raspberry Pi Pico gefunden.': 'No Raspberry Pi Pico found.',
    'sigrok-pico an %s: %d digitale und %d analoge Kanäle.': 'sigrok-pico on %s: %d digital and %d analog channels.',
    'Logic 2 erreichbar (Port %d).\nGefunden:\n%s': 'Logic 2 reachable (port %d).\nFound:\n%s',
    'Logic 2 erreichbar (Port %d), aber kein Saleae-Gerät angeschlossen: aufgezeichnet wird mit der Simulation von Logic 2.': 'Logic 2 reachable (port %d), but no Saleae device connected: recordings use the simulation of Logic 2.',
    'Verbindung zu %s wird geprüft …': 'Checking the connection to %s …',
    '%s: Verbindung in Ordnung': '%s: connection OK',
    '%s: Verbindung fehlgeschlagen': '%s: connection failed',
    'Der sigrok-pico tastet mit 5 kHz bis 120 MHz ab.': 'The sigrok-pico samples at 5 kHz to 120 MHz.',
    'Keine Abtastwerte empfangen (Aufzeichnung zu kurz oder Abtastrate zu hoch).': 'No samples received (recording too short or sample rate too high).',
    'Überlauf: Der sigrok-pico konnte die Daten nicht schnell genug senden. Die Aufzeichnung endet an dieser Stelle; mit einer niedrigeren Abtastrate dauert sie länger.': 'Overflow: the sigrok-pico could not send the data fast enough. The recording ends at this point; with a lower sample rate it lasts longer.',
    'Bei der Übertragung sind Daten verloren gegangen.': 'Data was lost during the transfer.',
    'Die Aufzeichnung wurde gekürzt (zu viele Daten).': 'The recording was truncated (too much data).',
    'Aufzeichnung': 'Recording',
    'Aufzeichnung öffnen… (Sigrok-Datei .sr)': 'Open recording… (Sigrok file .sr)',
    'Aufzeichnung speichern unter…': 'Save recording as…',
    'Aufzeichnung starten': 'Start recording',
    'Aufzeichnung beenden': 'Stop recording',
    'Hineinzoomen': 'Zoom in',
    'Herauszoomen': 'Zoom out',
    'Alles anzeigen': 'Show all',
    'Bitrate:': 'Bit rate:',
    'Abtastrate (Aufzeichnung):': 'Sample rate (recording):',
    'Aufzeichnung öffnen': 'Open recording',
    'Sigrok-Aufzeichnung': 'Sigrok recording',
    'Gespeichert: %s': 'Saved: %s',
    'Dekodiere …': 'Decoding …',
    'Dekodiere … %s %%': 'Decoding … %s %%',
    'Bitrate und Datenrate müssen positive ganze Zahlen sein.': 'Bit rate and data rate must be positive whole numbers.',
    'Bitrate, Datenrate und Abtastrate müssen positive ganze Zahlen sein.': 'Bit rate, data rate and sample rate must be positive whole numbers.',
    '%s: %s Frames, %s Abtastwerte, %s MHz, %s': '%s: %s frames, %s samples, %s MHz, %s',
    'Aufzeichnung wird gestartet …': 'Starting recording …',
    'Aufzeichnung läuft … %s s': 'Recording … %s s',
    'Aufzeichnung wird beendet …': 'Stopping recording …',
    'Aufzeichnung fehlgeschlagen: %s': 'Recording failed: %s',
    'Die Logikaufzeichnung braucht einen USBtingo (python-can-usbtingo).': 'The logic recording needs a USBtingo (python-can-usbtingo).',
    'Keine Aufzeichnung. Mit dem roten Punkt aufzeichnen oder eine Sigrok-Datei (.sr) öffnen.': 'No recording. Record using the red dot or open a Sigrok file (.sr).',
    'USBtingo-Treiber nicht verfügbar: %s': 'USBtingo driver not available: %s',
    'Gerät %s': 'Device %s',
    'Kein USBtingo gefunden.': 'No USBtingo found.',
    'USBtingo mit Seriennummer %s nicht gefunden.\nGefunden:\n%s': 'USBtingo with serial number %s not found.\nFound:\n%s',
    'Verbunden: %sUSBtingo, %s': 'Connected: %sUSBtingo, %s',
    'Schnittstelle:': 'Interface:',
    'Kanal, Bitrate, Datenrate und (beim Vector) Seriennummer müssen ganze Zahlen sein.': 'Channel, bit rate, data rate and (for Vector) serial number must be whole numbers.',
    'Vector-Treiber nicht verfügbar: %s': 'Vector driver not available: %s',
    'Gerät %s, Kanal %s%s': 'Device %s, channel %s%s',
    'Gerät:': 'Device:',
    'Geräte suchen': 'Find devices',
    'Geräte werden gesucht …': 'Searching for devices …',
    'Kein Vector-Gerät gefunden.': 'No Vector device found.',
    'Gerät oder Kanal nicht gefunden (Seriennummer %s, Kanal %s).\nGefunden:\n%s': 'Device or channel not found (serial number %s, channel %s).\nFound:\n%s',
    'Verbunden, Zustand: %s\nGefunden:\n%s': 'Connected, state: %s\nFound:\n%s',
    'Verbindung in Ordnung, Zustand: %s\nGefunden:\n%s': 'Connection OK, state: %s\nFound:\n%s',
    'Verbindung testen': 'Test connection',
    'Serieller Port:': 'Serial port:',
    'Serielle Baudrate:': 'Serial baud rate:',
    'Die serielle Baudrate muss eine positive ganze Zahl sein.': 'The serial baud rate must be a positive integer.',
    'OBD: Rechner-Zeitstempel, mögliche Frameverluste bei hoher Buslast.':
        'OBD: host timestamps; frames may be dropped under high bus load.',
    'Bitte einen seriellen Port für OBDLink / ELM327 auswählen.': 'Select a serial port for OBDLink / ELM327.',
    'OBDLink / ELM327 benötigt pyserial.': 'OBDLink / ELM327 requires pyserial.',
    'Serieller Schreibvorgang unvollständig.': 'Incomplete serial write.',
    'Ungültige Antwort vom OBD-Adapter.': 'Invalid response from the OBD adapter.',
    'Keine Antwort vom OBD-Adapter.': 'No response from the OBD adapter.',
    'OBD-Adapter meldet bei %s: %s': 'OBD adapter reported for %s: %s',
    'ELM327 ohne USER1-Unterstützung benötigt 250 oder 500 kbit/s.':
        'An ELM327 without USER1 support requires 250 or 500 kbit/s.',
    'Die serielle OBD-Verbindung ist geschlossen.': 'The OBD serial connection is closed.',
    'OBD-Monitor beendet: %s': 'OBD monitor stopped: %s',
    'OBDLink / ELM327 unterstützt hier nur klassische CAN-Datenframes.':
        'OBDLink / ELM327 supports only Classical CAN data frames here.',
    'ELM327 kann hier keine CAN-Frames ohne Nutzdaten senden.': 'ELM327 cannot send empty CAN data frames here.',
    'Verbunden: %s · %s · Rechner-Zeitstempel': 'Connected: %s · %s · host timestamps',
    'Vector I/O Configuration': 'Vector I/O Configuration',
    '%s · Firmware %s · Analog-Add-on 0–30 V bereit\n%s': '%s · firmware %s · analog add-on 0–30 V ready\n%s',
    '%s · Firmware %s · Modus %s: nicht für das Analog-Add-on eingerichtet („Pill einrichten“)': '%s · firmware %s · mode %s: not set up for the analog add-on ("Set up Pill")',
    'Analogeingang 0–30 V': 'Analog input 0–30 V',
    'Bitte die IP-Adresse oder den Hostnamen der Pill eingeben.': 'Please enter the IP address or host name of the Pill.',
    'Die Meldeschwelle muss zwischen 0,05 und 5 V liegen.': 'The report threshold must be between 0.05 and 5 V.',
    'Die Pill verlangt ein Passwort; das wird nicht unterstützt.': 'The Pill requires a password; this is not supported.',
    'Die Werte werden während der Live-Aufzeichnung über WebSocket gelesen; Zeitstempel = Messzeit der Pill.': 'The values are read over WebSocket during the live recording; time stamp = measurement time of the Pill.',
    'Digitaleingang 2': 'Digital input 2',
    'Eingerichtet. Die Pill muss neu starten (Shelly-App oder Weboberfläche).': 'Set up. The Pill has to restart (Shelly app or web interface).',
    'Einrichten fehlgeschlagen: %s': 'Setup failed: %s',
    'Funktion': 'Function',
    'Gerät nicht erreichbar: %s': 'Device not reachable: %s',
    'Gerät prüfen': 'Check device',
    'Gerät wird geprüft …': 'Checking device …',
    'IP-Adresse / Host': 'IP address / host',
    'Keine Antwort': 'No response',
    'Komponente': 'Component',
    'Meldeschwelle analog (V)': 'Analog report threshold (V)',
    'Meldeschwelle konnte nicht gesetzt werden: %s': 'The report threshold could not be set: %s',
    'Meldeschwelle wird gesetzt …': 'Setting report threshold …',
    'Pill einrichten': 'Set up Pill',
    'Pill wird eingerichtet …': 'Setting up Pill …',
    'Shelly %s: %s fehlt – The Pill im Modus „analog_in“?': 'Shelly %s: %s missing – is The Pill in mode "analog_in"?',
    'Shelly %s: %s – neuer Versuch': 'Shelly %s: %s – retrying',
    'Shelly The Pill': 'Shelly The Pill',
    'Shelly-Datenbasis konnte nicht erstellt werden: %s': 'The Shelly database could not be created: %s',
    'Ungültige Antwort des Geräts': 'Invalid response from the device',
    'Verbinde mit %s …': 'Connecting to %s …',
    'Verbindung vom Gerät geschlossen': 'Connection closed by the device',
    'Verbunden mit %s (%s)': 'Connected to %s (%s)',
    'WebSocket abgelehnt: %s': 'WebSocket rejected: %s',
    'Vector-Gerätesuche benötigt Windows mit installiertem XL-Treiber.':
        'Vector device discovery requires Windows with the XL Driver installed.',
    'Pin-Konfiguration': 'Pin configuration',
    'CAN-Interface': 'CAN interface',
    'Modell': 'Model',
    'Zykluszeit (ms)': 'Cycle time (ms)',
    'CH5 · D-SUB9 · %s aktive Pins': 'CH5 · D-SUB9 · %s active pins',
    'Analogeingang': 'Analog input',
    'Digitaleingang 0': 'Digital input 0',
    'Digitaleingang 1': 'Digital input 1',
    'Digitalausgang': 'Digital output',
    '%s Vector-I/O-Geräte gefunden.': '%s Vector I/O devices found.',
    'Kein VN1640/VN1640A mit CH5 gefunden.': 'No VN1640/VN1640A with CH5 found.',
    'Die Zykluszeit muss zwischen 1 und 100 ms liegen.': 'Cycle time must be between 1 and 100 ms.',
    'Bitte ein Gerät auswählen oder seine Seriennummer eingeben.': 'Select a device or enter its serial number.',
    'Bitte eindeutige DBC-Namen eingeben (maximal 32 Zeichen).': 'Enter unique DBC names (up to 32 characters).',
    'Vector-I/O-Datenbasis konnte nicht erstellt werden: %s': 'Could not create the Vector I/O database: %s',
    'Vector-App-Name:': 'Vector application name:',
    'Vector CAN-FD Bit-Timing': 'Vector CAN FD bit timing',
    'Arbitrierung': 'Arbitration',
    'Datenphase': 'Data phase',
    'Aus Bitrate berechnen': 'Calculate from bit rates',
    'Für diese Bitraten ergibt sich kein ganzzahliges Vector-Timing.':
        'These bit rates do not yield integer Vector timing values.',
    'Bitte sechs positive ganze Bit-Timing-Werte eingeben oder alle Felder leeren.':
        'Enter six positive integer bit timing values or leave all fields empty.',
    'Bitraten müssen positiv sein. Kanal und Vector-Seriennummer müssen nichtnegative ganze Zahlen sein.':
        'Bit rates must be positive. The channel and Vector serial number must be nonnegative integers.',
    'Zum Testen geänderter Einstellungen bitte die laufende Aufzeichnung stoppen.':
        'Stop the current recording to test changed settings.',
    'Verbindung wird getestet …': 'Testing connection …',
    'Der Trace Recorder benötigt python-can (%s).': 'The Trace Recorder needs python-can (%s).',
    'Kanal:': 'Channel:',
    'Seriennummer:': 'Serial number:',
    '(leer = beliebiges Gerät)': '(empty = any device)',
    'Modus:': 'Mode:',
    'Datenrate:': 'Data rate:',
    'Eingabefehler': 'Input error',
    'Kanal, Bitrate, Datenrate und Seriennummer müssen ganze Zahlen sein.':
        'Channel, bitrate, data rate and serial number must be whole numbers.',
    'Verbinde ...': 'Connecting ...',
    '%s Frames/s | %s gesamt | %s Error-Frames': '%s frames/s | %s total | %s error frames',

    # CAN_Panel.py and the panel in CANtrix.py
    'Panel öffnen…': 'Open panel…',
    'Panel öffnen… (%s+P)': 'Open panel… (%s+P)',
    'Panel öffnen': 'Open panel',
    'Vector-Panel': 'Vector panel',
    'Vector-Panel (.xvp)': 'Vector panel (.xvp)',
    'Panel-Datei (.xvp)': 'Panel file (.xvp)',
    '%s · %s Elemente · %s verknüpft': '%s · %s elements · %s linked',
    '%s Werte von %s Umgebungsvariablen': '%s values of %s environment variables',
    '"%s" ist keine gültige Panel-Datei (%s).': '"%s" is not a valid panel file (%s).',
    'In "%s" wurde kein Panel gefunden.': 'No panel found in "%s".',
    'Das Panel "%s" enthält keine Elemente.': 'The panel "%s" has no elements.',
    'Bitte eine Panel-Datei (.xvp) wählen.': 'Please select a panel file (.xvp).',
    'Die Panel-Datei ist größer als 20 MB.': 'The panel file is larger than 20 MB.',
    'nicht in der Datenbasis': 'not in the database',
    'nicht im Trace': 'not in the trace',
    'kein Trace geladen': 'no trace loaded',
    '%s (Umgebungsvariable)': '%s (environment variable)',
    'Cursor des Trace Viewers folgen': 'Follow the Trace Viewer cursor',
    'Tempo': 'Speed',
    'Kein Panel geladen': 'No panel loaded',
    '%s Elemente · %s verknüpft · %s mit Werten im Trace': '%s elements · %s linked · %s with values in the trace',
    '%s · nicht verknüpft': '%s · not linked',
    '%s · öffnet %s': '%s · opens %s',
    'In die Menüleiste': 'Move to menu bar',
    'In den Infobereich (Systemtray)': 'Move to system tray',
    'Menüleiste verlassen': 'Leave menu bar',
    'Infobereich verlassen': 'Leave system tray',
    'Die Fenster werden neu geöffnet, dabei geht die Live-Aufzeichnung verloren. Fortfahren?':
        'The windows are opened again and the live recording will be lost. Continue?',
    '%s Elemente · %s verknüpft · %s mit Live-Werten': '%s elements · %s linked · %s with live values',
    '%s Elemente · %s verknüpft · noch keine Live-Daten – Live-Aufzeichnung starten':
        '%s elements · %s linked · no live data yet – start the live recording',
    'nicht live verfügbar': 'not available live',
    'noch keine Live-Daten': 'no live data yet',
    'Vector-Panels (.xvp) mit Werten aus einem CAN-Trace anzeigen.':
        'Show Vector panels (.xvp) with values from a CAN trace.',
    'Zeit': 'Time',
    'Nach Adresse filtern: %s': 'Filter by address: %s',
    'Nach Name filtern: %s': 'Filter by name: %s',
    'Nach Service-UUID filtern: %s': 'Filter by service UUID: %s',
    'Nach Service-UUID filtern': 'Filter by service UUID',
    'Umgebungsvariable %s': 'Environment variable %s',
    '%s ersetzen?': 'Replace %s?',
    'Grafik in die Zwischenablage kopieren': 'Copy graph to clipboard',
    '2. Cursor hier setzen': 'Set 2nd cursor here',
    '„%s“ aus der Grafik entfernen': 'Remove "%s" from the graph',
    'Grafik in die Zwischenablage kopiert': 'Graph copied to the clipboard',
    'Alle Umgebungsvariablen des Geräts anlegen': 'Create all environment variables of the device',
    'BLE-Datenbasis konnte nicht erstellt werden: %s': 'The BLE database could not be created: %s',
    'Bluetooth-Low-Energy-Advertising': 'Bluetooth Low Energy advertising',
    'Empfang': 'Reception',
    'Scan starten': 'Start scan',
    'Scan beenden': 'Stop scan',
    'Liste leeren': 'Clear list',
    'Als CSV speichern…': 'Save as CSV…',
    'Adresse': 'Address',
    'Adresse:': 'Address:',
    'Service-UUID:': 'Service UUID:',
    'Pakete': 'Packets',
    'Geräte': 'Devices',
    'TX-Power': 'TX power',
    'Hersteller': 'Manufacturer',
    'Nur Änderungen': 'Changes only',
    'Passiver Scan': 'Passive scan',
    'Laufzeit (s):': 'Duration (s):',
    'Die Laufzeit muss eine positive Zahl sein.': 'The duration must be a positive number.',
    'Scan läuft …': 'Scanning …',
    'Scan beendet': 'Scan finished',
    'Scan fehlgeschlagen: %s': 'Scan failed: %s',
    '%s Pakete · %s Geräte': '%s packets · %s devices',
    'bleak ist nicht installiert (pip3 install --user bleak).': 'bleak is not installed (pip3 install --user bleak).',
    'Erklärung': 'Explanation',
    'Erklärung:': 'Explanation:',
    'AirPlay-Ziel': 'AirPlay target',
    'AirPlay-Quelle': 'AirPlay source',
    'Instant Hotspot (Anfrage)': 'Instant Hotspot (request)',
    'Instant Hotspot (Angebot)': 'Instant Hotspot (offer)',
    'Wo ist? (Find My)': 'Find My',
    'Aktivität unbekannt': 'activity unknown',
    'Aktivitätsmeldung abgeschaltet': 'activity reporting off',
    'Ruhezustand, Bildschirm aus': 'idle, screen off',
    'Audiowiedergabe bei ausgeschaltetem Bildschirm': 'audio playing, screen off',
    'Bildschirm an, wird benutzt': 'screen on, in use',
    'Videowiedergabe': 'video playing',
    'Uhr am Handgelenk und entsperrt': 'watch on wrist and unlocked',
    'kürzlich benutzt': 'recently used',
    'Fahrer in einem Fahrzeug': 'user is driving',
    'Telefonat oder FaceTime': 'phone or FaceTime call',
    'Windows-PC': 'Windows PC',
    'Windows-Laptop': 'Windows laptop',
    'Windows-Tablet': 'Windows tablet',
    'Thermometer': 'Health thermometer',
    'Geräteinformationen': 'Device information',
    'Herzfrequenz': 'Heart rate',
    'Batterie': 'Battery',
    'Blutdruck': 'Blood pressure',
    'Eingabegerät (HID)': 'Input device (HID)',
    'Radfahren: Geschwindigkeit/Trittfrequenz': 'Cycling speed and cadence',
    'Radfahren: Leistung': 'Cycling power',
    'Umweltsensor': 'Environmental sensing',
    'Benutzerdaten': 'User data',
    'Waage': 'Weight scale',
    'Fitnessgerät': 'Fitness machine',
    'BTHome-Sensor': 'BTHome sensor',
    'Corona-Warn-App / Exposure Notification': 'Exposure Notification',
    'Tile-Tracker': 'Tile tracker',
    'Aktion 0x%X': 'action 0x%X',
    'Hauptgerät der Apple-ID': 'primary device of the Apple ID',
    'AirDrop-Empfang an': 'AirDrop receiving on',
    'WLAN an': 'Wi-Fi on',
    'WLAN aus': 'Wi-Fi off',
    'Apple Watch gesperrt': 'Apple Watch locked',
    'Entsperren mit der Watch': 'unlock with the Watch',
    'automatisches Entsperren aktiv': 'auto unlock enabled',
    'Kennung (wechselt): %s': 'tag (changes): %s',
    'Zwischenablage-Status 0x%02X': 'clipboard status 0x%02X',
    'Zähler %s': 'counter %s',
    'Inhalt verschlüsselt (%s Byte)': 'content encrypted (%s bytes)',
    '%s dBm in 1 m Abstand': '%s dBm at 1 m distance',
    'vom Besitzer getrennt, sendet seinen Schlüssel': 'separated from its owner, sends its key',
    'Besitzer in der Nähe': 'owner nearby',
    'Apple-Typ 0x%02X': 'Apple type 0x%02X',
    'unvollständig': 'incomplete',
    'Gerätetyp %s': 'device type %s',
    'Microsoft-Gerätekennung (Connected Devices)': 'Microsoft device beacon (Connected Devices)',
    'bietet Kopplung an': 'offers pairing',
    'Batterie %s mV': 'battery %s mV',
    'Temperatur %.1f °C': 'temperature %.1f °C',
    'läuft seit %s s': 'running for %s s',
    'Ladezustand %s %%': 'charge level %s %%',
    'Dienst': 'Service',
    # Oszilloskop (CAN_Oscilloscope.py, CAN_ScopeDevice.py, CAN_ScopeProfiles.py)
    'Oszilloskop': 'Oscilloscope',
    'Bereit. IP-Adresse oder VISA-Ressource eingeben und verbinden.': 'Ready. Enter an IP address or VISA resource and connect.',
    '%s · %s Analogkanäle': '%s · %s analog channels',
    'Noch kein Bildschirmbild abgerufen': 'No screen image fetched yet',
    'Noch keine Messwerte abgerufen.': 'No measurements fetched yet.',
    'Offline – letztes Bild bleibt als Vorschau sichtbar': 'Offline – the last image stays visible as a preview',
    'Verbindung getrennt.': 'Disconnected.',
    'Verbindung getrennt – letztes Bild ist nicht aktuell': 'Disconnected – the last image is not current',
    'Bildschirm aktualisiert.': 'Screen updated.',
    'Speichern': 'Save',
    'Bildschirm': 'Screen',
    'Gerät': 'Device',
    '●  Kanal %s': '●  Channel %s',
    '%s Änderung(en) noch nicht gesendet. Eingaben z. B. 500m, 20 us, 1 kHz.': '%s change(s) not sent yet. Inputs e.g. 500m, 20 us, 1 kHz.',
    'Keine lokalen Änderungen. Optionen und Wertebereiche hängen vom Gerät ab.': 'No local changes. Options and value ranges depend on the device.',
    'Messungen werden für %s noch nicht unterstützt.': 'Measurements are not yet supported for %s.',
    '● Verbunden: %s (Demo)': '● Connected: %s (demo)',
    '● Verbunden: %s': '● Connected: %s',
    'Verbunden: %s': 'Connected: %s',
    'Gefundene Geräte: %s': 'Devices found: %s',
    'Gefundene Geräte:': 'Devices found:',
    'Eingetragen wurde: %s': 'Entered: %s',
    'Demo-Modus aktiv – es ist kein Oszilloskop angeschlossen.': 'Demo mode active – no oscilloscope is connected.',
    '%s Werte vom Gerät übernommen. Einige Werte wurden abgelehnt.': '%s values taken from the device. Some values were rejected.',
    '%s Werte vom Gerät übernommen.': '%s values taken from the device.',
    'Keine Änderungen zum Übernehmen.': 'No changes to apply.',
    'Auto-Bild · %s': 'Auto image · %s',
    'Gerätebild · %s': 'Device image · %s',
    'PNG + TXT gespeichert: %s': 'PNG + TXT saved: %s',
    'Konfiguration geladen – Bild bitte aktualisieren': 'Configuration loaded – please refresh the image',
    'Messwerte aktualisiert.': 'Measurements updated.',
    'SCPI-Aufruf abgeschlossen. Geänderte Einstellungen bei Bedarf neu lesen.': 'SCPI call finished. Read changed settings again if needed.',
    'Suchen': 'Search devices',
    'Verbinden': 'Connect',
    'Trennen': 'Disconnect',
    'Demo starten': 'Start demo',
    'Demo beenden': 'End demo',
    'Auto-Bild': 'Auto image',
    'Zuerst die Kanalwerte vom Gerät lesen oder eine gültige Skalierung eingeben.': 'First read the channel values from the device or enter a valid scale.',
    'Fehler: %s': 'Error: %s',
    'Timeout muss zwischen 1 und 120 Sekunden liegen.': 'The timeout must be between 1 and 120 seconds.',
    'Keine VISA-Geräte gefunden.': 'No VISA devices found.',
    'Demo-Modus': 'Demo mode',
    'Bitte zuerst die echte Geräteverbindung trennen.': 'Please disconnect the real device first.',
    'Geräterückmeldung': 'Device response',
    '%s ausgeführt. Einstellungen bei Bedarf mit „Vom Gerät lesen“ aktualisieren.': '%s executed. Update the settings with “Read from device” if needed.',
    'Bereit für dein Signal': 'Ready for your signal',
    # Hantek 6022BE (CAN_Hantek.py, CAN_Oscilloscope.py)
    'Abtastrate': 'Sample rate',
    'Hantek 6022BE (USB %s-%s, %s)': 'Hantek 6022BE (USB %s-%s, %s)',
    'Firmware geladen': 'firmware loaded',
    'ohne Firmware': 'without firmware',
    'Firmware: leer oder größer als 64 KiB.': 'Firmware: empty or larger than 64 KiB.',
    'Firmware: Prüfsumme oder Länge in Zeile %s falsch.': 'Firmware: wrong checksum or length in line %s.',
    'Firmware: Zeile %s ist kein Intel-HEX-Datensatz.': 'Firmware: line %s is not an Intel HEX record.',
    'Die Datei ist nicht die sigrok-Firmware des Hantek 6022BE (%s).': 'The file is not the sigrok firmware of the Hantek 6022BE (%s).',
    'Dieses Oszilloskop versteht keine SCPI-Befehle.': 'This oscilloscope does not understand SCPI commands.',
    'Für das Hantek 6022BE wird python-libusb1 benötigt (pip3 install --user libusb1) und libusb (macOS: brew install libusb).': 'The Hantek 6022BE needs python-libusb1 (pip3 install --user libusb1) and libusb (macOS: brew install libusb).',
    'Kein Hantek 6022BE gefunden. Ist es angeschlossen? (Windows: WinUSB-Treiber mit Zadig installieren.)': 'No Hantek 6022BE found. Is it connected? (Windows: install the WinUSB driver with Zadig.)',
    'Das Hantek 6022BE braucht die Firmware %s (sigrok).': 'The Hantek 6022BE needs the firmware %s (sigrok).',
    'Das Hantek 6022BE hat sich nach dem Laden der Firmware nicht neu gemeldet. Bitte aus- und wieder einstecken.': 'The Hantek 6022BE did not reappear after loading the firmware. Please unplug it and plug it in again.',
    'Keine Daten vom Hantek 6022BE.': 'No data from the Hantek 6022BE.',
    'Noch kein Bild erfasst.': 'No picture captured yet.',
    'IP-Adresse, Hostname oder VISA-Ressource; für das Hantek 6022BE: %s, für ein PicoScope: %s': 'IP address, host name or VISA resource; for the Hantek 6022BE: %s, for a PicoScope: %s',
    'Firmware-Datei jetzt auswählen? Sie gehört zu sigrok (PulseView bringt sie mit, sonst Paket sigrok-firmware-fx2lafw).': 'Choose the firmware file now? It belongs to sigrok (PulseView includes it, otherwise package sigrok-firmware-fx2lafw).',
    'Firmware für das Hantek 6022BE wählen': 'Choose the firmware for the Hantek 6022BE',
    'Änderungen werden übernommen …': 'Applying changes …',
    'Gerätebefehl wird ausgeführt …': 'Executing device command …',
    '%s ausgeführt.': '%s done.',
    'Erfassung läuft …': 'Acquiring …',
    'Läuft': 'Running',
    'Gestoppt': 'Stopped',
    'Getriggert': 'Triggered',
    'Ungetriggert (Auto)': 'Untriggered (auto)',
    'Trigger erzwungen': 'Trigger forced',
    'Warte auf Trigger': 'Waiting for trigger',
    'übersteuert': 'clipped',
    'Verstärkung %s': 'gain %s',
    # PicoScope 2000 (CAN_PicoScope.py)
    'Für PicoScopes werden die Treiber des PicoSDK benötigt (picotech.com: PicoSDK oder PicoScope 7). Ordner auch über die Umgebungsvariable PICOSDK_LIB angebbar.': 'PicoScopes need the drivers of the PicoSDK (picotech.com: PicoSDK or PicoScope 7). The folder can also be given with the environment variable PICOSDK_LIB.',
    'Kein PicoScope gefunden. Ist es angeschlossen und von keinem anderen Programm (PicoScope 7) geöffnet?': 'No PicoScope found. Is it connected and not opened by another program (PicoScope 7)?',
    'PicoScope 2204A/2205A (ps2000, wird beim Verbinden gesucht)': 'PicoScope 2204A/2205A (ps2000, looked for when connecting)',
    'PicoScope 2000 (ps2000a, %s)': 'PicoScope 2000 (ps2000a, %s)',
    'PicoScope: %s fehlgeschlagen.': 'PicoScope: %s failed.',
    'PicoScope: %s fehlgeschlagen (Status 0x%X).': 'PicoScope: %s failed (status 0x%X).',
    'PicoScope: keine gültige Zeitbasis.': 'PicoScope: no valid timebase.',
    'PicoScope %s wird nicht unterstützt (unterstützt: %s).': 'PicoScope %s is not supported (supported: %s).',
    'Keine Daten vom PicoScope.': 'No data from the PicoScope.',
    'Bereich ±%s': 'range ±%s',
    'Doppelklick: Fenstergröße an das Bild anpassen': 'Double-click: fit the window size to the image',
    'Verbinden und „Bild aktualisieren“ wählen': 'Connect and choose “Refresh image”',
    'Speicherort': 'Storage location',
    'Speicherort:': 'Storage location:',
    'Bitte einen Zielordner auswählen.': 'Please choose a target folder.',
    'Gerätekonfiguration speichern': 'Save device configuration',
    'Gerätekonfiguration laden': 'Load device configuration',
    'Konfiguration geladen: %s. %s Werte aktualisiert.': 'Configuration loaded: %s. %s values updated.',
    'nicht verfügbar': 'not available',
    'PNG + TXT speichern': 'Save PNG + TXT',
    'Bild aktualisieren': 'Refresh image',
    'Flanke': 'Edge',
    'Trigger erzwingen': 'Force trigger',
    'Konfiguration speichern…': 'Save configuration…',
    'Vom Gerät lesen': 'Read from device',
    'Messwerte abrufen': 'Fetch measurements',
    'Triggerpegel auf 50 %': 'Trigger level to 50 %',
    'Nachleuchten löschen': 'Clear persistence',
    'Befehl senden': 'Send command',
    'Installierte Optionen (*OPT?)': 'Installed options (*OPT?)',
    'Gerätesuche': 'Device search',
    'Ungültige Einstellung': 'Invalid setting',
    '%s Bytes gespeichert: %s': '%s bytes saved: %s',
    'Ordner…': 'Folder…',
    'alle': 'every',
    'Automatische Messungen': 'Automatic measurements',
    'Messwerte werden einzeln abgefragt. Bei laufender Erfassung können sie aus unterschiedlichen Erfassungen stammen.': 'Measurements are queried one by one. While acquiring they may come from different acquisitions.',
    'Expertenkonsole': 'Expert console',
    'Weitere Funktionen und installierte Optionen direkt per SCPI bedienen. Ein Befehl pro Aufruf; Änderungen wirken sofort.': 'Use further functions and installed options directly via SCPI. One command per call; changes take effect immediately.',
    'Binäre IEEE-Block-Antwort in Datei speichern': 'Save binary IEEE block answer to a file',
    'Für die Verbindung zum Oszilloskop wird PyVISA benötigt (pip3 install --user pyvisa pyvisa-py).': 'The connection to the oscilloscope needs PyVISA (pip3 install --user pyvisa pyvisa-py).',
    'Für @py werden pyusb und ein libusb-Treiber benötigt; alternativ NI-VISA/Keysight IO Libraries mit @ivi.': '@py needs pyusb and a libusb driver; alternatively NI-VISA/Keysight IO Libraries with @ivi.',
    'Oszilloskop-Konfiguration': 'Oscilloscope configuration',
    'Binärdatei': 'Binary file',
    'Keine Verbindung zum Oszilloskop.': 'No connection to the oscilloscope.',
    'Das Gerät hat einen leeren Setup-Datenblock geliefert.': 'The device returned an empty setup data block.',
    'Unbekanntes Konfigurationsformat oder Gerätemodell.': 'Unknown configuration format or device model.',
    'Der Setup-Datenblock ist leer oder beschädigt.': 'The setup data block is empty or damaged.',
    'Ungültige Bildschirmdaten vom Gerät.': 'Invalid screen data from the device.',
    'Genau einen SCPI-Befehl ohne Zeilenumbruch oder Semikolon eingeben.': 'Enter exactly one SCPI command without line break or semicolon.',
    'Binärmodus ist nur für Abfragen vorgesehen.': 'Binary mode is only meant for queries.',
    'Bitte IP-Adresse, Hostname oder VISA-Adresse eingeben.': 'Please enter an IP address, host name or VISA address.',
    'Konfiguration speichern/laden wird für %s noch nicht unterstützt.': 'Saving/loading the configuration is not yet supported for %s.',
    'Ungültige Konfigurationsdatei.': 'Invalid configuration file.',
    '%s\nGerätemeldung: %s': '%s\nDevice message: %s',
    'Vorgang abgebrochen; vorherige Änderungen bleiben wirksam.': 'Operation aborted; earlier changes stay in effect.',
    'Der Zahlenwert muss endlich sein.': 'The number must be finite.',
    'Ungültiger Zahlenwert: %r. Beispiel: 500m, 20 us oder 1e-3.': 'Invalid number: %r. Example: 500m, 20 us or 1e-3.',
    'Erwartete Einheit: %s; erhalten: %s.': 'Expected unit: %s; got: %s.',
    'Nicht unterstütztes Gerät (erwartet %s): %s': 'Unsupported device (expected %s): %s',
    '%s: Bitte einen Wert aus der Liste wählen.': '%s: Please choose a value from the list.',
    '%s: Minimum %s.': '%s: minimum %s.',
    '%s: Maximum %s.': '%s: maximum %s.',
    '%s: Eine ganze Zahl eingeben.': '%s: Enter a whole number.',
    '%s: Maximal %d druckbare ASCII-Zeichen.': '%s: At most %d printable ASCII characters.',
    'keine': 'none',
    'Messungen': 'Measurements',
    'Frequenz': 'Frequency',
    'Spitze–Spitze': 'Peak–peak',
    'Zeit / Division': 'Time / division',
    'Zeitversatz': 'Time offset',
    'Referenz': 'Reference',
    'Links': 'Left',
    'Mitte': 'Center',
    'Rechts': 'Right',
    'Feineinstellung': 'Fine adjustment',
    'Aus': 'Off',
    'Ein': 'On',
    'Zoom: Zeit / Div': 'Zoom: time / div',
    'Zoom: Versatz': 'Zoom: offset',
    'Trigger-Typ': 'Trigger type',
    'Rauschunterdrückung': 'Noise rejection',
    'HF-Unterdrückung': 'HF rejection',
    'Flankentrigger': 'Edge trigger',
    'Quelle': 'Source',
    'Steigend': 'Rising',
    'Fallend': 'Falling',
    'Beide': 'Either',
    'Alternierend': 'Alternating',
    'Pegel': 'Level',
    'Kopplung': 'Coupling',
    'Pulsbreitentrigger': 'Pulse width trigger',
    'Polarität': 'Polarity',
    'Positiv': 'Positive',
    'Negativ': 'Negative',
    'Bedingung': 'Condition',
    'Größer als': 'Greater than',
    'Kleiner als': 'Less than',
    'Im Bereich': 'In range',
    'Erfassung': 'Acquisition',
    'Erfassungstyp': 'Acquisition type',
    'Mittelwert': 'Average',
    'Mittelungen': 'Averages',
    'Segmente (Option)': 'Segments (option)',
    'Anzeige': 'Display',
    'Signalintensität': 'Waveform intensity',
    'Nachleuchten': 'Persistence',
    'Unendlich': 'Infinite',
    'Kanalbeschriftungen': 'Channel labels',
    'Quelle X1 / Y1': 'Source X1 / Y1',
    'Quelle X2 / Y2': 'Source X2 / Y2',
    'Voltmeter (Option)': 'Voltmeter (option)',
    'Aktiviert': 'Enabled',
    'Kanal 1': 'Channel 1',
    'Kanal 2': 'Channel 2',
    'Kanal 3': 'Channel 3',
    'Kanal 4': 'Channel 4',
    'Kanal anzeigen': 'Show channel',
    'Tastkopf-Faktor': 'Probe factor',
    'Eingangsimpedanz': 'Input impedance',
    'Spannung / Division': 'Voltage / division',
    'Bandbreitenlimit': 'Bandwidth limit',
    'Invertieren': 'Invert',
    'Beschriftung': 'Label',
    'Beschriftung anzeigen': 'Show label',
    'Quelle 1': 'Source 1',
    'Quelle 2': 'Source 2',
    'Anzeigen': 'Show',
    'Skalierung / Div': 'Scale / div',
    'FFT: Mitte': 'FFT: center',
    'FFT: Spannweite': 'FFT: span',
    'WaveGen 1 (Option)': 'WaveGen 1 (option)',
    'WaveGen 2 (Option)': 'WaveGen 2 (option)',
    'WaveGen (Option)': 'WaveGen (option)',
    'Signalform': 'Waveform',
    'Last': 'Load',
    'Hochohmig': 'High impedance',
    'Ausgang': 'Output state',
    'Holdoff-Modus': 'Holdoff mode',
    'Extern': 'External',
    'Netz': 'Line',
    'Pegel Kanal 1': 'Level channel 1',
    'Pegel Kanal 2': 'Level channel 2',
    'Pegel Kanal 3': 'Level channel 3',
    'Pegel Kanal 4': 'Level channel 4',
    'Pegel Extern': 'Level external',
    'Masse': 'Ground',
    'Position (Div)': 'Position (div)',
    'Bandbreite': 'Bandwidth',
    'Voll': 'Full',
    'Invertiert': 'Inverted',
    # Comment Rules (CAN_CommentRules)
    '%d Ausgaben in anderen Ereignissen (Timer, Start, Funktionen …) lassen sich nicht übertragen.': '%d outputs in other events (timer, start, functions …) cannot be transferred.',
    '%d Ausgaben in on message/on envVar, daraus %d Regeln.': '%d outputs in on message/on envVar, giving %d rules.',
    '%s Regeln aus CAPL übernommen.': '%s rules taken from CAPL.',
    '%s von %s Regeln ausgewählt': '%s of %s rules selected',
    'Aus CAPL (*.can)…': 'From CAPL (*.can)…',
    'Ausgabeschalter wie „write_selected & W_CPD“ entfallen. Vorausgewählt sind Regeln, deren Bedingungen vollständig übertragen wurden.': 'Output switches such as “write_selected & W_CPD” are left out. Preselected are rules whose conditions were transferred completely.',
    'Bedingung (%s) hängt vom CAPL-Zustand ab': 'Condition (%s) depends on the CAPL state',
    'Bedingung (%s) nicht übertragen': 'Condition (%s) not transferred',
    'Bedingung nicht übertragen': 'Condition not transferred',
    'CAPL-Programm': 'CAPL program',
    'CAPL-Programm wählen': 'Choose CAPL program',
    'Datei nicht gelesen: %s': 'File not read: %s',
    'Gefundene Ausgaben': 'Outputs found',
    'Keine neuen Regeln übernommen.': 'No new rules taken over.',
    'Nachricht "%s" nicht in der Datenbasis': 'Message "%s" not in the database',
    'Ohne Hinweis zur Bedingung': 'Without condition note',
    'Platzhalter: %d Wert ganzzahlig · %f Wert (z. B. %.2f) · %x/%X Rohwert hex (z. B. %04X) · %r Rohwert · %s Werte-Text · %v Wert mit Einheit · %u Einheit · %n Name · %m Nachricht · %i ID · %t Zeit · %b Datenbytes · %% Prozentzeichen · Werte des Frames: %.1f{Signal}, %02X{byte(2)}, %g{t}': 'Placeholders: %d value as integer · %f value (e.g. %.2f) · %x/%X raw value hex (e.g. %04X) · %r raw value · %s value text · %v value with unit · %u unit · %n name · %m message · %i ID · %t time · %b data bytes · %% percent sign · values of the frame: %.1f{Signal}, %02X{byte(2)}, %g{t}',
    'Regeln aus CAPL': 'Rules from CAPL',
    'Signale nicht in der Nachricht: %s': 'Signals not in the message: %s',
    'Ungültige Zusatzbedingung: %s': 'Invalid additional condition: %s',
    'Werte aus CAPL-Variablen: %s': 'Values from CAPL variables: %s',
    'Zusätzlich (UND): z. B. byte(0) == 0xCC && byte(1) & 0x01 && DriveMode == 4 (Signal physikalisch, Signal.raw = Rohwert)': 'Additionally (AND): e.g. byte(0) == 0xCC && byte(1) & 0x01 && DriveMode == 4 (signal physical, Signal.raw = raw value)',
    'Zusätzlich:': 'Additionally:',
    'auch write()': 'also write()',
    'außerhalb von Ereignissen': 'outside of events',
    'default-Zweig von switch (%s) nicht übertragen': 'default branch of switch (%s) not transferred',
    'else-Zweig von (%s) hängt vom CAPL-Zustand ab': 'else branch of (%s) depends on the CAPL state',
    'else-Zweig von (%s) nicht übertragen': 'else branch of (%s) not transferred',
    'Ereignis': 'Event',
    'Zeile': 'Line no.',
    'Bemerkungen automatisch aus Regeln': 'Remarks generated by rules',
    'Bitte einen Text angeben.': 'Please enter a text.',
    'CAN Trace Viewer – Comment Rules': 'CAN Trace Viewer – Comment Rules',
    'Die Datei enthält keine Regeln.': 'The file contains no rules.',
    'Kein Trace geladen: Regeln mit „Speichern unter…“ speichern.': 'No trace loaded: save the rules with “Save as…”.',
    'Keine Datenbasis und kein Trace geladen.': 'No database and no trace loaded.',
    'Laden…': 'Load…',
    'Mit <, <=, > und >= lassen sich nur Zahlen vergleichen.': 'Only numbers can be compared with <, <=, > and >=.',
    'Nachricht, Signal oder Umgebungsvariable': 'Message, signal or environment variable',
    'Nachrichten ohne Datenbasis': 'Messages without database',
    'Regel': 'Rule',
    'Regel entfernt.': 'Rule removed.',
    'Regel für Bemerkung anlegen…': 'Create remark rule…',
    'Mit Bemerkung als neue Regel übernehmen…': 'Take over as new rule with remark…',
    'Neue Regel mit der Bemerkung: Bedingung ergänzen und „Hinzufügen“ wählen.':
        'New rule with the remark: add the condition and choose “Add”.',
    'Regel geändert.': 'Rule changed.',
    'Regel hinzugefügt.': 'Rule added.',
    'Regeln': 'Rules',
    'Regeln geladen: %s': 'Rules loaded: %s',
    'Regeln gespeichert: %s': 'Rules saved: %s',
    'Regeln laden': 'Load rules',
    'Regeln nicht gelesen: %s': 'Rules not read: %s',
    'Regeln nicht gespeichert: %s': 'Rules not saved: %s',
    'Regeln speichern unter': 'Save rules as',
    'Regeldatei: %s': 'Rules file: %s',
    'Regeln des Traces geladen.': 'Rules of the trace loaded.',
    'Ziel:': 'Target:',
    'Ziel': 'Target',
    'Aktiv': 'Active',
    'Art': 'Kind',
    'jeder Wert': 'any value',
    'Bitte eine Nachricht, ein Signal oder eine Umgebungsvariable wählen.': 'Please choose a message, a signal or an environment variable.',
}
