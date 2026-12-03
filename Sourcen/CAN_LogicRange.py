"""Dialog "Bereich wählen" des Logic Analyzers (nur Standardbibliothek, Python 3.6).

Eine Aufzeichnung von Logic 2 (`.sal`) oder ein Export ist oft länger, als bei voller Abtastrate in den Speicher
passt. Vor dem Laden zeigt der Dialog die ganze Aufzeichnung als Überblick (je Kanal die Flankendichte, analog die
Schwankung, aus `activity` in CAN_Saleae.py) mit einem verschiebbaren Fenster; Start und Länge (höchstens
`info['longest']`) lassen sich auch eintippen. Ergebnis: (Beginn, Ende) in der Zeit der Kanäle oder None.
"""
import math
import time

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:  # without Tk the Logic Analyzer has no window either
    tk = ttk = None

from CAN_Common import C, Theme, apply_appearance, attach_dialog
from CAN_Language import language, tr

BINS = 600            # columns of the overview
ROW_HEIGHT = 20
LABEL_WIDTH = 110
AXIS_HEIGHT = 22
MAX_ROWS = 16


def seconds_text(value):
    text = ('%.6f' % value).rstrip('0').rstrip('.')
    return text.replace('.', ',') if language() == 'de' else text


def parse_seconds(text):
    return float(text.strip().replace(',', '.').rstrip('s').strip())


def nice_step(span, count):
    """Step 1, 2 or 5 × 10^n for about `count` intervals."""
    raw = max(span, 1e-9) / max(count, 1)
    power = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 5, 10):
        if raw <= factor * power:
            return factor * power
    return 10 * power


