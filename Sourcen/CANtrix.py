#!/usr/bin/env python3
"""CANtrix.

Hauptfenster mit Menü und "Status & Zusammenfassung". Nur hier werden die CAN-Datenbasis, der
CAN-Trace und das Panel geöffnet und einmal eingelesen; die gelesenen Daten gehen an alle Fenster: Database Editor,
Trace Viewer (mit Trace Recorder) und Panel Viewer laufen als Unterfenster und verwenden immer dieselben Dateien.
Datenbasis, Trace, Panel und Fenstereinstellungen lassen sich als
Konfiguration (.canconfig) speichern und wieder laden; die Unterfenster speichern selbst nichts.

Start: python3 CANtrix.py [KONFIGURATION] [-d DATENBASIS] [-t TRACE] [-p PANEL]
Kompatibel mit Python 3.6. Der Trace Recorder benötigt zusätzlich python-can.
"""
import argparse
import collections
import copy
import json
import math
import os
import re
import queue
import sys
import tempfile
import threading
import time

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:
    tk = None

from CAN_Common import (ask_save_path, attach_dialog, C, FloatingPane, MessageIndex, Theme, apply_appearance, draw_new_icon, draw_open_icon, draw_save_icon,
                        icon_hue, icon_line, icon_page, initial_geometry, rounded_rect, is_dark_mode, load_settings, parse_dbc_environment, workspace_dir, relative_path, resolve_path, resource_dir, save_settings, set_dark_mode, window_geometry,
                        natural_workspace, skip_gap, workspace_info)
from CAN_Workspace import prepare_workspace, restore_examples
from CAN_Generator import normalize_entries
from CAN_Info import (VERSION, AboutWindow, InfoWindow, can_self_update, check_update, download_source,
                      install_update, open_file, remove_old_updates, restart_program)
import CAN_Tray
from CAN_Panel import DEFAULT_SPEED, SPEEDS, bound_count, read_panel
from CAN_Language import LANGUAGES, keep_language, language, load_language, set_language, set_text, tr
from CAN_Plugins import PluginRun, build_command, normalize_plugins, script_path
from CAN_RecorderSettings import (BITRATES as RECORDER_BITRATES, DATA_BITRATES as RECORDER_DATA_BITRATES,
                                  INTERFACES as RECORDER_INTERFACES, TIMING_FIELDS, normalize_connection,
                                  vector_fd_timing)
from CAN_TraceViewer import DASH, SectionWindow, absolute_time_text, de_int, natural_key, trace_channels
from CAN_Traces import config_traces, load_traces, normalize_traces, trace_summary
from CAN_VectorIO import VectorIODialog, create_vector_io_database, normalize_vector_io
from CAN_Shelly import ShellyDialog, ShellyReader, create_shelly_database, normalize_shelly
from CAN_BLEMonitor import assign_names, create_ble_database, normalize_ble_variables
from CAN_DbcEditor import copy_generated_dbc, generated_category
from CAN_TraceWriters import write_trace
from CAN_Trixie import Trixie
from CAN_Databases import config_databases, database_summary, load_databases, normalize_databases
from CAN_CommandPalette import CommandPalette
from CAN_TrixieAsk import AskWindow
from CAN_ConfigWindow import ConfigWindow
from CAN_Debugger import variable_names as debugger_variable_names

SETTINGS_PATH = os.path.join(os.path.expanduser('~'), '.cantrix.json')
CONFIG_FORMAT = 'CANtrix'
CONFIG_FORMATS = (CONFIG_FORMAT, 'CAN Analyzer', 'CAN Analyser')  # accept existing configurations
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = workspace_dir()  # Arbeitsordner (CAN_Workspace.py): aus den Quellen der Projektordner, im Programm Dokumente/CANtrix
DEMO_CONFIG = os.path.join(ROOT, 'Demo_config.canconfig')  # first step "Demo-Konfiguration laden"
TIME_SLIDER_LENGTH = 450# time bar of the Panel Viewer in the toolbar (pixels)
MAIN_SIZE = (1260, 750)  # default size of the main window ("Status & Zusammenfassung")
RECENT_LIMIT = 5  # zuletzt verwendete Konfigurationen im Menü Datei
DEFAULT_CHANNELS = [str(number) for number in range(1, 9)]  # CAN-Kanäle zur Auswahl ohne geladenen Trace
STATUS_COLORS = {'ok': 'SUCCESS', 'warn': 'WARNING', 'error': 'DANGER', 'loading': 'ACCENT_HOVER'}  # palette keys
LOADERS = (('database', load_databases), ('trace', load_traces), ('panel', None))  # database/trace/panel: lists (panels: load_panels)
FILE_KINDS = ('database', 'trace', 'panel')  # files of a configuration

SOURCES = (('trace', 'Trace'), ('live', 'Live'))  # Datenquelle der Viewer
WINDOW_TITLES = {'database_viewer': 'Database Editor', 'trace_viewer': 'Trace Viewer',
                 'graph_viewer': 'Graph Viewer', 'panel_viewer': 'Panel Viewer', 'generator': 'Generator',
                 'logic': 'Logic Analyzer', 'ble': 'BLE Monitor', 'scope': 'Oszilloskop'}  # Fenster, die gedockt werden können (Tab-Text)

# Unterfenster: Schlüssel in der Konfiguration, Menütext
WINDOWS = (
    ('database_viewer', 'Database Editor'),
    ('trace_viewer', 'Trace Viewer'),
    ('graph_viewer', 'Graph Viewer'),
    ('panel_viewer', 'Panel Viewer'),
    ('generator', 'Generator'),
    ('logic', 'Logic Analyzer'),
    ('ble', 'BLE Monitor'),
    ('scope', 'Oszilloskop'),
)
TOOL_KEYS = ('generator', 'logic', 'ble', 'scope')  # windows in the menu 'Werkzeuge', the others in 'Ansicht'
VIEWER_KEYS = ('trace_viewer', 'graph_viewer')  # the two windows of the shared trace viewer engine
TRIGGER_KEYS = ('logic', 'scope')  # windows with a trigger (menu Messung > Trigger)
INTERFACE_NAMES = {'vector': 'Vector', 'usbtingo': 'USBtingo', 'obdlink': 'OBDLink'}  # status "Aktive Quellen"


def panel_key(index):
    """Window key of the index-th panel (0-based): 'panel_viewer', 'panel_viewer_2', …"""
    return 'panel_viewer' if index == 0 else 'panel_viewer_%d' % (index + 1)


def is_panel_key(key):
    return key == 'panel_viewer' or key.startswith('panel_viewer_')


def panel_number(key):
    return 1 if key == 'panel_viewer' else int(key.rsplit('_', 1)[1])


def config_windows(config):
    """Window states from a configuration, migrating the former combined Trace/Graph Viewer."""
    windows = dict(config.get('windows')) if isinstance(config.get('windows'), dict) else {}
    old = windows.get('trace_viewer')
    if isinstance(old, dict) and 'graph_viewer' not in windows:
        old_settings = old.get('settings') if isinstance(old.get('settings'), dict) else {}
        if 'show_graph' in old_settings or 'show_trace' in old_settings:
            if old_settings.get('show_graph') is not False:
                windows['graph_viewer'] = dict(old, settings=dict(old_settings, geometry=None))
                windows['graph_viewer']['settings'].pop('geometry')
            if old_settings.get('show_trace') is False:
                windows['trace_viewer'] = dict(old, open=False)
    return windows


def workspace_menu_text():
    """Label of the menu entry that shows the work folder, named after the file manager of the system."""
    if sys.platform == 'darwin':
        return 'Arbeitsordner im Finder zeigen'
    if sys.platform.startswith('win'):
        return 'Arbeitsordner im Explorer zeigen'
    return 'Arbeitsordner im Dateimanager zeigen'


def window_title(key):
    return 'Panel Viewer' if is_panel_key(key) else tr(WINDOW_TITLES[key])


def config_panels(config):
    """Panel paths of a configuration ('panels'; older versions: 'panel')."""
    paths = config.get('panels')
    if not isinstance(paths, list):
        paths = [config.get('panel')]
    return [path for path in paths if isinstance(path, str) and path]


def load_panels(paths, progress=None):
    """Read several panel files: {'panels': [panel, …], 'errors': [text, …]} (unreadable files are reported)."""
    panels, errors = [], []
    for index, path in enumerate(paths):
        try:
            panels.append(read_panel(path))
        except Exception as error:
            errors.append('%s: %s' % (os.path.basename(path), str(error) or error.__class__.__name__))
        if progress:
            progress((index + 1) / float(len(paths)))
    return {'panels': panels, 'errors': errors}


def draw_start_icon(canvas, color):
    """Triangle: start recording or playing."""
    green = C.SUCCESS
    canvas.create_polygon(11, 8, 22, 15, 11, 22, fill=green, outline=green, width=1.5, joinstyle='round',
                          tags=('icon',))


def draw_stop_icon(canvas, color):
    """Square: stop recording or playing."""
    red = C.DANGER
    canvas.create_rectangle(9, 9, 21, 21, fill=red, outline=red, width=1.5, tags=('icon',))


def draw_record_icon(canvas, color):
    """Red dot: start a live recording."""
    red = C.DANGER
    canvas.create_oval(9, 9, 21, 21, fill=red, outline=red, width=1.5, tags=('icon',))


def draw_tools_icon(canvas, color):
    """Toolbox with a small arrow: drop-down menu of the tools."""
    orange = icon_hue(1)
    canvas.create_line(10, 11, 10, 8, 17, 8, 17, 11, **icon_line(orange))
    canvas.create_rectangle(5, 11, 22, 22, fill=orange, outline=orange, tags=('icon',))
    canvas.create_line(5, 15, 22, 15, **icon_line(C.SURFACE))
    canvas.create_polygon(23, 18, 28, 18, 25.5, 21, fill=C.MUTED, outline=C.MUTED, tags=('icon',))


def draw_source_trace_icon(canvas, color):
    """Page with lines: data source trace file."""
    line = icon_line(icon_hue(3))
    canvas.create_line(17, 7, 9, 7, 9, 23, 21, 23, 21, 11, 17, 7, 17, 11, 21, 11, **line)
    for y in (15, 19):
        canvas.create_line(12, y, 18, y, **line)


def draw_source_live_icon(canvas, color):
    """Dot with radio waves: data source live."""
    color = icon_hue(1)
    canvas.create_oval(13, 13, 17, 17, fill=color, outline=color, tags=('icon',))
    canvas.create_arc(8, 8, 22, 22, start=-40, extent=80, style='arc', outline=color, width=1.5, tags=('icon',))
    canvas.create_arc(8, 8, 22, 22, start=140, extent=80, style='arc', outline=color, width=1.5, tags=('icon',))
    canvas.create_arc(4, 4, 26, 26, start=-40, extent=80, style='arc', outline=color, width=1.5, tags=('icon',))
    canvas.create_arc(4, 4, 26, 26, start=140, extent=80, style='arc', outline=color, width=1.5, tags=('icon',))


def draw_open_database_icon(canvas, color):
    """Page with a table: open database."""
    icon_page(canvas, C.MUTED)
    line = icon_line(icon_hue(3))
    for y in (14, 17.25, 20.5):
        canvas.create_line(12, y, 18, y, **line)
    canvas.create_line(14, 14, 14, 20.5, **line)


def draw_open_trace_icon(canvas, color):
    """Page with a signal: open CAN trace."""
    icon_page(canvas, C.MUTED)
    canvas.create_line(11.5, 18, 13, 18, 13, 14, 15.5, 14, 15.5, 20, 17.5, 20, 17.5, 16, 18.5, 16,
                       **icon_line(C.ACCENT_INK))


def draw_open_panel_icon(canvas, color):
    """Page with a gauge: open panel."""
    icon_page(canvas, C.MUTED)
    pink = icon_hue(6)
    canvas.create_arc(11, 14, 19, 22, start=0, extent=180, style='arc', outline=pink, width=1.5, tags=('icon',))
    canvas.create_line(15, 18, 17.5, 15.5, **icon_line(pink))


def draw_panel_icon(canvas, color):
    """Gauge with a needle: Panel Viewer."""
    pink = icon_hue(6)
    canvas.create_arc(7, 8, 23, 24, start=-30, extent=240, style='arc', outline=pink, width=1.5, tags=('icon',))
    canvas.create_line(15, 16, 19.5, 11.5, **icon_line(icon_hue(1), 2))
    canvas.create_oval(13.5, 14.5, 16.5, 17.5, fill=pink, outline=pink, tags=('icon',))


def draw_database_icon(canvas, color):
    """Database cylinder."""
    purple = icon_hue(3)
    canvas.create_oval(8, 7, 22, 12, fill=purple, outline=purple, width=1.5, tags=('icon',))
    for top in (12, 18):
        canvas.create_arc(8, top, 22, top + 5, start=180, extent=180, style='arc', outline=purple, width=1.5,
                          tags=('icon',))
    canvas.create_line(8, 9.5, 8, 20.5, **icon_line(purple))
    canvas.create_line(22, 9.5, 22, 20.5, **icon_line(purple))


def draw_trace_icon(canvas, color):
    """Table rows: Trace Viewer."""
    canvas.create_rectangle(8, 8, 22, 22, outline=C.MUTED, width=1.5, tags=('icon',))
    for y in (13, 17.5):
        canvas.create_line(8, y, 22, y, **icon_line(C.MUTED))
    canvas.create_line(13, 8, 13, 22, **icon_line(C.MUTED))
    canvas.create_line(15, 10.5, 20, 10.5, **icon_line(icon_hue(2), 2))


def draw_generator_icon(canvas, color):
    """CAN data frame with an outgoing arrow: Generator."""
    green = icon_hue(4)
    canvas.create_rectangle(5, 9, 16, 21, outline=C.MUTED, width=1.5, tags=('icon',))
    canvas.create_line(8, 13, 13, 13, **icon_line(green))
    canvas.create_line(8, 17, 13, 17, **icon_line(green))
    arrow = icon_line(green, 2)
    canvas.create_line(19, 15, 25, 15, **arrow)
    canvas.create_line(22, 12, 25, 15, 22, 18, **arrow)


def draw_logic_icon(canvas, color):
    """Square wave: Logic Analyzer."""
    canvas.create_line(7, 20, 7, 11, 12, 11, 12, 20, 17, 20, 17, 11, 23, 11, **icon_line(icon_hue(5), 2))
    canvas.create_line(7, 24, 23, 24, **icon_line(C.MUTED))


def draw_ble_icon(canvas, color):
    """Bluetooth rune: BLE Monitor."""
    canvas.create_line(10, 11, 20, 19.5, 15, 23.5, 15, 6.5, 20, 10.5, 10, 19, **icon_line(icon_hue(5), 1.5))


def draw_scope_icon(canvas, color):
    """Screen with a sine wave: Oszilloskop."""
    canvas.create_rectangle(6, 7, 24, 20, outline=C.MUTED, width=1.5, tags=('icon',))
    canvas.create_line(11, 23.5, 19, 23.5, **icon_line(C.MUTED))
    points = []
    for step in range(15):
        points.extend((8 + step, 13.5 - 4 * math.sin(step / 14.0 * 2 * math.pi)))
    canvas.create_line(*points, smooth=True, **icon_line(icon_hue(4), 2))


def draw_graph_icon(canvas, color):
    """Axes with a signal curve: Graph Viewer."""
    canvas.create_line(8, 7, 8, 22, 23, 22, **icon_line(C.MUTED))
    canvas.create_line(10, 18, 13, 13, 16, 16, 19, 9, 22, 12, **icon_line(icon_hue(2), 2))


def config_types():
    return [(tr('CANtrix-Konfiguration'), '*.canconfig'), ('JSON', '*.json'), (tr('Alle Dateien'), '*')]


def config_name(path):
    """Name of a configuration file without folder and extension, '' if there is none."""
    return os.path.splitext(os.path.basename(path or ''))[0]


def _frame_time(frame):
    return frame.time


def _value_time(value):
    return value[0]  # (time, text) of an environment variable


def existing_file(path):
    return path if isinstance(path, str) and os.path.isfile(path) else None


