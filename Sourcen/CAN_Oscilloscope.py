#!/usr/bin/env python3
"""Fenster "Oszilloskop": Bildschirm, Einstellungen und Messungen eines Oszilloskops (Keysight InfiniiVision
3000 T, 4000 X, 6000 X, Rohde & Schwarz RTB2002/RTB2004, RTM3002/RTM3004, RTA4004) per LAN oder USB über PyVISA,
die USB-Oszilloskope Hantek 6022BE (Adresse HANTEK6022BE, CAN_Hantek.py) und PicoScope 2204A/2205A/2206B/2207B/2208B
(Adresse PICOSCOPE, CAN_PicoScope.py; bei beiden zeichnet das Fenster die Kurven selbst, Run holt laufend Bilder,
gemeinsame Teile in CAN_ScopeSamples.py) und ein Demo-Modus ohne Gerät.

Übernommen aus dem Projekt "Oszilloskop" (scope_ui.py), im Stil der CANtrix-Fenster (Theme, Palette C, tr()).
Gerätezugriff in CAN_ScopeDevice.py, Gerätebefehle in CAN_ScopeProfiles.py. Die Geräteabfragen laufen in einem
Hintergrund-Thread (ein Auftrag gleichzeitig), die Oberfläche bleibt bedienbar. Das Gerätebild (PNG) wird mit
Pillow proportional skaliert, falls installiert, sonst mit Tk in ganzzahligen Faktoren.
"""
import base64
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:
    tk = None

from CAN_Common import C, Theme, apply_appearance, ask_save_path, initial_geometry, window_geometry
from CAN_Language import EN, load_language, set_text, tr
from CAN_Hantek import ADDRESS as HANTEK_ADDRESS, DemoHantek, FirmwareMissing, Hantek6022, find_firmware, \
    hantek_devices, is_hantek
from CAN_PicoScope import ADDRESS as PICO_ADDRESS, DemoPico, PicoScope, is_pico, pico_devices
from CAN_ScopeSamples import rate_text, si_text
from CAN_LogicTrigger import Trigger, TriggerDialog
from CAN_ScopeDevice import DemoOscilloscope, Oscilloscope
from CAN_ScopeProfiles import DEMO_MODELS, PROFILES, parse_number

BACKENDS = ('@ivi', '@py')
INTERVALS = ('1', '2', '5', '10')  # seconds between two pictures with "Auto-Bild"
DEFAULT_DIRECTORY = os.path.join(os.path.expanduser('~'), 'Pictures', 'Oszilloscope')
CHANNEL_HUES = (4, 2, 5, 6)  # C.SERIES_COLORS: yellow, green, cyan, pink like the channels of the devices
MEASUREMENTS = (('Frequenz', 'FREQuency', 'Hz'), ('Periode', 'PERiod', 's'), ('Spitze–Spitze', 'VPP', 'V'),
                ('Minimum', 'VMIN', 'V'), ('Maximum', 'VMAX', 'V'))
POLL_MS = 70
# actions of the trigger (CAN_LogicTrigger): key of Profile.actions, text in the dialog
TRIGGER_ACTIONS = (('single', 'Single'), ('run', 'Run'), ('stop', 'Stop'), ('force', 'Trigger erzwingen'))
TRIGGER_RETRY_MS = 20  # a device job is running: try the action again after this time
TRIGGER_WAIT_MS = 5000  # at most this long
STREAM_MS = 40  # Run of a streaming device (Hantek 6022BE): next picture this long after the last
WAVE_STATES = {'triggered': 'Getriggert', 'auto': 'Ungetriggert (Auto)', 'forced': 'Trigger erzwungen',
               'waiting': 'Warte auf Trigger'}
SCREEN_SIZE = (1000, 560)  # picture area of a new window (size of the demo picture; devices send similar sizes)


def png_size(png):
    """(width, height) from the header of a PNG, None if it is none."""
    if png[:8] != b'\x89PNG\r\n\x1a\n' or len(png) < 24:
        return None
    return int.from_bytes(png[16:20], 'big'), int.from_bytes(png[20:24], 'big')


def channel_color(number):
    return C.SERIES_COLORS[CHANNEL_HUES[number - 1]]


def choice_key(field, text):
    """German label of a choice field from its text in either language (other texts unchanged)."""
    if field.choices:
        for label in field.choices:
            if text in (label, EN.get(label, label)):
                return label
    return text


def shown_value(field, value):
    """Text of a value in the current language (choices are translated, numbers and texts not)."""
    return tr(value) if field.choices and value in field.choices else value


def fitted_photo(png, width, height, cache):
    """PhotoImage of the PNG that fits into width x height. With Pillow scaled exactly, otherwise Tk shrinks
    or enlarges it by whole factors. cache: dict kept by the caller (decoded picture of the current PNG)."""
    if cache.get('png') is not png:
        cache.clear()
        cache['png'] = png
    try:
        from PIL import Image, ImageTk
    except ImportError:
        Image = None
    if Image is not None:
        if 'pil' not in cache:
            with Image.open(BytesIO(png)) as image:
                cache['pil'] = image.convert('RGB')
        source = cache['pil']
        factor = min(width / float(source.width), height / float(source.height))
        size = (max(1, int(round(source.width * factor))), max(1, int(round(source.height * factor))))
        resample = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS')
        return ImageTk.PhotoImage(source.resize(size, resample))
    if 'tk' not in cache:
        cache['tk'] = tk.PhotoImage(data=base64.b64encode(png).decode('ascii'), format='png')
    source = cache['tk']
    ratio = min(width / float(source.width()), height / float(source.height()))
    if ratio < 1:
        return source.subsample(int(math.ceil(1 / ratio)))
    if ratio >= 2:
        return source.zoom(int(ratio))
    return source