class RangeDialog(object):
    """Modal; `result` is (begin, end) after "Laden", else None."""

    def __init__(self, parent, info, rows, name=''):
        self.info = info
        self.rows = rows[:MAX_ROWS]
        self.result = None
        self.longest = info['longest']
        total = info['end'] - info['begin']
        window = self.window = tk.Toplevel(parent)
        apply_appearance(window)
        window.title(tr('Bereich wählen'))
        window.resizable(False, False)
        attach_dialog(window, parent)
        theme = Theme(window)
        body = tk.Frame(window, background=C.APP_BG)
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        text = tr('Die Aufzeichnung dauert %s s. Bei %s MHz passen höchstens %s s in den Speicher. Bitte den '
                  'Bereich wählen, der geladen wird.') % (seconds_text(round(total, 3)),
                                                          seconds_text(info['rate'] / 1e6),
                                                          seconds_text(round(self.longest, 3)))
        ttk.Label(body, text=text, wraplength=LABEL_WIDTH + 700, justify=tk.LEFT).pack(anchor=tk.W, pady=(0, 10))
        card, _bar = theme.pane(body, name or tr('Überblick'))
        card.pack(fill=tk.X)
        height = AXIS_HEIGHT + ROW_HEIGHT * max(len(self.rows), 1) + 6
        self.canvas = tk.Canvas(card, width=LABEL_WIDTH + 700, height=height, background=C.SURFACE,
                                highlightthickness=0, cursor='sb_h_double_arrow')
        self.canvas.pack(padx=8, pady=8)
        self.canvas.bind('<Button-1>', self.on_drag)
        self.canvas.bind('<B1-Motion>', self.on_drag)

        fields = ttk.Frame(body)
        fields.pack(fill=tk.X, pady=(10, 0))
        first = info.get('first')
        default = info['begin'] if first is None else max(info['begin'], first - 0.001)
        self.start = tk.StringVar(value=seconds_text(round(default - info['begin'], 6)))
        self.duration = tk.StringVar(value=seconds_text(round(min(self.longest, total), 6)))
        ttk.Label(fields, text=tr('Start (s):')).grid(row=0, column=0, sticky=tk.W)
        start_entry = ttk.Entry(fields, textvariable=self.start, width=14)
        start_entry.grid(row=0, column=1, sticky=tk.W, padx=(6, 18))
        ttk.Label(fields, text=tr('Länge (s):')).grid(row=0, column=2, sticky=tk.W)
        duration_entry = ttk.Entry(fields, textvariable=self.duration, width=14)
        duration_entry.grid(row=0, column=3, sticky=tk.W, padx=(6, 18))
        ttk.Button(fields, text=tr('Erste Flanke'), command=self.to_first).grid(row=0, column=4, padx=(0, 6))
        ttk.Button(fields, text=tr('Anfang'), command=self.to_begin).grid(row=0, column=5)
        self.summary = ttk.Label(fields, text='', foreground=C.MUTED)
        self.summary.grid(row=1, column=0, columnspan=6, sticky=tk.W, pady=(6, 0))
        for entry in (start_entry, duration_entry):
            entry.bind('<FocusOut>', lambda event: self.draw())
            entry.bind('<KeyRelease>', lambda event: self.draw())

        buttons = ttk.Frame(body)
        buttons.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(buttons, text=tr('Bereich laden'), style='Accent.TButton', command=self.apply).pack(side=tk.RIGHT)
        ttk.Button(buttons, text=tr('Abbrechen'), command=self.close).pack(side=tk.RIGHT, padx=(0, 6))
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.bind('<Escape>', lambda event: self.close())
        window.bind('<Return>', lambda event: self.apply())
        self.draw()
        window.grab_set()
        start_entry.focus_set()

    # ------------------------------------------------------------------ values

    def _values(self):
        """(start, duration) relative to the beginning, clamped; None if a field is not a number."""
        try:
            start = parse_seconds(self.start.get())
            duration = parse_seconds(self.duration.get())
        except ValueError:
            return None
        total = self.info['end'] - self.info['begin']
        duration = min(max(duration, 1e-6), self.longest, total)
        start = min(max(start, 0.0), max(total - duration, 0.0))
        return start, duration

    def _set(self, start, duration=None):
        values = self._values()
        if duration is None:
            duration = values[1] if values else self.longest
        total = self.info['end'] - self.info['begin']
        duration = min(duration, self.longest, total)
        start = min(max(start, 0.0), max(total - duration, 0.0))
        self.start.set(seconds_text(round(start, 6)))
        self.duration.set(seconds_text(round(duration, 6)))
        self.draw()

    def to_first(self):
        first = self.info.get('first')
        self._set(0.0 if first is None else first - self.info['begin'] - 0.001)

    def to_begin(self):
        self._set(0.0)

    # ------------------------------------------------------------------ overview

    def _x(self, seconds):
        total = max(self.info['end'] - self.info['begin'], 1e-12)
        width = int(self.canvas['width']) - LABEL_WIDTH - 8
        return LABEL_WIDTH + seconds / total * width

    def on_drag(self, event):
        """Click or drag: the window is centred on the pointer."""
        values = self._values()
        duration = values[1] if values else self.longest
        total = max(self.info['end'] - self.info['begin'], 1e-12)
        width = int(self.canvas['width']) - LABEL_WIDTH - 8
        seconds = (event.x - LABEL_WIDTH) / float(width) * total
        self._set(seconds - duration / 2.0, duration)

    def draw(self):
        canvas = self.canvas
        canvas.delete('all')
        values = self._values()
        rows = self.rows
        bottom = AXIS_HEIGHT + ROW_HEIGHT * max(len(rows), 1)
        right = int(canvas['width']) - 8
        if values:
            x0, x1 = self._x(values[0]), self._x(values[0] + values[1])
            canvas.create_rectangle(x0, AXIS_HEIGHT, max(x1, x0 + 2), bottom, fill=C.ACCENT_SOFT, outline='')
        # time axis
        total = self.info['end'] - self.info['begin']
        step = nice_step(total, 8)
        value = 0.0
        while value <= total + 1e-9:
            x = self._x(value)
            canvas.create_line(x, AXIS_HEIGHT - 4, x, bottom, fill=C.GRID)
            canvas.create_text(x, AXIS_HEIGHT - 6, anchor=tk.S, text=seconds_text(round(value, 6)) + ' s',
                               fill=C.MUTED, font=('TkDefaultFont', 9))
            value += step
        # channels
        colors = C.SERIES_COLORS
        width = right - LABEL_WIDTH
        for index, (name, label, shares) in enumerate(rows):
            top = AXIS_HEIGHT + index * ROW_HEIGHT
            canvas.create_text(4, top + ROW_HEIGHT / 2, anchor=tk.W, text=('%s %s' % (name, label)).strip(),
                               fill=C.INK, font=('TkDefaultFont', 10))
            canvas.create_line(LABEL_WIDTH, top + ROW_HEIGHT - 1, right, top + ROW_HEIGHT - 1, fill=C.GRID)
            color = colors[index % len(colors)]
            count = len(shares)
            for column, share in enumerate(shares):
                if share <= 0:
                    continue
                x = LABEL_WIDTH + column * width / float(count)
                height = max(2.0, share * (ROW_HEIGHT - 4))
                canvas.create_rectangle(x, top + ROW_HEIGHT - 2 - height, x + max(width / float(count), 1.0),
                                        top + ROW_HEIGHT - 2, fill=color, outline='')
        if values:
            canvas.create_rectangle(x0, AXIS_HEIGHT, max(x1, x0 + 2), bottom, outline=C.ACCENT, width=2)
            self._summary(values)

    def _summary(self, values):
        start, duration = values
        text = tr('Geladen wird %s s bis %s s.') % (seconds_text(round(start, 6)),
                                                    seconds_text(round(start + duration, 6)))
        if self.info.get('start') is not None:
            moment = self.info['start'] + self.info['begin'] + start
            text += '  ' + tr('Uhrzeit: %s') % (time.strftime('%H:%M:%S', time.localtime(moment)) +
                                                seconds_text(round(moment % 1, 3))[1:])
        self.summary.configure(text=text)

    # ------------------------------------------------------------------ buttons

    def apply(self):
        values = self._values()
        if values is None:
            return
        begin = self.info['begin'] + values[0]
        self.result = (begin, begin + values[1])
        self.close()

    def close(self):
        try:
            self.window.grab_release()
        except tk.TclError:
            pass
        self.window.destroy()


def choose_range(parent, info, rows, name=''):
    """Shows the dialog and waits; returns (begin, end) or None."""
    dialog = RangeDialog(parent, info, rows, name)
    parent.wait_window(dialog.window)
    return dialog.result