if tk is not None:
    class AnalyserApp(object):
        def __init__(self, root):
            self.root = root
            self.settings = load_settings(SETTINGS_PATH)
            # Databases of the configuration: [{'path', 'channel'}] (CAN_Databases.py); self.database is all of
            # them combined ({'name', 'path', 'messages', 'environment', 'databases'}), None without one.
            self.database_entries = []
            self.vector_io = None
            self.shelly = None  # Shelly The Pill (CAN_Shelly.py): read while the live recording runs
            self.shelly_reader = None
            self.shelly_queue = queue.Queue()
            self.shelly_text = ''
            self._shelly_state = None
            self._live_running = False
            self.ble_variables = []  # environment variables of the BLE Monitor
            self.ble_values = {}  # their latest values, by name
            self.ble_pending = collections.deque(maxlen=10000)  # values while no Trace Viewer is open
            self.database = None
            self._database_cache = {}  # path -> ((mtime, size), database): unchanged files are not read again
            self.palette = None  # open command search (CAN_CommandPalette.py)
            self.config_window = None  # open ConfigWindow (CAN_ConfigWindow.py): databases, traces, panels, …
            # Content of the configuration when it was last loaded or saved (_config_content); None while a
            # configuration is being loaded. A difference is shown with * in the title (config_changed).
            self._saved_config = None
            self._title = None
            # Traces of the configuration: [{'path'}] (CAN_Traces.py); self.trace is all of them combined into one
            # ({'name', 'path', 'frames', 'status_count', 'recent', 'environment', 'start', 'traces'}), None without.
            self.trace_entries = []
            self.trace = None
            self._trace_cache = {}  # path -> ((mtime, size), trace as read): unchanged files are not read again
            self.generator_entries = []  # entries of the generator (CAN_Generator.py), kept while it is closed
            self.panels = {}  # window key -> panel {'name', 'path', 'title', 'width', 'height', 'controls'} (read_panel)
            self.config_path = None
            self.channel = None  # selected CAN channel (e.g. '1'), None for all; part of the configuration
            self.errors = []
            self.connection_text = ''
            self.windows = {}  # key -> (Toplevel, App)
            self.results = queue.Queue()
            self.loading = 0
            self._load_ids = dict((kind, 0) for kind in FILE_KINDS)
            self._config_generation = 0  # increases with every new or loaded configuration
            self._pending = {}  # kind -> path of a file that is being read
            # kind -> (load id, share done 0..1), written by the loading thread, shown by _update_progress
            self._progress = {}
            self._progress_rows = {}  # kind -> (row frame, progress bar, percent text)
            # Plugins belong to the configuration (.canconfig). Plugins from older versions, stored in the
            # settings file, start in the current, not yet saved configuration; they leave the settings
            # file once they were saved in a configuration (write_config).
            self.plugins = normalize_plugins(self.settings.get('plugins'))
            self.plugin_runs = []  # PluginRun windows
            self.info = None  # open InfoWindow
            self.ask_window = None  # open 'Trixie fragen' (CAN_TrixieAsk.py)
            self.about = None  # open AboutWindow

            set_language(self.settings.get('language'))
            self.status_var = tk.StringVar()
            set_text(self.status_var, 'Bereit')
            self.trixie_enabled = tk.BooleanVar(value=False)
            self.trixie = None
            set_dark_mode(root, self.settings.get('dark_mode') is not False)  # dark by default
            apply_appearance(root)
            self.dark_var = tk.BooleanVar(value=is_dark_mode())
            # Source of the viewers: 'trace' (loaded trace) or 'live' (recording), for Trace and Panel Viewer together
            self.source = tk.StringVar(value='trace')  # always starts with Trace, not remembered
            self.settings.pop('source', None)  # remembered by older versions
            self.panel_fit = tk.BooleanVar(value=self.settings.get('panel_fit') is not False)  # panels always at their best size
            self.docked = tk.BooleanVar(value=self.settings.get('docked') is True)  # windows as tabs in this window
            # Menu bar (macOS) / system tray (Windows): TrayIcon while the app lives there; not remembered
            self.tray_var = tk.BooleanVar(value=False)
            self.tray = None
            self._tray_hidden = []  # windows hidden when the app moved into the tray
            self._tray_docked = False  # docked view suspended while the app is in the tray
            self.run_var = tk.StringVar(value='stop')  # 'start' while recording or playing
            self._can_start = False
            # Time controls of the Panel Viewer (the Panel Viewer takes these variables over, see open_window).
            self.time_var = tk.StringVar(value='—')
            self.speed_var = tk.StringVar(value=self.settings.get('speed') if self.settings.get('speed') in SPEEDS
                                          else DEFAULT_SPEED)
            self.follow_var = tk.BooleanVar(value=self.settings.get('follow_cursor') is not False)
            self._setting_slider = False
            self._local_moment, self._local_job, self._local_last = 0.0, None, 0.0
            self._play_engaged = False  # the Trace Viewer shows only up to the playing position
            self.selection = None  # selected time range (start, end) of the trace; None = all
            # Checkmarks in the menu "Sprache": one per language, only the current one is set
            self.language_vars = dict((code, tk.BooleanVar(value=code == language())) for code, _ in LANGUAGES)

            root.title('CANtrix')
            if self.settings.get('main_layout', 1) < 2:
                # Once: the main window got bigger; keep the saved position, use the new size.
                position = str(self.settings.get('geometry', '')).partition('+')
                self.settings['geometry'] = '%dx%d' % MAIN_SIZE + (position[1] + position[2] if position[1] else '')
                self.settings['main_layout'] = 2
            geometry = initial_geometry(root, self.settings, '%dx%d' % MAIN_SIZE)
            root.geometry(geometry)
            root.minsize(560, 320)
            self.theme = Theme(root)
            self._build_menu()
            self._build_body()
            self.trixie = Trixie(root, self.status_var, on_click=self.show_trixie_ask)
            # The toolbar (with the time controls) must fit: widen the window if it is narrower.
            root.update_idletasks()
            size = re.match(r'(\d+)x(\d+)', geometry)
            if size and int(size.group(1)) < root.winfo_reqwidth():
                root.geometry('%dx%s' % (root.winfo_reqwidth(), size.group(2)))
            self._mark_saved()  # the start counts as saved
            self.render_status()
            root.protocol('WM_DELETE_WINDOW', self._main_window_closed)
            if root.tk.call('tk', 'windowingsystem') == 'aqua':
                root.createcommand('tk::mac::Quit', self.close)
            self._poll_job = root.after(60, self.poll_results)

        @property
        def database_path(self):
            return self.database['path'] if self.database else None

        @property
        def trace_path(self):
            return self.trace['path'] if self.trace else None

        def panel_keys(self):
            """Keys of the loaded panels in order."""
            return sorted(self.panels, key=panel_number)

        @property
        def panel(self):
            """The first panel (None without one)."""
            keys = self.panel_keys()
            return self.panels[keys[0]] if keys else None

        @property
        def panel_path(self):
            return self.panel['path'] if self.panel else None

        def _free_panel_key(self):
            number = 0
            while panel_key(number) in self.panels or panel_key(number) in self.windows:
                number += 1
            return panel_key(number)

        def _panel_apps(self):
            """The open Panel Viewers in order; the first one is the master of the time controls."""
            keys = sorted((key for key in self.windows if is_panel_key(key)), key=panel_number)
            return [self.windows[key][1] for key in keys]

        def _master(self):
            apps = self._panel_apps()
            return apps[0] if apps else None

        def _assign_master(self):
            """The first Panel Viewer owns the time controls and reports time and playing; the others follow."""
            for index, app in enumerate(self._panel_apps()):
                if index == 0:
                    app.time_var, app.speed_var, app.follow_var = self.time_var, self.speed_var, self.follow_var
                    app.on_time_changed = self._time_changed
                    app.on_playing_changed = self._playing_changed
                else:
                    app.on_time_changed = app.on_playing_changed = None
                    app.time_var = tk.StringVar()
                    app.follow_var = tk.BooleanVar(value=False)
            self._push_range()

        # ------------------------------------------------------------ layout

        def _build_menu(self):
            """The menu bar is shared by the main window and all child windows (see attach_menu)."""
            aqua = self.root.tk.call('tk', 'windowingsystem') == 'aqua'
            mod, label = ('Command', 'Cmd') if aqua else ('Control', 'Ctrl')
            menubar = self.menubar = tk.Menu(self.root)

            file_menu = self.file_menu = tk.Menu(menubar, tearoff=False)
            file_menu.add_command(label=tr('Neue Konfiguration'), accelerator=label + '+N', command=self.new_config)
            file_menu.add_command(label=tr('Konfiguration laden…'), accelerator=label + '+L',
                                  command=self.load_config_dialog)
            file_menu.add_command(label=tr('Konfiguration speichern'), accelerator=label + '+S',
                                  command=self.save_config)
            file_menu.add_command(label=tr('Konfiguration speichern unter…'), command=self.save_config_as)
            self._recent_start = file_menu.index(tk.END) + 1
            self._recent_items = 0
            file_menu.add_separator()
            file_menu.add_command(label=tr('Konfiguration bearbeiten…'), command=self.show_config)
            file_menu.add_command(label=tr('Datenbasen…'), accelerator=label + '+D',
                                  command=self.configure_databases)
            file_menu.add_command(label=tr('CAN-Traces…'), accelerator=label + '+O', command=self.configure_traces)
            file_menu.add_command(label=tr('Panel öffnen…'), accelerator=label + '+P', command=self.open_panel)
            file_menu.add_separator()
            file_menu.add_command(label=tr(workspace_menu_text()), command=self.open_workspace)
            file_menu.add_command(label=tr('Beispiele wiederherstellen'), command=self.restore_examples)
            file_menu.add_separator()
            # On macOS Cmd+Q already quits through tk::mac::Quit; the label only shows it.
            file_menu.add_command(label=tr('Beenden'), accelerator=label + '+Q' if aqua else '', command=self.close)
            menubar.add_cascade(label=tr('Datei'), menu=file_menu)

            # Ansicht: the main windows; Werkzeuge: measuring tools; both with Cmd/Ctrl+1…8 (WINDOWS order).
            window_menu = tk.Menu(menubar, tearoff=False)
            window_menu.add_command(label=tr('Hauptfenster'), command=self.show_main_window)
            window_menu.add_separator()
            tool_menu = tk.Menu(menubar, tearoff=False)
            window_keys = []
            for number, (key, title) in enumerate(WINDOWS, 1):
                menu = tool_menu if key in TOOL_KEYS else window_menu
                menu.add_command(label=tr(title), accelerator='%s+%d' % (label, number),
                                 command=lambda key=key: self.show_window(key))
                window_keys.append((str(number), lambda key=key: self.show_window(key)))
            window_menu.add_separator()
            window_menu.add_checkbutton(label=tr('Gedockte Ansicht'), variable=self.docked, command=self.toggle_docked)
            if CAN_Tray.AVAILABLE:
                label_text = tr('In die Menüleiste') if aqua else tr('In den Infobereich (Systemtray)')
                window_menu.add_checkbutton(label=label_text, variable=self.tray_var, command=self.toggle_tray)
            menubar.add_cascade(label=tr('Ansicht'), menu=window_menu)
            menubar.add_cascade(label=tr('Werkzeuge'), menu=tool_menu)

            # Messung: Start/Stop (entries 0 and 1, state in _update_recording_buttons), data source, CAN channel.
            measure_menu = self.measure_menu = tk.Menu(menubar, tearoff=False)
            measure_menu.add_command(label=tr('Start'), command=self.start_recording)
            measure_menu.add_command(label=tr('Stop'), command=self.stop_recording)
            measure_menu.add_separator()
            for value, text in SOURCES:
                measure_menu.add_radiobutton(label=text, value=value, variable=self.source,
                                             command=self.change_source)
            measure_menu.add_separator()
            measure_menu.add_command(label=tr('CAN-Kanal auswählen…'), command=self.choose_channel)
            measure_menu.add_separator()
            # Triggers of the Logic Analyzer and the oscilloscope: rebuilt when their state changes (render_status).
            # No postcommand: Tk on macOS runs the postcommands of all menus when the menu bar is clicked, and a
            # menu rebuilt at that moment only appears after the mouse moves.
            self.trigger_menu = tk.Menu(measure_menu, tearoff=False)
            self._trigger_entries = None
            measure_menu.add_cascade(label=tr('Trigger'), menu=self.trigger_menu)
            self._build_trigger_menu()
            menubar.add_cascade(label=tr('Messung'), menu=measure_menu)

            # Einstellungen: sources of the live recording, then the appearance.
            settings_menu = tk.Menu(menubar, tearoff=False)
            settings_menu.add_command(label=tr('CAN-Interface…'), command=self.configure_recorder)
            settings_menu.add_command(label=tr('Vector I/O Configuration…'), command=self.configure_vector_io)
            settings_menu.add_command(label=tr('Shelly The Pill…'), command=self.configure_shelly)
            settings_menu.add_command(label=tr('TRACE32…'), command=self.configure_debugger)
            settings_menu.add_separator()
            settings_menu.add_checkbutton(label='Dark Mode', variable=self.dark_var, command=self.toggle_dark_mode)
            language_menu = tk.Menu(settings_menu, tearoff=False)
            for code, name in LANGUAGES:
                language_menu.add_checkbutton(label=name, variable=self.language_vars[code],
                                              command=lambda code=code: self.change_language(code))
            settings_menu.add_cascade(label=tr('Sprache'), menu=language_menu)
            settings_menu.add_checkbutton(label=tr('Panel Größe immer optimal'), variable=self.panel_fit,
                                          command=self.toggle_panel_fit)
            settings_menu.add_checkbutton(label=tr('Trixie anzeigen'), variable=self.trixie_enabled,
                                          command=self.toggle_trixie)
            settings_menu.add_separator()
            settings_menu.add_command(label=tr('Arbeitsordner wählen…'), command=self.choose_workspace)
            menubar.add_cascade(label=tr('Einstellungen'), menu=settings_menu)

            self.plugin_menu = tk.Menu(menubar, tearoff=False)
            self.plugin_menu.add_command(label=tr('Plugins konfigurieren…'), command=self.configure_plugins)
            menubar.add_cascade(label='Plugins', menu=self.plugin_menu)

            info_menu = tk.Menu(menubar, tearoff=False)
            info_menu.add_command(label=tr('Befehl suchen…'), accelerator=label + '+K',
                                  command=self.show_command_palette)
            info_menu.add_command(label=tr('Trixie fragen…'), command=self.show_trixie_ask)
            info_menu.add_separator()
            info_menu.add_command(label=tr('Hilfe'), command=self.show_info)
            info_menu.add_command(label=tr('Auf Update prüfen'), command=self.check_for_update)
            info_menu.add_command(label=tr('Über CANtrix'), command=self.show_about)
            menubar.add_cascade(label='Info', menu=info_menu)

            self.shortcuts = [('<%s-%s>' % (mod, key), command) for key, command in (
                ('n', self.new_config), ('d', self.configure_databases), ('o', self.configure_traces), ('p', self.open_panel),
                ('l', self.load_config_dialog), ('s', self.save_config), ('k', self.show_command_palette))] + [
                ('<%s-Key-%s>' % (mod, key), command) for key, command in window_keys]
            self.attach_menu(self.root)
            self.update_recent_menu()
            self.update_plugin_menu()

        def attach_menu(self, window):
            """Show the main menu and its shortcuts in a window, so it is visible in every window."""
            window.configure(menu=self.menubar)
            for sequence, command in self.shortcuts:
                window.bind(sequence, lambda event, command=command: command())

        def show_command_palette(self):
            """Menu 'Info > Befehl suchen…' (Cmd/Ctrl+K): search all menu commands, over the window in front."""
            if self.palette is not None:
                try:
                    self.palette.window.lift()
                    self.palette.entry.focus_force()
                    return
                except tk.TclError:
                    self.palette = None
            try:
                focus = self.root.focus_get()
            except (KeyError, tk.TclError):
                focus = None
            parent = focus.winfo_toplevel() if focus is not None else self.root
            if parent.wm_state() == 'withdrawn':
                parent = self.root
            self.palette = CommandPalette(parent, self.menubar, skip=(tr('Befehl suchen…'),),
                                          on_close=self._palette_closed)

        def _palette_closed(self):
            self.palette = None

        def show_trixie_ask(self):
            """Menu 'Info > Trixie fragen…' and a click on Trixie's speech bubble: search help and menus."""
            if self.ask_window is not None:
                try:
                    self.ask_window.window.deiconify()
                    self.ask_window.window.lift()
                    self.ask_window.entry.focus_force()
                    return
                except tk.TclError:
                    self.ask_window = None
            trixie = self.trixie if self.trixie_enabled.get() else None
            self.ask_window = AskWindow(self.root, self.menubar, self._show_help_section, trixie=trixie,
                                        skip=(tr('Befehl suchen…'), tr('Trixie fragen…')),
                                        on_close=self._ask_closed)

        def _ask_closed(self):
            self.ask_window = None

        def _show_help_section(self, number, terms):
            self.show_info()
            self.info.show_section(number, terms)

        def show_main_window(self):
            if self.docked.get():
                if self.status_host is None:
                    self._build_status()  # the status pane was closed
                else:
                    self.status_host.tkraise()
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()

        # ------------------------------------------------------------ menu bar / system tray

        def toggle_tray(self):
            if self.tray_var.get():
                self.enter_tray()
            else:
                self.leave_tray()

        def enter_tray(self):
            """Hide all windows and show the icon in the menu bar (macOS) or the system tray (Windows)."""
            if self.tray is not None:
                return
            if self.docked.get() and not self._confirm_reopen():
                self.tray_var.set(False)
                return
            try:
                self.tray = CAN_Tray.TrayIcon(self.root, self._tray_items, APP_ICON, WINDOWS_ICON)
            except Exception as error:  # the native icon could not be created
                self.tray_var.set(False)
                messagebox.showerror('CANtrix', str(error), parent=self.root)
                return
            self.tray_var.set(True)
            # Every window opens on its own from the tray, so the docked view (panes inside the main window)
            # is suspended until the tray is left.
            if self.docked.get():
                self.docked.set(False)
                self._tray_docked = self._apply_docked()
            self._tray_hidden = [window for window in CAN_Tray.windows_of(self.root)
                                 if window.wm_state() != 'withdrawn']
            for window in self._tray_hidden:
                window.withdraw()

        def _confirm_reopen(self):
            """Switching between docked and free windows reopens them: ask before a live recording gets lost."""
            viewer = self._viewer()
            if viewer is None or not viewer._live_trace['frames']:
                return True
            self.root.deiconify()
            return messagebox.askokcancel(
                'CANtrix', tr('Die Fenster werden neu geöffnet, dabei geht die Live-Aufzeichnung verloren. Fortfahren?'),
                parent=self.root)

        def leave_tray(self, quitting=False):
            """Remove the icon and show the main window and the windows hidden before again.
            quitting: the app ends, so the windows are not docked again, only the setting is kept."""
            if self.tray is None:
                return
            if self._tray_docked and not quitting and not self._confirm_reopen():
                self.tray_var.set(True)
                return
            self.tray.destroy()
            self.tray = None
            self.tray_var.set(False)
            for window in self._tray_hidden:
                try:
                    if window.winfo_exists() and window.wm_state() == 'withdrawn':
                        window.deiconify()
                except tk.TclError:
                    pass
            self._tray_hidden = []
            if self._tray_docked:
                self._tray_docked = False
                if quitting:
                    self.settings['docked'] = True
                else:
                    self.root.deiconify()  # the panes need the size of the work area
                    self.root.update_idletasks()
                    self.docked.set(True)
                    self._apply_docked()
            self.show_main_window()

        def _tray_items(self):
            items = [(tr('Hauptfenster'), self.show_main_window), None]
            items.extend((tr(title), lambda key=key: self._tray_window(key)) for key, title in WINDOWS)
            if self.plugins:
                items.append(None)
                items.extend((plugin['name'], lambda plugin=plugin: self._tray_plugin(plugin))
                             for plugin in self.plugins)
            running = self.run_var.get() == 'start'
            can_start = not running and self._can_start
            source = self.source.get()
            items.extend((None, ('Start', self.start_recording, {'enabled': can_start}),
                          ('Stop', self.stop_recording, {'enabled': running}),
                          ('Trace', lambda: self._tray_source('trace'), {'checked': source != 'live'}),
                          ('Live', lambda: self._tray_source('live'), {'checked': source == 'live'})))
            settings = (('CAN-Kanal auswählen…', self.choose_channel), ('CAN-Interface…', self.configure_recorder),
                        ('Vector I/O Configuration…', self.configure_vector_io),
                        ('Shelly The Pill…', self.configure_shelly), ('TRACE32…', self.configure_debugger))
            items.extend((None, (tr('Einstellungen'),
                                 [(tr(label), lambda command=command: self._tray_dialog(command))
                                  for label, command in settings])))
            aqua = self.root.tk.call('tk', 'windowingsystem') == 'aqua'
            items.extend((None, (tr('Menüleiste verlassen') if aqua else tr('Infobereich verlassen'), self.leave_tray),
                          (tr('Beenden'), self.close)))
            return items

        def _tray_source(self, value):
            if value != self.source.get():
                self.source.set(value)
                self.change_source()

        def _tray_dialog(self, command):
            """Settings dialog from the tray menu; only one at a time (the menu stays usable while it is open)."""
            dialog = self.root.grab_current()
            if dialog is not None:
                dialog.winfo_toplevel().lift()
                return
            command()

        def _tray_window(self, key):
            if key != 'panel_viewer':
                self.open_window(key)
                return
            keys = sorted(set(self.panel_keys()) | set(other for other in self.windows if is_panel_key(other)),
                          key=panel_number)
            for other in keys:
                self.open_window(other)
            if not keys:  # no panel yet: an empty Panel Viewer, which is the parent of the file dialog
                self.open_window('panel_viewer')
                if 'panel_viewer' in self.windows:
                    self.open_panel(self.windows['panel_viewer'][0])

        def _tray_plugin(self, plugin):
            # Messages of a plugin that cannot start need a visible parent.
            if not os.path.isfile(script_path(plugin)) or (plugin['pass_trace'] and not self.trace_path):
                self.show_main_window()
            self.run_plugin(plugin)

        def _main_window_closed(self):
            """Close button of the main window: in the menu bar / tray the app keeps running."""
            if self.tray is not None:
                self.root.withdraw()
            else:
                self.close()

        def _build_body(self):
            theme = self.theme
            self._build_toolbar()
            theme.footer(self.root, self.status_var)
            # The work area: the status summary fills it; in the docked view it and the windows are panes in it.
            self.area = tk.Frame(self.root, background=C.APP_BG)
            self.area.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            self.area.bind('<Configure>', lambda event: self._refit_panes())
            self.watermark_canvas = tk.Canvas(self.area, borderwidth=0, highlightthickness=0,
                                              background=C.APP_BG)
            self.watermark_canvas.place(relwidth=1, relheight=1)
            self.watermark_canvas.bind('<Configure>', lambda event: self._draw_watermark())
            self.status_host = None
            self.status_canvas = self.progress_frame = None
            self.status_rows = []  # (label, value, kind), see render_status
            self._draw_watermark()
            self._build_status()

        def _build_status(self):
            """(Re)build the status summary: a card filling the main window, or a pane in the docked view."""
            if self.status_host is not None:
                try:
                    self.status_host.destroy()
                except tk.TclError:
                    pass
            self._progress_rows = {}
            if self.docked.get():
                host = self.status_host = self._new_pane('status', tr('Status & Zusammenfassung'),
                                                         self._status_closed)
                parent = host.body
            else:
                host, _ = self.theme.pane(self.area, tr('Status & Zusammenfassung'))
                host.pack(fill=tk.BOTH, expand=True)
                self.status_host = parent = host
            canvas = self.status_canvas = tk.Canvas(parent, height=150, borderwidth=0, highlightthickness=0,
                                                    background=C.SURFACE)
            canvas.pack(fill=tk.BOTH, expand=True)
            canvas.bind('<Configure>', lambda event: self._draw_status())
            canvas.after_idle(self._draw_status)
            # Progress bars of the files being read, below the summary (shown only while loading).
            self.progress_frame = tk.Frame(parent, background=C.SURFACE)
            if hasattr(self, 'database_entries'):  # not during the first build (render_status follows later)
                self.render_status()
                self._update_progress()

        def _status_closed(self):
            """Close button of the status pane: it comes back with 'Ansicht > Hauptfenster'."""
            self._remember_pane('status', self.status_host)
            try:
                self.status_host.destroy()
            except tk.TclError:
                pass
            self.status_host = self.status_canvas = self.progress_frame = None
            self._progress_rows = {}

        # ------------------------------------------------------------ panes (docked view)

        def _new_pane(self, key, title, on_close, geometry=None):
            """Pane in the work area: geometry (dict) from a configuration, else the remembered one, else a default."""
            pane = FloatingPane(self.area, self.theme, title, on_close)
            geometry = geometry or self.settings.get('dock', {}).get(key)
            if not (isinstance(geometry, dict) and pane.apply_dict(geometry)):
                area_w, area_h = pane.area_size()
                count = len([child for child in self.area.winfo_children() if isinstance(child, FloatingPane)]) - 1
                if key == 'status':
                    pane.set_geometry(0, 0, int(area_w * 0.5), int(area_h * 0.55))
                else:
                    pane.set_geometry(40 + 30 * count, 24 + 24 * count, int(area_w * 0.7), int(area_h * 0.85))
                pane.default_geometry = True  # no saved geometry: the window may choose a better size
            pane.tkraise()
            return pane

        def _remember_pane(self, key, pane):
            if pane is not None:
                self.settings.setdefault('dock', {})[key] = pane.geometry_dict()

        def _refit_panes(self):
            for child in self.area.winfo_children():
                if isinstance(child, FloatingPane):
                    child.refit()

        def _status_action(self, label):
            """What a click on a group of the status overview opens: (text shown while hovering, command)."""
            actions = {
                tr('Konfiguration'): ('Konfiguration bearbeiten…', self.show_config),
                'Plugins': ('Plugins konfigurieren…', self.configure_plugins),
                'Plugin': ('Plugins konfigurieren…', self.configure_plugins),
                tr('Datenbasis'): ('Datenbasen…', self.configure_databases),
                'Trace': ('CAN-Traces…', self.configure_traces),
                tr('Trace-Status'): ('CAN-Traces…', self.configure_traces),
                tr('Trace-Ereignis'): ('CAN-Traces…', self.configure_traces),
                'Panel': ('Panels', lambda: self.show_config('panels')),
                tr('CAN-Kanal'): ('CAN-Kanal auswählen…', self.choose_channel),
                tr('Verbindung'): ('CAN-Interface…', self.configure_recorder),
                'Shelly': ('Shelly The Pill…', self.configure_shelly),
                tr('Aktive Quellen'): ('Quellen', lambda: self.show_config('sources')),
                'Trigger': ('Trigger', self._post_trigger_menu),
            }
            return actions.get(label)

        def _draw_status(self):
            """Draw the rows of the summary. A click on a group (rows with the same label) opens what belongs to
            it (_status_action); without a configuration the first steps follow (_draw_first_steps)."""
            canvas = self.status_canvas
            if canvas is None:
                return
            canvas.delete('all')
            width = canvas.winfo_width()
            theme = self.theme
            value_x = 16 + 130  # like the former tab stop of the text
            y = 12
            previous = None
            groups = []  # [label, first y, last y]
            for label, value, kind in self.status_rows:
                # Further rows of the same group (e.g. plugins) are only indented, without a label.
                if label != previous:
                    groups.append([label, y, y])
                    canvas.create_text(16, y, anchor=tk.NW, text=label, fill=C.MUTED, font=theme.font_heading,
                                       tags=('group%d' % (len(groups) - 1),))
                previous = label
                color = getattr(C, STATUS_COLORS[kind]) if kind else C.INK
                item = canvas.create_text(value_x, y, anchor=tk.NW, text=value, fill=color, font=theme.font_mono,
                                          width=max(100, width - value_x - 16), tags=('group%d' % (len(groups) - 1),))
                groups[-1][2] = canvas.bbox(item)[3]
                y = canvas.bbox(item)[3] + 6
            for number, (label, top, bottom) in enumerate(groups):
                action = self._status_action(label)
                if action is not None:
                    self._bind_status_group(canvas, 'group%d' % number, top, bottom, width, action)
            if self._first_steps_wanted():
                self._draw_first_steps(canvas, y + 24, width)

        def _bind_status_group(self, canvas, tag, top, bottom, width, action):
            """Hover highlight (a row-wide rectangle behind the texts) and click for one group of the overview."""
            text, command = action
            back = canvas.create_rectangle(6, top - 3, max(7, width - 6), bottom + 3, fill=C.SURFACE, outline='',
                                           tags=(tag,))
            canvas.tag_lower(back)

            def enter(_event):
                canvas.itemconfigure(back, fill=C.ACCENT_SOFT)
                canvas.configure(cursor='hand2')
                canvas.delete('status_hint')
                canvas.create_text(width - 16, top, anchor=tk.NE, text='→ ' + tr(text), fill=C.ACCENT_INK,
                                   font=self.theme.font_label, tags=('status_hint', tag))

            def leave(_event):
                canvas.itemconfigure(back, fill=C.SURFACE)
                canvas.configure(cursor='')
                canvas.delete('status_hint')

            canvas.tag_bind(tag, '<Enter>', enter)
            canvas.tag_bind(tag, '<Leave>', leave)
            canvas.tag_bind(tag, '<ButtonRelease-1>', lambda event: command())

        def _first_steps_wanted(self):
            """Nothing to show yet: no configuration file, no databases, traces or panels, nothing loading."""
            return not (self.config_path or self.database_entries or self.trace_entries or self.panels
                        or self._pending)

        def _first_steps(self):
            label = 'Cmd' if self.root.tk.call('tk', 'windowingsystem') == 'aqua' else 'Ctrl'
            steps = [('Datenbasis hinzufügen', 'DBC, ARXML oder HTML', self._add_database_files),
                     ('Trace öffnen', 'ASC, BLF, MF4, TRC, candump und mehr', self._add_trace_files)]
            if os.path.isfile(DEMO_CONFIG):
                steps.append(('Demo-Konfiguration laden', 'Beispiel mit Datenbasis, Trace und Panel',
                              lambda: self.load_config(DEMO_CONFIG)))
            return steps, tr('Tipp: %s+K sucht jeden Befehl, z. B. „Kanal“ oder „Dark Mode“.') % label

        def _draw_first_steps(self, canvas, top, width):
            """Large actions for the empty state: add a database, open a trace, load the demo configuration."""
            theme = self.theme
            steps, tip = self._first_steps()
            canvas.create_text(16, top, anchor=tk.NW, text=tr('Erste Schritte'), fill=C.INK, font=theme.font_title)
            top += 34
            card_w, card_h, gap = 260, 68, 14
            for number, (title, text, command) in enumerate(steps):
                x = 16 + number * (card_w + gap)
                tag = 'step%d' % number
                frame = rounded_rect(canvas, x, top, x + card_w, top + card_h, 10, fill=C.SURFACE_ALT,
                                     outline=C.LINE_STRONG, width=1, tags=(tag,))
                canvas.create_text(x + 16, top + 14, anchor=tk.NW, text=tr(title), fill=C.ACCENT_INK,
                                   font=theme.font_heading, tags=(tag,))
                canvas.create_text(x + 16, top + 38, anchor=tk.NW, text=tr(text), fill=C.MUTED,
                                   font=theme.font_axis, width=card_w - 32, tags=(tag,))

                def enter(_event, frame=frame):
                    canvas.itemconfigure(frame, outline=C.ACCENT, fill=C.ACCENT_SOFT)
                    canvas.configure(cursor='hand2')

                def leave(_event, frame=frame):
                    canvas.itemconfigure(frame, outline=C.LINE_STRONG, fill=C.SURFACE_ALT)
                    canvas.configure(cursor='')

                canvas.tag_bind(tag, '<Enter>', enter)
                canvas.tag_bind(tag, '<Leave>', leave)
                canvas.tag_bind(tag, '<ButtonRelease-1>', lambda event, command=command: command())
            canvas.create_text(16, top + card_h + 16, anchor=tk.NW, text=tip, fill=C.MUTED, font=theme.font_label)

        def _add_database_files(self):
            """First step "Datenbasis hinzufügen": the tab Datenbasen with the file selection."""
            self.show_config('databases')
            self.root.after_idle(self.config_window.databases.choose_files)

        def _add_trace_files(self):
            """First step "Trace öffnen": the tab CAN-Traces with the file selection."""
            self.show_config('traces')
            self.root.after_idle(self.config_window.traces.choose_files)

        def _draw_watermark(self):
            """Draw the subtle name behind the windows on the main work area."""
            canvas = self.watermark_canvas
            if canvas is None:
                return
            canvas.delete('all')
            canvas.create_text(max(24, canvas.winfo_width() - 28), max(24, canvas.winfo_height() - 24),
                               anchor=tk.SE, text='CANtrix', fill=C.LINE_STRONG, font=self.theme.font_brand)

        def _build_toolbar(self):
            """Toolbar with configuration, viewer and recording controls."""
            label = 'Cmd' if self.root.tk.call('tk', 'windowingsystem') == 'aqua' else 'Ctrl'
            toolbar = tk.Frame(self.root, background=C.SURFACE)
            toolbar.pack(side=tk.TOP, fill=tk.X, padx=16, pady=10)
            save_tip = lambda: (tr('Konfiguration speichern (%s+S)') % label if self.config_path
                                else tr('Konfiguration speichern unter…'))
            icons = {'database_viewer': draw_database_icon, 'trace_viewer': draw_trace_icon, 'graph_viewer': draw_graph_icon,
                     'generator': draw_generator_icon, 'logic': draw_logic_icon, 'ble': draw_ble_icon,
                     'scope': draw_scope_icon, 'panel_viewer': draw_panel_icon}
            groups = (
                ((draw_new_icon, self.new_config, lambda: tr('Neue Konfiguration (%s+N)') % label),
                 (draw_open_icon, self.load_config_dialog, lambda: tr('Konfiguration laden… (%s+L)') % label),
                 (draw_save_icon, self.save_config, save_tip)),
                ((draw_open_database_icon, self.configure_databases, lambda: tr('Datenbasen… (%s+D)') % label),
                 (draw_open_trace_icon, self.configure_traces, lambda: tr('CAN-Traces… (%s+O)') % label),
                 (draw_open_panel_icon, self.open_panel, lambda: tr('Panel öffnen… (%s+P)') % label)),
                tuple((icons[key], lambda key=key: self.show_window(key), lambda title=title: tr(title))
                      for key, title in WINDOWS if key not in TOOL_KEYS),
            )
            for index, group in enumerate(groups):
                if index:
                    tk.Frame(toolbar, background=C.SURFACE, width=18).pack(side=tk.LEFT)
                for draw, command, tip in group:
                    self.theme.icon_button(toolbar, draw, command, tip).pack(side=tk.LEFT, padx=(0, 6))
            # The tools (Generator, Logic Analyzer, BLE Monitor, oscilloscope) behind one drop-down icon.
            tools = self.theme.icon_button(toolbar, draw_tools_icon, lambda: self._post_tools_menu(tools),
                                           lambda: tr('Werkzeuge: Generator, Logic Analyzer, BLE Monitor, Oszilloskop'))
            tools.pack(side=tk.LEFT, padx=(0, 6))
            # Next to the icons: Start/Stop of the recording, then Trace/Live for Trace Viewer and Panel Viewer.
            # Like Trace/Live: the active state (recording/playing = Start, otherwise Stop) is highlighted.
            tk.Frame(toolbar, background=C.SURFACE, width=18).pack(side=tk.LEFT)
            # One toggle: stopped shows Start (triangle = play the trace, dot = record live), running shows Stop
            # (square, highlighted).
            self.run_button = self.theme.icon_button(
                toolbar, lambda canvas, color: self._run_icon()(canvas, color),
                self.toggle_recording, self._run_tooltip, active=lambda: self.run_var.get() == 'start')
            self.run_button.reason = lambda: tr('Kein Trace zum Abspielen geladen (Datei > CAN-Traces…)')
            self.run_button.pack(side=tk.LEFT, padx=(0, 6))
            tk.Frame(toolbar, background=C.SURFACE, width=12).pack(side=tk.LEFT)
            # One toggle: shows the active data source (page = Trace, radio waves = Live); a click switches.
            self.source_button = self.theme.icon_button(
                toolbar, lambda canvas, color: (draw_source_live_icon if self.source.get() == 'live'
                                                else draw_source_trace_icon)(canvas, color),
                lambda: self._choose_source('trace' if self.source.get() == 'live' else 'live'),
                lambda: tr('Datenquelle Live – Klick: Trace') if self.source.get() == 'live'
                else tr('Datenquelle Trace – Klick: Live'),
                active=lambda: self.source.get() == 'live')
            self.source_button.pack(side=tk.LEFT, padx=(0, 6))
            self.source_text = tk.StringVar(value='Live' if self.source.get() == 'live' else 'Trace')
            ttk.Label(toolbar, textvariable=self.source_text, width=6, foreground=C.MUTED).pack(side=tk.LEFT)
            # CAN channel shown by Trace Viewer and Panel Viewer (also under "Messung > CAN-Kanal auswählen…").
            self.channel_var = tk.StringVar()
            self.channel_box = ttk.Combobox(toolbar, textvariable=self.channel_var, state='readonly', width=11)
            self.channel_box.pack(side=tk.LEFT, padx=(6, 0))
            self.channel_box.bind('<<ComboboxSelected>>', lambda event: self._channel_selected())
            self.theme.bind_tooltip(self.channel_box, lambda: tr('CAN-Kanal für Trace Viewer und Panel Viewer'))
            self._update_channel_box()
            for variable in (self.run_var, self.source):
                variable.trace_add('write', lambda *args: self._refresh_toolbar_icons())
            self.source.trace_add('write', lambda *args: self.source_text.set(
                'Live' if self.source.get() == 'live' else 'Trace'))
            # Time of the Panel Viewer (trace state): slider, time, speed, follow the cursor of the Trace Viewer.
            # Only in the state Trace: hidden while the data source is Live (_update_time_controls).
            toolbar = self.time_frame = tk.Frame(toolbar, background=C.SURFACE)
            toolbar.pack(side=tk.RIGHT)
            self.follow_box = ttk.Checkbutton(toolbar, text=tr('Cursor des Trace Viewers folgen'),
                                              variable=self.follow_var, command=self._remember_time_settings)
            self.follow_box.pack(side=tk.RIGHT)
            self.speed_box = ttk.Combobox(toolbar, textvariable=self.speed_var, values=SPEEDS, width=5,
                                          state='readonly')
            self.speed_box.pack(side=tk.RIGHT, padx=(0, 12))
            self.speed_box.bind('<<ComboboxSelected>>', lambda event: self._remember_time_settings())
            ttk.Label(toolbar, text=tr('Tempo'), foreground=C.MUTED).pack(side=tk.RIGHT, padx=(12, 6))
            ttk.Label(toolbar, textvariable=self.time_var, width=18, anchor=tk.E,
                      font=self.theme.font_mono).pack(side=tk.RIGHT)
            self.time_slider = ttk.Scale(toolbar, orient=tk.HORIZONTAL, from_=0.0, to=1.0, length=TIME_SLIDER_LENGTH,
                                         command=self.on_time_slider)
            self.time_slider.pack(side=tk.RIGHT, padx=(12, 8))
            # Two bars on the time slider select the range of the trace (Trace Viewer, Graph Viewer, saving).
            self.range_markers = []
            for index in (0, 1):
                marker = tk.Frame(toolbar, width=6, bg=C.WARNING, cursor='sb_h_double_arrow')
                marker.bind('<B1-Motion>', lambda event, which=index: self._drag_marker(which, event))
                marker.bind('<ButtonRelease-1>', lambda event: self._apply_selection())
                self.theme.bind_tooltip(marker, lambda index=index: self._range_marker_tooltip(index))
                self.range_markers.append(marker)
            self.time_slider.bind('<Configure>', lambda event: self._place_markers(), add='+')
            self._update_recording_buttons()

        # ------------------------------------------------------------ work folder (CAN_Workspace.py)

        def open_workspace(self):
            """Menu 'Arbeitsordner im Finder/Explorer zeigen': the folder with Database, Traces, Panel, Plugins in Finder/Explorer."""
            if os.path.isdir(ROOT):
                open_file(ROOT)
            else:
                messagebox.showerror(tr('Arbeitsordner'), tr('Der Arbeitsordner fehlt: %s') % ROOT, parent=self.root)

        def restore_examples(self):
            """Menu 'Beispiele wiederherstellen': copy missing example files into the work folder; existing files
            stay unchanged."""
            try:
                copied = restore_examples(ROOT)
            except OSError as error:
                messagebox.showerror(tr('Beispiele wiederherstellen'),
                                     tr('Die Beispiele konnten nicht kopiert werden: %s') % error, parent=self.root)
                return
            if copied:
                text = tr('%s Beispieldateien kopiert nach:\n%s') % (len(copied), ROOT)
            elif workspace_info()[1] == 'project':
                text = tr('Die Beispiele liegen im Projektordner:\n%s') % ROOT
            else:
                text = tr('Alle Beispiele sind schon vorhanden in:\n%s') % ROOT
            messagebox.showinfo(tr('Beispiele wiederherstellen'), text, parent=self.root)
            self.render_status()

        def choose_workspace(self):
            """Menu 'Arbeitsordner wählen…': stored as 'workspace' in ~/.cantrix.json, used from the next start
            (all windows and plugins take ROOT when they are loaded)."""
            path = filedialog.askdirectory(parent=self.root, title=tr('Arbeitsordner wählen'),
                                           initialdir=ROOT if os.path.isdir(ROOT) else None, mustexist=False)
            if not path:
                return
            path = os.path.abspath(path)
            try:
                prepare_workspace(path)
            except OSError as error:
                messagebox.showerror(tr('Arbeitsordner'), tr('Der Ordner kann nicht benutzt werden: %s') % error,
                                     parent=self.root)
                return
            if os.path.normcase(path) == os.path.normcase(natural_workspace()[0]):
                self.settings.pop('workspace', None)  # the folder used anyway (sources: project, program: documents)
            else:
                self.settings['workspace'] = path
            save_settings(self.settings, SETTINGS_PATH)
            if os.path.normcase(path) == os.path.normcase(ROOT):
                return
            messagebox.showinfo(tr('Arbeitsordner'), tr('Neuer Arbeitsordner ab dem nächsten Start:\n%s') % path,
                                parent=self.root)

        def toggle_trixie(self):
            if self.trixie_enabled.get():
                self.trixie.show()
                self.trixie.say(tr('Hallo! Ich bin Trixie. Klick auf meine Sprechblase, wenn du etwas wissen willst.'))
            else:
                self.trixie.hide()

        def _choose_source(self, value):
            self.source.set(value)
            self.change_source()

        def _run_icon(self):
            if self.run_var.get() == 'start':
                return draw_stop_icon
            return draw_record_icon if self.source.get() == 'live' else draw_start_icon

        def _run_tooltip(self):
            live = self.source.get() == 'live'
            if self.run_var.get() == 'start':
                return tr('Aufzeichnung beenden') if live else tr('Abspielen anhalten')
            return tr('Aufzeichnung starten') if live else tr('Trace abspielen')

        def _post_tools_menu(self, button):
            """Drop-down menu of the tool windows under the toolbar icon."""
            label = 'Cmd' if self.root.tk.call('tk', 'windowingsystem') == 'aqua' else 'Ctrl'
            menu = tk.Menu(button, tearoff=False)
            for number, (key, title) in enumerate(WINDOWS, 1):
                if key in TOOL_KEYS:
                    menu.add_command(label=tr(title), accelerator='%s+%d' % (label, number),
                                     command=lambda key=key: self.show_window(key))
            try:
                menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
            finally:
                menu.grab_release()

        def _channel_names(self):
            channels = [None] + list(self.channel_choices())
            return channels, [tr('Alle Kanäle')] + [tr('Kanal %s') % channel for channel in channels[1:]]

        def _update_channel_box(self):
            """Entries and value of the channel selection in the toolbar (trace loaded, channel or language changed)."""
            box = getattr(self, 'channel_box', None)
            if box is None:
                return
            channels, names = self._channel_names()
            try:
                box.configure(values=names)
                self.channel_var.set(names[channels.index(self.channel)] if self.channel in channels else names[0])
            except tk.TclError:  # the main window is being closed
                pass

        def _channel_selected(self):
            channels, names = self._channel_names()
            choice = self.channel_var.get()
            channel = channels[names.index(choice)] if choice in names else None
            if channel != self.channel:
                self.set_channel(channel)

        def _update_time_controls(self):
            """Slider, time, speed and "follow the cursor" exist only for the state Trace: hidden while Live."""
            frame = getattr(self, 'time_frame', None)
            if frame is None:
                return
            live = self.source.get() == 'live'
            try:
                if live and frame.winfo_manager():
                    frame.pack_forget()
                elif not live and not frame.winfo_manager():
                    frame.pack(side=tk.RIGHT)
            except tk.TclError:
                pass

        def _refresh_toolbar_icons(self):
            try:
                for button in (self.run_button, self.source_button):
                    button.event_generate('<<IconRefresh>>')
            except tk.TclError:  # the main window is being closed
                pass

        def _file_row(self, label, kind, path):
            if kind in self._pending:
                return label, tr('Wird geladen: %s') % self._request_text(self._pending[kind]), 'loading'
            return label, path or tr('Nicht geladen'), 'ok' if path else ''

        @staticmethod
        def _request_text(value):
            """File names of a load request (a path, or the database list)."""
            if isinstance(value, list):
                return ', '.join(os.path.basename(entry['path'] if isinstance(entry, dict) else entry)
                                 for entry in value)
            return os.path.basename(value)

        def _database_rows(self):
            """Per database of the configuration: path (with its CAN channel) and contents."""
            if not self.database_entries:
                return [(tr('Datenbasis'), tr('Nicht geladen'), '')]
            pending = self._pending.get('database') or []
            loaded = dict(((item['path'], item['channel']), item)
                          for item in (self.database or {}).get('databases') or [])
            rows = []
            for entry in self.database_entries:
                text = entry['path'] + (tr(' · Kanal %s') % entry['channel'] if entry['channel'] else '')
                item = loaded.get((entry['path'], entry['channel']))
                if any(other['path'] == entry['path'] for other in pending):
                    rows.append((tr('Datenbasis'), tr('Wird geladen: %s') % text, 'loading'))
                elif item is not None:
                    rows.append((tr('Datenbasis'), text, 'ok'))
                    rows.append((tr('Datenbasis'), database_summary(item), ''))
                else:
                    rows.append((tr('Datenbasis'), text + tr(' · nicht geladen'), 'error'))
            return rows

        def _trace_rows(self):
            """Per trace of the configuration: path and frames, start, place in the combined trace."""
            if not self.trace_entries:
                return [('Trace', tr('Nicht geladen'), '')]
            pending = self._pending.get('trace') or []
            parts = dict((part['path'], part) for part in (self.trace or {}).get('traces') or [])
            rows = []
            for entry in self.trace_entries:
                part = parts.get(entry['path'])
                if any(other['path'] == entry['path'] for other in pending):
                    rows.append(('Trace', tr('Wird geladen: %s') % entry['path'], 'loading'))
                elif part is not None:
                    rows.append(('Trace', entry['path'], 'ok'))
                    if len(self.trace_entries) > 1:
                        rows.append(('Trace', trace_summary(part), ''))
                else:
                    rows.append(('Trace', entry['path'] + tr(' · nicht geladen'), 'error'))
            return rows

        def _trace_info(self, entry):
            """Column "Inhalt" of the trace window; '!' at the start marks an error."""
            if any(other['path'] == entry['path'] for other in self._pending.get('trace') or []):
                return tr('wird geladen…')
            for part in (self.trace or {}).get('traces') or []:
                if part['path'] == entry['path']:
                    return trace_summary(part)
            return '!' + tr('nicht geladen')

        def _database_info(self, entry):
            """Column "Inhalt" of the database window; '!' at the start marks an error."""
            if any(other['path'] == entry['path'] for other in self._pending.get('database') or []):
                return tr('wird geladen…')
            for item in (self.database or {}).get('databases') or []:
                if item['path'] == entry['path'] and item['channel'] == entry['channel']:
                    return database_summary(item)
            return '!' + tr('nicht geladen')

        def _update_progress(self):
            """One progress bar per file being read; rows of finished files disappear."""
            if self.progress_frame is None:  # the status pane is closed
                return
            for kind in list(self._progress_rows):
                if kind not in self._pending:
                    self._progress_rows.pop(kind)[0].destroy()
            if not self._pending:
                self.progress_frame.pack_forget()
                return
            if not self.progress_frame.winfo_ismapped():
                self.progress_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=16, pady=(0, 12), before=self.status_canvas)
            for kind, _ in LOADERS:
                if kind not in self._pending:
                    continue
                if kind not in self._progress_rows:
                    row = tk.Frame(self.progress_frame, background=C.SURFACE)
                    row.pack(side=tk.TOP, fill=tk.X, pady=2)
                    tk.Label(row, text={'database': tr('Datenbasis'), 'trace': 'Trace'}.get(kind, 'Panel'),
                             width=12, anchor=tk.W,
                             background=C.SURFACE, foreground=C.MUTED, font=self.theme.font_heading).pack(side=tk.LEFT)
                    percent = tk.StringVar(value='0 %')
                    tk.Label(row, textvariable=percent, width=6, anchor=tk.E, background=C.SURFACE,
                             foreground=C.MUTED, font=self.theme.font_label).pack(side=tk.RIGHT)
                    bar = ttk.Progressbar(row, orient=tk.HORIZONTAL, mode='determinate', maximum=100)
                    bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 8))
                    self._progress_rows[kind] = (row, bar, percent)
                _, bar, percent = self._progress_rows[kind]
                load_id, share = self._progress.get(kind, (None, 0.0))
                value = int(round(100 * share)) if load_id == self._load_ids[kind] else 0
                bar['value'] = value
                percent.set('%d %%' % value)

        def _plugin_rows(self):
            """One row per configured plugin."""
            if not self.plugins:
                return [('Plugins', tr('Keine'), '')]
            rows = []
            for plugin in self.plugins:
                suffix = {'trace': ' · bekommt den Trace', 'live': ' · Live-Modus'}.get(plugin['mode'])
                text = '%s · %s%s' % (plugin['name'], plugin['script'], tr(suffix) if suffix else '')
                if os.path.isfile(script_path(plugin)):
                    rows.append(('Plugin', text, ''))
                else:
                    rows.append(('Plugin', text + tr(' · Skript fehlt'), 'error'))
            return rows

        def render_status(self):
            """Summary of the opened files, as the CAN Tracer showed it."""
            self._update_channel_box()
            self._build_trigger_menu()
            messages = self.database['messages'] if self.database else []
            frames = self.trace['frames'] if self.trace else []
            index = MessageIndex(messages)
            known = sum(1 for frame in frames if index.find(frame.id, frame.channel) is not None) if messages else 0
            unique = len(set(frame.channel_key() for frame in frames))
            # Order: configuration (with its plugins), database, trace, panel, CAN channel; notes at the end.
            # Rows of a group share their label, which is shown only once (see below).
            rows = [(tr('Konfiguration'), self.config_path or tr('Keine'), '')] + self._plugin_rows() + \
                self._database_rows() + self._trace_rows()
            if self.trace:  # the combined trace
                if len(self.trace.get('traces') or ()) > 1:
                    rows.append(('Trace', tr('Zusammengeführt: %s Traces, Start %s') % (
                        de_int(len(self.trace['traces'])),
                        absolute_time_text(self.trace['start'], 0.0) if self.trace.get('start') else DASH), ''))
                rows += [('Trace', '%s Frames · %s IDs' % (de_int(len(frames)), de_int(unique)), ''),
                         ('Trace', tr('%s Frames mit Datenbasis-Nachricht') % de_int(known), '')]
            environment = self.trace.get('environment') if self.trace else None
            if environment:
                count = sum(len(values) for values in environment.values())
                rows.append(('Trace', tr('%s Werte von %s Umgebungsvariablen') % (de_int(count),
                                                                               de_int(len(environment))), ''))
            errors = self.trace.get('errors') if self.trace else None
            if errors:
                rows.append(('Trace', tr('%s CAN-Fehler (Error Frames)') % de_int(len(errors)), 'warn'))
            if self.trace and self.trace['status_count']:
                rows.append((tr('Trace-Status'), tr('%s Status-/Ereigniszeilen') % de_int(self.trace['status_count']),
                             'warn'))
            if self.trace:
                rows.extend((tr('Trace-Ereignis'), event, 'warn') for event in self.trace['recent'])
            if not self.panels:
                rows.append(self._file_row('Panel', 'panel', None))
            for key in self.panel_keys():
                panel = self.panels[key]
                rows.append(('Panel', panel['path'], 'ok'))
                rows.append(('Panel', tr('%s · %s Elemente · %s verknüpft') % (
                    panel['title'], de_int(len(panel['controls'])), de_int(bound_count(panel))), ''))
            if self.panels and 'panel' in self._pending:
                rows.append(self._file_row('Panel', 'panel', None))
            rows.append((tr('CAN-Kanal'), self._channel_text(), ''))
            connected = self.connection_text.startswith(('Verbunden', 'Connected'))
            rows.append((tr('Verbindung'), self.connection_text or tr('Nicht verbunden'),
                         'ok' if connected else ''))
            if self.shelly_text:
                rows.append(('Shelly', self.shelly_text, {'connected': 'ok', 'error': 'error'}.get(self._shelly_state, '')))
            sources = self._active_sources()
            rows.append((tr('Aktive Quellen'), ' · '.join(sources) if sources else tr('Keine'),
                         'ok' if sources else ''))
            rows.extend(('Trigger', text, 'warn') for text in self._armed_triggers())
            rows.extend((tr('Hinweis'), error, 'error') for error in self.errors)
            self.status_rows = rows
            self._draw_status()
            self._update_title()
            if self._config_open():
                self.config_window.panels.refresh()
                self.config_window.sources.refresh()

        def _active_sources(self):
            """Inputs delivering data right now: CAN (and Vector I/O) while recording, Shelly, BLE scan, TRACE32."""
            sources = []
            viewer = self._viewer()
            if self.recording():
                interface = (viewer.connection if viewer is not None and viewer.connection else
                             self.recorder_connection()).get('interface')
                if interface != 'none':
                    sources.append('CAN (%s)' % INTERFACE_NAMES.get(interface, interface))
                    if self.vector_io and interface == 'vector':
                        sources.append('Vector I/O')
            if self.shelly_reader is not None:
                sources.append('Shelly')
            ble = self.windows.get('ble')
            if ble is not None and getattr(ble[1], 'scanner', None) is not None:
                sources.append('BLE')
            if viewer is not None and getattr(viewer, '_debug_poller', None) is not None:
                sources.append('TRACE32')
            return sources

        def _trigger_apps(self):
            """(key, title, app or None) for the windows with a trigger (Logic Analyzer, oscilloscope)."""
            return [(key, title, self.windows[key][1] if key in self.windows else None)
                    for key, title in WINDOWS if key in TRIGGER_KEYS]

        def _armed_triggers(self):
            """Texts of the armed triggers, e.g. "Logic Analyzer: DriveStatus.DriveMode == Sport"."""
            texts = []
            for _key, title, app in self._trigger_apps():
                trigger = getattr(app, 'trigger', None)
                if trigger is not None:
                    texts.append('%s: %s' % (tr(title), trigger.description()))
            return texts

        def _build_trigger_menu(self):
            """Menu 'Messung > Trigger': per window its trigger (armed with its condition, off, window closed); a
            click opens the window and its trigger dialog. At the end: switch all off."""
            entries = []
            armed = False
            for key, title, app in self._trigger_apps():
                trigger = getattr(app, 'trigger', None)
                if trigger is not None:
                    armed = True
                    text = tr('%s: scharf – %s') % (tr(title), trigger.description())
                elif app is not None:
                    text = tr('%s: aus') % tr(title)
                else:
                    text = tr('%s: Fenster geschlossen') % tr(title)
                entries.append((key, text))
            entries.append((None, tr('Alle Trigger ausschalten'), armed))
            if entries == self._trigger_entries:  # unchanged: leave the menu alone (it may be open right now)
                return
            self._trigger_entries = entries
            menu = self.trigger_menu
            menu.delete(0, tk.END)
            for key, text in entries[:-1]:
                menu.add_command(label=text, command=lambda key=key: self.open_trigger(key))
            menu.add_separator()
            menu.add_command(label=entries[-1][1], command=self.disarm_triggers,
                             state=tk.NORMAL if armed else tk.DISABLED)

        def _post_trigger_menu(self):
            """Click on the trigger row of the status overview: the trigger menu at the pointer."""
            self._build_trigger_menu()
            try:
                self.trigger_menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
            finally:
                self.trigger_menu.grab_release()

        def open_trigger(self, key):
            """Open the window (if needed) and its trigger dialog."""
            self.show_window(key)
            if key in self.windows:
                app = self.windows[key][1]
                self.root.after_idle(app.open_trigger)

        def disarm_triggers(self):
            for _key, _title, app in self._trigger_apps():
                if app is not None and getattr(app, 'trigger', None) is not None:
                    app._set_trigger(None)

        def _connection_status(self, text):
            """Connection status of the recording (from the Recorder), shown in the status overview."""
            self.connection_text = text or ''
            self.render_status()

        def _channel_text(self):
            text = tr('Kanal %s') % self.channel if self.channel is not None else tr('Alle Kanäle')
            if self.trace:
                text += tr(' · im Trace: %s') % ', '.join(trace_channels(self.trace['frames']))
            return text

        def _initial_dir(self, path):
            if path and os.path.isdir(os.path.dirname(path)):
                return os.path.dirname(path)
            return ROOT

        # ------------------------------------------------------------ database and trace

        def configure_databases(self):
            """Menu 'Datenbasen…' (Cmd/Ctrl+D): configuration window with the databases."""
            self.show_config('databases')
            self.trixie.say('Datenbasen geöffnet. Wer findet die meisten Signale?')

        def show_config(self, tab=None):
            """Window "Konfiguration" (CAN_ConfigWindow.py), optionally with one of its tabs."""
            if self._config_open():
                self.config_window.show(tab)
                return
            self.config_window = ConfigWindow(self, tab or 'databases')

        def _config_open(self):
            window = self.config_window
            return window is not None and window.exists()

        def set_databases(self, entries):
            """New list of databases (database window, configuration, command line): read and use them."""
            self.database_entries = normalize_databases(entries)
            if self.database_entries:
                self.load_files({'database': [dict(entry) for entry in self.database_entries]})
            else:
                self._load_ids['database'] += 1  # a database still being read is no longer wanted
                self._pending.pop('database', None)
                self._update_progress()
                self.take_over({'database': None})

        def configure_traces(self):
            """Menu 'CAN-Traces…' (Cmd/Ctrl+O): configuration window with the traces."""
            self.show_config('traces')
            self.trixie.say('Trace-Auswahl geöffnet. Mal sehen, was die Botschaften erzählen.')

        def set_traces(self, entries):
            """New list of traces (trace window, configuration, command line): read, combine and use them."""
            self.trace_entries = normalize_traces(entries)
            if self.trace_entries:
                self.load_files({'trace': [dict(entry) for entry in self.trace_entries]})
            else:
                self._load_ids['trace'] += 1  # a trace still being read is no longer wanted
                self._pending.pop('trace', None)
                self._update_progress()
                self.take_over({'trace': None})

        def open_panel(self, parent=None):
            paths = filedialog.askopenfilenames(
                parent=parent or self.root, title=tr('Panel öffnen'), initialdir=self._initial_dir(self.panel_path),
                filetypes=[(tr('Vector-Panel'), '*.xvp'), (tr('Alle Dateien'), '*')])
            self.add_panels([os.path.abspath(path) for path in paths])

        def add_panels(self, paths):
            """Load panels and open a Panel Viewer for each (a panel that is already open is brought to the front)."""
            loaded = dict((panel['path'], key) for key, panel in self.panels.items())
            new = []
            for path in paths:
                if path in loaded:
                    self.open_window(loaded[path])
                elif path not in new:
                    new.append(path)
            if not new:
                return
            before = set(self.panels)

            def show():
                for key in sorted(set(self.panels) - before, key=panel_number):
                    self.open_window(key)
            self.load_files({'panel': new}, show)

        def remove_panel(self, key):
            """Take a panel out of the configuration (configuration window); its window is closed first.
            False if the window stays open."""
            if key in self.windows and not self.close_window(key):
                return False
            self.panels.pop(key, None)
            self._assign_master()
            self.render_status()
            return True

        def panel_rows(self):
            """Panels of the configuration for the configuration window: (key, path, content, window open)."""
            return [(key, self.panels[key]['path'], tr('%s · %s Elemente') % (
                self.panels[key]['title'], de_int(len(self.panels[key]['controls']))), key in self.windows)
                    for key in self.panel_keys()]

        def source_rows(self):
            """Inputs of the live recording for the configuration window: (title, current setting, dialog)."""
            connection = self.recorder_connection()
            interface = connection['interface']
            recorder = tr(RECORDER_INTERFACES[interface])
            if interface == 'obdlink':
                recorder += ' · ' + (connection['port'] or tr('kein Port'))
            elif interface != 'none':
                recorder += ' · %s kBit/s' % de_int(connection['bitrate'] // 1000)
                if connection['fd']:
                    recorder += ' · CAN FD %g MBit/s' % (connection['data_bitrate'] / 1e6)
            not_set = tr('Nicht eingerichtet')
            vector_io = self.vector_io
            vector_text = (tr('%s · Seriennummer %s · %s Ein-/Ausgänge') % (
                vector_io['model'], vector_io['serial'], len(vector_io['pins'])) if vector_io else not_set)
            shelly = self.shelly
            shelly_text = tr('%s · %s Eingänge') % (shelly['host'], len(shelly['pins'])) if shelly else not_set
            viewer = self._viewer()
            if viewer is None:
                debugger = tr('Einstellungen im Trace Viewer')
            else:
                settings = viewer.debugger_settings
                count = len(debugger_variable_names(settings))
                debugger = ('%s:%s · ' % (settings['host'], settings['port'])
                            + (tr('%s Variablen') % count if count else tr('Keine Variablen')))
            return [('CAN-Interface', recorder, self.configure_recorder),
                    ('Vector I/O', vector_text, self.configure_vector_io),
                    ('Shelly The Pill', shelly_text, self.configure_shelly),
                    ('TRACE32', debugger, self.configure_debugger)]

        def show_window(self, key):
            """Menu and icons: open a window. Panel Viewer: loaded panels without a window open again, otherwise
            another panel is chosen and opened in a new Panel Viewer."""
            if key != 'panel_viewer':
                self.open_window(key)
                return
            closed = [other for other in self.panel_keys() if other not in self.windows]
            for other in closed:
                self.open_window(other)
            if not closed:
                self.open_panel()

        def set_trace(self, path):
            """Use a single trace (instead of the list)."""
            self.set_traces([path])

        def load_files(self, request, done=None):
            """Read files in the background. request: {'database': [...], 'trace': [...], 'panel': [paths]} (optional).
            done() runs after the files were taken over, also when one could not be read."""
            ids = {}
            for kind in request:
                self._load_ids[kind] += 1
                ids[kind] = self._load_ids[kind]
                self._pending[kind] = request[kind]
            self.render_status()
            self._update_progress()
            self.loading += 1
            self.root.configure(cursor='watch')
            set_text(self.status_var, 'Lade %s…', ', '.join(self._request_text(value) for value in request.values()))
            self.trixie.say('Konfiguration wird geladen …' if self.config_path else 'Daten werden geladen …')
            cache = {'database': dict(self._database_cache), 'trace': dict(self._trace_cache)}  # for the thread

            def run():
                loaded, errors = {}, []
                for kind, loader in LOADERS:
                    if kind in request:
                        try:
                            def progress(share, kind=kind):
                                self._progress[kind] = (ids[kind], share)  # read by the GUI thread
                            if kind == 'database':
                                loaded[kind] = loader(request[kind], progress, cache[kind])
                                errors.extend(loaded[kind].pop('errors'))  # files that could not be read
                            elif kind == 'trace':
                                result = loader(request[kind], progress, cache[kind])
                                errors.extend(result['errors'])
                                loaded[kind] = result['trace']  # None if no trace could be read
                                loaded['trace_cache'] = result['cache']
                            else:
                                result = load_panels(request[kind], progress)
                                errors.extend(result['errors'])
                                loaded[kind] = result['panels']
                        except Exception as error:  # reported in the status
                            text = str(error) or error.__class__.__name__
                            if isinstance(error, OSError) and getattr(error, 'strerror', None):
                                text = '%s: %s' % (error.strerror, error.filename or '')
                            errors.append('%s: %s' % (self._request_text(request[kind]), text))
                self.results.put((ids, loaded, errors, done))
            threading.Thread(target=run, daemon=True).start()

        def poll_results(self):
            try:
                while True:
                    ids, loaded, errors, done = self.results.get_nowait()
                    self.loading -= 1
                    # A newer request for the same kind wins over an older one that finished later.
                    self._trace_cache.update(loaded.pop('trace_cache', {}))
                    fresh = dict((kind, value) for kind, value in loaded.items()
                                 if ids[kind] == self._load_ids[kind])
                    for kind in ids:  # finished (read or failed), unless a newer request is running
                        if ids[kind] == self._load_ids[kind]:
                            self._pending.pop(kind, None)
                    self.errors = errors
                    self.take_over(fresh)
                    if done is not None:
                        done()
                    if errors:
                        set_text(self.status_var, 'Laden fehlgeschlagen: %s', errors[0])
                        self.trixie.say('Huch! Beim Laden ist etwas schiefgelaufen.')
                    elif fresh:
                        names = [item['name'] for value in fresh.values() for item in
                                 (value if isinstance(value, list) else [value]) if item and item['name']]
                        set_text(self.status_var, 'Geladen: %s', ', '.join(names))
                        kinds = set(fresh)
                        if 'database' in kinds:
                            self.trixie.comment('database_loaded')
                        elif 'trace' in kinds:
                            self.trixie.comment('trace_loaded')
                        elif 'panel' in kinds:
                            self.trixie.comment('panel_loaded')
            except queue.Empty:
                pass
            self._update_progress()
            if not self.loading:
                self.root.configure(cursor='')
            self._update_title()  # e.g. BLE variables or a setting changed without a new status
            self._poll_job = self.root.after(60, self.poll_results)

        def take_over(self, fresh):
            """Use newly read files and pass them on to the open windows."""
            if 'database' in fresh:
                database = fresh['database']
                if database is not None:
                    self._database_cache.update(database.pop('cache', {}))
                    known = set(entry['path'] for entry in self.database_entries)
                    self._database_cache = dict((path, value) for path, value in self._database_cache.items()
                                                if path in known)
                self.database = database if database and database['databases'] else None
                fresh = dict(fresh, database=self.database)
            if 'panel' in fresh:
                for panel in fresh['panel']:
                    # an open empty Panel Viewer takes the panel, otherwise it gets a window of its own
                    empty = [key for key in sorted(self.windows, key=lambda key: key) if is_panel_key(key)
                             and key not in self.panels]
                    key = empty[0] if empty else self._free_panel_key()
                    self.panels[key] = panel
                    if key in self.windows:
                        self.windows[key][1].set_sources({'panel': panel})
                fresh = dict((kind, value) for kind, value in fresh.items() if kind != 'panel')
            if 'trace' in fresh:
                self.selection = None
                self._reset_position()
                self.trace = fresh['trace']
                known = set(entry['path'] for entry in self.trace_entries)
                self._trace_cache = dict((path, value) for path, value in self._trace_cache.items() if path in known)
                # A trace with a single channel selects it; a channel the trace does not use is dropped.
                channels = trace_channels(self.trace['frames']) if self.trace else []
                if len(channels) == 1:
                    self.channel = channels[0]
                elif self.channel not in channels:
                    self.channel = None
            self.render_status()
            if self._config_open():
                self.config_window.update_info()
            if not fresh:
                self._update_recording_buttons()
                return
            files = dict((kind, value) for kind, value in fresh.items() if kind != 'panel')
            viewer = self._viewer()
            if viewer is not None and files:
                viewer.set_channel(self.channel, redraw=False)  # set_sources redraws
                viewer.set_sources(files)
            for key, (_, app) in list(self.windows.items()):
                if key in VIEWER_KEYS:
                    continue
                if is_panel_key(key):
                    app.channel = self.channel  # set_sources rebuilds
                    app.set_sources(fresh)
                elif 'database' in fresh and hasattr(app, 'set_database'):  # not BLE Monitor
                    app.set_database(self.database)
            if 'trace' in fresh and not self._panel_apps():
                self._local_moment = self._local_range()[0]
                self._time_changed()
            self._update_recording_buttons()  # a loaded trace can be played

        def sources(self):
            return dict((kind, value) for kind, value in (('database', self.database), ('trace', self.trace))
                        if value is not None)

        # ------------------------------------------------------------ child windows

        def _viewer(self):
            """The Trace Viewer engine behind the windows Trace Viewer and Graph Viewer (None if none is open)."""
            for key in VIEWER_KEYS:
                if key in self.windows:
                    return self.windows[key][1].engine
            return None

        def open_window(self, key, state=None):
            """Open (or bring to front) a child window. state: window state from a configuration;
            without it the window settings from the last time the window was closed are used."""
            if key in self.windows:
                window = self.windows[key][0]
                if getattr(window, 'docked', False):
                    window.pane.tkraise()
                    return
                window.deiconify()
                window.lift()
                window.focus_force()
                self.trixie.comment('window', window_title(key))
                return
            if state is None:
                remembered = self.settings.get('windows', {}).get(key)
                state = {'settings': remembered} if isinstance(remembered, dict) else {}
            settings = state.get('settings') if isinstance(state.get('settings'), dict) else None
            docked = self.docked.get()
            if docked:  # a pane in the main window
                window = self._new_pane(key, window_title(key), lambda key=key: self.close_window(key),
                                        state.get('dock')).body
            else:
                window = tk.Toplevel(self.root)
                apply_appearance(window)
            try:
                if key == 'database_viewer':
                    from CAN_DatabaseEditor import ViewerApp
                    keep_language(window)  # the Database Editor is in English only
                    app = ViewerApp(window, settings=settings, database=self.database)
                    app.on_saved = self._database_saved
                    app.on_new = self._database_created
                    app.on_open = self.configure_databases
                    app.on_action = self._database_action
                elif key == 'generator':
                    from CAN_Generator import GeneratorApp
                    app = GeneratorApp(window, settings=settings, database=self.database,
                                       entries=self.generator_entries)
                    app.on_send = self._generator_send
                elif key == 'logic':
                    from CAN_LogicAnalyzer import LogicApp
                    app = LogicApp(window, settings=settings, connection=self.recorder_connection())
                    app.get_bus = self._usbtingo_bus
                    app.on_export = self._logic_exported
                    app.set_database(self.database)  # signals for the trigger
                    app.config_name = lambda: config_name(self.config_path)
                    app.on_trigger_changed = self.render_status
                elif key == 'ble':
                    from CAN_BLEMonitor import BLEMonitorApp
                    app = BLEMonitorApp(window, settings=settings)
                    app.variables = lambda: list(self.ble_variables)
                    app.on_variables = self.set_ble_variables
                    app.on_values = self._ble_samples
                    app.on_scan_started = self._ble_scan_started
                    app.on_scanning = self.render_status
                elif key == 'scope':
                    from CAN_Oscilloscope import OscilloscopeApp
                    app = OscilloscopeApp(window, settings=settings)
                    app.set_database(self.database)  # signals for the trigger
                    app.on_trigger_changed = self.render_status
                elif key in VIEWER_KEYS:
                    from CAN_TraceViewer import TraceViewerApp
                    section = 'trace' if key == 'trace_viewer' else 'graph'
                    engine, new_engine = self._viewer(), False
                    if engine is None:
                        view = state.get('view') if isinstance(state.get('view'), dict) else None
                        sources = dict((kind, value) for kind, value in self.sources().items() if kind != 'panel')
                        engine = TraceViewerApp(window, settings=settings, view=view, sources=sources,
                                                channel=self.channel, section=section)
                        engine.on_live = self._live_frames
                        engine.on_live_environment = self._live_environment
                        engine.on_watch_database = self._generated_database_changed
                        engine.config_name = lambda: config_name(self.config_path)
                        engine.connection = self.recorder_connection()
                        engine.on_source_changed = self._source_rejected
                        engine.on_running_changed = self._recording_changed
                        engine.on_debugger_changed = self.render_status
                        engine.on_live_recorded = self._plugin_frames
                        engine.on_live_cleared = self._plugins_end_recording
                        engine.on_connection_status = self._connection_status
                        engine.attach_menu = self.attach_menu  # also for its selection windows
                        engine.on_cursor_changed = self._cursor_changed
                        if self.selection:
                            engine.set_range(*self.selection)
                        engine.on_generator_add = self._generator_add
                        new_engine = True
                    else:
                        engine.add_section(section, window, settings)
                    app = SectionWindow(engine, section)
                else:
                    from CAN_Panel import PanelViewerApp
                    sources = self.sources()
                    if key in self.panels:
                        sources['panel'] = self.panels[key]
                    app = PanelViewerApp(window, settings=settings, sources=sources, channel=self.channel,
                                         always_fit=self.panel_fit.get())
                    app.on_open_panels = self.add_panels  # panel buttons
            except Exception as error:
                (window.pane if docked else window).destroy()
                if self.tray is not None:
                    self.show_main_window()
                messagebox.showerror('CANtrix', str(error), parent=self.root)
                return
            if not docked:
                self.attach_menu(window)
            elif key == 'scope' and getattr(window.pane, 'default_geometry', False):
                app.fit_window()  # a new pane: as large as the picture of the oscilloscope needs
            self.windows[key] = (window, app)
            if key in VIEWER_KEYS and new_engine:
                app.engine.add_environment_samples(self.ble_pending)  # scanned before the window was opened
                self.ble_pending.clear()
                app.engine.set_source(self.source.get())
            if is_panel_key(key):
                app.set_source(self.source.get())
                viewer = self._viewer()
                if viewer is not None:
                    app.live_environment(viewer.live_environment_values())
                app.live_environment(self.ble_values)
                self._assign_master()
                self._local_stop()
                self._master().show_time()
                self._time_changed()
            self._update_recording_buttons()
            if key in TRIGGER_KEYS:
                self._build_trigger_menu()  # "aus" instead of "Fenster geschlossen"
            self.trixie.comment('window', window_title(key))
            if is_panel_key(key) and self._viewer() is not None and app is self._master():
                app.set_cursor(self._viewer().cursor_time)
            if is_panel_key(key) and self._config_open():
                self.config_window.panels.refresh()
            window.protocol('WM_DELETE_WINDOW', lambda key=key: self.close_window(key))
            window.bind('<Destroy>', lambda event, key=key, window=window: self._on_destroy(event, key, window))

        def _usbtingo_bus(self):
            """Open connection of a running recording with a USBtingo (for the logic recording), else None."""
            viewer = self._viewer()
            recorder = viewer.recorder if viewer is not None else None
            if recorder is None or not recorder.running() or recorder.reader is None:
                return None
            bus = recorder.reader.bus
            return bus if hasattr(bus, 'recording_start') else None

        def _generator_send(self, identifier, data, extended):
            """Generator: send over the connection of the recording. Returns an error text or None."""
            viewer = self._viewer()
            recorder = viewer.recorder if viewer is not None else None
            if recorder is None or not recorder.running():
                return tr('Nicht verbunden: Aufzeichnung (Datenquelle Live) starten.')
            try:
                recorder.send(identifier, data, extended)
            except RuntimeError as error:
                return str(error)
            return None

        def _generator_add(self, identifier, data):
            """Right click in the trace table: the frame becomes an entry of the generator."""
            self.open_window('generator')
            if 'generator' in self.windows:
                self.windows['generator'][1].add_entry(identifier, data)

        def _database_saved(self, paths):
            """The Database Editor saved changes: read the databases again (viewers, status, trace)."""
            if self.database_entries:
                self.set_databases(self.database_entries)

        def _database_action(self, action, name):
            self.trixie.comment(action, name)

        def _database_created(self, path):
            """The Database Editor created an empty DBC file: add it to the databases of the configuration."""
            entries = [dict(entry) for entry in self.database_entries]
            if path not in [entry['path'] for entry in entries]:
                entries.append({'path': path, 'channel': None})
            self.set_databases(entries)

        def _generated_database_changed(self, old_path, path):
            category = generated_category(path) if path else None
            entries = [entry for entry in self.database_entries
                       if entry['path'] == path or (entry['path'] != old_path and
                                                    (category is None or generated_category(entry['path']) != category))]
            if path and not any(entry['path'] == path for entry in entries):
                entries.append({'path': path, 'channel': None})
            if path or entries != self.database_entries:  # the same file may have new contents: read it again
                self.set_databases(entries)

        def _name_generated_databases(self, path):
            """Before saving the configuration as `path`: its generated databases carry its name."""
            renamed = {}
            for entry in self.database_entries:
                new = copy_generated_dbc(entry['path'], config_name(path))
                if new != entry['path']:
                    renamed[entry['path']] = new
            if not renamed:
                return
            if self.vector_io and self.vector_io.get('database') in renamed:
                self.vector_io = dict(self.vector_io, database=renamed[self.vector_io['database']])
            if self.shelly and self.shelly.get('database') in renamed:
                self.shelly = dict(self.shelly, database=renamed[self.shelly['database']])
            viewer = self._viewer()
            if viewer is not None:
                old = viewer.debugger_settings.get('environment_database')
                if old in renamed:
                    viewer.debugger_settings['environment_database'] = renamed[old]
            self.set_databases([dict(entry, path=renamed.get(entry['path'], entry['path']))
                                for entry in self.database_entries])

        def _cursor_changed(self, moment):
            """Cursor set in the Trace Viewer: the Panel Viewer shows the values at that time. Without a Panel
            Viewer the main window keeps the time itself (table and graph follow the position)."""
            panel = self._master()
            if panel is not None:
                panel.set_cursor(moment)
            elif moment is not None and self.follow_var.get() and self.source.get() != 'live' \
                    and self._local_range()[1] > self._local_range()[0]:
                self._local_stop()
                self._play_engaged = True
                self._local_set(moment)

        # ------------------------------------------------------------ time without a Panel Viewer

        def _local_sequences(self):
            """Times with data in the trace (frames and values of environment variables), each sorted by time."""
            trace = self.trace or {}
            sequences = [(trace['frames'], _frame_time)] if trace.get('frames') else []
            sequences.extend((values, _value_time) for values in (trace.get('environment') or {}).values() if values)
            return sequences

        def _local_range(self):
            """First and last time with data (frames and environment variables, e.g. a trace of Shelly values)."""
            times = [key(items[index]) for items, key in self._local_sequences() for index in (0, -1)]
            return (min(times), max(times)) if times else (0.0, 0.0)

        def _local_set(self, moment):
            t0, t1 = self._local_range()
            self._local_moment = min(max(moment, t0), t1)
            self._time_changed()

        def _local_speed(self):
            if self.speed_var.get() == '\u221e':
                return float('inf')
            try:
                return float(self.speed_var.get().rstrip('\u00d7').replace(',', '.'))
            except ValueError:
                return 1.0

        def _local_play(self):
            t0, t1 = self._playback_range()
            if self._local_job is not None or t1 <= t0:
                return
            self._play_engaged = True
            self._local_set(t0)  # playing always starts at the beginning
            self._local_last = time.monotonic()
            self._local_job = self.root.after(40, self._local_step)
            self._playing_changed()

        def _local_step(self):
            now = time.monotonic()
            speed = self._local_speed()
            moment = float('inf') if speed == float('inf') else self._local_moment + (now - self._local_last) * speed
            self._local_last = now
            moment = skip_gap(moment, speed, self._local_sequences())  # e.g. days between two aligned traces
            _, end = self._playback_range()
            if moment >= end:
                self._local_job = None
                self._local_set(end)
                self._playing_changed()
                return
            self._local_set(moment)
            self._local_job = self.root.after(40, self._local_step)

        def _local_stop(self):
            if self._local_job is not None:
                self.root.after_cancel(self._local_job)
                self._local_job = None
                self._playing_changed()

        def _playback_range(self):
            """Return the selected time range, or the complete trace when none is selected."""
            t0, t1 = self._local_range()
            if not self.selection:
                return t0, t1
            start, end = self.selection
            return min(max(start, t0), t1), min(max(end, t0), t1)

        def change_source(self):
            """Switch 'Trace'/'Live' (toolbar or menu): Trace Viewer and Panel Viewer together. Live needs the
            Trace Viewer for Start/Stop, so it is opened."""
            source = self.source.get()
            self._reset_position()
            if source == 'live' and self._viewer() is None:
                self.open_window('trace_viewer')  # sets the source of the new window itself
            if self._viewer() is not None:
                self._viewer().set_source(self.source.get())
            for panel in self._panel_apps():
                panel.set_source(self.source.get())
            self._push_range()
            self._place_markers()
            self._update_recording_buttons()
            self.trixie.comment('online' if source == 'live' else 'offline')

        def on_time_slider(self, value):
            if self._setting_slider:
                return
            panel = self._master()
            self._play_engaged = True  # from now on the Trace Viewer follows the time
            if panel is not None:
                panel.user_time(float(value))
            else:
                self._local_stop()
                self._local_set(float(value))

        def _time_changed(self):
            """The Panel Viewer changed its time or range: move the slider."""
            panel = self._master()
            if panel is not None:
                t0, t1, moment = panel.t0, panel.t1, panel.moment
                for other in self._panel_apps()[1:]:  # the other panels show the same time
                    other.set_time(min(max(moment, other.t0), other.t1))
            else:
                t0, t1 = self._local_range()
                moment = self._local_moment
                self.time_var.set('%.3f / %.3f s' % (moment, t1) if t1 > t0 else '\u2014')
            self._setting_slider = True
            try:
                self.time_slider.configure(from_=t0, to=max(t1, t0 + 1e-6))
                self.time_slider.set(moment)
            except tk.TclError:
                pass
            self._setting_slider = False
            self._place_markers()
            self._push_position()

        # ------------------------------------------------------------ range of the trace

        def _slider_domain(self):
            return float(self.time_slider.cget('from')), float(self.time_slider.cget('to'))

        def _slider_x(self, moment):
            """x position (in the slider) of a time."""
            return float(self.root.tk.splitlist(self.root.tk.call(str(self.time_slider), 'coords', moment))[0])

        def _place_markers(self):
            """The orange bars sit on the slider at the start and end of the selection (hidden without a trace
            and while recording)."""
            try:
                t0, t1 = self._slider_domain()
                show = self.source.get() != 'live' and bool((self.trace or {}).get('frames')) and t1 - t0 > 1e-3
                if not show:
                    for marker in self.range_markers:
                        marker.place_forget()
                    return
                height = self.time_slider.winfo_height() + 14
                for marker, moment in zip(self.range_markers, self.selection or (t0, t1)):
                    marker.place(in_=self.time_slider, x=self._slider_x(moment), rely=0.5, anchor='center',
                                 height=height)
                    marker.lift()
            except (tk.TclError, ValueError, IndexError):  # slider not yet shown or being closed
                pass

        def _range_marker_tooltip(self, index):
            try:
                t0, t1 = self._slider_domain()
                start, end = self.selection or (t0, t1)
                moment = start if index == 0 else end
                return tr('Startzeit: %.3f s') % moment if index == 0 else tr('Endzeit: %.3f s') % moment
            except (tk.TclError, ValueError, TypeError):
                return None

        def _drag_marker(self, index, event):
            try:
                t0, t1 = self._slider_domain()
                x0, x1 = self._slider_x(t0), self._slider_x(t1)
                if x1 <= x0:
                    return
                x = event.x_root - self.time_slider.winfo_rootx()
                moment = min(max(t0 + (x - x0) / (x1 - x0) * (t1 - t0), t0), t1)
            except (tk.TclError, ValueError, IndexError):
                return
            start, end = self.selection or (t0, t1)
            if index == 0:
                start = min(moment, end)
            else:
                end = max(moment, start)
            self.selection = (start, end)
            self._place_markers()

        def _apply_selection(self):
            """Bar released: the selection is complete when it is not the whole trace."""
            try:
                t0, t1 = self._slider_domain()
            except (tk.TclError, ValueError):
                return
            if self.selection and self.selection[0] <= t0 + 1e-6 and self.selection[1] >= t1 - 1e-6:
                self.selection = None
            self._push_range()

        def _push_range(self):
            panel = self._master()
            if panel is not None:
                start, end = (None, None) if self.source.get() == 'live' or not self.selection else self.selection
                panel.set_play_range(start, end)
            viewer = self._viewer()
            if viewer is not None:
                start, end = (None, None) if self.source.get() == 'live' or not self.selection else self.selection
                viewer.set_range(start, end)

        def _playing_changed(self):
            """Playing started or stopped: from the first start on, the Trace Viewer follows the position."""
            if self.playing():
                self._play_engaged = True
            self._push_position()
            self._update_recording_buttons()

        def _push_position(self):
            """Position of the playing to the Trace Viewer (table and graph show only what lies before it)."""
            viewer = self._viewer()
            panel = self._master()
            if viewer is None:
                return
            moment = panel.moment if panel is not None else self._local_moment
            position = moment if self._play_engaged and self.source.get() != 'live' else None
            viewer.set_position(position, self.playing())

        def _reset_position(self):
            """Back to the whole trace in the Trace Viewer (new trace, other source, Panel Viewer closed)."""
            self._play_engaged = False
            self._local_stop()
            self._local_moment = self._local_range()[0]
            self._push_position()

        def toggle_panel_fit(self):
            """Menu "Panel Größe immer optimal": remember it and fit the open panels now."""
            self.settings['panel_fit'] = self.panel_fit.get()
            for app in self._panel_apps():
                app.always_fit = self.panel_fit.get()
                if app.always_fit:
                    app.fit_window()

        def _remember_time_settings(self):
            self.settings['speed'] = self.speed_var.get()
            self.settings['follow_cursor'] = self.follow_var.get()

        def playing(self):
            panel = self._master()
            return panel.playing() if panel is not None else self._local_job is not None

        def recording(self):
            viewer = self._viewer()
            recorder = viewer.recorder if viewer else None
            return recorder is not None and recorder.running()

        def _update_recording_buttons(self):
            """Live: Start records, Stop ends it. Trace: Start plays the trace in the Panel Viewer (if it has a
            trace), Stop pauses. The active one (Start while running, otherwise Stop) is highlighted."""
            if self.source.get() == 'live':
                running = self.recording()
                can_start = not running
            else:
                running = self.playing()
                panel = self._master()
                # Without a Panel Viewer the main window plays (a trace is enough, a panel is not needed).
                can_start = not running and (panel.can_play() if panel is not None
                                             else self._local_range()[1] > self._local_range()[0])
            self._can_start = can_start  # also for the tray menu
            self._update_time_controls()
            try:
                # The time controls act on the Panel Viewer in the state Trace.
                active = self.source.get() != 'live' and (bool(self._panel_apps()) or bool(self.trace))
                self.time_slider.state(['!disabled'] if active else ['disabled'])
                self.follow_box.state(['!disabled'] if active else ['disabled'])
                self.speed_box.configure(state='readonly' if active else 'disabled')
                self.run_var.set('start' if running else 'stop')
                self.run_button.state(['!disabled'] if running or can_start else ['disabled'])
                self.measure_menu.entryconfigure(0, state=tk.NORMAL if can_start else tk.DISABLED)
                self.measure_menu.entryconfigure(1, state=tk.NORMAL if running else tk.DISABLED)
            except tk.TclError:  # the main window is being closed
                pass

        def toggle_recording(self):
            """The Start/Stop toggle: stops while running, otherwise starts."""
            if self.run_var.get() == 'start':
                self.stop_recording()
            else:
                self.start_recording()

        def start_recording(self):
            self._start()
            self._update_recording_buttons()  # shows what really happened (e.g. not started)
            if self.recording():
                self.trixie.comment('record_started')
            elif self.source.get() != 'live' and self.playing():
                self.trixie.comment('play_started')

        def stop_recording(self):
            was_recording = self.recording()
            was_playing = self.playing()
            self._stop()
            self._update_recording_buttons()
            if was_recording:
                self.trixie.comment('record_stopped')
            elif was_playing:
                self.trixie.comment('play_stopped')

        def _start(self):
            """Button Start. Live: the Trace Viewer (opened if needed) records and shows the frames. Trace: the
            Panel Viewer plays the trace."""
            if self.source.get() != 'live':
                if not self._panel_apps() and self.panels:
                    self.show_window('panel_viewer')
                    if self._master() is not None:
                        self._master().root.update()
                if self._master() is not None:
                    self._master().play()
                else:
                    self._local_play()
                return
            if self._viewer() is None:
                self.open_window('trace_viewer')
                if self._viewer() is None:
                    return
                self._viewer().root.update()  # lays the window out and applies the source
            viewer = self._viewer()
            if viewer.recorder is not None:
                viewer.start_live()

        def _stop(self):
            if self.source.get() != 'live':
                if self._master() is not None:
                    self._master().stop()
                else:
                    self._local_stop()
            elif self.recording():
                self._viewer().stop_live()

        def _source_rejected(self, source):
            """The Trace Viewer could not switch (e.g. python-can missing): back to Trace everywhere."""
            self.source.set(source)
            for panel in self._panel_apps():
                panel.set_source(source)
            self._update_recording_buttons()

        def _live_frames(self, messages, reset=False):
            """Messages received by the Trace Recorder: the Panel Viewer can show them live."""
            for panel in self._panel_apps():
                panel.live_frames(messages, reset)
            for key in ('logic', 'scope'):  # trigger of the Logic Analyzer and the oscilloscope
                if key in self.windows:
                    self.windows[key][1].live_frames(messages, reset)

        def _recording_changed(self, running):
            """The recording of the Trace Viewer started or stopped: buttons and live plugins follow."""
            self._update_recording_buttons()
            self._live_running = running
            self._update_shelly()
            self.render_status()  # active sources
            if running:
                for run in self._live_plugins():
                    run.begin_recording()
            else:
                # The last messages arrive with the next tick of the recorder, so end the input a bit later.
                active = [run for run in self._live_plugins() if run.state == 'active']
                if active:
                    self.root.after(200, lambda: [run.end_recording() for run in active])

        def _live_plugins(self):
            return [run for run in self.plugin_runs if run.live and run.window.winfo_exists()]

        def _plugin_frames(self, frames):
            for run in self._live_plugins():
                run.feed(frames)

        def _plugins_end_recording(self):
            for run in self._live_plugins():
                run.end_recording()

        def _live_environment(self, samples):
            for panel in self._panel_apps():
                panel.live_environment(samples)
            for key in ('logic', 'scope'):  # trigger of the Logic Analyzer and the oscilloscope
                if key in self.windows:
                    self.windows[key][1].live_environment(samples)

        def _window_closed(self, key):
            """A child window is gone: the time controls and Start/Stop follow."""
            try:
                if is_panel_key(key):
                    self._assign_master()  # the next Panel Viewer takes over the time controls
                    if not self._panel_apps():
                        self._reset_position()
                    self._time_changed()  # without a Panel Viewer the main window keeps the time itself
                    if self._config_open():
                        self.config_window.panels.refresh()
                self._update_recording_buttons()
            except tk.TclError:  # the main window is being closed
                pass

        def _on_destroy(self, event, key, window):
            if event.widget is window and self.windows.get(key, (None,))[0] is window:
                del self.windows[key]
                self._window_closed(key)

        # ------------------------------------------------------------ Trace Viewer

        def toggle_dark_mode(self):
            """Menu 'Dark Mode': switch all windows; the choice is remembered in ~/.cantrix.json."""
            dark = self.dark_var.get()
            set_dark_mode(self.root, dark)
            self._draw_watermark()
            self.settings['dark_mode'] = dark
            for _, app in self.windows.values():
                redraw = getattr(app, 'theme_changed', None)
                if redraw is not None:
                    redraw()

        # ------------------------------------------------------------ CAN channel

        def channel_choices(self):
            """Channels for the selection: those of the loaded trace, without a trace channels 1 to 8."""
            channels = trace_channels(self.trace['frames']) if self.trace else list(DEFAULT_CHANNELS)
            if self.channel is not None and self.channel not in channels:
                channels = sorted(channels + [self.channel], key=natural_key)
            return channels

        def choose_channel(self):
            """Menu 'Messung > CAN-Kanal auswählen…': small modal dialog with a selection box."""
            ChannelDialog(self.root, self.channel_choices(), self.channel, self.set_channel)

        def recorder_connection(self):
            return normalize_connection(self.settings.get('recorder'))

        def configure_recorder(self):
            """Menu 'Einstellungen > CAN-Interface…': modal dialog for channel, bitrate, serial number, data rate."""
            RecorderDialog(self.root, self.recorder_connection(), self.set_recorder_connection, self.test_recorder)

        def configure_vector_io(self):
            config = VectorIODialog(self.root, self.vector_io).result
            if config is None:
                return
            try:
                path = create_vector_io_database(config, config_name=config_name(self.config_path))
            except (OSError, ValueError) as error:
                messagebox.showerror(tr('Vector I/O Configuration'),
                                     tr('Vector-I/O-Datenbasis konnte nicht erstellt werden: %s') % error,
                                     parent=self.root)
                return
            old_path = (self.vector_io or {}).get('database')
            if path:
                config['database'] = path
            self.vector_io = config
            self._generated_database_changed(old_path, path)

        def configure_shelly(self):
            """Menu 'Einstellungen > Shelly The Pill': host and inputs; their values join the live recording."""
            config = ShellyDialog(self.root, self.shelly).result
            if config is None:
                return
            try:
                path = create_shelly_database(config, config_name=config_name(self.config_path))
            except (OSError, ValueError) as error:
                messagebox.showerror(tr('Shelly The Pill'),
                                     tr('Shelly-Datenbasis konnte nicht erstellt werden: %s') % error,
                                     parent=self.root)
                return
            old_path = (self.shelly or {}).get('database')
            if path:
                config['database'] = path
            self._stop_shelly()
            self.shelly = config
            self._generated_database_changed(old_path, path)
            viewer = self._viewer()
            if path and viewer is not None and not viewer.show_environment.get():
                viewer.show_environment.set(True)  # the inputs are environment variables
                viewer.on_row_kinds()
            self._update_shelly()

        def _update_shelly(self):
            """Read The Pill only while the live recording runs and inputs are configured."""
            wanted = self._live_running and self.shelly and self.shelly['pins']
            if wanted and self.shelly_reader is None:
                self.shelly_queue = queue.Queue()
                self.shelly_reader = ShellyReader(self.shelly, self.shelly_queue)
                self.shelly_reader.start()
                self.root.after(50, self._poll_shelly)
            elif not wanted:
                self._stop_shelly()

        def _stop_shelly(self):
            if self.shelly_reader is not None:
                self.shelly_reader.stop()
                self._drain_shelly()
                self.shelly_reader = None
            self._shelly_state = None
            if self.shelly_text:
                self.shelly_text = ''
                self.render_status()

        def _poll_shelly(self):
            if self.shelly_reader is None:
                return
            self._drain_shelly()
            self.root.after(50, self._poll_shelly)

        def _drain_shelly(self):
            samples = []
            while True:
                try:
                    item = self.shelly_queue.get_nowait()
                except queue.Empty:
                    break
                if item[0] == 'samples':
                    samples.extend(item[1])
                elif self.shelly_reader is not None and not self.shelly_reader._stop_event.is_set():
                    _, state, text, args = item
                    self._shelly_state = state
                    self.shelly_text = tr(text) % args if text else ''
                    self.render_status()
            if samples:
                latest = dict((name, text) for _, name, text in samples)
                self._live_environment(latest)
                viewer = self._viewer()
                if viewer is not None:
                    viewer.add_environment_samples(samples)

        def set_ble_variables(self, variables):
            """BLE Monitor: write the database of its environment variables and add it to the databases."""
            variables = assign_names(variables)
            try:
                path = create_ble_database(variables, config_name=config_name(self.config_path))
            except (OSError, ValueError) as error:
                messagebox.showerror('BLE Monitor', tr('BLE-Datenbasis konnte nicht erstellt werden: %s') % error,
                                     parent=self.root)
                return
            old_path = next((entry['path'] for entry in self.database_entries
                             if generated_category(entry['path']) == 'BLE'), None)
            self.ble_variables = variables
            names = set(entry['name'] for entry in variables)
            self.ble_values = dict((name, text) for name, text in self.ble_values.items() if name in names)
            self._generated_database_changed(old_path, path)

        def _logic_exported(self, trace, database):
            """Logic Analyzer: channels exported as environment variables. The database of the variables and the
            trace join the configuration; the trace is combined with the other traces by its start time."""
            old = next((entry['path'] for entry in self.database_entries
                        if generated_category(entry['path']) == 'LogicAnalyzer'), None)
            self._generated_database_changed(old, database)
            if not any(os.path.normcase(entry['path']) == os.path.normcase(trace) for entry in self.trace_entries):
                self.set_traces([dict(entry) for entry in self.trace_entries] + [{'path': trace}])
            else:
                self.set_traces([dict(entry) for entry in self.trace_entries])  # read the new contents
            viewer = self._viewer()
            if viewer is not None and not viewer.show_environment.get():
                viewer.show_environment.set(True)  # the exported values are environment variables
                viewer.on_row_kinds()

        def _ble_scan_started(self):
            """BLE Monitor: a scan starts. The data source goes to Live (online), so its values are shown."""
            if self.source.get() != 'live':
                self.source.set('live')
                self.change_source()

        def _ble_samples(self, samples):
            """BLE Monitor: values of its environment variables for the Panel Viewers and the live recording."""
            latest = dict((name, text) for _, name, text in samples)
            self.ble_values.update(latest)
            self._live_environment(latest)
            viewer = self._viewer()
            if viewer is not None:
                viewer.add_environment_samples(samples)
            else:
                self.ble_pending.extend(samples)

        def configure_debugger(self):
            """Menu 'Einstellungen > TRACE32': variables, interval, host and port (kept in the view of the Trace Viewer)."""
            viewer = self._viewer()
            if viewer is None:
                self.open_window('trace_viewer')
                viewer = self._viewer()
            if viewer is not None:
                viewer.configure_debugger()

        def test_recorder(self, connection, done):
            """Test the connection in a thread; done(ok, text) runs in the GUI thread, the status row is updated."""
            if normalize_connection(connection)['interface'] == 'none':
                done(True, tr('Kein CAN-Interface: aufgezeichnet werden nur Umgebungsvariablen (Shelly, BLE, TRACE32).'))
                return
            try:
                from CAN_TraceRecorder import test_connection
            except ImportError as error:
                done(False, tr('Der Trace Recorder benötigt python-can (%s).') % error)
                return
            viewer = self._viewer()
            recorder = viewer.recorder if viewer is not None else None
            reader = recorder.reader if recorder is not None and recorder.running() else None
            if reader is not None and reader.connection != normalize_connection(connection):
                done(False, tr('Zum Testen geänderter Einstellungen bitte die laufende Aufzeichnung stoppen.'))
                return
            bus = reader.bus if reader is not None else None
            if reader is not None and bus is None:
                done(False, tr('Verbinde ...'))
                return
            outcome = queue.Queue()
            threading.Thread(target=lambda: outcome.put(test_connection(connection, bus)), daemon=True).start()

            def poll():
                try:
                    ok, text = outcome.get_nowait()
                except queue.Empty:
                    self.root.after(100, poll)
                    return
                if not (recorder is not None and recorder.running()):
                    self._connection_status(text.split('\n')[0] if ok else tr('Nicht verbunden'))
                done(ok, text)
            poll()

        def set_recorder_connection(self, connection):
            self.settings['recorder'] = connection
            save_settings(self.settings, SETTINGS_PATH)
            if self._viewer() is not None:
                self._viewer().connection = dict(connection)
            if 'logic' in self.windows:
                self.windows['logic'][1].set_connection(connection)

        def set_channel(self, channel):
            """Use a CAN channel ('1', '2', …; None for all) in the Trace Viewer and the status."""
            self.channel = channel
            self.render_status()
            if self._viewer() is not None:
                self._viewer().set_channel(channel)
            for panel in self._panel_apps():
                panel.set_channel(channel)
            if channel is None:
                set_text(self.status_var, 'CAN-Kanal: alle Kanäle')
            else:
                set_text(self.status_var, 'CAN-Kanal: %s', channel)

        def change_language(self, code):
            """Menu 'Sprache': switch all windows; the choice is remembered in ~/.cantrix.json."""
            for other, variable in self.language_vars.items():
                variable.set(other == code)
            # Always remember an explicit choice, even if it is the system language that is already active.
            if self.settings.get('language') != code:
                self.settings['language'] = code
                save_settings(self.settings, SETTINGS_PATH)
            if code == language():
                return
            set_language(code, self.root)
            self.render_status()
            apps = [app for _, app in self.windows.values()] + [self.config_window, self.info,
                                                                 self.about, self.ask_window] + self.plugin_runs
            for app in apps:
                update = getattr(app, 'language_changed', None)
                if update is not None:
                    try:
                        update()
                    except tk.TclError:  # window already closed
                        pass

        def close_window(self, key):
            """Close a child window and remember its window settings for the next time it is opened. A panel
            stays in the configuration (remove_panel takes it out)."""
            window, app = self.windows[key]
            # A docked viewer is hosted by a DockFrame inside a FloatingPane.  Keep a
            # reference to the pane while closing it: destroying the DockFrame only
            # schedules destruction of its pane (see FloatingPane._body_destroyed),
            # which can leave a dead pane covering the other panes until Tk reaches
            # the idle queue.  This is especially noticeable when the panel is
            # closed and another window is selected immediately afterwards.
            pane = window.pane if getattr(window, 'docked', False) else None
            confirm = getattr(app, 'confirm_close', None)
            if confirm is not None and not confirm():  # e.g. unsaved changes in the Database Editor
                return False
            del self.windows[key]
            if key == 'generator':
                self.generator_entries = app.collect_entries()
            self._window_closed(key)
            self._remember_window(key, app)
            if getattr(window, 'docked', False):
                self._remember_pane(key, window.pane)
            try:
                app.close()
            except tk.TclError:
                pass
            if pane is not None:
                try:
                    pane.destroy()
                except tk.TclError:
                    pass
            if key in TRIGGER_KEYS or key == 'ble':
                self.render_status()  # its trigger or scan is gone
            return True

        def _remember_window(self, key, app):
            """Window settings for the next time the window is opened (a docked view has no geometry of its own:
            the geometry of the floating window is kept)."""
            try:
                settings = dict(app.window_settings())
            except tk.TclError:
                return
            remembered = self.settings.setdefault('windows', {})
            if not settings.get('geometry') and isinstance(remembered.get(key), dict):
                settings = dict(settings, geometry=remembered[key].get('geometry'))
                if not settings['geometry']:
                    del settings['geometry']
            remembered[key] = settings

        # ------------------------------------------------------------ docked view

        def toggle_docked(self):
            """Menu 'Ansicht > Gedockte Ansicht'."""
            self._tray_docked = False  # chosen by the user while in the tray: nothing to restore
            self._apply_docked()

        def _apply_docked(self):
            """Open windows are closed and opened again in the form of self.docked; False if the user cancelled."""
            states = {}
            for key in list(self.windows):
                app = self.windows[key][1]
                state = {'settings': app.window_settings()}
                if key in VIEWER_KEYS:
                    state['view'] = app.engine.collect_view()
                states[key] = state
            for key in states:
                if not self.close_window(key):  # e.g. the user cancelled closing the Database Editor
                    self.docked.set(not self.docked.get())
                    return False
            self._docked_changed()
            for key, state in states.items():
                self.open_window(key, state)
            return True

        def _docked_changed(self):
            """The docked view was switched (no window open): remember it and rebuild the status summary."""
            if isinstance(self.status_host, FloatingPane):
                self._remember_pane('status', self.status_host)
            self.settings['docked'] = self.docked.get()
            self._build_status()

        def close_windows(self):
            """Close all child windows; False when one of them stays open (the user cancelled)."""
            for key in list(self.windows):
                if key in self.windows and not self.close_window(key):
                    return False
            return True

        # ------------------------------------------------------------ configuration

        def collect_config(self, base=None):
            """Configuration as dict; file paths relative to the folder `base` of the configuration file."""
            def rel(path):
                return relative_path(path, base)

            def rel_entries(entries):
                return [dict(entry, path=rel(entry['path'])) for entry in entries]

            windows = {'main': {'geometry': window_geometry(self.root)}}
            status_dock = self.settings.get('dock', {}).get('status')
            if isinstance(self.status_host, FloatingPane):
                status_dock = self.status_host.geometry_dict()
            if isinstance(status_dock, dict):
                windows['status'] = {'dock': status_dock}
            generator = self.windows['generator'][1].collect_entries() if 'generator' in self.windows \
                else self.generator_entries
            # Panel windows are saved by position (panel_viewer, panel_viewer_2, …), like the list of panels.
            positions = dict((key, panel_key(index)) for index, key in enumerate(self.panel_keys()))
            for key, (window, app) in self.windows.items():
                saved_key = positions.get(key, key)
                state = {'open': True}
                try:
                    state['settings'] = app.window_settings()
                except tk.TclError:
                    pass
                if getattr(window, 'docked', False):
                    state['dock'] = window.pane.geometry_dict()  # place in the docked view
                if key in VIEWER_KEYS:
                    state['view'] = app.engine.collect_view()
                windows[saved_key] = state
            for key, saved_key in positions.items():  # a panel without a window stays in the configuration
                if key not in self.windows:
                    windows[saved_key] = {'open': False}
            vector_io = dict(self.vector_io) if self.vector_io else None
            if vector_io and vector_io.get('database'):
                vector_io['database'] = rel(vector_io['database'])
            shelly = dict(self.shelly) if self.shelly else None
            if shelly and shelly.get('database'):
                shelly['database'] = rel(shelly['database'])
            # 'database' (first path) keeps the configuration readable for older versions.
            return {'vector_io': vector_io, 'shelly': shelly, 'ble_variables': self.ble_variables,
                    'format': CONFIG_FORMAT, 'version': 1,
                    'docked': self.docked.get() or self._tray_docked,
                    'speed': self.speed_var.get(), 'follow_cursor': self.follow_var.get(), 'databases': rel_entries(self.database_entries),
                    'database': rel(self.database_entries[0]['path']) if self.database_entries else None,
                    'traces': rel_entries(self.trace_entries),
                    'trace': rel(self.trace_entries[0]['path']) if self.trace_entries else None, 'panel': rel(self.panel_path),
                    'panels': [rel(self.panels[key]['path']) for key in self.panel_keys()], 'generator': generator, 'channel': self.channel, 'windows': windows, 'plugins': self.plugins}

        def _config_content(self):
            """What belongs to the configuration and is changed by the user (not window places): to see
            unsaved changes."""
            content = {'databases': self.database_entries, 'traces': self.trace_entries,
                       'panels': [self.panels[key]['path'] for key in self.panel_keys()], 'plugins': self.plugins,
                       'channel': self.channel, 'vector_io': self.vector_io, 'shelly': self.shelly,
                       'ble_variables': self.ble_variables}
            return json.dumps(content, sort_keys=True, default=str)

        def _mark_saved(self):
            """The configuration as it is now counts as saved (after loading, saving or starting a new one)."""
            self._saved_config = self._config_content()
            self._update_title()

        def config_changed(self):
            """True when the configuration has changes that are not saved in its file."""
            return self._saved_config is not None and self._config_content() != self._saved_config

        def config_title(self):
            """Name of the configuration file ('Neue Konfiguration' without one), with * for unsaved changes."""
            name = os.path.basename(self.config_path) if self.config_path else tr('Neue Konfiguration')
            return name + (' *' if self.config_changed() else '')

        def _update_title(self):
            if self.config_path:
                title = 'CANtrix – ' + self.config_title()
            else:
                title = 'CANtrix' + (' *' if self.config_changed() else '')
            if title != self._title:
                self._title = title
                self.root.title(title)
            if self._config_open():
                self.config_window.set_title(self.config_title())

        def _confirm_unsaved(self):
            """Before a new or loaded configuration and before quitting: offer to save changes. False if the
            user cancelled (or saving did not happen)."""
            if not self.config_changed():
                return True
            name = os.path.basename(self.config_path) if self.config_path else tr('Neue Konfiguration')
            answer = messagebox.askyesnocancel(
                'CANtrix', tr('Die Konfiguration „%s“ wurde geändert.\n\nÄnderungen speichern?') % name,
                parent=self.root)
            if answer is None:
                return False
            if answer:
                self.save_config()
                return not self.config_changed()
            return True

        def save_config(self):
            if self.config_path:
                self.write_config(self.config_path)
            else:
                self.save_config_as()

        def save_config_as(self):
            path = ask_save_path(
                parent=self.root, title=tr('Konfiguration speichern'), defaultextension='.canconfig',
                initialdir=self._initial_dir(self.config_path or self.settings.get('last_config')),
                initialfile=os.path.basename(self.config_path or 'CANtrix.canconfig'),
                filetypes=config_types())
            if path:
                self.write_config(os.path.abspath(path))

        def write_config(self, path):
            try:
                self._name_generated_databases(path)
                with open(path, 'w', encoding='utf-8') as handle:
                    json.dump(self.collect_config(os.path.dirname(os.path.abspath(path))), handle, indent=2)
            except OSError as error:
                messagebox.showerror('CANtrix', tr('Speichern fehlgeschlagen:\n%s') % error, parent=self.root)
                return
            self.config_path = path
            self.settings.pop('plugins', None)  # old place of the plugins, now in the configuration
            self.remember_config(path)
            self._mark_saved()
            self.render_status()
            set_text(self.status_var, 'Konfiguration gespeichert: %s', os.path.basename(path))
            self.trixie.comment('config_saved')

        # ------------------------------------------------------------ recent configurations

        def recent_configs(self):
            recent = self.settings.get('recent_configs')
            if not isinstance(recent, list):
                last = self.settings.get('last_config')
                recent = [last] if isinstance(last, str) else []
            return [path for path in recent if isinstance(path, str)][:RECENT_LIMIT]

        def remember_config(self, path):
            """Put a configuration at the top of the recent list (and save it right away)."""
            self.settings['last_config'] = path
            self.settings['recent_configs'] = ([path] + [item for item in self.recent_configs()
                                                         if item != path])[:RECENT_LIMIT]
            save_settings(self.settings, SETTINGS_PATH)
            self.update_recent_menu()

        def update_recent_menu(self):
            """Recent configurations in the file menu, after a separator below 'speichern unter…'."""
            menu = self.file_menu
            if self._recent_items:
                menu.delete(self._recent_start, self._recent_start + self._recent_items - 1)
            recent = self.recent_configs()
            names = [os.path.basename(path) for path in recent]
            index = self._recent_start
            if recent:
                menu.insert_separator(index)
                index += 1
            for number, path in enumerate(recent, 1):
                label = '%d  %s' % (number, names[number - 1])
                if names.count(names[number - 1]) > 1:  # same file name in different folders
                    label += '  (%s)' % os.path.basename(os.path.dirname(path))
                menu.insert_command(index, label=label, command=lambda path=path: self.open_recent(path))
                index += 1
            self._recent_items = index - self._recent_start

        def open_recent(self, path):
            if not os.path.isfile(path):
                messagebox.showerror('CANtrix', tr('Konfiguration nicht gefunden:\n%s') % path,
                                     parent=self.root)
                self.settings['recent_configs'] = [item for item in self.recent_configs() if item != path]
                save_settings(self.settings, SETTINGS_PATH)
                self.update_recent_menu()
                return
            self.load_config(path)

        def new_config(self):
            """Start empty: close the child windows and forget database, trace and configuration file."""
            if not self._confirm_unsaved() or not self.close_windows():  # unsaved changes: the user cancelled
                return
            self._config_generation += 1
            for kind in self._load_ids:  # results of files still being read are ignored
                self._load_ids[kind] += 1
            self._pending.clear()
            self._update_progress()
            self.database = self.trace = None
            self.selection = None
            self.panels = {}
            self.generator_entries = []
            self.database_entries = []
            self.vector_io = None
            self._stop_shelly()
            self.shelly = None
            self.ble_variables = []
            self.ble_values = {}
            self.ble_pending.clear()
            self.trace_entries = []
            self.errors = []
            self.config_path = None
            self.channel = None
            self.use_plugins([])
            if self._config_open():
                self.config_window.reload()
            self._mark_saved()
            self._play_engaged = False
            set_text(self.status_var, 'Neue Konfiguration')
            self._update_recording_buttons()
            self.trixie.comment('config_new')

        # ------------------------------------------------------------ plugins

        def update_plugin_menu(self):
            """Configured plugins below 'Plugins konfigurieren…', after a separator."""
            menu = self.plugin_menu
            if menu.index(tk.END) > 0:
                menu.delete(1, tk.END)
            if self.plugins:
                menu.add_separator()
            for plugin in self.plugins:
                menu.add_command(label=plugin['name'], command=lambda plugin=plugin: self.run_plugin(plugin))

        def show_info(self):
            """Menu 'Info': README.md in its own window."""
            if self.info is not None and self.info.window.winfo_exists():
                self.info.show()
                return
            self.info = InfoWindow(self.root, self.attach_menu)

        def check_for_update(self):
            """Menu 'Auf Update prüfen': fragt im Hintergrund die neueste Version ab und meldet das Ergebnis (kein Download)."""
            if getattr(self, '_update_running', False):
                return
            self._update_running = True
            results = queue.Queue()

            def work():
                results.put(check_update())

            def poll():
                try:
                    error, latest, newer, asset = results.get_nowait()
                except queue.Empty:
                    self.root.after(100, poll)
                    return
                self._update_running = False
                if error == 'none':
                    messagebox.showinfo('CANtrix', tr('Es wurde keine veröffentlichte Version gefunden.'),
                                        parent=self.root)
                elif error:
                    messagebox.showerror('CANtrix', tr('Die Prüfung ist fehlgeschlagen:\n%s') % error,
                                         parent=self.root)
                elif newer and asset and can_self_update():
                    if messagebox.askyesno('CANtrix', tr('Ein Update ist verfügbar: Version %s\n'
                                                              '(installiert: %s)\n\nJetzt installieren und neu starten?')
                                           % (latest, VERSION), parent=self.root):
                        self.install_update(asset)
                elif newer:
                    if messagebox.askyesno('CANtrix', tr('Ein Update ist verfügbar: Version %s\n'
                                                              '(installiert: %s)\n\nQuellen jetzt herunterladen?')
                                           % (latest, VERSION), parent=self.root):
                        self.download_update(latest)
                else:
                    messagebox.showinfo('CANtrix', tr('Das Programm ist auf dem neuesten Stand (Version %s).')
                                        % VERSION, parent=self.root)

            threading.Thread(target=work, daemon=True).start()
            poll()

        def install_update(self, url):
            """Lädt die App der neuen Version, ersetzt die laufende und startet neu (nur im fertigen Programm)."""
            set_text(self.status_var, 'Update wird geladen …')
            self.root.update_idletasks()
            results = queue.Queue()
            threading.Thread(target=lambda: results.put(install_update(url)), daemon=True).start()

            def poll():
                try:
                    error = results.get_nowait()
                except queue.Empty:
                    self.root.after(100, poll)
                    return
                if error:
                    set_text(self.status_var, 'Update fehlgeschlagen')
                    messagebox.showerror('CANtrix', tr('Das Update ist fehlgeschlagen:\n%s') % error,
                                         parent=self.root)
                    return
                messagebox.showinfo('CANtrix', tr('Das Update wurde installiert. Das Programm startet neu.'),
                                    parent=self.root)
                self.close()  # sichert die Einstellungen; bricht der Nutzer ab (ungespeicherte Änderungen), bleibt es offen
                try:
                    if not self.root.winfo_exists():
                        restart_program()
                except tk.TclError:
                    restart_program()

            poll()

        def download_update(self, tag):
            """Lädt die Quellen der neuen Version als ZIP (Ziel per Dialog) im Hintergrund; ersetzt nichts im Programm."""
            path = ask_save_path(parent=self.root, title=tr('Quellen speichern unter…'),
                                                initialfile='CANtrix-%s.zip' % tag, defaultextension='.zip',
                                                filetypes=[('ZIP', '*.zip')])
            if not path:
                return
            results = queue.Queue()
            threading.Thread(target=lambda: results.put(download_source(tag, path)), daemon=True).start()

            def poll():
                try:
                    error = results.get_nowait()
                except queue.Empty:
                    self.root.after(100, poll)
                    return
                if error:
                    messagebox.showerror('CANtrix', tr('Der Download ist fehlgeschlagen:\n%s') % error,
                                         parent=self.root)
                else:
                    messagebox.showinfo('CANtrix', tr('Die Quellen wurden gespeichert:\n%s') % path,
                                        parent=self.root)
                    open_file(os.path.dirname(path))

            poll()

        def show_about(self):
            """Menu 'Über CANtrix': icon, copyright and version."""
            if self.about is not None and self.about.window.winfo_exists():
                self.about.show()
                return
            self.about = AboutWindow(self.root)

        def configure_plugins(self):
            self.show_config('plugins')

        def use_plugins(self, plugins):
            """Plugins of a new or loaded configuration (menu and status)."""
            self.plugins = normalize_plugins(plugins)
            self.update_plugin_menu()
            self.render_status()

        def set_plugins(self, plugins):
            """Changed in the configuration window: used right away, saved with the configuration."""
            self.plugins = normalize_plugins(plugins)
            self.update_plugin_menu()
            self.render_status()

        def run_plugin(self, plugin):
            if not os.path.isfile(script_path(plugin)):
                messagebox.showerror('CANtrix', tr('Plugin-Skript nicht gefunden:\n%s') % script_path(plugin),
                                     parent=self.root)
                return
            if plugin['pass_trace'] and not self.trace_path:
                messagebox.showerror('CANtrix', tr('Das Plugin "%s" braucht einen Trace.\n'
                                                        'Bitte zuerst einen CAN-Trace öffnen.') % plugin['name'],
                                     parent=self.root)
                return
            trace_file = self.trace_path
            selection = self.selection if self.source.get() != 'live' else None
            if plugin['pass_trace'] and (len(self.trace.get('traces') or ()) > 1 or selection):
                trace_file = self.write_combined_trace()
                if trace_file is None:
                    return
            try:
                command = build_command(plugin, trace_file)
            except ValueError as error:
                messagebox.showerror('CANtrix', tr('Die Argumente des Plugins sind ungültig (%s).') % error,
                                     parent=self.root)
                return
            self.plugin_runs = [run for run in self.plugin_runs if run.window.winfo_exists()]
            database_paths = [entry['path'] for entry in self.database_entries if existing_file(entry['path'])]
            run = PluginRun(self.root, plugin, command, self.attach_menu, database_paths, self.channel)
            self.plugin_runs.append(run)
            set_text(self.status_var, 'Plugin gestartet: %s', plugin['name'])
            self.trixie.comment('plugin_started', plugin['name'])
            engine = self._viewer()
            recording = engine.recording() if run.live and engine is not None else None
            if recording is not None:
                run.begin_recording(*recording)

        def write_combined_trace(self):
            """Several traces or a selected range: write the trace (combined / only the range, times from 0) as
            ASC to the temporary folder for a plugin."""
            path = os.path.join(tempfile.gettempdir(), 'CANtrix_combined_trace.asc')
            start = self.trace.get('start')
            begin = self.selection[0] if self.selection else 0.0
            frames, environment = self.trace['frames'], self.trace.get('environment') or {}
            errors = self.trace.get('errors') or []
            if self.selection:
                end = self.selection[1]
                frames = [copy.copy(frame) for frame in frames if begin <= frame.time <= end]
                for frame in frames:
                    frame.time -= begin
                environment = dict((name, [(moment - begin, text) for moment, text in values if begin <= moment <= end])
                                   for name, values in environment.items())
                errors = [(moment - begin, channel, text) for moment, channel, text in errors
                          if begin <= moment <= end]
            try:
                write_trace(path, 'asc', frames, environment,
                            (start.timestamp() if start else time.time()) + begin, errors)
            except OSError as error:
                messagebox.showerror('CANtrix', tr('Der zusammengeführte Trace konnte nicht geschrieben '
                                                        'werden:\n%s') % error, parent=self.root)
                return None
            return path

        def load_config_dialog(self):
            path = filedialog.askopenfilename(
                parent=self.root, title=tr('Konfiguration laden'), filetypes=config_types(),
                initialdir=self._initial_dir(self.config_path or self.settings.get('last_config')))
            if path:
                self.load_config(os.path.abspath(path))

        def _restore_vector_io(self, saved, base, databases, name=''):
            config = normalize_vector_io(saved)
            if config is None:
                return None, databases
            saved_path = resolve_path(config.pop('database', None), base)
            path = saved_path if existing_file(saved_path) and config['pins'] else None
            if path is None:
                try:
                    path = create_vector_io_database(config, config_name=name)
                except (OSError, ValueError) as error:
                    messagebox.showerror(tr('Vector I/O Configuration'),
                                         tr('Vector-I/O-Datenbasis konnte nicht erstellt werden: %s') % error,
                                         parent=self.root)
                    return config, databases
            if path:
                config['database'] = path
            if saved_path and saved_path != path:
                databases = [entry for entry in databases if entry['path'] != saved_path]
            if path and not any(entry['path'] == path for entry in databases):
                databases.append({'path': path, 'channel': None})
            return config, databases

        def _restore_shelly(self, saved, base, databases, name=''):
            config = normalize_shelly(saved)
            if config is None:
                return None, databases
            saved_path = resolve_path(config.pop('database', None), base)
            path = saved_path if existing_file(saved_path) and config['pins'] else None
            if path is None:
                try:
                    path = create_shelly_database(config, config_name=name)
                except (OSError, ValueError) as error:
                    messagebox.showerror(tr('Shelly The Pill'),
                                         tr('Shelly-Datenbasis konnte nicht erstellt werden: %s') % error,
                                         parent=self.root)
                    return config, databases
            if path:
                config['database'] = path
            if saved_path and saved_path != path:
                databases = [entry for entry in databases if entry['path'] != saved_path]
            if path and not any(entry['path'] == path for entry in databases):
                databases.append({'path': path, 'channel': None})
            return config, databases

        def _restore_ble_variables(self, saved, databases, name=''):
            """Variables of a configuration; their database is created again if it is missing or does not
            contain them under their names."""
            variables = normalize_ble_variables(saved)
            generated = [entry for entry in databases if generated_category(entry['path']) == 'BLE']
            names = set(entry['name'] for entry in variables)
            found = set()
            for entry in generated:
                if existing_file(entry['path']):
                    with open(entry['path'], encoding='latin-1') as handle:
                        found.update(parse_dbc_environment(handle.read()))
            if variables and not names <= found:
                try:
                    path = create_ble_database(variables, config_name=name)
                except (OSError, ValueError) as error:
                    messagebox.showerror('BLE Monitor', tr('BLE-Datenbasis konnte nicht erstellt werden: %s') % error,
                                         parent=self.root)
                    return variables, databases
                databases = [entry for entry in databases if entry not in generated]
                databases.append({'path': path, 'channel': None})
            return variables, databases

        def load_config(self, path):
            self.trixie.say('Konfiguration wird geladen …')
            try:
                with open(path, encoding='utf-8') as handle:
                    config = json.load(handle)
                if not isinstance(config, dict) or config.get('format') not in CONFIG_FORMATS:
                    raise ValueError(tr('Die Datei ist keine CANtrix-Konfiguration.'))
            except (OSError, ValueError) as error:
                messagebox.showerror('CANtrix', tr('Laden fehlgeschlagen:\n%s') % error, parent=self.root)
                return

            base = os.path.dirname(os.path.abspath(path))  # relative paths count from the configuration file
            databases = config_databases(config, base)
            traces = config_traces(config, base)
            panel_paths = [resolve_path(item, base) for item in config_panels(config)]
            if not self._confirm_unsaved() or not self.close_windows():  # unsaved changes: the user cancelled
                return
            self.vector_io, databases = self._restore_vector_io(config.get('vector_io'), base, databases, config_name(path))
            self._stop_shelly()
            self.shelly, databases = self._restore_shelly(config.get('shelly'), base, databases, config_name(path))
            self.ble_values = {}
            self.ble_pending.clear()
            self.ble_variables, databases = self._restore_ble_variables(config.get('ble_variables'), databases,
                                                                        config_name(path))
            missing = [entry['path'] for entry in databases + traces if not existing_file(entry['path'])]
            missing.extend(path for path in panel_paths if not existing_file(path))
            self.database = self.trace = None
            self.panels = {}
            self.generator_entries = normalize_entries(config.get('generator'))
            self.database_entries = databases
            self.trace_entries = traces
            self.errors = []
            self.config_path = path
            self.remember_config(path)
            channel = config.get('channel')
            self.channel = str(channel) if isinstance(channel, (str, int)) and str(channel) else None
            self.use_plugins(config.get('plugins'))
            if self._config_open():
                self.config_window.reload()
            self._saved_config = None  # unchanged until the files were read (then _mark_saved)
            self._config_generation += 1
            generation = self._config_generation

            windows = config_windows(config)
            status_state = windows.get('status')
            status_dock = status_state.get('dock') if isinstance(status_state, dict) else None
            if isinstance(status_dock, dict):
                self.settings.setdefault('dock', {})['status'] = status_dock
            # Docked view and time controls belong to the configuration (older ones: keep the current values).
            if isinstance(config.get('docked'), bool) and self.tray is not None:
                self._tray_docked = config['docked']  # applied when the tray is left
            elif isinstance(config.get('docked'), bool) and config['docked'] != self.docked.get():
                self.docked.set(config['docked'])
                self._docked_changed()
            elif self.docked.get() and isinstance(status_dock, dict) and self.status_host is not None:
                self._build_status()
            if config.get('speed') in SPEEDS:
                self.speed_var.set(config['speed'])
            if isinstance(config.get('follow_cursor'), bool):
                self.follow_var.set(config['follow_cursor'])
            main = windows.get('main') if isinstance(windows.get('main'), dict) else {}
            self.root.geometry(initial_geometry(self.root, main, window_geometry(self.root)))

            def open_windows():
                # The windows open after the files were read, so the Trace Viewer can restore its view.
                if generation != self._config_generation:  # a newer configuration was started meanwhile
                    return
                for key, _ in WINDOWS:
                    state = windows.get(key)
                    if not is_panel_key(key) and isinstance(state, dict) and state.get('open'):
                        self.open_window(key, state)
                for index, key in enumerate(self.panel_keys()):  # a panel gets its window unless saved as closed
                    state = windows.get(panel_key(index))
                    if not isinstance(state, dict) or state.get('open') is not False:
                        self.open_window(key, state if isinstance(state, dict) else None)
                self._mark_saved()  # what was read (e.g. the channel chosen for the trace) is the saved state
                if not panel_paths and isinstance(windows.get('panel_viewer'), dict) \
                        and windows['panel_viewer'].get('open'):
                    self.open_window('panel_viewer', windows['panel_viewer'])  # an empty Panel Viewer
                if not self.errors:
                    set_text(self.status_var, 'Konfiguration geladen: %s', os.path.basename(path))
                    self.trixie.say('Konfiguration geladen. Trixie ist startklar!')
                if missing:
                    messagebox.showwarning('CANtrix', tr('Nicht gefunden:\n%s') % '\n'.join(missing),
                                           parent=self.root)

            existing_panels = [path for path in panel_paths if existing_file(path)]
            request = {'panel': existing_panels} if existing_panels else {}
            if traces:
                request['trace'] = [dict(entry) for entry in traces]  # missing files are reported
            if databases:
                request['database'] = [dict(entry) for entry in databases]  # missing files are reported
            if request:
                self.load_files(request, open_windows)
            else:
                open_windows()

        # ------------------------------------------------------------ closing

        def close(self):
            self.leave_tray(quitting=True)  # questions about unsaved changes need visible windows
            try:
                if self.root.state() != 'iconic':  # a minimised window has no usable size
                    self.settings['geometry'] = window_geometry(self.root)
                if isinstance(self.status_host, FloatingPane):
                    self._remember_pane('status', self.status_host)
            except tk.TclError:
                pass
            if not self._confirm_unsaved() or not self.close_windows():
                return
            for run in self.plugin_runs:  # running plugins end with the analyser
                run.stop()
            self._stop_shelly()
            save_settings(self.settings, SETTINGS_PATH)
            self.root.after_cancel(self._poll_job)
            self.root.destroy()


if tk is not None:

    class RecorderDialog(object):
        """Modal connection settings of the Trace Recorder."""

        def __init__(self, parent, connection, on_choose, on_test=None):
            connection = normalize_connection(connection)
            self.on_choose = on_choose
            self.on_test = on_test
            window = self.window = tk.Toplevel(parent)
            apply_appearance(window)
            window.title(tr('CAN-Interface'))
            window.resizable(False, False)
            attach_dialog(window, parent)
            theme = Theme(window)
            card, _ = theme.pane(window, tr('Verbindung'))
            card.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            body = ttk.Frame(card, padding=(16, 12, 16, 16))
            body.pack(fill=tk.BOTH, expand=True)
            self.labels = labels = dict((key, tr(text)) for key, text in RECORDER_INTERFACES.items())
            self.interface = tk.StringVar(value=labels[connection.get('interface', 'vector')])
            self.channel = tk.StringVar(value=str(connection['channel']))
            self.bitrate = tk.StringVar(value=str(connection['bitrate']))
            self.serial = tk.StringVar(value='' if connection['serial'] is None else str(connection['serial']))
            self.data_bitrate = tk.StringVar(value=str(connection['data_bitrate']))
            self.mode = tk.StringVar(value='CAN FD' if connection['fd'] else 'CAN')
            self.app_name = tk.StringVar(value=connection['app_name'])
            self.port = tk.StringVar(value=connection['port'])
            self.serial_baud = tk.StringVar(value=str(connection['serial_baud']))
            port_box = ttk.Entry(body, textvariable=self.port, width=30)
            serial_baud_box = ttk.Combobox(body, textvariable=self.serial_baud,
                                           values=(38400, 115200, 230400, 500000), width=12)
            self.saved_timing = connection['timing']
            app_box = ttk.Entry(body, textvariable=self.app_name, width=14)
            data_rate_box = ttk.Combobox(body, textvariable=self.data_bitrate, values=RECORDER_DATA_BITRATES, width=12)
            channel_box = ttk.Spinbox(body, from_=0, to=63, width=12, textvariable=self.channel)
            mode_box = ttk.Combobox(body, textvariable=self.mode, values=['CAN', 'CAN FD'],
                                    width=12, state='readonly')
            serial_box = ttk.Entry(body, textvariable=self.serial, width=14)
            bitrate_box = ttk.Combobox(body, textvariable=self.bitrate, values=RECORDER_BITRATES, width=12)
            fields = (
                (tr('Schnittstelle:'), ttk.Combobox(body, textvariable=self.interface,
                                                    values=list(labels.values()), width=24,
                                                    state='readonly')),
                (tr('Modus:'), mode_box),
                (tr('Kanal:'), channel_box),
                ('Bitrate (CAN):', bitrate_box),
                ('Bitrate (CAN FD):', data_rate_box),
                (tr('Seriennummer:'), serial_box),
                (tr('Vector-App-Name:'), app_box),
                (tr('Serieller Port:'), port_box),
                (tr('Serielle Baudrate:'), serial_baud_box),
            )
            for row, (text, widget) in enumerate(fields):
                ttk.Label(body, text=text).grid(row=row, column=0, sticky=tk.W, pady=3, padx=(0, 12))
                widget.grid(row=row, column=1, sticky=tk.W, pady=3)
            ttk.Label(body, text=tr('(leer = beliebiges Gerät)'), foreground=C.MUTED,
                      font=theme.font_axis).grid(row=5, column=2, sticky=tk.W, padx=(8, 0))
            self.device = tk.StringVar()
            self.devices = []
            ttk.Label(body, text=tr('Gerät:')).grid(row=len(fields), column=0, sticky=tk.W, pady=3, padx=(0, 12))
            device_row = ttk.Frame(body)
            device_row.grid(row=len(fields), column=1, columnspan=2, sticky=tk.EW, pady=3)
            self.device_box = ttk.Combobox(device_row, textvariable=self.device, values=[], width=34, state='readonly')
            self.device_box.pack(side=tk.LEFT)
            self.device_box.bind('<<ComboboxSelected>>', self.device_selected)
            self.search_button = ttk.Button(device_row, text=tr('Geräte suchen'), command=self.search_devices)
            self.search_button.pack(side=tk.LEFT, padx=(6, 0))

            timing_frame = ttk.LabelFrame(body, text=tr('Vector CAN-FD Bit-Timing'), padding=8)
            timing_frame.grid(row=len(fields) + 1, column=0, columnspan=3, sticky=tk.EW, pady=(8, 0))
            self.timing_vars = {}
            timing_widgets = []
            for column, label in enumerate(('SJW', 'TSEG1', 'TSEG2'), 1):
                ttk.Label(timing_frame, text=label).grid(row=0, column=column, padx=4)
            for index, key in enumerate(TIMING_FIELDS):
                var = tk.StringVar(value=str(self.saved_timing.get(key, '')))
                box = ttk.Entry(timing_frame, textvariable=var, width=6)
                box.grid(row=1 + index // 3, column=1 + index % 3, padx=4, pady=2)
                self.timing_vars[key] = var
                timing_widgets.append(box)
            ttk.Label(timing_frame, text=tr('Arbitrierung')).grid(row=1, column=0, sticky=tk.W, padx=(0, 6))
            ttk.Label(timing_frame, text=tr('Datenphase')).grid(row=2, column=0, sticky=tk.W, padx=(0, 6))
            calculate = ttk.Button(timing_frame, text=tr('Aus Bitrate berechnen'), command=self.calculate_timing)
            calculate.grid(row=3, column=0, columnspan=4, sticky=tk.W, pady=(6, 0))
            timing_widgets.append(calculate)

            def update_fields(*args):
                interface = self.interface.get()
                obd = interface == labels['obdlink']
                vector = interface == labels['vector']
                none = interface == labels['none']  # no CAN adapter: nothing to set
                if obd and self.mode.get() != 'CAN':
                    self.mode.set('CAN')
                fd = self.mode.get() == 'CAN FD' and not obd and not none
                vector_state = ['!disabled'] if vector else ['disabled']
                mode_box.state(['disabled'] if obd or none else ['!disabled'])
                serial_box.state(['disabled'] if obd or none else ['!disabled'])
                bitrate_box.state(['disabled'] if none else ['!disabled'])
                for widget in (port_box, serial_baud_box):
                    widget.state(['!disabled'] if obd else ['disabled'])
                for widget in (channel_box, app_box, self.search_button, self.device_box):
                    widget.state(vector_state)
                data_rate_box.state(['!disabled'] if fd else ['disabled'])
                for widget in timing_widgets:
                    widget.state(['!disabled'] if fd and vector else ['disabled'])
                if obd:
                    self.obd_hint.grid()
                else:
                    self.obd_hint.grid_remove()
                if none:
                    self.none_hint.grid()
                else:
                    self.none_hint.grid_remove()

            self.none_hint = ttk.Label(body, text=tr('Ohne CAN-Interface zeichnet Start nur Umgebungsvariablen auf '
                                                     '(Shelly The Pill, BLE Monitor, TRACE32).'),
                                       wraplength=370, foreground=C.MUTED)
            self.none_hint.grid(row=len(fields) + 2, column=0, columnspan=3, sticky=tk.W, pady=(8, 0))
            self.obd_hint = ttk.Label(body, text=tr('OBD: Rechner-Zeitstempel, mögliche Frameverluste bei hoher Buslast.'),
                                      wraplength=370, foreground=C.MUTED)
            self.obd_hint.grid(row=len(fields) + 2, column=0, columnspan=3, sticky=tk.W, pady=(8, 0))
            self.interface.trace_add('write', update_fields)
            self.mode.trace_add('write', update_fields)
            update_fields()
            buttons = ttk.Frame(body, padding=(0, 14, 0, 0))
            buttons.grid(row=len(fields) + 4, column=0, columnspan=3, sticky=tk.EW)
            self.result = tk.StringVar()
            ttk.Label(body, textvariable=self.result, wraplength=360, justify=tk.LEFT).grid(
                row=len(fields) + 3, column=0, columnspan=3, sticky=tk.W, pady=(8, 0))
            self.test_button = ttk.Button(buttons, text=tr('Verbindung testen'), command=self.test)
            self.test_button.pack(side=tk.LEFT)
            self.test_light = tk.Canvas(buttons, width=12, height=12, background=C.SURFACE, highlightthickness=0)
            self.test_light.create_oval(1, 1, 11, 11, fill=C.SUBTLE, outline='', tags=('status',))
            self.test_light.pack(side=tk.LEFT, padx=(6, 0))
            ttk.Button(buttons, text=tr('Abbrechen'), command=window.destroy).pack(side=tk.RIGHT)
            ttk.Button(buttons, text='OK', style='Accent.TButton', command=self.ok).pack(side=tk.RIGHT, padx=6)
            window.bind('<Return>', lambda event: self.ok())
            window.bind('<Escape>', lambda event: window.destroy())
            window.update_idletasks()
            x = parent.winfo_rootx() + (parent.winfo_width() - window.winfo_reqwidth()) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - window.winfo_reqheight()) // 3
            window.geometry('+%d+%d' % (max(0, x), max(0, y)))
            window.grab_set()

        def search_devices(self):
            """Sucht Vector-Geräte im Hintergrund und füllt die Geräteauswahl."""
            self.search_button.state(['disabled'])
            set_text(self.result, 'Geräte werden gesucht …')
            found = []

            def work():
                try:
                    from CAN_TraceRecorder import detect_vector_devices
                    found.append(detect_vector_devices())
                except Exception as exc:
                    found.append(exc)

            def poll():
                if not self.window.winfo_exists():
                    return
                if not found:
                    self.window.after(100, poll)
                    return
                self.search_button.state(['!disabled'])
                result = found[0]
                if isinstance(result, Exception):
                    self.result.set(tr('Vector-Treiber nicht verfügbar: %s') % result)
                elif not result:
                    self.result.set(tr('Kein Vector-Gerät gefunden.'))
                else:
                    from CAN_TraceRecorder import device_text
                    self.devices = result
                    self.device_box.configure(values=[device_text(device) for device in result])
                    self.device_box.current(0)
                    self.device_selected()
                    self.result.set('')
            threading.Thread(target=work, daemon=True).start()
            poll()

        def device_selected(self, event=None):
            index = self.device_box.current()
            if 0 <= index < len(self.devices):
                device = self.devices[index]
                self.serial.set(str(device['serial']))
                if isinstance(device['channel'], int):
                    self.channel.set(str(device['channel']))
                if device['fd']:
                    self.mode.set('CAN FD')

        def test(self):
            connection = self.read()
            if connection is None or self.on_test is None:
                return
            self.test_button.state(['disabled'])
            self.test_light.itemconfigure('status', fill=C.SUBTLE)
            set_text(self.result, 'Verbindung wird getestet …')

            def done(ok, text):
                if self.window.winfo_exists():
                    self.test_button.state(['!disabled'])
                    self.test_light.itemconfigure('status', fill=C.SUCCESS if ok else C.DANGER)
                    self.result.set(text)
            self.on_test(connection, done)

        def calculate_timing(self):
            try:
                timing = vector_fd_timing(int(self.bitrate.get()), int(self.data_bitrate.get()))
            except ValueError:
                timing = {}
            if not timing:
                messagebox.showinfo(tr('CAN-Interface'),
                                    tr('Für diese Bitraten ergibt sich kein ganzzahliges Vector-Timing.'),
                                    parent=self.window)
                return
            for key, value in timing.items():
                self.timing_vars[key].set(str(value))

        def read(self):
            interface = next(key for key, label in self.labels.items() if self.interface.get() == label)
            vector, obd = interface == 'vector', interface == 'obdlink'
            fd = not obd and self.mode.get() == 'CAN FD'
            port = self.port.get().strip()
            if obd and not port:
                messagebox.showerror(tr('Eingabefehler'),
                                     tr('Bitte einen seriellen Port für OBDLink / ELM327 auswählen.'),
                                     parent=self.window)
                return None
            try:
                serial = self.serial.get().strip()
                channel = int(self.channel.get()) if vector else 0
                bitrate = int(self.bitrate.get())
                data_bitrate = int(self.data_bitrate.get())
                serial = (int(serial) if serial else None) if vector else (serial or None)
                if channel < 0 or bitrate <= 0 or data_bitrate <= 0 or isinstance(serial, int) and serial < 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror(tr('Eingabefehler'),
                                     tr('Bitraten müssen positiv sein. Kanal und Vector-Seriennummer müssen '
                                        'nichtnegative ganze Zahlen sein.'), parent=self.window)
                return None
            try:
                serial_baud = int(self.serial_baud.get())
                if serial_baud <= 0:
                    raise ValueError
            except ValueError:
                if obd:
                    messagebox.showerror(tr('Eingabefehler'), tr('Die serielle Baudrate muss eine positive ganze Zahl sein.'),
                                         parent=self.window)
                    return None
                serial_baud = None

            timing = self.saved_timing
            if vector and fd:
                fields = {key: var.get().strip() for key, var in self.timing_vars.items()}
                try:
                    timing = {key: int(value) for key, value in fields.items()} if any(fields.values()) else {}
                    if any(value <= 0 for value in timing.values()):
                        raise ValueError
                except ValueError:
                    messagebox.showerror(tr('Eingabefehler'),
                                         tr('Bitte sechs positive ganze Bit-Timing-Werte eingeben oder alle Felder leeren.'),
                                         parent=self.window)
                    return None
            return normalize_connection({'interface': interface, 'channel': channel, 'bitrate': bitrate,
                                         'serial': serial, 'data_bitrate': data_bitrate, 'fd': fd,
                                         'app_name': self.app_name.get(), 'timing': timing,
                                         'port': port, 'serial_baud': serial_baud})

        def ok(self):
            connection = self.read()
            if connection is None:
                return
            self.window.destroy()
            self.on_choose(connection)

    class ChannelDialog(object):
        """Modal selection of the CAN channel. on_choose(channel) gets '1', '2', … or None (all channels)."""

        def __init__(self, parent, channels, current, on_choose):
            self.channels = [None] + list(channels)
            self.on_choose = on_choose
            window = self.window = tk.Toplevel(parent)
            apply_appearance(window)
            window.title(tr('CAN-Kanal auswählen'))
            window.resizable(False, False)
            attach_dialog(window, parent)
            theme = Theme(window)
            card, _ = theme.pane(window, tr('CAN-Kanal'))
            card.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            body = ttk.Frame(card, padding=(16, 12, 16, 16))
            body.pack(fill=tk.BOTH, expand=True)
            names = [tr('Alle Kanäle')] + [tr('Kanal %s') % channel for channel in channels]
            self.choice = tk.StringVar(value=names[self.channels.index(current)] if current in self.channels
                                       else names[0])
            self.names = names
            box = ttk.Combobox(body, textvariable=self.choice, values=names, state='readonly', width=24)
            box.pack(side=tk.TOP, fill=tk.X)
            ttk.Label(body, text=tr('Der Trace Viewer zeigt nur die Frames dieses Kanals.'), foreground=C.MUTED,
                      font=theme.font_axis).pack(side=tk.TOP, anchor=tk.W, pady=(6, 0))
            buttons = ttk.Frame(body, padding=(0, 14, 0, 0))
            buttons.pack(side=tk.TOP, fill=tk.X)
            ttk.Button(buttons, text=tr('Abbrechen'), command=window.destroy).pack(side=tk.RIGHT)
            ttk.Button(buttons, text='OK', style='Accent.TButton', command=self.ok).pack(side=tk.RIGHT, padx=6)
            window.bind('<Return>', lambda event: self.ok())
            window.bind('<Escape>', lambda event: window.destroy())
            # Centred over the main window, modal.
            window.update_idletasks()
            x = parent.winfo_rootx() + (parent.winfo_width() - window.winfo_reqwidth()) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - window.winfo_reqheight()) // 3
            window.geometry('+%d+%d' % (max(0, x), max(0, y)))
            box.focus_set()
            window.grab_set()

        def ok(self):
            channel = self.channels[self.names.index(self.choice.get())]
            self.window.destroy()
            self.on_choose(channel)