if tk is not None:

    class Dial(tk.Canvas):
        """Knob of a channel: dragging up/down, a click on - / + and the arrow keys step the V/div value."""

        def __init__(self, parent, number, callback):
            tk.Canvas.__init__(self, parent, width=66, height=62, background=C.SURFACE, highlightthickness=0,
                               takefocus=True, cursor='hand2')
            self.number, self.callback, self.last_y = number, callback, 0
            self.draw()
            self.bind('<Button-1>', self.start)
            self.bind('<B1-Motion>', self.drag)
            self.bind('<Key-Up>', lambda event: callback(1))
            self.bind('<Key-Down>', lambda event: callback(-1))
            self.bind('<FocusIn>', lambda event: self.configure(highlightthickness=1,
                                                                highlightbackground=channel_color(self.number)))
            self.bind('<FocusOut>', lambda event: self.configure(highlightthickness=0))

        def draw(self):
            self.delete('all')
            self.configure(background=C.SURFACE)
            self.create_oval(8, 7, 58, 57, fill=C.LINE, outline=C.LINE_STRONG)
            self.create_oval(11, 8, 55, 52, fill=C.SURFACE_ALT, outline=C.LINE_STRONG, width=2)
            self.create_line(33, 14, 33, 23, fill=channel_color(self.number), width=4, capstyle='round')
            self.create_text(3, 35, text='−', fill=C.MUTED)
            self.create_text(63, 35, text='+', fill=C.MUTED)

        def start(self, event):
            self.focus_set()
            self.last_y = event.y
            if event.x < 10 or event.x > 56:
                self.callback(-1 if event.x < 10 else 1)

        def drag(self, event):
            difference = self.last_y - event.y
            if abs(difference) >= 8:
                self.callback(1 if difference > 0 else -1)
                self.last_y = event.y

    class OscilloscopeApp(object):
        def __init__(self, root, settings=None):
            """root: Tk, Toplevel or DockFrame. settings: window settings (window_settings())."""
            self.root = root
            self.settings = dict(settings or {})
            saved = self.settings.get
            self.theme = Theme(root)
            self.device_scope = Oscilloscope()
            self.usb_scope = Hantek6022()  # address HANTEK6022BE
            self.pico_scope = PicoScope()  # address PICOSCOPE
            firmware = saved('hantek_firmware')
            self.firmware = firmware if isinstance(firmware, str) and os.path.isfile(firmware) else None
            self.scope = self.device_scope  # the demo device while the demo mode runs
            self.worker = ThreadPoolExecutor(max_workers=1)
            self.pending = None
            self.callback = self.failure = None
            self.quiet = False
            self.background = False  # the running job is a picture of Run: buttons stay usable, others wait
            self.queued = None  # (run_job arguments) waiting for the background job
            self.closing = False
            self.poll_job = self.live_job = self.resize_job = self.stream_job = None
            self.ready_buttons = []  # enabled while connected and idle
            self.action_buttons = []  # (button, key of Profile.actions): also only if the model has the action
            self.feature_buttons = []  # (button, profile feature)
            self.channel_entries = []
            self.channel_frames = []
            self.form_entries = []
            self.variables = dict((command, tk.StringVar()) for profile in PROFILES.values()
                                  for command in profile.settings)
            self.original = {}  # command -> value read from the device (German label for choices)
            self.png = None  # last picture of the device screen
            self.wave = None  # last Waveform of a device without a screen (Hantek 6022BE)
            self.photo = None
            self.photo_cache = {}
            self.measured = None  # (channel, [(label, value or None, unit)]) of the last measurement
            self.address = tk.StringVar(value=str(saved('address', '')))
            self.backend = tk.StringVar(value=saved('backend') if saved('backend') in BACKENDS else '@ivi')
            self.demo_model = tk.StringVar(value=saved('demo_model') if saved('demo_model') in DEMO_MODELS
                                           else 'DSOX4024A')
            self.timeout = tk.StringVar(value=str(saved('timeout', '15')))
            self.directory = tk.StringVar(value=str(saved('directory') or DEFAULT_DIRECTORY))
            self.interval = tk.StringVar(value=str(saved('interval')) if str(saved('interval')) in INTERVALS
                                         else '2')
            self.live = tk.BooleanVar(value=False)
            sections = self.scope.profile.sections
            self.section = saved('section') if saved('section') in sections else 'Horizontal'
            self.section_text = tk.StringVar(value=tr(self.section))
            self.status = tk.StringVar()
            self.badge = tk.StringVar()
            self.identity = tk.StringVar()
            self.image_status = tk.StringVar()
            self.edit_status = tk.StringVar()
            self.measure_channel = tk.StringVar(value='CHANnel1')
            self.measure_results = tk.StringVar()
            self.console_command = tk.StringVar(value='*IDN?')
            self.console_binary = tk.BooleanVar(value=False)
            self.channel_titles = []
            # Trigger on a CAN signal or an environment variable (CAN_LogicTrigger): setting of the dialog, compiled
            # Trigger while armed (None = off); the analyzer passes database and live data.
            self.database = None
            trigger = saved('trigger')
            self.trigger_setting = dict(trigger) if isinstance(trigger, dict) else {}
            self.trigger = None
            self.on_trigger_changed = None  # callback(): armed or switched off (CANtrix: menu Messung > Trigger)
            self.trigger_dialog = None
            self.trigger_text = tk.StringVar()
            set_text(self.trigger_text, 'Trigger…')
            set_text(self.status, 'Bereit. IP-Adresse oder VISA-Ressource eingeben und verbinden.')
            set_text(self.identity, 'Keysight InfiniiVision 3000 T, 4000 X, 6000 X · R&S RTB2000, RTM3000, RTA4000 · '
                                    'Hantek 6022BE · PicoScope 2204A, 2206B')
            set_text(self.image_status, 'Noch kein Bildschirmbild abgerufen')
            set_text(self.measure_results, 'Noch keine Messwerte abgerufen.')
            self._build_layout()
            root.title(tr('Oszilloskop'))
            root.minsize(900, 600)
            geometry = initial_geometry(root, self.settings, '')
            if geometry:
                root.geometry(geometry)
            elif not getattr(root, 'docked', False):
                # New window: the picture area in the proportions of the picture (docked: CANtrix calls fit_window).
                root.update_idletasks()
                root.geometry('%dx%d' % (min(root.winfo_reqwidth(), root.winfo_screenwidth() - 40),
                                         min(root.winfo_reqheight(), root.winfo_screenheight() - 80)))
                root.after_idle(self.fit_window)
            # From now on the picture area asks for little, so the required size is that of the controls (fit_window).
            self.screen.configure(width=160, height=90)
            self.show_section()
            for variable in self.variables.values():
                variable.trace_add('write', self.update_edit_status)
            self.set_enabled()
            if isinstance(saved('sash'), int):
                self.root.after_idle(lambda: self._restore_sash(saved('sash')))
            self.live_job = self.root.after(1000, self.live_tick)
            self.stream_job = self.root.after(STREAM_MS, self.stream_tick)

        # ------------------------------------------------------------ layout

        def _build_layout(self):
            theme, root = self.theme, self.root
            theme.header(root, tr('Oszilloskop'), subtitle_variable=self.identity)
            footer = theme.footer(root, self.status)
            self.badge_label = theme.footer_label(footer, self.badge)
            body = tk.Frame(root, background=C.APP_BG)
            body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

            # The controls stand in the title rows of the cards: as much height as possible for the picture.
            card, row = theme.pane(body, tr('Verbindung'))
            card.pack(side=tk.TOP, fill=tk.X)
            ttk.Label(row, text=tr('Adresse:')).pack(side=tk.LEFT, padx=(4, 0))
            self.address_entry = ttk.Entry(row, textvariable=self.address, width=30)
            self.address_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 8))
            self.address_entry.bind('<Return>', lambda event: self.connect())
            self.theme.bind_tooltip(self.address_entry, lambda: tr(
                'IP-Adresse, Hostname oder VISA-Ressource; für das Hantek 6022BE: %s, für ein PicoScope: %s') % (
                HANTEK_ADDRESS, PICO_ADDRESS))
            self.backend_box = ttk.Combobox(row, textvariable=self.backend, values=BACKENDS, width=5,
                                            state='readonly')
            self.backend_box.pack(side=tk.LEFT, padx=(0, 8))
            self.search_button = ttk.Button(row, text=tr('Suchen'), command=self.search_devices)
            self.search_button.pack(side=tk.LEFT, padx=(0, 12))
            ttk.Label(row, text=tr('Timeout (s):')).pack(side=tk.LEFT)
            self.timeout_entry = ttk.Entry(row, textvariable=self.timeout, width=4)
            self.timeout_entry.pack(side=tk.LEFT, padx=(6, 12))
            self.connect_button = ttk.Button(row, text=tr('Verbinden'), command=self.connect, style='Accent.TButton')
            self.connect_button.pack(side=tk.LEFT)
            self.demo_button = ttk.Button(row, text=tr('Demo starten'), command=self.start_demo)
            self.demo_button.pack(side=tk.LEFT, padx=(12, 6))
            self.demo_box = ttk.Combobox(row, textvariable=self.demo_model, values=DEMO_MODELS, width=11,
                                         state='readonly')
            self.demo_box.pack(side=tk.LEFT, padx=(0, 4))

            card, row = theme.pane(body, tr('Speichern'))
            card.pack(side=tk.BOTTOM, fill=tk.X)
            ttk.Label(row, text=tr('Speicherort:')).pack(side=tk.LEFT, padx=(4, 0))
            ttk.Entry(row, textvariable=self.directory).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 8))
            ttk.Button(row, text=tr('Ordner…'), command=self.choose_directory).pack(side=tk.LEFT, padx=(0, 8))
            self._button(row, tr('PNG + TXT speichern'), self.capture, 'Accent.TButton').pack(side=tk.LEFT,
                                                                                            padx=(0, 4))

            paned = self.paned = ttk.PanedWindow(body, orient=tk.HORIZONTAL)
            paned.pack(fill=tk.BOTH, expand=True, pady=12)
            left, bar = theme.pane(paned, tr('Bildschirm'))
            paned.add(left, weight=3)
            right, _ = theme.pane(paned, tr('Gerät'))
            paned.add(right, weight=2)
            self._build_screen(left, bar)
            self._build_device(right)

        def _button(self, parent, text, command, style='TButton'):
            """Button that needs a connection."""
            button = ttk.Button(parent, text=text, command=command, style=style)
            self.ready_buttons.append(button)
            return button

        def _action_button(self, parent, text, action, style='TButton'):
            """Button of a device action (key of Profile.actions): needs a connection to a model that has it."""
            button = ttk.Button(parent, text=text, command=lambda: self.action(action), style=style)
            self.action_buttons.append((button, action))
            return button

        def _feature_button(self, parent, feature, text, command, style='TButton'):
            """Button that needs a connection to a model with the feature."""
            button = ttk.Button(parent, text=text, command=command, style=style)
            self.feature_buttons.append((button, feature))
            return button

        def _build_screen(self, card, bar):
            # Title row: picture state, then (right) refresh and "Auto-Bild" with its interval.
            ttk.Label(bar, text='s', foreground=C.MUTED).pack(side=tk.RIGHT, padx=(4, 4))
            self.interval_box = ttk.Combobox(bar, textvariable=self.interval, values=INTERVALS, width=3,
                                             state='readonly')
            self.interval_box.pack(side=tk.RIGHT)
            ttk.Label(bar, text=tr('alle'), foreground=C.MUTED).pack(side=tk.RIGHT, padx=(0, 6))
            self.live_check = ttk.Checkbutton(bar, text=tr('Auto-Bild'), variable=self.live)
            self.live_check.pack(side=tk.RIGHT, padx=(12, 8))
            self._button(bar, tr('Bild aktualisieren'), self.refresh_screen).pack(side=tk.RIGHT)
            self.theme.bar_label(bar, self.image_status)
            # Channels: title over knob | V/div field, unit and apply button.
            channels = self.channel_bar = ttk.Frame(card, padding=(8, 0, 8, 8))
            channels.pack(side=tk.BOTTOM, fill=tk.X)
            for number in range(1, 5):
                frame = tk.Frame(channels, background=C.SURFACE, highlightthickness=1, highlightbackground=C.LINE,
                                 highlightcolor=C.LINE)
                frame.columnconfigure(1, weight=1)
                self.channel_frames.append(frame)
                title = tk.StringVar()
                set_text(title, '●  Kanal %s', number)
                self.channel_titles.append(title)
                label = tk.Label(frame, textvariable=title, background=C.SURFACE, foreground=channel_color(number),
                                 font=self.theme.font_heading, cursor='hand2', pady=2)
                label.grid(row=0, column=0, columnspan=2, sticky=tk.EW)
                label.bind('<Button-1>', lambda event, number=number: self.select_channel(number))
                Dial(frame, number, lambda direction, number=number: self.step_scale(number, direction)).grid(
                    row=1, column=0, rowspan=2, padx=(2, 0), pady=(0, 4))
                command = self.scope.profile.channel_scale.format(n=number)
                values = ttk.Frame(frame)
                values.grid(row=1, column=1, sticky=tk.EW, padx=(2, 6))
                entry = ttk.Entry(values, textvariable=self.variables[command], justify=tk.CENTER, width=7)
                entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
                self.channel_entries.append(entry)
                tk.Label(values, text='V/div', background=C.SURFACE, foreground=C.MUTED,
                         font=self.theme.font_label).pack(side=tk.LEFT, padx=(4, 0))
                self._button(frame, tr('Übernehmen'), lambda number=number: self.apply_channel(number)).grid(
                    row=2, column=1, sticky=tk.EW, padx=(2, 6), pady=(4, 6))
            self._show_channels()
            self.screen = tk.Canvas(card, background=C.APP_BG, highlightthickness=0, width=SCREEN_SIZE[0],
                                    height=SCREEN_SIZE[1])
            self.screen.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
            self.screen.bind('<Configure>', self._schedule_resize)
            self.screen.bind('<Double-Button-1>', lambda event: self.fit_window())
            self.theme.bind_tooltip(self.screen, lambda: tr('Doppelklick: Fenstergröße an das Bild anpassen'))

        def _build_device(self, card):
            run = ttk.Frame(card, padding=(8, 8, 8, 4))
            run.pack(fill=tk.X)
            for text, action in (('▶ Run', 'run'), ('■ Stop', 'stop'), ('Single', 'single'),
                                 ('Auto Scale', 'autoscale')):
                self._action_button(run, text, action).pack(
                    side=tk.LEFT, expand=True, fill=tk.X, padx=2)
            # also without a connection: the trigger can wait for it
            self.trigger_button = ttk.Button(run, textvariable=self.trigger_text, command=self.open_trigger)
            self.trigger_button.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)
            self.theme.bind_tooltip(self.trigger_button, lambda: tr(
                'Trigger: Gerätebefehl ausführen, wenn ein CAN-Signal oder eine Umgebungsvariable eine Bedingung '
                'erfüllt…'))
            notebook = self.notebook = ttk.Notebook(card)
            notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=(4, 8))
            self.tabs = []
            for text, build in (('Einstellungen', self._build_settings), ('Messungen', self._build_measurements),
                                ('SCPI', self._build_console)):
                frame = ttk.Frame(notebook, padding=8)
                notebook.add(frame, text=tr(text))
                self.tabs.append(text)
                build(frame)

        def _build_settings(self, parent):
            picker = ttk.Frame(parent)
            picker.pack(fill=tk.X, pady=(0, 8))
            self.section_box = ttk.Combobox(picker, textvariable=self.section_text, state='readonly')
            self.section_box.pack(side=tk.LEFT, fill=tk.X, expand=True)
            self.section_box.bind('<<ComboboxSelected>>', lambda event: self._section_selected())
            self._button(picker, tr('Trigger'), lambda: self.open_section('Trigger')).pack(side=tk.LEFT, padx=(6, 0))
            self._button(picker, tr('Flanke'), lambda: self.open_section('Flankentrigger')).pack(
                side=tk.LEFT, padx=(6, 0))
            self._action_button(parent, tr('Trigger erzwingen'), 'force').pack(
                side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
            setup = ttk.Frame(parent)
            setup.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
            self._feature_button(setup, 'configuration', tr('Konfiguration speichern…'),
                                 self.save_configuration).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))
            self._feature_button(setup, 'configuration', tr('Konfiguration laden…'),
                                 self.load_configuration).pack(side=tk.LEFT, expand=True, fill=tk.X)
            actions = ttk.Frame(parent)
            actions.pack(side=tk.BOTTOM, fill=tk.X)
            self._button(actions, tr('Vom Gerät lesen'), self.read_section).pack(
                side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))
            self._button(actions, tr('Übernehmen'), self.apply_section, 'Accent.TButton').pack(
                side=tk.LEFT, expand=True, fill=tk.X)
            self.edit_label = ttk.Label(parent, textvariable=self.edit_status, foreground=C.MUTED, wraplength=380)
            self.edit_label.pack(side=tk.BOTTOM, fill=tk.X, pady=8)
            frame = ttk.Frame(parent)
            frame.pack(fill=tk.BOTH, expand=True)
            canvas = self.form_canvas = tk.Canvas(frame, background=C.SURFACE, highlightthickness=0, width=380,
                                                  height=200)
            scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=canvas.yview)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            canvas.configure(yscrollcommand=scrollbar.set)
            self.form = ttk.Frame(canvas, padding=(4, 4, 12, 4))
            self.form_window = canvas.create_window(0, 0, window=self.form, anchor=tk.NW)
            self.form.bind('<Configure>', lambda event: canvas.configure(scrollregion=canvas.bbox('all')))
            canvas.bind('<Configure>', lambda event: (canvas.itemconfigure(self.form_window, width=event.width),
                                                      self.edit_label.configure(wraplength=max(200, event.width))))
            self._bind_wheel(canvas)
            self._bind_wheel(self.form)

        def _bind_wheel(self, widget):
            """Scroll the settings with the mouse wheel and (Tk 9) the touchpad."""
            canvas = self.form_canvas

            def wheel(event):
                if event.delta:
                    steps = event.delta // 120 if abs(event.delta) >= 120 else event.delta
                    canvas.yview_scroll(-int(steps), 'units')
                return 'break'
            widget.bind('<MouseWheel>', wheel)
            widget.bind('<Button-4>', lambda event: canvas.yview_scroll(-1, 'units'))
            widget.bind('<Button-5>', lambda event: canvas.yview_scroll(1, 'units'))
            if widget.tk.call('info', 'commands', 'tk::PreciseScrollDeltas'):
                def touchpad(event):
                    _, delta = widget.tk.splitlist(widget.tk.call('tk::PreciseScrollDeltas', event.delta))
                    if float(delta):
                        canvas.yview_scroll(-int(round(float(delta) / 10.0)) or (-1 if float(delta) > 0 else 1),
                                            'units')
                    return 'break'
                widget.bind('<TouchpadScroll>', touchpad)

        def _build_measurements(self, parent):
            ttk.Label(parent, text=tr('Automatische Messungen'), font=self.theme.font_title).pack(
                anchor=tk.W, pady=(4, 10))
            self.measure_box = ttk.Combobox(parent, textvariable=self.measure_channel, state='readonly',
                                            values=tuple('CHANnel%d' % number for number in range(1, 5)))
            self.measure_box.pack(fill=tk.X)
            self._feature_button(parent, 'measurements', tr('Messwerte abrufen'), self.measure,
                                 'Accent.TButton').pack(fill=tk.X, pady=10)
            ttk.Label(parent, textvariable=self.measure_results, justify=tk.LEFT, font=self.theme.font_mono).pack(
                anchor=tk.W, pady=8)
            ttk.Label(parent, text=tr('Messwerte werden einzeln abgefragt. Bei laufender Erfassung können sie aus '
                                      'unterschiedlichen Erfassungen stammen.'),
                      wraplength=360, foreground=C.MUTED).pack(anchor=tk.W, pady=8)
            self._action_button(parent, tr('Triggerpegel auf 50 %'), 'find_level').pack(fill=tk.X, pady=4)
            self._action_button(parent, tr('Nachleuchten löschen'), 'clear_persistence').pack(fill=tk.X, pady=4)

        def _build_console(self, parent):
            ttk.Label(parent, text=tr('Expertenkonsole'), font=self.theme.font_title).pack(anchor=tk.W, pady=(4, 8))
            ttk.Label(parent, text=tr('Weitere Funktionen und installierte Optionen direkt per SCPI bedienen. '
                                      'Ein Befehl pro Aufruf; Änderungen wirken sofort.'),
                      wraplength=360, foreground=C.MUTED).pack(fill=tk.X, pady=(0, 8))
            entry = ttk.Entry(parent, textvariable=self.console_command)
            entry.pack(fill=tk.X)
            entry.bind('<Return>', lambda event: self.send_console())
            ttk.Checkbutton(parent, text=tr('Binäre IEEE-Block-Antwort in Datei speichern'),
                            variable=self.console_binary).pack(anchor=tk.W, pady=8)
            self._feature_button(parent, 'scpi', tr('Befehl senden'), self.send_console, 'Accent.TButton').pack(
                fill=tk.X)
            self._feature_button(parent, 'scpi', tr('Installierte Optionen (*OPT?)'),
                                 lambda: self.send_console('*OPT?')).pack(
                side=tk.BOTTOM, fill=tk.X)
            self.console_log = tk.Text(parent, background=C.SURFACE_ALT, foreground=C.INK, insertbackground=C.INK,
                                       height=9, width=35, wrap=tk.WORD, relief=tk.FLAT, padx=8, pady=8,
                                       highlightthickness=1, highlightbackground=C.LINE, highlightcolor=C.LINE,
                                       font=self.theme.font_mono, state=tk.DISABLED)
            self.console_log.pack(fill=tk.BOTH, expand=True, pady=8)

        def _restore_sash(self, position):
            try:
                self.paned.sashpos(0, position)
            except tk.TclError:
                pass

        # ------------------------------------------------------------ settings form

        def _sections(self):
            return self.scope.profile.sections

        def _section_selected(self):
            text = self.section_text.get()
            for name in self._sections():
                if text in (name, tr(name)):
                    self.section = name
            self.show_section()

        def show_section(self):
            sections = self._sections()
            if self.section not in sections:
                self.section = 'Horizontal'
            self.section_box.configure(values=[tr(name) for name in sections])
            self.section_text.set(tr(self.section))
            for widget in self.form.winfo_children():
                widget.destroy()
            self.form.columnconfigure(1, weight=1)
            self.form_entries = []
            for row, field in enumerate(sections[self.section]):
                text = tr(field.label) + (' (%s)' % field.unit if field.unit else '')
                label = ttk.Label(self.form, text=text, wraplength=200)
                label.grid(row=row, column=0, sticky=tk.W, padx=(0, 12), pady=5)
                variable = self.variables[field.command]
                if field.choices:
                    entry = ttk.Combobox(self.form, textvariable=variable, state='readonly', width=15,
                                         values=[tr(choice) for choice in field.choices])
                else:
                    entry = ttk.Entry(self.form, textvariable=variable, width=15)
                entry.grid(row=row, column=1, sticky=tk.EW, pady=5)
                self.form_entries.append(entry)
                for widget in (label, entry):
                    self._bind_wheel(widget)
            self.form_canvas.yview_moveto(0)
            self.update_edit_status()
            self.set_enabled()

        def _changes(self):
            """command -> value (German label for choices) of the fields of the group that differ from the device."""
            changes = {}
            for field in self._sections()[self.section]:
                value = choice_key(field, self.variables[field.command].get())
                if value != self.original.get(field.command, ''):
                    changes[field.command] = value
            return changes

        def update_edit_status(self, *args):
            count = len(self._changes())
            if count:
                set_text(self.edit_status, '%s Änderung(en) noch nicht gesendet. Eingaben z. B. 500m, 20 us, 1 kHz.',
                         count)
            else:
                set_text(self.edit_status, 'Keine lokalen Änderungen. Optionen und Wertebereiche hängen vom Gerät ab.')

        def select_channel(self, number):
            self.section = 'Kanal %d' % number
            self.show_section()

        def open_section(self, name):
            self.section = name
            self.show_section()
            if self.scope.device is not None and not self._busy():
                self.read_section()

        def step_scale(self, number, direction):
            if self._busy() or self.scope.device is None:
                return
            self.select_channel(number)
            variable = self.variables[self.scope.profile.channel_scale.format(n=number)]
            try:
                value = parse_number(variable.get(), 'V')
                if value <= 0:
                    raise ValueError()
                variable.set('%.6g' % (value * (1.25 if direction > 0 else .8)))
            except ValueError:
                set_text(self.status, 'Zuerst die Kanalwerte vom Gerät lesen oder eine gültige Skalierung eingeben.')

        def _show_channels(self):
            """Show one channel card per analog channel of the model (2 or 4)."""
            count = self.scope.profile.channels
            for number, frame in enumerate(self.channel_frames, 1):
                shown = number <= count
                self.channel_bar.columnconfigure(number - 1, weight=1 if shown else 0,
                                                 uniform='channel' if shown else '')
                if shown:
                    frame.grid(row=0, column=number - 1, sticky=tk.NSEW, padx=(0 if number == 1 else 6, 0))
                else:
                    frame.grid_remove()

        def apply_profile(self):
            """Show the groups and channel fields of the connected model; the values are read again."""
            profile = self.scope.profile
            self._show_channels()
            channels = tuple('CHANnel%d' % number for number in range(1, profile.channels + 1))
            self.measure_box.configure(values=channels)
            if self.measure_channel.get() not in channels:
                self.measure_channel.set(channels[0])
            for number, entry in enumerate(self.channel_entries, 1):
                variable = self.variables.get(profile.channel_scale.format(n=number))
                if variable is not None:  # hidden channel cards of models with fewer channels keep theirs
                    entry.configure(textvariable=variable)
            if profile.measurements:
                set_text(self.measure_results, 'Noch keine Messwerte abgerufen.')
            else:
                set_text(self.measure_results, 'Messungen werden für %s noch nicht unterstützt.', profile.model)
            self.measured = None
            self.original.clear()
            for variable in self.variables.values():
                variable.set('')
            self.show_section()

        # ------------------------------------------------------------ state

        def _demo_active(self):
            return isinstance(self.scope, (DemoOscilloscope, DemoHantek, DemoPico)) and self.scope.device is not None

        def _busy(self):
            """A job runs that the user waits for (not a picture of Run)."""
            return self.pending is not None and not self.background

        def _streaming(self):
            return getattr(self.scope, 'streaming', False)

        def set_enabled(self):
            busy = self._busy() or self.closing
            connected = self.scope.device is not None
            demo = self._demo_active()
            for button in self.ready_buttons:
                button.state(['!disabled' if connected and not busy else 'disabled'])
            self.connect_button.configure(text=tr('Trennen') if connected else tr('Verbinden'))
            self.connect_button.state(['disabled' if busy else '!disabled'])
            self.demo_button.configure(text=tr('Demo beenden') if demo else tr('Demo starten'))
            self.demo_button.state(['disabled' if busy or (connected and not demo) else '!disabled'])
            self.demo_box.configure(state='disabled' if connected or busy else 'readonly')
            self.search_button.state(['disabled' if connected or busy else '!disabled'])
            for button, action in self.action_buttons:
                supported = action in self.scope.profile.actions
                button.state(['!disabled' if connected and supported and not busy else 'disabled'])
            for button, feature in self.feature_buttons:
                supported = getattr(self.scope.profile, feature)
                button.state(['!disabled' if connected and supported and not busy else 'disabled'])
            for entry in (self.address_entry, self.timeout_entry):
                entry.state(['disabled' if connected or busy else '!disabled'])
            self.backend_box.configure(state='disabled' if connected or busy else 'readonly')
            for entry in self.form_entries + self.channel_entries:
                if isinstance(entry, ttk.Combobox):
                    entry.configure(state='readonly' if connected and not busy else 'disabled')
                else:
                    entry.state(['!disabled' if connected and not busy else 'disabled'])
            self.live_check.state(['!disabled' if connected and not self.closing else 'disabled'])
            self.interval_box.configure(state='readonly' if connected and not self.closing else 'disabled')
            if connected:
                set_text(self.badge, '● Verbunden: %s (Demo)' if demo else '● Verbunden: %s', self.scope.profile.model)
                self.badge_label.configure(foreground=C.SUCCESS)
            else:
                set_text(self.badge, '● Offline')
                self.badge_label.configure(foreground=C.MUTED)

        # ------------------------------------------------------------ device jobs

        def run_job(self, function, message, callback=None, quiet=False, failure=None, background=False):
            """Run function in the worker thread; callback(result) afterwards in the GUI thread.
            message: status text while it runs (German template, set_text). failure(error): True = handled (no
            message box). background: picture of Run, a job started meanwhile waits for it (queued)."""
            if self.closing:
                return
            if self.pending is not None:
                if self.background and not background:
                    self.queued = (function, message, callback, quiet, failure)
                return
            if not background:
                set_text(self.status, message)
            self.callback, self.quiet, self.failure, self.background = callback, quiet, failure, background
            scope = self.scope

            def guarded():
                try:
                    return function()
                except Exception as error:
                    # A timed-out reply may arrive late: close before another request takes it as its answer.
                    if isinstance(error, (TimeoutError, ConnectionError)) or \
                            type(error).__module__.startswith(('pyvisa', 'usb1')):
                        try:
                            scope.disconnect()
                        except Exception:
                            pass
                    raise

            self.pending = self.worker.submit(guarded)
            if not background:
                self.set_enabled()
            self.poll_job = self.root.after(POLL_MS, self._poll)

        def _poll(self):
            self.poll_job = None
            if self.closing:
                return
            if not self.pending.done():
                self.poll_job = self.root.after(POLL_MS, self._poll)
                return
            callback, quiet, failure, job = self.callback, self.quiet, self.failure, self.pending
            self.pending = None
            self.background = False
            try:
                result = job.result()
            except Exception as error:
                self.live.set(False)
                if getattr(self.scope, 'running', False):
                    self.scope.running = False  # no endless repetition of the error
                set_text(self.status, 'Fehler: %s', str(error))
                if self.scope.device is None:
                    set_text(self.image_status, 'Verbindung getrennt – letztes Bild ist nicht aktuell')
                self.set_enabled()
                if failure is not None and failure(error):
                    pass
                elif not quiet:
                    messagebox.showerror(tr('Oszilloskop'), str(error), parent=self.root)
                self._run_queued()
                return
            if callback is not None:
                callback(result)
            self.set_enabled()
            self._run_queued()

        def _run_queued(self):
            if self.queued is not None and self.pending is None:
                queued, self.queued = self.queued, None
                self.run_job(*queued)

        def _timeout_seconds(self):
            try:
                timeout = parse_number(self.timeout.get(), 's')
            except ValueError as error:
                messagebox.showerror(tr('Oszilloskop'), str(error), parent=self.root)
                return None
            if not 1 <= timeout <= 120:
                messagebox.showerror(tr('Oszilloskop'), tr('Timeout muss zwischen 1 und 120 Sekunden liegen.'),
                                     parent=self.root)
                return None
            return timeout

        def connect(self):
            if self._busy():
                return
            if self.scope.device is not None:
                self.live.set(False)
                self.run_job(self.scope.disconnect, 'Verbindung wird getrennt …', lambda result: self.disconnected())
                return
            timeout = self._timeout_seconds()
            if timeout is None:
                return
            address, backend = self.address.get(), self.backend.get()
            hantek = is_hantek(address)
            target = self.usb_scope if hantek else self.pico_scope if is_pico(address) else self.device_scope
            if self.scope is not target:
                self.scope = target
                self.apply_profile()
            scope = self.scope
            if hantek:
                self.firmware = self.firmware or find_firmware()
                scope.firmware = self.firmware

            def connect_device():
                identity = scope.connect(address, backend)
                scope.device.timeout = int(timeout * 1000)
                return identity

            def connected(identity):
                self._connected(identity)
                set_text(self.status, 'Verbunden: %s', identity)
                self.read_section()

            self.run_job(connect_device, 'Verbindung wird aufgebaut …', connected,
                         failure=self._firmware_failure if hantek else None)

        def _firmware_failure(self, error):
            """Hantek 6022BE without a known (or with an unsuitable) firmware file: let the user choose one."""
            if not isinstance(error, FirmwareMissing):
                return False
            if not messagebox.askokcancel(
                    tr('Hantek 6022BE'), str(error) + '\n\n' + tr(
                        'Firmware-Datei jetzt auswählen? Sie gehört zu sigrok (PulseView bringt sie mit, sonst '
                        'Paket sigrok-firmware-fx2lafw).'), parent=self.root):
                return True
            path = filedialog.askopenfilename(
                parent=self.root, title=tr('Firmware für das Hantek 6022BE wählen'),
                initialdir=os.path.dirname(self.firmware) if self.firmware else None,
                filetypes=[(tr('Firmware'), '*.fw *.ihx *.hex'), (tr('Alle Dateien'), '*')])
            if path:
                self.firmware = path
                self.root.after_idle(self.connect)
            return True

        def _connected(self, identity):
            self.identity.set(identity)
            self.apply_profile()
            self.png = self.wave = None
            self.draw_screen()

        def search_devices(self):
            if self._busy() or self.scope.device is not None:
                return
            backend = self.backend.get()

            def search():
                usb = hantek_devices() + pico_devices()
                try:
                    import pyvisa
                except ImportError:
                    if usb:
                        return usb, []
                    raise RuntimeError(tr('Für die Verbindung zum Oszilloskop wird PyVISA benötigt '
                                          '(pip3 install --user pyvisa pyvisa-py).'))
                manager = pyvisa.ResourceManager(backend)
                try:
                    return usb, list(manager.list_resources())
                finally:
                    manager.close()

            def found(result):
                usb, visa = result
                resources = usb + visa
                if not resources:
                    text = tr('Keine VISA-Geräte gefunden.')
                    if backend == '@py':
                        text += ' ' + tr('Für @py werden pyusb und ein libusb-Treiber benötigt; alternativ '
                                         'NI-VISA/Keysight IO Libraries mit @ivi.')
                    self.status.set(text)
                    messagebox.showinfo(tr('Gerätesuche'), text, parent=self.root)
                    return
                visa_usb = [resource for resource in visa if resource.upper().startswith('USB')]
                if usb:
                    self.address.set(HANTEK_ADDRESS if usb[0].startswith('Hantek') else PICO_ADDRESS)
                else:
                    self.address.set((visa_usb or visa)[0])
                set_text(self.status, 'Gefundene Geräte: %s', '  |  '.join(resources))
                if len(resources) > 1:
                    messagebox.showinfo(tr('Gerätesuche'), tr('Gefundene Geräte:') + '\n\n' + '\n'.join(resources)
                                        + '\n\n' + tr('Eingetragen wurde: %s') % self.address.get(),
                                        parent=self.root)

            self.run_job(search, 'Suche nach VISA-Geräten …', found)

        def start_demo(self):
            if self._busy():
                return
            if self.scope.device is not None and not self._demo_active():
                messagebox.showinfo(tr('Demo-Modus'), tr('Bitte zuerst die echte Geräteverbindung trennen.'),
                                    parent=self.root)
                return
            if self.scope.device is not None:
                self.live.set(False)
                self.run_job(self.scope.disconnect, 'Demo-Modus wird beendet …', lambda result: self.disconnected())
                return
            model = self.demo_model.get()
            if PROFILES[model].scpi:
                self.scope = DemoOscilloscope(PROFILES[model])
            else:
                self.scope = DemoHantek() if model == '6022BE' else DemoPico(model)
            self.apply_profile()

            def connected(identity):
                self._connected(identity)
                set_text(self.status, 'Demo-Modus aktiv – es ist kein Oszilloskop angeschlossen.')
                self.read_section()

            self.run_job(self.scope.connect, 'Demo-Modus wird gestartet …', connected)

        def disconnected(self):
            self.live.set(False)
            set_text(self.identity, '%s · %s Analogkanäle', self.scope.profile.model, self.scope.profile.channels)
            set_text(self.image_status, 'Offline – letztes Bild bleibt als Vorschau sichtbar')
            set_text(self.status, 'Verbindung getrennt.')

        def read_section(self):
            fields = self._sections()[self.section]
            self.run_job(lambda: self.scope.read_settings(fields), 'Einstellungen werden gelesen …',
                         self.settings_received)

        def settings_received(self, result):
            values, errors = result
            settings = self.scope.profile.settings
            for command, value in values.items():
                self.original[command] = value
                self.variables[command].set(shown_value(settings[command], value))
            if errors:
                set_text(self.status, '%s Werte vom Gerät übernommen. Einige Werte wurden abgelehnt.', len(values))
                messagebox.showwarning(tr('Geräterückmeldung'), '\n\n'.join(errors), parent=self.root)
            else:
                set_text(self.status, '%s Werte vom Gerät übernommen.', len(values))

        def apply_channel(self, number):
            self.select_channel(number)
            self.apply_section()

        def apply_section(self):
            changes = self._changes()
            if not changes:
                set_text(self.status, 'Keine Änderungen zum Übernehmen.')
                return
            try:
                for command, value in changes.items():
                    self.scope.profile.settings[command].encode(value)
            except ValueError as error:
                messagebox.showerror(tr('Ungültige Einstellung'), str(error), parent=self.root)
                return
            scope = self.scope
            if self._streaming():
                def work():  # stopped: show the last picture again with the new settings
                    result = scope.apply_settings(changes)
                    return result, scope.screen() if not scope.running and scope.wave is not None else None

                def done(result):
                    self.settings_received(result[0])
                    if result[1] is not None:
                        self.screen_received(result[1])

                self.run_job(work, 'Änderungen werden übernommen …', done)
                return
            self.run_job(lambda: scope.apply_settings(changes), 'Änderungen werden gesendet und zurückgelesen …',
                         self.settings_received)

        def action(self, name):
            command = self.scope.profile.actions[name]
            scope = self.scope
            if self._streaming():
                fields = list(scope.profile.settings.values())

                def work():  # the values may change (Auto Scale, level); stopped: a new picture shows the effect
                    result = scope.action(command)
                    wave = scope.screen() if not scope.running and name in ('autoscale', 'find_level', 'force') \
                        else None
                    return result, scope.read_settings(fields), wave

                def done(result):
                    self.settings_received(result[1])
                    if result[2] is not None:
                        self.screen_received(result[2])
                    self._show_running()
                    set_text(self.status, '%s ausgeführt.', result[0])

                self.run_job(work, 'Gerätebefehl wird ausgeführt …', done)
                return
            self.run_job(lambda: scope.action(command), 'Gerätebefehl wird gesendet …', lambda result: set_text(
                self.status, '%s ausgeführt. Einstellungen bei Bedarf mit „Vom Gerät lesen“ aktualisieren.', result))

        # ------------------------------------------------------------ trigger (CAN_LogicTrigger)

        def set_database(self, database):
            """Database of the configuration (set by the analyzer): signals for the trigger."""
            self.database = database
            if self.trigger is not None:
                try:
                    self.trigger = Trigger(self.trigger_setting, database)
                except ValueError as error:
                    self._set_trigger(None)
                    set_text(self.status, 'Trigger ausgeschaltet: %s', str(error))

        def _trigger_action(self):
            action = self.trigger_setting.get('action')
            return action if action in dict(TRIGGER_ACTIONS) else TRIGGER_ACTIONS[0][0]

        def open_trigger(self):
            if self.trigger_dialog is not None and self.trigger_dialog.window.winfo_exists():
                self.trigger_dialog.window.lift()
                return
            self.trigger_dialog = TriggerDialog(
                self.root, self.database, self.trigger_setting, self.trigger is not None, self.arm_trigger,
                lambda: self._set_trigger(None),
                hint=tr('Ausgewertet werden die Live-Daten (Datenquelle Live mit laufender Aufzeichnung, BLE Monitor, '
                        'TRACE32). Ist die Bedingung zum ersten Mal erfüllt, führt das Oszilloskop die Aktion aus.'),
                actions=[(key, tr(text)) for key, text in TRIGGER_ACTIONS])

        def arm_trigger(self, setting):
            self.trigger_setting = dict(setting)
            try:
                trigger = Trigger(setting, self.database)
            except ValueError as error:
                set_text(self.status, 'Trigger ausgeschaltet: %s', str(error))
                self._set_trigger(None)
                return
            self._set_trigger(trigger)

        def _set_trigger(self, trigger):
            self.trigger = trigger
            if self.on_trigger_changed is not None:
                self.on_trigger_changed()
            set_text(self.trigger_text, '⚡ Trigger' if trigger is not None else 'Trigger…')
            self.trigger_button.configure(style='Accent.TButton' if trigger is not None else 'TButton')
            if trigger is not None:
                set_text(self.status, 'Warte auf Trigger: %s → %s', trigger.description(),
                         lambda: tr(dict(TRIGGER_ACTIONS)[self._trigger_action()]))
            else:
                set_text(self.status, 'Trigger aus')

        def live_frames(self, messages, reset=False):
            """CAN messages of the live recording (python-can, from the analyzer)."""
            if self.trigger is not None:
                hit = self.trigger.check_frames(messages)
                if hit:
                    self._fire(hit)

        def live_environment(self, samples):
            """Live values of environment variables {name: text} (BLE Monitor, TRACE32)."""
            if self.trigger is not None:
                hit = self.trigger.check_environment(samples)
                if hit:
                    self._fire(hit)

        def _fire(self, hit, waited=0):
            """The condition is met for the first time: send the device command (once, the trigger is off then).
            A running device job (e.g. "Auto-Bild") is waited for, at most TRIGGER_WAIT_MS."""
            if waited == 0:
                self._set_trigger(None)
            if self.closing:
                return
            if self.scope.device is None:
                set_text(self.status, 'Getriggert (%s), aber kein Oszilloskop verbunden.', hit)
                return
            if self._busy():
                if waited < TRIGGER_WAIT_MS:
                    self.root.after(TRIGGER_RETRY_MS, lambda: self._fire(hit, waited + TRIGGER_RETRY_MS))
                else:
                    set_text(self.status, 'Getriggert (%s), das Oszilloskop war aber beschäftigt.', hit)
                return
            action = self._trigger_action()
            command = self.scope.profile.actions[action]
            scope = self.scope
            self.run_job(lambda: scope.action(command), 'Gerätebefehl wird gesendet …',
                         lambda result: (self._show_running(),
                                         set_text(self.status, 'Getriggert (%s): %s ausgeführt.', hit, result)))
            set_text(self.status, 'Getriggert (%s): Gerätebefehl wird gesendet …', hit)

        # ------------------------------------------------------------ screen

        def refresh_screen(self, quiet=False):
            self.run_job(self.scope.screen, 'Bildschirm wird übertragen …', self.screen_received, quiet=quiet)

        def screen_received(self, png):
            if not isinstance(png, bytes):  # Waveform of a device without a screen
                self.wave, self.png = png, None
                self._show_running()
                self.draw_screen()
                if not self.scope.running:
                    set_text(self.status, 'Bildschirm aktualisiert.')
                return
            self.png, self.wave = png, None
            if self.live.get():
                set_text(self.image_status, 'Auto-Bild · %s', datetime.now().strftime('%H:%M:%S'))
            else:
                set_text(self.image_status, 'Gerätebild · %s', datetime.now().strftime('%H:%M:%S'))
            self.draw_screen()
            set_text(self.status, 'Bildschirm aktualisiert.')

        def draw_screen(self):
            canvas = self.screen
            width, height = max(canvas.winfo_width(), 2), max(canvas.winfo_height(), 2)
            canvas.delete('all')
            canvas.configure(background=C.APP_BG)
            if self.wave is not None:
                self.draw_waveform(canvas, width, height)
                return
            if self.png is not None:
                try:
                    self.photo = fitted_photo(self.png, width, height, self.photo_cache)
                except Exception as error:  # damaged picture
                    set_text(self.status, 'Fehler: %s', str(error))
                    self.png = None
                else:
                    canvas.create_image(width / 2.0, height / 2.0, image=self.photo)
                    return
            for number in range(1, 10):
                canvas.create_line(width * number / 10.0, 0, width * number / 10.0, height, fill=C.GRID, dash=(2, 4))
            for number in range(1, 8):
                canvas.create_line(0, height * number / 8.0, width, height * number / 8.0, fill=C.GRID, dash=(2, 4))
            canvas.create_line(width / 2.0, 0, width / 2.0, height, fill=C.LINE_STRONG)
            canvas.create_line(0, height / 2.0, width, height / 2.0, fill=C.LINE_STRONG)
            canvas.create_text(width / 2.0, height / 2.0 - 20, text=tr('Bereit für dein Signal'), fill=C.INK,
                               font=self.theme.font_section)
            canvas.create_text(width / 2.0, height / 2.0 + 12, text=tr('Verbinden und „Bild aktualisieren“ wählen'),
                               fill=C.MUTED, font=self.theme.font_text)

        def _show_running(self):
            """Title row of the picture: state of the acquisition and of the trigger (streaming devices)."""
            if not self._streaming():
                return
            wave, scope = self.wave, self.scope
            parts = [lambda: tr('Läuft') if scope.running else tr('Gestoppt')]
            if scope.running and scope.single:
                parts = [lambda: tr('Single')]
            if wave is not None:
                parts.append(lambda: tr(WAVE_STATES.get(wave.state, wave.state)))
                parts.append(rate_text(wave.rate))
                parts.append(wave.captured.strftime('%H:%M:%S'))
            set_text(self.image_status, ' · '.join(['%s'] * len(parts)), *parts)

        def draw_waveform(self, canvas, width, height):
            """Curves of the last Waveform on a 10 x 8 division grid (the trigger in the middle)."""
            wave = self.wave
            for number in range(1, 10):
                canvas.create_line(width * number / 10.0, 0, width * number / 10.0, height, fill=C.GRID, dash=(2, 4))
            for number in range(1, 8):
                canvas.create_line(0, height * number / 8.0, width, height * number / 8.0, fill=C.GRID, dash=(2, 4))
            canvas.create_line(width / 2.0, 0, width / 2.0, height, fill=C.LINE_STRONG)
            canvas.create_line(0, height / 2.0, width, height / 2.0, fill=C.LINE_STRONG)
            canvas.create_rectangle(0, 0, width - 1, height - 1, outline=C.LINE_STRONG)
            span = 10 * wave.scale
            font = self.theme.font_label
            texts = []
            for channel in wave.channels:
                if not channel.shown:
                    continue
                color = channel_color(channel.number)

                def row(volts, channel=channel):
                    y = height / 2.0 - (volts - channel.offset) / channel.scale * height / 8.0
                    return min(height + 2.0, max(-2.0, y))

                coords = []
                for start, low, high in zip(channel.starts, channel.lows, channel.highs):
                    x = width / 2.0 + wave.time_of(start) / span * width
                    coords.extend((x, row(high), x, row(low)))
                if len(coords) >= 4:
                    canvas.create_line(*coords, fill=color, width=1.5)
                ground = min(height - 8.0, max(8.0, row(0)))
                canvas.create_text(3, ground, text='%d▸' % channel.number, anchor=tk.W, fill=color, font=font)
                texts.append((color, 'CH%d  %s/div%s' % (channel.number, si_text(channel.scale, 'V'),
                                                         '  ' + tr('übersteuert') if channel.clipped else '')))
            trigger = wave.trigger
            source = wave.channels[trigger['source'] - 1] if wave.channels else None
            if source is not None and source.shown:
                y = height / 2.0 - (trigger['level'] - source.offset) / source.scale * height / 8.0
                canvas.create_text(width - 3, min(height - 8.0, max(8.0, y)), text='◂T', anchor=tk.E,
                                   fill=channel_color(source.number), font=font)
            canvas.create_text(width / 2.0, 2, text='▾', anchor=tk.N, fill=C.WARNING, font=font)
            x = 10
            for color, text in texts:
                item = canvas.create_text(x, height - 6, text=text, anchor=tk.SW, fill=color, font=font)
                x = canvas.bbox(item)[2] + 18
            canvas.create_text(width - 10, height - 6, anchor=tk.SE, fill=C.MUTED, font=font,
                               text='%s/div  ·  %s  ·  %s' % (si_text(wave.scale, 's'), rate_text(wave.rate),
                                                              '↑' if trigger['slope'] > 0 else '↓'))
            if not wave.channels:
                canvas.create_text(width / 2.0, height / 2.0, text=tr('Warte auf Trigger'), fill=C.MUTED,
                                   font=self.theme.font_section)

        def fit_window(self, tries=20):
            """Resize the window (the pane when docked) so that the picture area has the proportions of the picture:
            in its own size, or smaller where the screen (the work area) does not allow it. The change of width goes
            to the picture side."""
            self.root.update_idletasks()
            if not self.screen.winfo_ismapped():  # not shown yet: its sizes are not known
                if tries:
                    self.root.after(50, lambda: self.fit_window(tries - 1))
                return
            picture = (png_size(self.png) if self.png is not None else None) or SCREEN_SIZE
            pane = getattr(self.root, 'pane', None)
            docked = getattr(self.root, 'docked', False) and pane is not None
            if docked:
                x, y, old_w, old_h = pane.geo
                max_w, max_h = pane.area_size()
            else:
                old_w, old_h = self.root.winfo_width(), self.root.winfo_height()
                max_w, max_h = self.root.winfo_screenwidth() - 40, self.root.winfo_screenheight() - 80
            extra_w = old_w - self.screen.winfo_width()  # everything beside and around the picture area
            extra_h = old_h - self.screen.winfo_height()
            scale = min(1.0, (max_w - extra_w) / float(picture[0]), (max_h - extra_h) / float(picture[1]))
            # Never narrower or lower than the controls need (the picture then gets a margin).
            chrome_w, chrome_h = (old_w - self.root.winfo_width(), old_h - self.root.winfo_height()) if docked \
                else (0, 0)
            min_w = min(self.root.winfo_reqwidth() + chrome_w, max_w)
            min_h = min(self.root.winfo_reqheight() + chrome_h, max_h)
            width = max(int(picture[0] * max(scale, 0.1)) + extra_w, min_w)
            height = max(int(picture[1] * max(scale, 0.1)) + extra_h, min_h)
            try:
                sash = int(self.paned.sashpos(0))
            except (tk.TclError, ValueError):
                sash = None
            if docked:
                pane.set_geometry(max(0, min(x, max_w - width)), max(0, min(y, max_h - height)), width, height)
            else:
                self.root.geometry('%dx%d' % (width, height))
            if sash is not None:
                self.root.update_idletasks()
                self._restore_sash(sash + width - old_w)

        def _schedule_resize(self, event=None):
            if self.resize_job is not None:
                self.root.after_cancel(self.resize_job)
            self.resize_job = self.root.after(60, self._resize)

        def _resize(self):
            self.resize_job = None
            self.draw_screen()

        def live_tick(self):
            self.live_job = None
            if self.closing:
                return
            if self.live.get() and self.scope.device is not None and self.pending is None:
                self.refresh_screen(quiet=True)
            self.live_job = self.root.after(int(float(self.interval.get() or 2) * 1000), self.live_tick)

        def stream_tick(self):
            """Run of a streaming device (Hantek 6022BE): the next picture as soon as the last one is there."""
            self.stream_job = None
            if self.closing:
                return
            scope = self.scope
            if self._streaming() and scope.running and scope.device is not None and self.pending is None \
                    and self.queued is None:
                self.run_job(scope.screen, 'Erfassung läuft …', self.screen_received, quiet=True, background=True)
            self.stream_job = self.root.after(STREAM_MS, self.stream_tick)

        # ------------------------------------------------------------ files

        def choose_directory(self):
            directory = filedialog.askdirectory(parent=self.root, initialdir=self.directory.get() or None)
            if directory:
                self.directory.set(directory)

        def capture(self):
            directory = self.directory.get().strip()
            if not directory:
                messagebox.showerror(tr('Speicherort'), tr('Bitte einen Zielordner auswählen.'), parent=self.root)
                return
            scope = self.scope

            def saved(paths):
                if not self._streaming():  # the device picture of the saved moment
                    self.screen_received(paths[0].read_bytes())
                set_text(self.status, 'PNG + TXT gespeichert: %s', str(paths[0]))

            self.run_job(lambda: scope.capture(directory), 'Screenshot und Einstellungen werden gespeichert …', saved)

        def save_configuration(self):
            path = ask_save_path(parent=self.root, title=tr('Gerätekonfiguration speichern'),
                                 defaultextension='.oszsetup', initialfile=self.scope.profile.model + '.oszsetup',
                                 filetypes=[(tr('Oszilloskop-Konfiguration'), '*.oszsetup')])
            if path:
                scope = self.scope
                self.run_job(lambda: scope.save_configuration(path), 'Konfiguration wird vom Gerät gelesen …',
                             lambda result: set_text(self.status, 'Konfiguration gespeichert: %s', path))

        def load_configuration(self):
            path = filedialog.askopenfilename(
                parent=self.root, title=tr('Gerätekonfiguration laden'),
                filetypes=[(tr('Oszilloskop-Konfiguration'), '*.oszsetup'), (tr('Alle Dateien'), '*')])
            if not path:
                return
            scope = self.scope

            def loaded(result):
                self.original.clear()
                for variable in self.variables.values():
                    variable.set('')
                set_text(self.image_status, 'Konfiguration geladen – Bild bitte aktualisieren')
                fields = self._sections()[self.section]

                def refreshed(values):
                    self.settings_received(values)
                    set_text(self.status, 'Konfiguration geladen: %s. %s Werte aktualisiert.', path, len(values[0]))

                self.run_job(lambda: scope.read_settings(fields), 'Konfiguration geladen; Werte werden aktualisiert …',
                             refreshed)

            self.run_job(lambda: scope.load_configuration(path), 'Konfiguration wird an das Gerät gesendet …', loaded)

        # ------------------------------------------------------------ measurements and console

        def measure(self):
            channel, scope = self.measure_channel.get(), self.scope

            def query():
                if hasattr(scope, 'measure'):  # computed from the samples (Hantek 6022BE)
                    return scope.measure(channel)
                results = []
                for label, mnemonic, unit in MEASUREMENTS:
                    value = float(scope.query_checked(':MEASure:%s? %s' % (mnemonic, channel)))
                    results.append((label, value if math.isfinite(value) and abs(value) < 1e37 else None, unit))
                return results

            def received(results):
                self.measured = (channel, results)
                self._show_measurements()
                set_text(self.status, 'Messwerte aktualisiert.')

            self.run_job(query, 'Messwerte werden abgefragt …', received)

        def _show_measurements(self):
            if self.measured is None:
                return
            channel, results = self.measured
            width = max(len(tr(label)) for label, _, _ in results) + 2
            lines = [channel, '']
            for label, value, unit in results:
                text = '%.6g %s' % (value, unit) if value is not None else tr('nicht verfügbar')
                lines.append(tr(label).ljust(width) + text)
            self.measure_results.set('\n'.join(lines))

        def send_console(self, preset=None):
            command = preset or self.console_command.get()
            binary = self.console_binary.get() and preset is None
            destination = None
            if binary:
                destination = ask_save_path(parent=self.root, defaultextension='.bin',
                                            filetypes=[(tr('Binärdatei'), '*.bin')])
                if not destination:
                    return
            scope = self.scope

            def received(result):
                if isinstance(result, bytes):
                    Path(destination).write_bytes(result)
                    result = tr('%s Bytes gespeichert: %s') % (len(result), destination)
                self.console_log.configure(state=tk.NORMAL)
                self.console_log.insert(tk.END, '> %s\n%s\n\n' % (command, result))
                self.console_log.see(tk.END)
                self.console_log.configure(state=tk.DISABLED)
                set_text(self.status, 'SCPI-Aufruf abgeschlossen. Geänderte Einstellungen bei Bedarf neu lesen.')

            self.run_job(lambda: scope.console(command, binary), 'SCPI-Aufruf …', received)

        # ------------------------------------------------------------ window

        def theme_changed(self):
            self.draw_screen()  # the other widgets are recoloured by set_dark_mode

        def language_changed(self):
            for index, text in enumerate(self.tabs):
                self.notebook.tab(index, text=tr(text))
            for field in self.scope.profile.settings.values():
                if field.choices:
                    variable = self.variables[field.command]
                    variable.set(shown_value(field, choice_key(field, variable.get())))
            self.show_section()
            self._show_measurements()
            self.draw_screen()

        def window_settings(self):
            settings = dict(geometry=window_geometry(self.root), address=self.address.get(),
                            backend=self.backend.get(), timeout=self.timeout.get(), directory=self.directory.get(),
                            interval=self.interval.get(), demo_model=self.demo_model.get(), section=self.section,
                            trigger=dict(self.trigger_setting))
            if self.firmware:
                settings['hantek_firmware'] = self.firmware
            try:
                settings['sash'] = int(self.paned.sashpos(0))
            except (tk.TclError, ValueError):
                pass
            return settings

        def close(self):
            self.closing = True
            if self.trigger_dialog is not None and self.trigger_dialog.window.winfo_exists():
                self.trigger_dialog.close()
            self.live.set(False)
            for job in (self.poll_job, self.live_job, self.resize_job, self.stream_job):
                if job is not None:
                    try:
                        self.root.after_cancel(job)
                    except tk.TclError:
                        pass
            # The worker runs one job at a time: the connection is closed after a running query.
            self.worker.submit(self.scope.disconnect)
            self.worker.shutdown(wait=False)
            self.root.destroy()


def main():
    load_language()
    root = tk.Tk()
    apply_appearance(root)
    app = OscilloscopeApp(root)
    root.protocol('WM_DELETE_WINDOW', app.close)
    root.mainloop()


if __name__ == '__main__':
    main()