APP_ICON = os.path.join(resource_dir(), 'Bilder', 'CANtrix-Icon.png')
WINDOWS_ICON = os.path.join(resource_dir(), 'Bilder', 'CANtrix.ico')
SPLASH_IMAGE = os.path.join(resource_dir(), 'Bilder', 'CANtrix Automotive Analyse Splashscreen.png')
SPLASH_MILLISECONDS = 1800
SPLASH_MAX_SCREEN_FRACTION = 0.50


def show_splash(root, path=SPLASH_IMAGE):
    """Start image in the middle of the screen. Returns the window or None (see hide_splash)."""
    try:
        image = tk.PhotoImage(master=root, file=path)
        # Larger than 80 % of the screen: reduce by whole factors.
        factor = max(1, -(-image.width() // int(root.winfo_screenwidth() * SPLASH_MAX_SCREEN_FRACTION)),
                     -(-image.height() // int(root.winfo_screenheight() * SPLASH_MAX_SCREEN_FRACTION)))
        if factor > 1:
            image = image.subsample(factor)
        splash = tk.Toplevel(root)
        splash.overrideredirect(True)
        splash.configure(background=C.APP_BG)
        canvas = tk.Canvas(splash, width=image.width(), height=image.height(), borderwidth=0,
                           highlightthickness=0, background=C.APP_BG)
        canvas.create_image(image.width() // 2, image.height() // 2, image=image)
        canvas.create_text(image.width() - 24, image.height() - 18, anchor=tk.SE,
                           text='Version ' + VERSION, fill='#cbd5e1',
                           font=('Helvetica', 13, 'bold'))
        canvas.image = image  # keep a reference
        canvas.pack()
        x = (root.winfo_screenwidth() - image.width()) // 2
        y = (root.winfo_screenheight() - image.height()) // 2
        splash.geometry('+%d+%d' % (x, y))
        splash.update()
        splash.lift()
        splash.update()
        splash.shown_at = time.time()
        return splash
    except (tk.TclError, OSError):  # missing or unreadable image: start without it
        return None


def hide_splash(splash, milliseconds=SPLASH_MILLISECONDS):
    """Keep the start image above the main window until it has been visible for milliseconds, then remove it."""
    if splash is None:
        return
    try:
        splash.attributes('-topmost', True)  # above the main window, which has just been shown
        splash.lift()
        splash.update()
        remaining = max(0, int(milliseconds - (time.time() - splash.shown_at) * 1000))
        splash.after(remaining, splash.destroy)
    except tk.TclError:
        pass


def run_gui(config_path=None, database_paths=None, trace_paths=None, panel_paths=None):
    if tk is None:
        print(tr('Fehler: tkinter ist in dieser Python-Installation nicht verfügbar.'), file=sys.stderr)
        return 1
    remove_old_updates()
    try:  # folder structure and examples in the work folder (first start of the program, new examples)
        prepare_workspace(ROOT)
        workspace_error = None
    except OSError as error:
        workspace_error = error
    if sys.platform == 'win32':
        import ctypes
        # Group the Python launchers and the packaged EXE under the same Windows taskbar identity.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('FrankieOldenburg.CANtrix')
    root = tk.Tk()
    try:
        if sys.platform == 'win32':
            root.iconbitmap(default=WINDOWS_ICON)
        else:
            root.iconphoto(True, tk.PhotoImage(master=root, file=APP_ICON))
    except tk.TclError:
        pass
    apply_appearance(root)
    root.withdraw()  # the start image comes first, then the main window
    splash = show_splash(root)
    app = AnalyserApp(root)
    root.deiconify()
    hide_splash(splash)
    if workspace_error is not None:
        messagebox.showerror('CANtrix', tr('Der Arbeitsordner konnte nicht angelegt werden: %s') % workspace_error,
                             parent=root)
    if config_path:
        app.load_config(os.path.abspath(config_path))
    request = {}
    if database_paths:  # -d several times: several databases
        app.database_entries = normalize_databases(database_paths)
        request['database'] = [dict(entry) for entry in app.database_entries]
    if trace_paths:  # -t several times: several traces, combined into one
        app.trace_entries = normalize_traces(trace_paths)
        request['trace'] = [dict(entry) for entry in app.trace_entries]
    if panel_paths:  # -p several times: a Panel Viewer each, shown right away
        request['panel'] = [os.path.abspath(path) for path in panel_paths]
    if request:
        app.load_files(request, (lambda: [app.open_window(key) for key in app.panel_keys()]) if panel_paths else None)
    root.mainloop()
    return 0


def main(argv=None):
    load_language(SETTINGS_PATH)
    parser = argparse.ArgumentParser(description=tr('CAN-Datenbasen und CAN-Traces analysieren.'))
    parser.add_argument('config', nargs='?', help=tr('Konfiguration (.canconfig), die beim Start geladen wird'))
    parser.add_argument('-d', '--database', action='append',
                        help=tr('CAN-Datenbasis (DBC, ARXML, HTML); mehrfach angeben für mehrere Datenbasen'))
    parser.add_argument('-t', '--trace', action='append',
                        help=tr('CAN-Trace (ASC, BLF, MF4, TRC, LOG, CSV, PCAP, VSB …); mehrfach angeben für mehrere '
                                'Traces, die zu einem zusammengeführt werden'))
    parser.add_argument('-p', '--panel', action='append',
                        help=tr('Vector-Panel (.xvp)'))
    args = parser.parse_args(argv)
    return run_gui(args.config, args.database, args.trace, args.panel)


if __name__ == '__main__':
    sys.exit(main())
