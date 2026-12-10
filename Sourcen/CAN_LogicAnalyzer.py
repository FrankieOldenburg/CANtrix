"""Logic Analyzer: digitale und analoge Signale aufzeichnen und anzeigen (sigrok-pico, Saleae Logic oder USBtingo).

Das Fenster zeigt wie PulseView je Kanal eine Zeile. Mit dem sigrok-pico (`CAN_SigrokPico.py`, bis zu 21 digitale und
3 analoge Kanäle) oder einem Saleae Logic über Logic 2 (`CAN_Saleae.py`, 16 Kanäle, je digital und analog) ist es ein
allgemeiner Logic Analyzer ohne CAN-Bezug; Exporte von Logic 2 (Binär, CSV) lassen sich öffnen. Beim USBtingo, der die CAN-RX-Leitung
aufzeichnet (`recording_start`/`recording_stop` des python-can-Plugins `python-can-usbtingo`), wird der Pegel als CAN
dekodiert: darunter die einzelnen Bits (Stuff-Bits blau) und die CAN-Felder (ID, Steuerbits, Datenbytes, CRC, EOF …).
Aufzeichnungen sind Sigrok-Dateien (`.sr`). Lesen und Dekodieren brauchen nur die Standardbibliothek (Python 3.6).
"""
import bisect
import contextlib
import math
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from array import array

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter import font as tkfont
except ImportError:  # pragma: no cover
    tk = None

from CAN_Common import ask_save_path, C, Theme, apply_appearance, attach_dialog, draw_cursor_icon, draw_fit_icon, draw_open_icon, draw_save_icon, icon_hue, \
    icon_line, initial_geometry, window_geometry
from CAN_LogicExport import export as export_environment, is_valid_name, parse_start, start_text, variable_name
from CAN_Language import language, set_text, tr
from CAN_LogicRange import BINS as RANGE_BINS, choose_range
from CAN_LogicTrigger import Trigger, TriggerDialog
from CAN_SigrokPico import ANALOG, DIGITAL, PicoRecording, analog_limit, list_ports, write_sigrok, \
    test_device as test_pico
from CAN_Saleae import ANALOG as SALEAE_ANALOG, AUTO_RATE as SALEAE_AUTO_RATE, DIGITAL as SALEAE_DIGITAL, \
    DIGITAL_RATES as SALEAE_RATES, THRESHOLDS, SaleaeRecording, activity, finish, is_export, load_channels, \
    range_info, test_device as test_saleae

BITRATES = [10000, 20000, 50000, 100000, 125000, 250000, 500000, 800000, 1000000]
DATA_BITRATES = [1000000, 2000000, 4000000, 5000000, 8000000]
SAMPLE_RATES = [1000000, 2000000, 5000000, 10000000, 20000000, 40000000]  # of the USBtingo: 120 MHz / 3 … 255
PICO_RATES = [10000, 50000, 100000, 160000, 240000, 400000, 500000] + SAMPLE_RATES + [60000000, 120000000]
SAMPLE_POINT = 0.75
DLC_LENGTHS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
MIN_SAMPLES_PER_BIT = 4
DEVICES = ('USBtingo', 'sigrok-pico', 'Saleae Logic')  # recording hardware
GENERAL = ('sigrok-pico', 'Saleae Logic')  # general logic analyzers: channel selection and labels, no CAN decoding
CHANNEL_GROUPS = {'sigrok-pico': (ANALOG, DIGITAL), 'Saleae Logic': (SALEAE_ANALOG, SALEAE_DIGITAL)}
SETTING_KEYS = {'sigrok-pico': ('channels', 'labels'), 'Saleae Logic': ('saleae_channels', 'saleae_labels')}
PICO_AUTO_RATE = 5000000  # "Auto" of the sigrok-pico without analog channels

_CWD_LOCK = threading.Lock()


# ---------------------------------------------------------------- Sigrok files

def read_sigrok(path):
    """Reads a Sigrok session file (`.sr`, a zip): returns {'rate': Hz, 'digital': [(name, levels as bytes with 0/1
    per sample)], 'analog': [(name, array 'f' of volts)]}."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if 'metadata' not in names:
            raise ValueError(tr('Keine Sigrok-Datei (Eintrag "metadata" fehlt).'))
        meta = archive.read('metadata').decode('utf-8', 'replace')
        match = re.search(r'^samplerate=\s*([\d.]+)\s*([kMG]?)Hz', meta, re.M | re.I)
        if not match:
            raise ValueError(tr('Die Sigrok-Datei enthält keine Abtastrate.'))
        rate = float(match.group(1)) * {'': 1, 'k': 1e3, 'm': 1e6, 'g': 1e9}[match.group(2).lower()]
        unit = int((re.search(r'^unitsize=\s*(\d+)', meta, re.M) or [0, 1])[1]) or 1
        capture = (re.search(r'^capturefile=\s*(\S+)', meta, re.M) or [0, 'logic-1'])[1]

        def chunks(prefix):
            found = [(re.fullmatch(re.escape(prefix) + r'-(\d+)', name), name) for name in names]
            found = sorted((int(match.group(1)), name) for match, name in found if match)
            return b''.join(archive.read(name) for _, name in found)

        probes = [(int(number) - 1, name) for number, name in re.findall(r'^probe(\d+)=\s*(.*?)\s*$', meta, re.M)]
        data = chunks(capture)
        if data and not probes:
            probes = [(0, 'CAN')]
        digital = []
        for bit, name in sorted(probes):
            if data and bit // 8 < unit:
                table = bytes((value >> (bit % 8)) & 1 for value in range(256))
                digital.append((name, data[bit // 8::unit].translate(table)))
        analog = []
        for number, name in sorted((int(a), b) for a, b in re.findall(r'^analog(\d+)=\s*(.*?)\s*$', meta, re.M)):
            raw = chunks('analog-1-%d' % number)
            values = array('f')
            values.frombytes(raw[:len(raw) // 4 * 4])
            if sys.byteorder != 'little':
                values.byteswap()
            if values:
                analog.append((name, values))
        if not digital and not analog:
            raise ValueError(tr('Die Sigrok-Datei enthält keine Messdaten.'))
    return {'rate': int(round(rate)), 'digital': digital, 'analog': analog}


def split_name(name):
    """A channel name written with a label ('D2 SCL') gives ('D2', 'SCL'), any other name (name, '')."""
    match = re.match(r'^(D\d+|A\d+) +(\S.*)$', name)
    return (match.group(1), match.group(2)) if match else (name, '')


def find_edges(levels):
    """Indices of the samples at which the level changes (array of unsigned)."""
    edges = array('I')
    if not levels:
        return edges
    level, pos, find = levels[0], 0, levels.find
    while True:
        pos = find(1 - level, pos)
        if pos < 0:
            return edges
        edges.append(pos)
        level = 1 - level


# ---------------------------------------------------------------- CAN decoder

class EndOfData(Exception):
    pass


class FrameError(Exception):
    pass


class Decoder(object):
    """Decodes classical CAN and CAN FD (bit rate switch) from the sampled levels of the CAN RX line.

    Result: starts/ends (sample index of each bit), flags (bit 0 value, bit 1 stuff bit, bit 2 data phase),
    fields (start, end, label, detail, kind) and frames (start, end, text)."""

    def __init__(self, levels, rate, nominal, data_rate=None, sample_point=SAMPLE_POINT, cancel=None,
                 progress=None):
        self.d = levels
        self.n = len(levels)
        self.tb = rate / float(nominal)
        self.tbd = rate / float(data_rate or nominal)
        self.sp = sample_point
        self.cancel = cancel
        self.progress = progress
        self.starts, self.ends, self.flags = array('I'), array('I'), bytearray()
        self.fields, self.frames = [], []
        self._fields = []  # (first bit, last bit, label, detail, kind) while decoding
        self.start, self.prev, self.prev_pt, self.fast, self.last = 0.0, 1, -1, False, 1
        self.bit_start = 0.0
        self.run_val, self.run_len = 1, 0

    # --- bits
    def raw(self):
        """Next bit (stuff bits included), synchronised to the edge before it."""
        tb = self.tbd if self.fast else self.tb
        d, s = self.d, self.start
        pt = int(s + tb * self.sp)
        if pt >= self.n:
            raise EndOfData()
        v = d[pt]
        if v != self.prev:
            j = d.find(v, self.prev_pt + 1, pt + 1)
            if j >= 0:
                s = float(j)
                pt = int(s + tb * self.sp)
                if pt >= self.n:
                    raise EndOfData()
                v = d[pt]
        self.prev, self.prev_pt, self.last = v, pt, v
        self.bit_start = s
        self.start = s + tb
        self.starts.append(int(s))
        self.ends.append(int(s + tb))
        self.flags.append(v | (4 if self.fast else 0))
        return v

    def bit(self):
        """Next data bit with dynamic destuffing; returns (value, index)."""
        while True:
            v = self.raw()
            index = len(self.flags) - 1
            if self.run_len == 5:  # a stuff bit
                self.flags[index] |= 2
                if v == self.run_val:
                    raise FrameError(tr('Stuff-Fehler'))
                self.run_val, self.run_len = v, 1
                continue
            if v == self.run_val:
                self.run_len += 1
            else:
                self.run_val, self.run_len = v, 1
            return v, index

    def trailing_stuff(self):
        """A stuff bit after the last bit of a stuffed region (when the last five bits were equal)."""
        if self.run_len == 5:
            v = self.raw()
            self.flags[-1] |= 2
            if v == self.run_val:
                raise FrameError(tr('Stuff-Fehler'))

    def fixed_stuff(self):
        before = self.last
        v = self.raw()
        self.flags[-1] |= 2
        if v == before:
            raise FrameError(tr('Stuff-Fehler (festes Stuff-Bit)'))

    def take(self, count):
        value, first, index = 0, None, -1
        for _ in range(count):
            v, index = self.bit()
            if first is None:
                first = index
            value = (value << 1) | v
        return value, first, index

    def field(self, first, last, label, detail, kind):
        self._fields.append((first, last, label, detail, kind))

    # --- frame
    def frame(self, sof):
        """Decodes the frame whose start bit begins at sample sof; returns the sample after its end."""
        self.start, self.prev, self.prev_pt, self.fast, self.last = float(sof), 1, sof - 1, False, 1
        first_bit = len(self.flags)
        self.raw()
        self.run_val, self.run_len = 0, 1
        self.field(first_bit, first_bit, 'SOF', tr('Start of Frame'), 'ctrl')
        ident, a, b = self.take(11)
        self.field(a, b, 'ID: %d (0x%X)' % (ident, ident), tr('Identifier: %d (0x%X)') % (ident, ident), 'id')
        x1, i1, _ = self.take(1)  # RTR (classic) or SRR (extended); in CAN FD RRS
        ide, i2, _ = self.take(1)
        brs = low = 0
        if not ide:  # base format
            fd, i3, _ = self.take(1)  # FDF, in classical CAN the reserved bit r0
            self.field(i1, i1, 'RRS' if fd else 'RTR', ('RRS: %d' if fd else 'RTR: %d') % x1, 'flag')
            self.field(i2, i2, 'IDE', tr('IDE: 0 (Standard-ID)'), 'flag')
            self.field(i3, i3, 'FDF' if fd else 'r0', 'FDF: 1 (CAN FD)' if fd else 'r0: 0', 'flag')
            rtr = x1
            identifier = ident
        else:  # extended format
            self.field(i1, i1, 'SRR', 'SRR: %d' % x1, 'flag')
            self.field(i2, i2, 'IDE', tr('IDE: 1 (Extended-ID)'), 'flag')
            low, a, b = self.take(18)
            identifier = (ident << 18) | low
            self.field(a, b, 'Full ID: %d (0x%X)' % (identifier, identifier),
                       tr('Full ID (29 Bit): %d (0x%X)') % (identifier, identifier), 'fullid')
            rtr, i3, _ = self.take(1)  # RTR, in CAN FD r1
            fd, i4, _ = self.take(1)  # FDF, in classical CAN r1
            self.field(i3, i3, 'r1' if fd else 'RTR', ('r1: %d' if fd else 'RTR: %d') % rtr, 'flag')
            self.field(i4, i4, 'FDF' if fd else 'r1', 'FDF: 1 (CAN FD)' if fd else 'r1: 0', 'flag')
            if not fd:
                v, a, b = self.take(1)
                self.field(a, b, 'r0', 'r0: %d' % v, 'flag')
        if fd:
            v, a, b = self.take(1)
            self.field(a, b, 'r0', 'r0: %d' % v, 'flag')
            brs, a, b = self.take(1)
            self.field(a, b, 'BRS', tr('BRS: 1 (Datenphase schneller)') if brs else 'BRS: 0', 'flag')
            if brs:  # the data phase begins at the sample point of the BRS bit
                self.fast = True
                self.start = self.bit_start + self.tb * self.sp + self.tbd * (1 - self.sp)
                self.ends[-1] = int(self.start)
            esi, a, b = self.take(1)
            self.field(a, b, 'ESI', 'ESI: %d' % esi, 'flag')
        dlc, a, b = self.take(4)
        length = DLC_LENGTHS[dlc] if fd else min(dlc, 8)
        if not fd and rtr:
            length = 0
        self.field(a, b, 'DLC: %d' % dlc, tr('DLC: %d (%d Datenbytes)') % (dlc, length), 'dlc')
        data = []
        for number in range(length):
            value, a, b = self.take(8)
            data.append(value)
            self.field(a, b, 'DB', tr('Datenbyte %d: 0x%02X') % (number, value), 'data')
        if fd:  # stuff count and CRC with fixed stuff bits (one before every group of four bits)
            self.trailing_stuff()
            crc_bits = 17 if length <= 16 else 21
            values, indices = [], []
            for position in range(4 + crc_bits):
                if position % 4 == 0:
                    self.fixed_stuff()
                values.append(self.raw())
                indices.append(len(self.flags) - 1)
            count = (values[0] << 2) | (values[1] << 1) | values[2]
            count ^= (count >> 1) ^ (count >> 2)  # Gray code
            self.field(indices[0], indices[3], 'SC: %d' % count,
                       tr('Stuff-Zähler: %d (Parität %d)') % (count, values[3]), 'stuffcount')
            crc = 0
            for v in values[4:]:
                crc = (crc << 1) | v
            self.field(indices[4], indices[-1], 'CRC-%d' % crc_bits, tr('CRC-%d: 0x%X') % (crc_bits, crc), 'crc')
        else:
            crc, a, b = self.take(15)
            self.field(a, b, 'CRC-15', tr('CRC-15: 0x%X') % crc, 'crc')
            self.trailing_stuff()
        v = self.raw()
        index = len(self.flags) - 1
        self.field(index, index, 'CRC-D', tr('CRC-Delimiter'), 'ctrl')
        if v != 1:
            raise FrameError(tr('Form-Fehler: CRC-Delimiter'))
        if self.fast:  # back to the nominal bit rate
            self.fast = False
            self.start = self.bit_start + self.tbd * self.sp + self.tb * (1 - self.sp)
            self.ends[-1] = int(self.start)
        v = self.raw()
        index = len(self.flags) - 1
        self.field(index, index, 'ACK', tr('ACK-Slot: dominant (bestätigt)') if v == 0
                   else tr('ACK-Slot: rezessiv (nicht bestätigt)'), 'ctrl')
        v = self.raw()
        index = len(self.flags) - 1
        self.field(index, index, 'ACK-D', tr('ACK-Delimiter'), 'ctrl')
        if v != 1:
            raise FrameError(tr('Form-Fehler: ACK-Delimiter'))
        first = len(self.flags)
        for _ in range(7):
            if self.raw() != 1:
                raise FrameError(tr('Form-Fehler: EOF'))
        self.field(first, len(self.flags) - 1, 'EOF', tr('End of Frame'), 'eof')
        text = '0x%X%s%s: %s' % (identifier, ' FD' if fd else '', ' BRS' if brs else '',
                                 ' '.join('%02X' % v for v in data))
        self.frames.append((int(self.starts[first_bit]), int(self.ends[-1]), text))
        return int(self.start)

    def flush_fields(self):
        for first, last, label, detail, kind in self._fields:
            first = max(0, min(first, len(self.starts) - 1))
            last = max(first, min(last, len(self.starts) - 1))
            self.fields.append((int(self.starts[first]), int(self.ends[last]), label, detail, kind))
        self._fields = []

    # --- search
    def resync(self, pos):
        """Position after a stretch of at least 7 recessive bit times (idle bus) at or after pos."""
        d, need = self.d, int(7 * self.tb)
        while pos < self.n:
            zero = d.find(0, pos)
            if zero < 0:
                return self.n
            one = d.find(1, zero)
            if one < 0:
                return self.n
            nxt = d.find(0, one)
            if (self.n if nxt < 0 else nxt) - one >= need:
                return one + need
            pos = one
        return self.n

    def run(self):
        d, pos = self.d, 0
        if self.n < 2:
            return
        if d[0] == 0:
            pos = self.resync(0)
        count = 0
        while pos < self.n:
            if self.cancel is not None and self.cancel():
                return
            sof = d.find(0, pos)
            if sof < 0:
                break
            try:
                pos = self.frame(sof)
            except EndOfData:
                break
            except FrameError as error:
                index = len(self.flags) - 1
                self.field(index, index, tr('Fehler'), str(error), 'error')
                pos = self.resync(int(self.start))
            self.flush_fields_safe()
            count += 1
            if self.progress is not None and count % 50 == 0:
                self.progress(pos / float(self.n))
        self.flush_fields_safe()

    def flush_fields_safe(self):
        if self._fields:
            self.flush_fields()


def decode(levels, rate, nominal, data_rate=None, cancel=None, progress=None):
    """Decodes the levels; returns a dict (starts, ends, flags, fields, frames, field_starts) or raises ValueError."""
    if rate / float(nominal) < MIN_SAMPLES_PER_BIT or (data_rate and rate / float(data_rate) < MIN_SAMPLES_PER_BIT):
        raise ValueError(tr('Die Abtastrate (%s MHz) ist für diese Bitrate zu niedrig (mindestens %d Abtastwerte '
                            'je Bit).') % ('%g' % (rate / 1e6), MIN_SAMPLES_PER_BIT))
    decoder = Decoder(levels, rate, nominal, data_rate, cancel=cancel, progress=progress)
    decoder.run()
    return {'starts': decoder.starts, 'ends': decoder.ends, 'flags': decoder.flags, 'fields': decoder.fields,
            'frames': decoder.frames, 'field_starts': [field[0] for field in decoder.fields]}


# ---------------------------------------------------------------- time axis

def nice_step(minimum):
    """Smallest 1, 2 or 5 times a power of ten that is at least minimum."""
    if minimum <= 0:
        return 1.0
    exponent = math.floor(math.log10(minimum))
    for factor in (1, 2, 5, 10):
        step = factor * 10 ** exponent
        if step >= minimum * 0.999:
            return step


def time_unit(step):
    """(factor, name) of the unit in which ticks of this step are shown."""
    if step < 1e-6:
        return 1e-9, 'ns'
    if step < 1e-3:
        return 1e-6, 'µs'
    if step < 1:
        return 1e-3, 'ms'
    return 1.0, 's'


def number_text(value, decimals):
    text = '%.*f' % (decimals, value)
    return text.replace('.', ',') if language() == 'de' else text


def time_text(seconds):
    """Time with a sensible unit, e.g. '340,50 µs'."""
    factor, unit = time_unit(abs(seconds) or 1e-3)
    return '%s %s' % (number_text(seconds / factor, 2), unit)


def exact_time_text(seconds, rate):
    """Time with as many decimals as one sample at this rate needs, e.g. '1,234560 ms'."""
    factor, unit = time_unit(abs(seconds) or 1.0 / rate)
    decimals = min(9, max(0, int(math.ceil(-math.log10(1.0 / rate / factor) - 1e-9))))
    return '%s %s' % (number_text(seconds / factor, decimals), unit)


def frequency_text(hertz):
    """Frequency with a sensible unit, e.g. '6,667 kHz'."""
    for factor, unit in ((1e9, 'GHz'), (1e6, 'MHz'), (1e3, 'kHz')):
        if hertz >= factor:
            return '%s %s' % (number_text(hertz / factor, 3), unit)
    return '%s Hz' % number_text(hertz, 3)


# ---------------------------------------------------------------- icons

def draw_record_icon(canvas, color):
    """Red dot: start recording."""
    canvas.create_oval(9, 9, 21, 21, fill=C.DANGER, outline=C.DANGER, tags=('icon',))


def draw_stop_square_icon(canvas, color):
    canvas.create_rectangle(9, 9, 21, 21, fill=C.DANGER, outline=C.DANGER, width=1.5, tags=('icon',))


def draw_zoom_icon(plus):
    def draw(canvas, color):
        blue = icon_hue(5)
        canvas.create_oval(8, 8, 19, 19, outline=blue, width=1.5, tags=('icon',))
        canvas.create_line(18, 18, 23, 23, **icon_line(blue, 2))
        canvas.create_line(11, 13.5, 16, 13.5, **icon_line(blue))
        if plus:
            canvas.create_line(13.5, 11, 13.5, 16, **icon_line(blue))
    return draw


def draw_export_icon(canvas, color):
    """Square wave with an arrow into a table: channels to environment variables of the trace."""
    green = icon_hue(2)
    canvas.create_line(6, 20, 9, 20, 9, 12, 13, 12, 13, 20, 16, 20, **icon_line(green, 1.5))
    blue = icon_hue(5)
    canvas.create_rectangle(18, 8, 25, 23, outline=blue, width=1.5, tags=('icon',))
    canvas.create_line(18, 13, 25, 13, **icon_line(blue))
    canvas.create_line(18, 18, 25, 18, **icon_line(blue))
    canvas.create_line(11, 7, 17, 7, **icon_line(blue, 1.5))
    canvas.create_line(14, 4, 17, 7, 14, 10, **icon_line(blue, 1.5))


def draw_trigger_icon(canvas, color):
    """Rising edge with a flash: trigger on a CAN signal or an environment variable."""
    canvas.create_line(5, 21, 11, 21, 11, 9, 17, 9, **icon_line(icon_hue(2), 1.5))
    orange = icon_hue(3)
    canvas.create_polygon(22, 5, 17, 15, 21, 15, 19, 25, 25, 13, 21, 13, 24, 5, fill=orange, outline=orange,
                          tags=('icon',))




# ---------------------------------------------------------------- window

LABEL_WIDTH = 140  # left column with the channel names, wider for long labels
LABEL_WIDTH_MAX = 320
RULER_HEIGHT = 30
WAVE_HEIGHT = 64
ROW_HEIGHT = 34
CHANNEL_HEIGHT = 32  # digital channel when there are several
ANALOG_HEIGHT = 60
KIND_COLORS = {'id': 6, 'fullid': 4, 'data': 2, 'crc': 1, 'eof': 3, 'flag': 5, 'dlc': 7, 'ctrl': 7,
               'stuffcount': 5}
DARK_TEXT = '#111827'
CURSOR_GRAB = 5  # pixels around a cursor line in which it can be dragged
CURSOR_SNAP = 6  # pixels within which a dragged cursor jumps to an edge


@contextlib.contextmanager
def working_directory(path):
    """The plugin writes its temporary sample file into the current directory; this keeps it out of the project."""
    with _CWD_LOCK:
        old = os.getcwd()
        os.chdir(path)
        try:
            yield
        finally:
            os.chdir(old)


if tk is not None:

    class LogicApp(object):
        def __init__(self, root, settings=None, connection=None):
            """root: Tk, Toplevel or DockFrame. settings: window settings. connection: settings of the recorder
            (bit rates). get_bus (set by the analyzer) returns the open USBtingo of a running recording or None."""
            self.root = root
            self.settings = dict(settings or {})
            connection = connection or {}
            self.get_bus = None
            self.capture = None  # dict: path, rate, levels, edges, name
            self.decoded = None
            self.view_start, self.spp = 0.0, 1.0
            self.recording = None  # dict while recording: bus, owned, folder, path, started
            self.busy = False
            self.testing = False  # a connection test runs
            self.temp_folder = None
            self.queue = queue.Queue()
            self.job = 0
            self.poll_job = None
            self.decode_job = None
            self.timer_job = None
            self.hover = None
            self._fresh = True
            self.drag = None
            self.cursors = [None, None]  # sample positions of cursor A and B
            self.show_cursors = bool(self.settings.get('cursors', False))
            self.cursor_drag = None  # index of the cursor being dragged
            self.cursor_info = tk.StringVar()
            self.on_export = None  # (trace path, database path): set by the analyzer, adds both to the configuration
            self.config_name = lambda: ''  # name of the configuration (for the generated database)
            self.export_dialog = None
            # Trigger (CAN_LogicTrigger): setting of the dialog, compiled Trigger while armed (None = off)
            self.database = None
            trigger = self.settings.get('trigger')
            self.trigger_setting = dict(trigger) if isinstance(trigger, dict) else {}
            self.trigger = None
            self.on_trigger_changed = None  # callback(): armed or switched off (CANtrix: menu Messung > Trigger)
            self.trigger_dialog = None
            self.status = tk.StringVar()
            self.theme = Theme(root)
            saved = lambda key, default: self.settings.get(key, default)
            self.bitrate = tk.StringVar(value=str(saved('bitrate', connection.get('bitrate', 500000))))
            self.fd = tk.BooleanVar(value=bool(saved('fd', connection.get('fd', False))))
            self.data_bitrate = tk.StringVar(value=str(saved('data_bitrate', connection.get('data_bitrate', 2000000))))
            self.sample_rate = tk.StringVar(value=str(saved('sample_rate', 'Auto')))
            self.connection = dict(connection)
            device = saved('device', DEVICES[0])
            self.device = tk.StringVar(value=device if device in DEVICES else DEVICES[0])
            self.port = tk.StringVar(value=str(saved('port', 'Auto')))
            # channel selection and labels per general device (sigrok-pico, Saleae Logic)
            self.channel_sets, self.label_sets = {}, {}
            for kind, (analog, digital) in CHANNEL_GROUPS.items():
                channel_key, label_key = SETTING_KEYS[kind]
                channels = saved(channel_key, [saved('input', digital[0])] if kind == 'sigrok-pico' else [digital[0]])
                channels = channels if isinstance(channels, list) else []
                chosen = dict((name, tk.BooleanVar(value=name in channels)) for name in analog + digital)
                if not any(variable.get() for variable in chosen.values()):
                    chosen[digital[0]].set(True)
                labels = saved(label_key, {})
                labels = labels if isinstance(labels, dict) else {}
                self.channel_sets[kind] = chosen
                self.label_sets[kind] = dict((name, tk.StringVar(value=str(labels.get(name, ''))))
                                             for name in analog + digital)
            self.input = tk.StringVar(value=str(saved('input', DIGITAL[0])))  # channel decoded as CAN
            threshold = str(saved('threshold', THRESHOLDS[0]))
            self.threshold = tk.StringVar(value=threshold if threshold in THRESHOLDS else THRESHOLDS[0])
            self.label_width = LABEL_WIDTH
            self.label_job = None
            self.channel_text = tk.StringVar()
            self.channel_window = None
            self.top = 0  # vertical scroll position (pixels)
            self._build_layout()
            for labels in self.label_sets.values():
                for variable in labels.values():
                    variable.trace_add('write', self._label_changed)
            root.title('Logic Analyzer')
            root.minsize(760, 340)
            root.geometry(initial_geometry(root, self.settings, '1100x430'))
            set_text(self.status, 'Bereit')
            self._update_buttons()

        # ------------------------------------------------------------ layout

        def _build_layout(self):
            theme = self.theme
            theme.header(self.root, 'Logic Analyzer', tr('Signale aufzeichnen und anzeigen'))
            theme.footer(self.root, self.status)
            body = tk.Frame(self.root, background=C.APP_BG)
            body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            card, bar = theme.pane(body, tr('Aufzeichnung'))
            card.pack(fill=tk.BOTH, expand=True)
            buttons = (
                ('open', draw_open_icon, self.open_file, tr('Aufzeichnung öffnen… (Sigrok-Datei .sr)')),
                ('save', draw_save_icon, self.save_file, tr('Aufzeichnung speichern unter…')),
                ('export', draw_export_icon, self.export_channels,
                 tr('Kanäle als Umgebungsvariablen in den Trace exportieren…')),
                ('record', draw_record_icon, self.start_recording, tr('Aufzeichnung starten')),
                ('stop', draw_stop_square_icon, self.stop_recording, tr('Aufzeichnung beenden')),
                ('trigger', draw_trigger_icon, self.open_trigger,
                 tr('Trigger: Aufzeichnung starten, wenn ein CAN-Signal oder eine Umgebungsvariable eine Bedingung '
                    'erfüllt…')),
                ('zoom_in', draw_zoom_icon(True), lambda: self.zoom(0.5), tr('Hineinzoomen')),
                ('zoom_out', draw_zoom_icon(False), lambda: self.zoom(2.0), tr('Herauszoomen')),
                ('fit', draw_fit_icon, self.fit, tr('Alles anzeigen')),
                ('cursor', draw_cursor_icon, self.toggle_cursors,
                 tr('Cursor A und B ein/aus (ziehen zum Verschieben, Rechtsklick zum Setzen)')),
            )
            self.buttons = {}
            for key, draw, command, tip in buttons:
                active = (lambda: self.show_cursors) if key == 'cursor' else \
                    (lambda: self.trigger is not None) if key == 'trigger' else None
                button = theme.icon_button(bar, draw, command, tip, active=active)
                button.pack(side=tk.LEFT, padx=(8 if key in ('open', 'zoom_in', 'cursor') else 2, 2), pady=3)
                self.buttons[key] = button
            self.cursor_label = theme.bar_label(bar, self.cursor_info)
            self.cursor_label.pack_configure(padx=(10, 0))
            source = ttk.Frame(card, padding=(12, 8, 12, 0))
            source.pack(side=tk.TOP, fill=tk.X)
            ttk.Label(source, text=tr('Gerät:')).pack(side=tk.LEFT)
            self.device_box = ttk.Combobox(source, textvariable=self.device, values=DEVICES, state='readonly',
                                           width=12)
            self.device_box.pack(side=tk.LEFT, padx=(4, 12))
            self.device_box.bind('<<ComboboxSelected>>', lambda event: self._device_changed())
            self.test_button = ttk.Button(source, text=tr('Verbindung testen'), command=self.test_connection)
            self.test_button.pack(side=tk.RIGHT)
            self.pico_row = ttk.Frame(source)  # only for the general devices (sigrok-pico, Saleae Logic)
            self.port_row = ttk.Frame(self.pico_row)  # only for the sigrok-pico
            ttk.Label(self.port_row, text=tr('Anschluss:')).pack(side=tk.LEFT)
            self.port_box = ttk.Combobox(self.port_row, textvariable=self.port, width=24,
                                         postcommand=self._update_ports)
            self.port_box.pack(side=tk.LEFT, padx=(4, 12))
            self.threshold_row = ttk.Frame(self.pico_row)  # only for the Saleae Logic
            ttk.Label(self.threshold_row, text=tr('Schwelle (V):')).pack(side=tk.LEFT)
            self.threshold_box = ttk.Combobox(self.threshold_row, textvariable=self.threshold, values=THRESHOLDS,
                                              state='readonly', width=5)
            self.threshold_box.pack(side=tk.LEFT, padx=(4, 12))
            self.channel_button = ttk.Button(self.pico_row, text=tr('Kanäle…'), command=self.choose_channels)
            self.channel_button.pack(side=tk.LEFT)
            ttk.Label(self.pico_row, textvariable=self.channel_text).pack(side=tk.LEFT, padx=(6, 12))
            self.input_label = ttk.Label(source, text=tr('CAN-Kanal:'))
            self.input_box = ttk.Combobox(source, textvariable=self.input, state='readonly', width=6)
            self.input_box.bind('<<ComboboxSelected>>', lambda event: self._can_changed())
            settings = ttk.Frame(card, padding=(12, 8, 12, 4))
            settings.pack(side=tk.TOP, fill=tk.X)
            self.can_row = ttk.Frame(settings)  # decoding, only for the USBtingo
            self.can_row.pack(side=tk.LEFT)
            ttk.Label(self.can_row, text=tr('Bitrate:')).pack(side=tk.LEFT)
            bitrate = ttk.Combobox(self.can_row, textvariable=self.bitrate, values=BITRATES, width=9)
            bitrate.pack(side=tk.LEFT, padx=(4, 12))
            ttk.Checkbutton(self.can_row, text='CAN FD', variable=self.fd, command=self._settings_changed).pack(
                side=tk.LEFT, padx=(0, 4))
            ttk.Label(self.can_row, text=tr('Datenrate:')).pack(side=tk.LEFT, padx=(8, 0))
            data = self.data_box = ttk.Combobox(self.can_row, textvariable=self.data_bitrate, values=DATA_BITRATES,
                                                width=9)
            data.pack(side=tk.LEFT, padx=(4, 12))
            self.rate_label = ttk.Label(settings, text=tr('Abtastrate (Aufzeichnung):'))
            self.rate_label.pack(side=tk.LEFT)
            rate = self.rate_box = ttk.Combobox(settings, textvariable=self.sample_rate, width=10)
            rate.pack(side=tk.LEFT, padx=(4, 0))
            for box in (bitrate, data, rate):
                box.bind('<<ComboboxSelected>>', lambda event: self._settings_changed())
                box.bind('<Return>', lambda event: self._settings_changed())
                box.bind('<FocusOut>', lambda event: self._settings_changed())
            self._update_data_box()
            self._update_device()
            area = tk.Frame(card, background=C.SURFACE)
            area.pack(fill=tk.BOTH, expand=True, padx=1, pady=(4, 1))
            self.scroll = ttk.Scrollbar(area, orient=tk.HORIZONTAL, command=self._on_scrollbar)
            self.scroll.pack(side=tk.BOTTOM, fill=tk.X)
            self.vscroll = ttk.Scrollbar(area, orient=tk.VERTICAL, command=self._on_vscrollbar)
            self.vscroll.pack(side=tk.RIGHT, fill=tk.Y)
            self.canvas = tk.Canvas(area, background=C.SURFACE, highlightthickness=0, height=240)
            self.canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            self.font = tkfont.Font(font=theme.font_axis)
            canvas = self.canvas
            canvas.bind('<Configure>', lambda event: self.render())
            canvas.bind('<MouseWheel>', self._on_wheel)
            canvas.bind('<Shift-MouseWheel>', self._on_pan_wheel)
            canvas.bind('<Button-4>', lambda event: self.zoom(0.8, event.x))
            canvas.bind('<Button-5>', lambda event: self.zoom(1.25, event.x))
            canvas.bind('<ButtonPress-1>', self._on_press)
            canvas.bind('<B1-Motion>', self._on_drag)
            canvas.bind('<ButtonRelease-1>', self._on_release)
            aqua = self.root.tk.call('tk', 'windowingsystem') == 'aqua'
            right = ('<Button-2>', '<Control-Button-1>', '<Button-3>') if aqua else ('<Button-3>',)
            for sequence in right:  # right click (macOS: Tk 8.6 Button-2, Tk 9 Button-3, Control+click)
                canvas.bind(sequence, self._on_context)
            canvas.bind('<Double-Button-1>', self._on_double)
            canvas.bind('<Motion>', self._on_motion)
            canvas.bind('<Leave>', lambda event: self._show_hover(None))

        def _update_device(self):
            device = self.device.get()
            self._close_channels()  # it shows the channels of one device
            if device in GENERAL:
                self.pico_row.pack(side=tk.LEFT, after=self.device_box)
                self.can_row.pack_forget()
            else:
                self.pico_row.pack_forget()
                self.can_row.pack(side=tk.LEFT, padx=(0, 8), before=self.rate_label)
            for row, shown in ((self.port_row, device == 'sigrok-pico'), (self.threshold_row, device == 'Saleae Logic')):
                if shown:
                    row.pack(side=tk.LEFT, before=self.channel_button)
                else:
                    row.pack_forget()
            rates = {'sigrok-pico': PICO_RATES, 'Saleae Logic': sorted(SALEAE_RATES)}.get(device, SAMPLE_RATES)
            self.rate_box.configure(values=['Auto'] + rates)
            self._update_channels()

        def decoding(self):
            """CAN is decoded only for the USBtingo; sigrok-pico and Saleae Logic are general logic analyzers."""
            return self.device.get() not in GENERAL

        def _general(self):
            """The general device whose channels and labels are used (the sigrok-pico for the USBtingo)."""
            return self.device.get() if self.device.get() in GENERAL else 'sigrok-pico'

        @property
        def channels(self):
            return self.channel_sets[self._general()]

        @property
        def labels(self):
            return self.label_sets[self._general()]

        def groups(self):
            """(analog, digital) channel names of the device."""
            return CHANNEL_GROUPS[self._general()]

        def _device_changed(self):
            self._update_device()
            self.decoded = None
            if self.capture is not None:
                self._use_can_channel()
                self._start_decode()
            self.render()

        def label_of(self, name):
            """Label the user gave a channel of the sigrok-pico or Saleae Logic, else ''."""
            if self.decoding() or name not in self.labels:
                return ''
            return self.labels[name].get().strip()

        def _label_changed(self, *args):
            if self.label_job is None:
                self.label_job = self.root.after(200, self._show_labels)

        def _show_labels(self):
            self.label_job = None
            self.render()

        def selected_channels(self):
            analog, digital = self.groups()
            return [name for name in analog + digital if self.channels[name].get()]

        def _can_choices(self):
            """Channels of the capture that can be decoded as CAN."""
            if self.capture is None or not self.decoding():
                return []
            return [name for name, _, _ in self.capture['digital']]

        def can_channel(self):
            """Name of the channel of the capture that is decoded as CAN, or None."""
            names = self._can_choices()
            if not names:
                return None
            if self.input.get() in names:
                return self.input.get()
            return next((name for name in names if name.upper() == 'CAN'), names[0])

        def _update_channels(self):
            """Text of the channel selection and the choice of the CAN channel."""
            parts = []
            for group in self.groups():
                chosen = [name for name in group if self.channels[name].get()]
                if len(chosen) > 2 and group.index(chosen[-1]) - group.index(chosen[0]) == len(chosen) - 1:
                    parts.append('%s–%s' % (chosen[0], chosen[-1]))
                elif len(chosen) > 4:
                    parts.append('%d × %s' % (len(chosen), group[0][0]))
                else:
                    parts.extend(chosen)
            self.channel_text.set(', '.join(parts))
            names = self._can_choices()
            self.input_box.configure(values=names)
            if self.can_channel() is not None:
                self.input.set(self.can_channel())
            if len(names) > 1:  # a file with several channels
                self.input_label.pack(side=tk.LEFT)
                self.input_box.pack(side=tk.LEFT, padx=(4, 0))
            else:
                self.input_label.pack_forget()
                self.input_box.pack_forget()

        def _can_changed(self):
            if self.capture is not None:
                self._use_can_channel()
                self.decoded = None
                self.render()
                self._start_decode()

        def _use_can_channel(self):
            """Take over levels and edges of the CAN channel into the capture."""
            name = self.can_channel()
            found = next((entry for entry in self.capture['digital'] if entry[0] == name), None)
            self.capture['can'] = name
            self.capture['levels'], self.capture['edges'] = found[1:] if found else (None, None)

        # ------------------------------------------------------------ channel selection

        def choose_channels(self):
            if self.channel_window is not None:
                self.channel_window.lift()
                self.channel_window.focus_force()
                return
            window = self.channel_window = tk.Toplevel(self.root)
            apply_appearance(window)
            window.title(tr('Kanalauswahl'))
            window.resizable(False, False)
            attach_dialog(window, self.root)
            theme = Theme(window)
            body = tk.Frame(window, background=C.APP_BG)
            body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            analog, digital = self.groups()
            pico = self._general() == 'sigrok-pico'
            for title, group, rows in ((tr('Analog'), analog, 3 if pico else 8), (tr('Digital'), digital, 7 if pico else 8)):
                card, bar = theme.pane(body, title)
                card.pack(fill=tk.X, pady=(0, 10))
                for text, value in ((tr('Keine'), False), (tr('Alle'), True)):
                    ttk.Button(bar, text=text, command=lambda group=group, value=value:
                               self._set_channels(group, value)).pack(side=tk.RIGHT, padx=2)
                grid = ttk.Frame(card, padding=(12, 8))
                grid.pack(fill=tk.X)
                for index, name in enumerate(group):  # one column after the other: check mark and label
                    row, column = index % rows, 2 * (index // rows)
                    ttk.Checkbutton(grid, text=name, width=4, variable=self.channels[name],
                                    command=self._channels_changed).grid(row=row, column=column, sticky=tk.W, pady=2)
                    ttk.Entry(grid, textvariable=self.labels[name], width=14).grid(row=row, column=column + 1,
                                                                                   padx=(0, 16), pady=2)
            ttk.Label(body, text=tr('Das Textfeld neben einem Kanal ist seine Bezeichnung.')).pack(anchor=tk.W)
            if pico:
                ttk.Label(body, text=tr('Analog: höchstens 400 / 240 / 160 kHz bei 1 / 2 / 3 Kanälen.')).pack(anchor=tk.W)
            else:
                ttk.Label(body, text=tr('Jeder Eingang lässt sich gleichzeitig analog und digital aufzeichnen.')).pack(
                    anchor=tk.W)
            ttk.Button(body, text=tr('Schließen'), command=self._close_channels).pack(anchor=tk.E, pady=(8, 0))
            window.protocol('WM_DELETE_WINDOW', self._close_channels)
            window.bind('<Escape>', lambda event: self._close_channels())

        def _set_channels(self, group, value):
            for name in group:
                self.channels[name].set(value)
            self._channels_changed()

        def _channels_changed(self):
            self._update_channels()
            if self.capture is None:
                self.render()  # the empty rows show the selected channels

        def _close_channels(self):
            if self.channel_window is not None:
                self.channel_window.destroy()
                self.channel_window = None

        def _update_ports(self):
            self.port_box.configure(values=['Auto'] + list_ports())

        def _settings_changed(self):
            self._update_data_box()
            if self.capture is not None:
                if self.decode_job is not None:
                    self.root.after_cancel(self.decode_job)
                self.decode_job = self.root.after(250, self._start_decode)

        def _update_data_box(self):
            self.data_box.configure(state='normal' if self.fd.get() else 'disabled')

        def _update_buttons(self):
            recording = self.recording is not None
            idle = not recording and not self.busy
            for key, enabled in (('open', idle), ('save', idle and self.capture is not None),
                                 ('export', idle and self.capture is not None),
                                 ('record', idle), ('stop', recording and not self.busy), ('trigger', idle),
                                 ('zoom_in', self.capture is not None), ('zoom_out', self.capture is not None),
                                 ('fit', self.capture is not None), ('cursor', self.capture is not None)):
                self.buttons[key].state(['!disabled' if enabled else 'disabled'])
                if self.busy:
                    reason = 'Bitte warten, es wird noch gearbeitet'
                elif recording and key != 'stop' and key in ('open', 'save', 'export', 'record', 'trigger'):
                    reason = 'Nicht während der Aufzeichnung'
                elif key == 'stop':
                    reason = 'Keine Aufzeichnung aktiv'
                else:
                    reason = 'Noch keine Aufzeichnung geladen'
                self.buttons[key].reason = lambda reason=reason: tr(reason)
            self.device_box.configure(state='readonly' if idle else 'disabled')
            self.port_box.configure(state='normal' if idle else 'disabled')
            self.input_box.configure(state='readonly' if idle else 'disabled')
            self.channel_button.state(['!disabled' if idle else 'disabled'])
            self.threshold_box.configure(state='readonly' if idle else 'disabled')
            self.test_button.state(['!disabled' if idle and not self.testing else 'disabled'])
            if not idle:
                self._close_channels()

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

        def open_trigger(self):
            if self.trigger_dialog is not None and self.trigger_dialog.window.winfo_exists():
                self.trigger_dialog.window.lift()
                return
            self.trigger_dialog = TriggerDialog(self.root, self.database, self.trigger_setting,
                                                self.trigger is not None, self.arm_trigger,
                                                lambda: self._set_trigger(None))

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
            self.buttons['trigger'].event_generate('<<IconRefresh>>')
            if self.on_trigger_changed is not None:
                self.on_trigger_changed()
            if trigger is not None:
                set_text(self.status, 'Warte auf Trigger: %s', trigger.description())
            elif self.recording is None and not self.busy:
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

        def _fire(self, hit):
            """The condition is met for the first time: start the recording (once, the trigger is off then)."""
            self._set_trigger(None)
            if self.recording is not None or self.busy:
                return
            self.start_recording()
            if self.busy:
                set_text(self.status, 'Getriggert (%s): Aufzeichnung wird gestartet …', hit)

        # ------------------------------------------------------------ rates

        def rates(self):
            """(nominal, data) bit rate from the fields; ValueError for invalid input."""
            nominal = int(self.bitrate.get())
            data = int(self.data_bitrate.get()) if self.fd.get() else None
            if nominal <= 0 or (data is not None and data <= 0):
                raise ValueError
            return nominal, data

        def sampling_rate(self):
            """Rate for recording: None = automatic (10 x bit rate)."""
            text = self.sample_rate.get().strip()
            return None if text.lower() in ('', 'auto') else int(text)

        def set_connection(self, connection):
            """The recorder settings changed: take over bit rates."""
            self.connection = dict(connection)
            self.bitrate.set(str(connection.get('bitrate', self.bitrate.get())))
            self.fd.set(bool(connection.get('fd', False)))
            self.data_bitrate.set(str(connection.get('data_bitrate', self.data_bitrate.get())))
            self._settings_changed()

        # ------------------------------------------------------------ files and decoding

        def open_file(self):
            path = filedialog.askopenfilename(parent=self.root, title=tr('Aufzeichnung öffnen'),
                                              filetypes=[(tr('Aufzeichnungen'), ('*.sr', '*.sal', '*.bin', '*.csv')),
                                                         (tr('Sigrok-Aufzeichnung'), '*.sr'),
                                                         (tr('Logic-2-Aufzeichnung (Saleae)'), '*.sal'),
                                                         (tr('Logic-2-Export (Saleae)'), ('*.bin', '*.csv')),
                                                         (tr('Alle Dateien'), '*')])
            if path:
                self.load(path)

        def save_file(self):
            if self.capture is None:
                return
            name = os.path.splitext(os.path.basename(self.capture['path']))[0] + '.sr'
            path = ask_save_path(parent=self.root, title=tr('Aufzeichnung speichern unter…'),
                                                initialfile=name, defaultextension='.sr',
                                                filetypes=[(tr('Sigrok-Aufzeichnung'), '*.sr')])
            if not path:
                return
            try:
                if self.decoding() and self.capture['path'].lower().endswith('.sr'):
                    shutil.copyfile(self.capture['path'], path)
                else:  # written anew: with the current labels
                    full = lambda name: ('%s %s' % (name, self.label_of(name))).strip()
                    write_sigrok(path, self.capture['rate'],
                                 [(full(name), levels) for name, levels, _ in self.capture['digital']],
                                 [(full(name), values) for name, values in self.capture['analog']])
            except OSError as error:
                messagebox.showerror('Logic Analyzer', str(error), parent=self.root)
                return
            set_text(self.status, 'Gespeichert: %s', path)

        def load(self, path, start=None, window=None, loaded=None):
            """Read a Sigrok file and decode it (in the background). start: Unix time of the first sample, if
            known (recordings); otherwise it is estimated from the file time. A Logic 2 capture or export too long
            for the memory asks for the range first (window: the chosen one, loaded: its channels)."""
            self.job += 1
            job = self.job
            self.busy = True
            self._update_buttons()
            set_text(self.status, 'Wird geladen: %s', path)

            def work():
                try:
                    if is_export(path):  # Logic 2 (Saleae): the whole export, on one sample grid
                        source = loaded if loaded is not None else load_channels(path)
                        if loaded is None:
                            info = range_info(source)
                            if info is not None:  # too long: the range dialog decides (GUI thread)
                                rows = activity(source, info['begin'], info['end'], RANGE_BINS)
                                self.queue.put(('range', job, (path, start, source, info, rows)))
                                return
                        data = finish(source, window)
                        data['digital'] = [(('%s %s' % (name, data['labels'].get(name, ''))).strip(), levels)
                                           for name, levels in data['digital']]
                        data['analog'] = [(('%s %s' % (name, data['labels'].get(name, ''))).strip(), values)
                                          for name, values in data['analog']]
                    else:
                        data = read_sigrok(path)
                    labels, digital, analog = {}, [], []
                    for full, levels in data['digital']:
                        name, labels[name] = split_name(full)
                        digital.append((name, levels, find_edges(levels)))
                    for full, values in data['analog']:
                        name, labels[name] = split_name(full)
                        analog.append((name, values))
                    capture = {'path': path, 'rate': data['rate'], 'digital': digital, 'analog': analog,
                               'labels': labels,
                               'samples': max(len(entry[1]) for entry in digital + analog),
                               'name': os.path.basename(path),
                               'notes': list(data.get('notes', [])) +
                               ([tr('Die Aufzeichnung wurde gekürzt (zu viele Daten).')]
                                if data.get('truncated') else [])}
                    begin = start if start is not None else data.get('start')  # .sal: its start time
                    capture['start_known'] = begin is not None  # else: the file was written at the end
                    capture['start'] = begin if begin is not None else \
                        os.path.getmtime(path) - capture['samples'] / float(data['rate'])
                    self.queue.put(('capture', job, capture))
                except Exception as error:
                    self.queue.put(('error', job, str(error)))
            threading.Thread(target=work, daemon=True).start()
            self._poll()

        def _choose_range(self, path, start, loaded, info, rows):
            """A capture too long for the memory: which part is loaded."""
            window = choose_range(self.root, info, rows, os.path.basename(path))
            if window is None:
                self.busy = False
                self._update_buttons()
                set_text(self.status, 'Laden abgebrochen: %s', path)
                return
            self.load(path, start, window, loaded)

        def _start_decode(self):
            self.decode_job = None
            if self.capture is None:
                return
            if self.capture['levels'] is None:  # analog channels only
                self.busy = False
                self._update_buttons()
                self._capture_status()
                return
            try:
                nominal, data = self.rates()
            except ValueError:
                set_text(self.status, 'Bitrate und Datenrate müssen positive ganze Zahlen sein.')
                return
            self.job += 1
            job = self.job
            capture = self.capture
            self.busy = True
            self._update_buttons()
            set_text(self.status, 'Dekodiere …')

            def work():
                try:
                    result = decode(capture['levels'], capture['rate'], nominal, data,
                                    cancel=lambda: job != self.job,
                                    progress=lambda share: self.queue.put(('progress', job, share)))
                    self.queue.put(('decoded', job, result))
                except Exception as error:
                    self.queue.put(('decode_error', job, str(error)))
            threading.Thread(target=work, daemon=True).start()
            self._poll()

        def _poll(self):
            if self.poll_job is not None:
                return
            self.poll_job = self.root.after(60, self._poll_now)

        def _poll_now(self):
            self.poll_job = None
            pending = True
            while True:
                try:
                    kind, job, payload = self.queue.get_nowait()
                except queue.Empty:
                    break
                if kind == 'record_started':
                    self._recording_started(payload)
                    continue
                if kind == 'tested':
                    self._tested(*payload)
                    continue
                if kind == 'record_error':
                    self.busy = False
                    self._update_buttons()
                    set_text(self.status, 'Aufzeichnung fehlgeschlagen: %s', payload)
                    messagebox.showerror('Logic Analyzer', payload, parent=self.root)
                    continue
                if kind in ('exported', 'export_error'):
                    self.busy = False
                    self._update_buttons()
                    self._exported(kind, payload)
                    continue
                if kind == 'record_stopped':
                    self.busy = False
                    self.recording = None
                    self._update_buttons()
                    if payload.get('error'):
                        shutil.rmtree(payload['folder'], ignore_errors=True)
                        set_text(self.status, 'Aufzeichnung fehlgeschlagen: %s', payload['error'])
                        messagebox.showerror('Logic Analyzer', payload['error'], parent=self.root)
                    else:
                        self._forget_temp()
                        self.temp_folder = payload['folder']
                        self.load(payload['path'], payload.get('started'))
                        if payload.get('notes'):
                            messagebox.showwarning('Logic Analyzer', '\n\n'.join(payload['notes']),
                                                   parent=self.root)
                    continue
                if job != self.job:
                    continue
                if kind == 'progress':
                    set_text(self.status, 'Dekodiere … %s %%', lambda share=payload: '%d' % round(share * 100))
                elif kind == 'capture':
                    self.capture = payload
                    self.cursors = [None, None]  # placed in the visible part again
                    self._fresh = True
                    self.decoded = None
                    self.top = 0
                    if any(payload['labels'].values()):  # the file brings its labels
                        for name, label in payload['labels'].items():
                            if name in self.labels:
                                self.labels[name].set(label)
                    self._update_channels()
                    self._use_can_channel()
                    self.fit()
                    self.busy = False
                    self._start_decode()
                    if payload.get('notes'):
                        messagebox.showwarning('Logic Analyzer', '\n\n'.join(payload['notes']), parent=self.root)
                elif kind == 'range':
                    self.root.after_idle(lambda payload=payload: self._choose_range(*payload))
                elif kind == 'decoded':
                    self.decoded = payload
                    self.busy = False
                    self._update_buttons()
                    self._capture_status()
                    self._fit_first_frame()
                    self.render()
                elif kind == 'decode_error':
                    self.decoded = None
                    self.busy = False
                    self._update_buttons()
                    set_text(self.status, '%s', payload)
                    self.render()
                elif kind == 'error':
                    self.busy = False
                    self._update_buttons()
                    set_text(self.status, '%s', payload)
                    messagebox.showerror('Logic Analyzer', payload, parent=self.root)
            if self.busy or self.testing or self.recording is not None:
                self.poll_job = self.root.after(60, self._poll_now)

        def _capture_status(self):
            capture = self.capture
            seconds = capture['samples'] / float(capture['rate'])
            samples, rate = '{:,}'.format(capture['samples']), '%g' % (capture['rate'] / 1e6)
            if self.decoded is None:
                set_text(self.status, '%s: %s Abtastwerte, %s MHz, %s', capture['name'], samples, rate,
                         time_text(seconds))
            else:
                set_text(self.status, '%s: %s Frames, %s Abtastwerte, %s MHz, %s', capture['name'],
                         '%d' % len(self.decoded['frames']), samples, rate, time_text(seconds))

        def _fit_first_frame(self):
            """After loading: show the first frame (otherwise everything stays)."""
            if getattr(self, '_fresh', True) and self.decoded and self.decoded['frames']:
                start, end, _ = self.decoded['frames'][0]
                width = max(1, self._plot_width())
                span = max(end - start, 10) * 1.1
                self.spp = max(span / width, 1 / 32.0)
                self.view_start = max(0.0, start - span * 0.04)
            self._fresh = False

        # ------------------------------------------------------------ connection test

        def _usbtingo_connection(self, nominal, data):
            """Connection settings for opening the USBtingo (from the recorder settings and the fields)."""
            connection = dict(self.connection)
            connection.update({'interface': 'usbtingo', 'channel': 0, 'bitrate': nominal, 'fd': bool(data),
                               'data_bitrate': data or nominal})
            if not isinstance(connection.get('serial'), str):
                connection['serial'] = None  # a Vector serial number does not identify the USBtingo
            return connection

        def test_connection(self):
            """Checks in the background whether the chosen device answers; the result comes as a message."""
            if self.testing or self.recording is not None or self.busy:
                return
            device = self.device.get()
            if device == 'USBtingo':
                try:
                    nominal, data = self.rates()
                except ValueError:
                    messagebox.showerror(tr('Eingabefehler'), tr('Bitrate, Datenrate und Abtastrate müssen positive '
                                                                 'ganze Zahlen sein.'), parent=self.root)
                    return
                connection = self._usbtingo_connection(nominal, data)
                bus = self.get_bus() if self.get_bus is not None else None
            port = self.port.get().strip()
            port = None if port.lower() in ('', 'auto') else port

            def work():
                try:
                    if device == 'sigrok-pico':
                        result = True, test_pico(port)
                    elif device == 'Saleae Logic':
                        result = test_saleae()
                    else:
                        try:
                            from CAN_TraceRecorder import test_connection
                        except ImportError as error:
                            raise RuntimeError(tr('Der Trace Recorder benötigt python-can (%s).') % error)
                        result = test_connection(connection, bus)
                except Exception as error:
                    result = False, str(error) or error.__class__.__name__
                self.queue.put(('tested', 0, (device,) + tuple(result)))
            self.testing = True
            self._update_buttons()
            set_text(self.status, 'Verbindung zu %s wird geprüft …', device)
            threading.Thread(target=work, daemon=True).start()
            self._poll()

        def _tested(self, device, ok, text):
            self.testing = False
            self._update_buttons()
            if ok:
                set_text(self.status, '%s: Verbindung in Ordnung', device)
                messagebox.showinfo('Logic Analyzer', text, parent=self.root)
            else:
                set_text(self.status, '%s: Verbindung fehlgeschlagen', device)
                messagebox.showerror('Logic Analyzer', text, parent=self.root)

        # ------------------------------------------------------------ recording

        def start_recording(self):
            if self.recording is not None or self.busy:
                return
            try:
                nominal, data = self.rates() if self.decoding() else (None, None)
                sampling = self.sampling_rate()
            except ValueError:
                messagebox.showerror(tr('Eingabefehler'), tr('Bitrate, Datenrate und Abtastrate müssen positive '
                                                             'ganze Zahlen sein.'), parent=self.root)
                return
            if sampling is not None and sampling <= 0:
                return
            if not self.decoding():
                self._start_general(sampling)
                return
            bus = self.get_bus() if self.get_bus is not None else None
            connection = self._usbtingo_connection(nominal, data)
            self.busy = True
            self._update_buttons()
            set_text(self.status, 'Aufzeichnung wird gestartet …')

            def work():
                owned, started = False, None
                try:
                    if bus is None:
                        from CAN_TraceRecorder import open_bus
                        started = open_bus(connection)
                        owned = True
                    else:
                        started = bus
                    if not hasattr(started, 'recording_start'):
                        raise RuntimeError(tr('Die Logikaufzeichnung braucht einen USBtingo '
                                              '(python-can-usbtingo).'))
                    folder = tempfile.mkdtemp(prefix='canlogic')
                    path = os.path.join(folder, 'usbtingo_capture.sr')
                    try:
                        with working_directory(folder):
                            started.recording_start(path, sampling)
                    except Exception:
                        shutil.rmtree(folder, ignore_errors=True)
                        raise
                    self.queue.put(('record_started', 0, {'bus': started, 'owned': owned, 'folder': folder,
                                                          'path': path, 'started': time.time()}))
                except Exception as error:
                    if owned and started is not None:
                        try:
                            started.shutdown()
                        except Exception:
                            pass
                    self.queue.put(('record_error', 0, str(error) or error.__class__.__name__))
            threading.Thread(target=work, daemon=True).start()
            self._poll()

        def _start_general(self, sampling):
            """Recording with the sigrok-pico or the Saleae Logic (through Logic 2)."""
            channels = self.selected_channels()
            if not channels:
                messagebox.showerror('Logic Analyzer', tr('Es ist kein Kanal gewählt.'), parent=self.root)
                return
            saleae = self.device.get() == 'Saleae Logic'
            port = self.port.get().strip()
            port = None if port.lower() in ('', 'auto') else port
            threshold = None if self.threshold.get() == 'Auto' else float(self.threshold.get())
            rate = sampling or (SALEAE_AUTO_RATE if saleae else PICO_AUTO_RATE)
            notes = []
            count = len([name for name in channels if name in ANALOG])
            if not saleae and count and rate > analog_limit(count):
                if sampling:
                    notes.append(tr('Mit %d analogen Kanälen sind höchstens %d kHz möglich.')
                                 % (count, analog_limit(count) // 1000))
                rate = analog_limit(count)
            self.capture, self.decoded = None, None
            self._update_channels()
            self.render()
            self.busy = True
            self._update_buttons()
            set_text(self.status, 'Aufzeichnung wird gestartet …')

            def work():
                folder = None
                try:
                    folder = tempfile.mkdtemp(prefix='canlogic')
                    recorder = SaleaeRecording(channels, rate, threshold) if saleae else \
                        PicoRecording(port, channels, rate)
                    name = 'saleae_capture.sr' if saleae else 'sigrok_pico_capture.sr'
                    self.queue.put(('record_started', 0, {
                        'recorder': recorder, 'notes': notes, 'folder': folder,
                        'path': os.path.join(folder, name), 'started': time.time()}))
                except Exception as error:
                    if folder:
                        shutil.rmtree(folder, ignore_errors=True)
                    self.queue.put(('record_error', 0, str(error) or error.__class__.__name__))
            threading.Thread(target=work, daemon=True).start()
            self._poll()

        def _recording_started(self, info):
            self.busy = False
            self.recording = info
            info['draining'] = info.get('owned', False)
            if info.get('owned'):  # nobody reads the CAN frames of an own connection: drop them
                def drain():
                    while info['draining']:
                        try:
                            info['bus'].recv(timeout=0.1)
                        except Exception:
                            time.sleep(0.1)
                threading.Thread(target=drain, daemon=True).start()
            self._update_buttons()
            self._tick()

        def _tick(self):
            self.timer_job = None
            if self.recording is None:
                return
            recorder = self.recording.get('recorder')
            if recorder is not None and recorder.finished():  # overflow or device removed
                self.stop_recording()
                return
            seconds = int(time.time() - self.recording['started'])
            set_text(self.status, 'Aufzeichnung läuft … %s s', '%d' % seconds)
            self.timer_job = self.root.after(500, self._tick)

        def stop_recording(self):
            info = self.recording
            if info is None or self.busy:
                return
            self.busy = True
            self._update_buttons()
            set_text(self.status, 'Aufzeichnung wird beendet …')
            threading.Thread(target=self._stop_work, args=(info,), daemon=True).start()
            self._poll()

        def _stop_work(self, info):
            result = {'folder': info['folder'], 'path': info['path'], 'started': info.get('started')}
            try:
                if 'recorder' in info:
                    result['notes'] = info['notes'] + info['recorder'].stop(info['path'])
                else:
                    with working_directory(info['folder']):
                        info['bus'].recording_stop()
            except Exception as error:
                result['error'] = str(error) or error.__class__.__name__
            finally:
                info['draining'] = False
                if info.get('owned'):
                    try:
                        info['bus'].shutdown()
                    except Exception:
                        pass
            self.queue.put(('record_stopped', 0, result))

        def _forget_temp(self):
            if self.temp_folder:
                shutil.rmtree(self.temp_folder, ignore_errors=True)
                self.temp_folder = None

        # ------------------------------------------------------------ view

        def _plot_width(self):
            return max(1, self.canvas.winfo_width() - self.label_width - 8)

        def _total(self):
            return self.capture['samples'] if self.capture is not None else 0

        def _limit(self):
            """Keep the view inside the capture."""
            total, width = self._total(), self._plot_width()
            if total <= 0:
                self.view_start, self.spp = 0.0, 1.0
                return
            self.spp = min(max(self.spp, 1 / 32.0), max(total / float(width), 1 / 32.0))
            span = self.spp * width
            self.view_start = min(max(self.view_start, 0.0), max(0.0, total - span))

        def fit(self):
            if self.capture is None:
                return
            self.view_start = 0.0
            self.spp = self._total() / float(self._plot_width())
            self.render()

        def zoom(self, factor, x=None):
            """factor < 1 zooms in. x: canvas position that stays fixed (default: the middle)."""
            if self.capture is None:
                return
            width = self._plot_width()
            x = width / 2.0 if x is None else min(max(x - self.label_width, 0), width)
            anchor = self.view_start + x * self.spp
            self.spp *= factor
            self._limit()
            self.view_start = anchor - x * self.spp
            self.render()

        def _on_vscrollbar(self, action, *args):
            height, content = self._heights()
            if action == 'moveto':
                self.top = float(args[0]) * content
            elif action == 'scroll':
                self.top += int(args[0]) * (height * 0.9 if args[1] == 'pages' else CHANNEL_HEIGHT)
            self.render()

        def _on_wheel(self, event):
            delta = event.delta
            if delta and event.x < self.label_width:  # over the channel names: scroll the channels
                self.top -= CHANNEL_HEIGHT if delta > 0 else -CHANNEL_HEIGHT
                self.render()
            elif delta:
                self.zoom(0.8 if delta > 0 else 1.25, event.x)

        def _on_pan_wheel(self, event):
            self.view_start -= (1 if event.delta > 0 else -1) * self._plot_width() * self.spp * 0.1
            self.render()

        def _on_press(self, event):
            self.cursor_drag = self._cursor_near(event.x)
            self.drag = None if self.cursor_drag is not None else (event.x, self.view_start)

        def _on_drag(self, event):
            if self.cursor_drag is not None:
                self._set_cursor(self.cursor_drag, event.x, event.y)
                return
            if self.drag is None:
                return
            self.view_start = self.drag[1] - (event.x - self.drag[0]) * self.spp
            self.render()

        def _on_release(self, event):
            self.drag = self.cursor_drag = None

        # ------------------------------------------------------------ export to the trace

        def _ranges(self):
            """{key: (first sample, last sample)} of the ranges offered for the export."""
            total = self._total()
            span = self._plot_width() * self.spp
            ranges = {'all': (0, total),
                      'view': (int(max(0, self.view_start)), int(min(total, math.ceil(self.view_start + span))))}
            if self.show_cursors and None not in self.cursors:
                first, last = sorted(self.cursors)
                if last - first >= 1:
                    ranges['cursors'] = (int(first), int(math.ceil(last)))
            return ranges

        def export_channels(self):
            if self.capture is None or self.busy or self.recording is not None:
                return
            if self.export_dialog is not None:
                self.export_dialog.window.lift()
                return
            self.export_dialog = ExportDialog(self)

        def _run_export(self, selection, key, min_change, start):
            """Called by the dialog: export in the background."""
            first, last = self._ranges()[key]
            capture = self.capture
            rate = float(capture['rate'])
            labels = dict((name, self.label_of(name) or capture['labels'].get(name, ''))
                          for name, _ in selection)
            config = self.config_name()
            self.busy = True
            self._update_buttons()
            set_text(self.status, 'Exportiere in den Trace …')

            def work():
                try:
                    result = export_environment(capture, selection, first, last, start + first / rate, min_change,
                                                config, labels)
                    self.queue.put(('exported', 0, result))
                except Exception as error:
                    self.queue.put(('export_error', 0, str(error) or error.__class__.__name__))
            threading.Thread(target=work, daemon=True).start()
            self._poll()

        def _exported(self, kind, payload):
            if kind == 'export_error':
                set_text(self.status, 'Export fehlgeschlagen: %s', payload)
                messagebox.showerror('Logic Analyzer', payload, parent=self.root)
                return
            trace, database, count = payload
            set_text(self.status, '%s Werte exportiert: %s', '{:,}'.format(count), os.path.basename(trace))
            if self.on_export is not None:
                self.on_export(trace, database)
            else:
                messagebox.showinfo('Logic Analyzer', tr('Exportiert:\n%s\n%s') % (trace, database), parent=self.root)

        # ------------------------------------------------------------ cursors

        def toggle_cursors(self):
            if self.capture is None:
                return
            self.show_cursors = not self.show_cursors
            if self.show_cursors:
                self._place_cursors(only_missing=False)
            self.buttons['cursor'].event_generate('<<IconRefresh>>')
            self.render()

        def _place_cursors(self, only_missing=True):
            """Cursors at a third and two thirds of the visible part (only_missing: just the unset ones, else also
            those outside the view)."""
            span = self._plot_width() * self.spp
            total = self._total()
            for index, share in ((0, 1 / 3.0), (1, 2 / 3.0)):
                current = self.cursors[index]
                visible = current is not None and self.view_start <= current <= self.view_start + span
                if current is None or (not only_missing and not visible):
                    self.cursors[index] = min(max(self.view_start + span * share, 0.0), float(total))

        def _cursor_near(self, x):
            """Index of the cursor whose line is within CURSOR_GRAB pixels of x (the nearest), or None."""
            if not self.show_cursors or self.capture is None or x < self.label_width:
                return None
            found = [(abs(self._x(sample) - x), index) for index, sample in enumerate(self.cursors)
                     if sample is not None and abs(self._x(sample) - x) <= CURSOR_GRAB]
            return min(found)[1] if found else None

        def _snap(self, x, y):
            """Sample under x; on a digital row it jumps to an edge within CURSOR_SNAP pixels."""
            sample = self.view_start + (x - self.label_width) * self.spp
            row = next((row for row in self._rows() if row[3] <= y < row[4]), None)
            if row is not None and row[0] == 'digital' and row[2] is not None:
                edges = row[2][1]
                index = bisect.bisect_left(edges, sample)
                near = [edges[i] for i in (index - 1, index) if 0 <= i < len(edges)]
                if near:
                    edge = min(near, key=lambda value: abs(value - sample))
                    if abs(edge - sample) / self.spp <= CURSOR_SNAP:
                        return float(edge)
            return min(max(sample, 0.0), float(self._total()))

        def _set_cursor(self, index, x, y):
            self.cursors[index] = self._snap(x, y)
            if not self.show_cursors:
                self.show_cursors = True
                self._place_cursors()  # the other one, if it was never set
                self.buttons['cursor'].event_generate('<<IconRefresh>>')
            self.render()

        def _on_context(self, event):
            if self.capture is None or event.x < self.label_width:
                return 'break'
            menu = tk.Menu(self.root, tearoff=False)
            menu.add_command(label=tr('Cursor A hierher'), command=lambda: self._set_cursor(0, event.x, event.y))
            menu.add_command(label=tr('Cursor B hierher'), command=lambda: self._set_cursor(1, event.x, event.y))
            if self.show_cursors:
                menu.add_separator()
                menu.add_command(label=tr('Cursor ausblenden'), command=self.toggle_cursors)
            menu.tk_popup(event.x_root, event.y_root)
            return 'break'

        def _update_cursor_info(self):
            if not self.show_cursors or self.capture is None or None in self.cursors:
                self.cursor_info.set('')
                return
            rate = float(self.capture['rate'])
            first, second = (sample / rate for sample in self.cursors)
            delta = abs(second - first)
            self.cursor_info.set('A: %s · B: %s · Δt = %s · 1/Δt = %s' % (
                exact_time_text(first, rate), exact_time_text(second, rate), exact_time_text(delta, rate),
                frequency_text(1.0 / delta) if delta > 0 else '–'))

        def _draw_cursors(self, width, bottom, ruler=False):
            """Dashed lines over the rows; with ruler=True the flags A and B in the time axis."""
            if not self.show_cursors or None in self.cursors:
                return
            canvas, font = self.canvas, self.theme.font_axis
            for letter, sample, color in (('A', self.cursors[0], C.DANGER), ('B', self.cursors[1], C.WARNING)):
                x = self._x(sample)
                if not self.label_width <= x <= width:
                    continue
                if ruler:
                    canvas.create_line(x, 14, x, RULER_HEIGHT, fill=color, width=1.5)
                    canvas.create_rectangle(x - 7, 1, x + 7, 15, fill=color, outline=color)
                    canvas.create_text(x, 8, text=letter, fill=DARK_TEXT, font=font)
                else:
                    canvas.create_line(x, RULER_HEIGHT, x, bottom, fill=color, width=1.5, dash=(4, 3))

        def _on_scrollbar(self, action, *args):
            if self.capture is None:
                return
            width = self._plot_width()
            span = self.spp * width
            if action == 'moveto':
                self.view_start = float(args[0]) * self._total()
            elif action == 'scroll':
                self.view_start += int(args[0]) * (span * 0.9 if args[1] == 'pages' else span * 0.1)
            self.render()

        def _on_double(self, event):
            """Double click on a field or bit: zoom to it."""
            found = self._item_at(event.x, event.y)
            if found is None:
                return
            start, end = found[0], found[1]
            width = self._plot_width()
            span = max(end - start, 4) * 1.4
            self.spp = max(span / width, 1 / 32.0)
            self.view_start = start - (span - (end - start)) / 2.0
            self._limit()
            self.render()

        # ------------------------------------------------------------ hover

        def _rows(self):
            """Rows below the ruler: [(kind, name, data, top, bottom)] in canvas coordinates (scrolled).
            kind: 'analog', 'digital', 'bits', 'fields'."""
            if self.capture is None and self.decoding():
                items = [('digital', 'CAN', None, WAVE_HEIGHT), ('bits', 'CAN: Bits', None, ROW_HEIGHT),
                         ('fields', 'CAN: Fields', None, ROW_HEIGHT)]
            elif self.capture is None:
                analog = self.groups()[0]
                items = [('analog' if name in analog else 'digital', name, None,
                          ANALOG_HEIGHT if name in analog else CHANNEL_HEIGHT) for name in self.selected_channels()]
            else:
                items = [('analog', name, values, ANALOG_HEIGHT) for name, values in self.capture['analog']]
                single = len(self.capture['digital']) == 1 and not items
                for name, levels, edges in self.capture['digital']:
                    items.append(('digital', name, (levels, edges), WAVE_HEIGHT if single else CHANNEL_HEIGHT))
                    if name == self.capture['can']:
                        items.append(('bits', 'CAN: Bits', None, ROW_HEIGHT))
                        items.append(('fields', 'CAN: Fields', None, ROW_HEIGHT))
            rows, top = [], RULER_HEIGHT - int(self.top)
            for kind, name, data, height in items:
                rows.append((kind, name, data, top, top + height))
                top += height
            return rows

        def _heights(self):
            """(visible height, height of all rows) below the ruler."""
            rows = self._rows()
            return max(1, self.canvas.winfo_height() - RULER_HEIGHT), (rows[-1][4] - rows[0][3]) if rows else 0

        def _item_at(self, x, y):
            """(start, end, text) of the bit, field or analog value under the pointer, or None."""
            if self.capture is None or x < self.label_width or y < RULER_HEIGHT:
                return None
            sample = self.view_start + (x - self.label_width) * self.spp
            decoded = self.decoded
            row = next((row for row in self._rows() if row[3] <= y < row[4]), None)
            if row is None:
                return None
            if row[0] == 'analog':
                index = int(sample)
                if 0 <= index < len(row[2]):
                    name = ('%s %s' % (row[1], self.label_of(row[1]))).strip()
                    return index, index + 1, '%s: %s V' % (name, number_text(row[2][index], 2))
            elif row[0] == 'bits' and decoded is not None:
                starts = decoded['starts']
                index = bisect.bisect_right(starts, sample) - 1
                if 0 <= index < len(starts) and sample < decoded['ends'][index]:
                    flag = decoded['flags'][index]
                    kind = tr('Stuff-Bit') if flag & 2 else tr('Bit')
                    return (starts[index], decoded['ends'][index],
                            '%s: %d%s' % (kind, flag & 1, ' (%s)' % tr('Datenphase') if flag & 4 else ''))
            elif row[0] == 'fields' and decoded is not None:
                fields = decoded['fields']
                index = bisect.bisect_right(decoded['field_starts'], sample) - 1
                if 0 <= index < len(fields) and sample < fields[index][1]:
                    return fields[index][0], fields[index][1], fields[index][3]
            return None

        def _on_motion(self, event):
            near = self._cursor_near(event.x) is not None
            self.canvas.configure(cursor='sb_h_double_arrow' if near else '')
            self._show_hover(self._item_at(event.x, event.y), event.x)

        def _show_hover(self, item, x=0):
            if item == self.hover:
                return
            self.hover = item
            if item is None:
                if self.capture is not None and not self.busy and self.recording is None:
                    self._capture_status()
                return
            rate = self.capture['rate']
            self.status.set('%s · %s' % (item[2], time_text(item[0] / float(rate))))

        # ------------------------------------------------------------ drawing

        def theme_changed(self):
            self.render()

        def language_changed(self):
            self.render()

        def _update_label_width(self):
            names = [row[1] for row in self._rows() if row[0] in ('analog', 'digital')]
            longest = max([self.font.measure(self.label_of(name)) for name in names] + [0])
            # 70 pixels name tag, behind the label the voltage scale of analog channels
            self.label_width = min(LABEL_WIDTH_MAX, max(LABEL_WIDTH, 70 + longest + 52))

        def _fitting(self, text, width):
            """text, shortened with '…' to at most width pixels."""
            if self.font.measure(text) <= width:
                return text
            while text and self.font.measure(text + '…') > width:
                text = text[:-1]
            return text + '…'

        def render(self):
            canvas = self.canvas
            canvas.delete('all')
            width = canvas.winfo_width()
            if width < 50:
                return
            self._update_label_width()
            self._limit()
            height, content = self._heights()
            content = max(1, content)  # no rows without a selected channel
            self.top = max(0, min(self.top, content - height))
            self.vscroll.set(self.top / float(content), min(1.0, (self.top + height) / float(content)))
            rows = self._rows()
            bottom = max([canvas.winfo_height()] + [row[4] for row in rows[-1:]])
            font = self.theme.font_axis
            if self.capture is not None:
                self._draw_grid(width, bottom)
            number = 0
            for kind, name, data, top, end in rows:
                if end < RULER_HEIGHT or top > canvas.winfo_height():
                    number += kind in ('analog', 'digital')
                    continue
                middle = (top + end) / 2.0
                if kind in ('analog', 'digital'):
                    if len(rows) == 1 or (self.decoding() and (self.capture is None or (
                            len(self.capture['digital']) == 1 and not self.capture['analog']))):
                        fill, ink = C.INK, C.SURFACE
                    else:
                        fill, ink = C.SERIES_COLORS[number % len(C.SERIES_COLORS)], DARK_TEXT
                    number += 1
                    canvas.create_rectangle(14, middle - 10, 62, middle + 10, fill=fill, outline='')
                    canvas.create_text(38, middle, text=name, fill=ink, font=font)
                    label = self.label_of(name)
                    if label:
                        canvas.create_text(70, middle, text=self._fitting(label, self.label_width - 122), fill=C.INK,
                                           font=font, anchor=tk.W)
                else:
                    canvas.create_text(14, middle, text='▸ ' + name, fill=C.INK, font=font, anchor=tk.W)
                if self.capture is None:
                    continue
                if kind == 'digital':
                    self._draw_wave(width, (top, end), *data)
                elif kind == 'analog':
                    self._draw_analog(width, (top, end), data)
                elif kind == 'bits' and self.decoded is not None:
                    self._draw_bits(width, (top, end))
                elif kind == 'fields' and self.decoded is not None:
                    self._draw_fields(width, (top, end))
            canvas.create_line(self.label_width - 4, 0, self.label_width - 4, bottom, fill=C.LINE)
            if self.capture is not None:
                if self.show_cursors:
                    self._place_cursors()
                self._draw_cursors(width, bottom)
            self._update_cursor_info()
            if self.capture is None:
                canvas.create_text(self.label_width + 20, RULER_HEIGHT + 30, anchor=tk.W, fill=C.MUTED,
                                   text=tr('Keine Aufzeichnung. Mit dem roten Punkt aufzeichnen oder eine Sigrok-Datei '
                                           '(.sr) öffnen.'), font=font)
            else:
                self._draw_ruler(width)  # last: it covers rows scrolled below it
                self._draw_cursors(width, bottom, ruler=True)
            self._update_scrollbar()

        def _update_scrollbar(self):
            total = self._total()
            if total <= 0:
                self.scroll.set(0, 1)
                return
            span = self._plot_width() * self.spp
            self.scroll.set(self.view_start / total, min(1.0, (self.view_start + span) / total))

        def _x(self, sample):
            return self.label_width + (sample - self.view_start) / self.spp

        def _ticks(self):
            """(step, tick times in seconds) of the time axis."""
            rate = float(self.capture['rate'])
            first, last = self.view_start / rate, (self.view_start + self._plot_width() * self.spp) / rate
            step = nice_step(110 * self.spp / rate)
            tick = math.ceil(first / step - 1e-9)
            ticks = []
            while tick * step <= last:
                ticks.append(tick * step)
                tick += 1
            return step, ticks

        def _draw_grid(self, width, bottom):
            for seconds in self._ticks()[1]:
                x = self._x(seconds * self.capture['rate'])
                self.canvas.create_line(x, RULER_HEIGHT, x, bottom, fill=C.GRID)

        def _draw_ruler(self, width):
            canvas, rate = self.canvas, float(self.capture['rate'])
            font = self.theme.font_axis
            step, ticks = self._ticks()
            factor, unit = time_unit(step)
            decimals = max(0, int(-math.floor(math.log10(step / factor) + 1e-9)))
            canvas.create_rectangle(0, 0, width, RULER_HEIGHT, fill=C.SURFACE, outline='')
            canvas.create_line(self.label_width - 4, 0, self.label_width - 4, RULER_HEIGHT, fill=C.LINE)
            flags = [self._x(sample) for sample in self.cursors if sample is not None] if self.show_cursors else []
            for seconds in ticks:
                x = self._x(seconds * rate)
                canvas.create_line(x, RULER_HEIGHT - 8, x, RULER_HEIGHT, fill=C.MUTED)
                text = '+' + number_text(seconds / factor, decimals) + ' ' + unit
                if any(abs(x - flag) < self.font.measure(text) / 2.0 + 10 for flag in flags):
                    continue  # the flag of a cursor stands there
                canvas.create_text(x, RULER_HEIGHT - 12, text=text, fill=C.MUTED, font=font, anchor=tk.S)
            canvas.create_line(self.label_width, RULER_HEIGHT, width, RULER_HEIGHT, fill=C.LINE)

        def _draw_wave(self, width, row, levels, edges):
            canvas = self.canvas
            top, bottom = row
            margin = min(10, (bottom - top) // 5)
            high, low = top + margin, bottom - margin
            color = C.INK
            a = self.view_start
            b = a + self._plot_width() * self.spp
            lo, hi = bisect.bisect_left(edges, int(a) + 1), bisect.bisect_left(edges, int(b) + 1)
            canvas.create_rectangle(self.label_width, top + 2, width - 4, bottom - 2, fill=C.APP_BG, outline='')
            if hi - lo > 2 * self._plot_width():  # too dense: only mark where the level changes
                for x in range(self.label_width, width - 4):
                    sample = a + (x - self.label_width) * self.spp
                    index = bisect.bisect_left(edges, int(sample))
                    if index < len(edges) and edges[index] < sample + self.spp:
                        canvas.create_line(x, high, x, low, fill=color)
                return
            level = levels[min(int(a), len(levels) - 1)]
            x = float(self.label_width)
            points = [x, high if level else low]
            for index in range(lo, hi):
                edge_x = self._x(edges[index])
                points += [edge_x, high if level else low]
                level = 1 - level
                points += [edge_x, high if level else low]
            points += [width - 4, high if level else low]
            if len(points) >= 4:
                canvas.create_line(*points, fill=color, width=1.5)

        def _draw_analog(self, width, row, values):
            """Voltage over time, 0 … 3.3 V (more if the file contains it)."""
            canvas = self.canvas
            top, bottom = row
            canvas.create_rectangle(self.label_width, top + 2, width - 4, bottom - 2, fill=C.APP_BG, outline='')
            if 'range' not in self.capture:
                self.capture['range'] = {}
            if id(values) not in self.capture['range']:
                self.capture['range'][id(values)] = (min(0.0, min(values)), max(3.3, max(values)))
            low, high = self.capture['range'][id(values)]
            scale = (bottom - top - 12) / (high - low)
            y = lambda volts: bottom - 6 - (volts - low) * scale
            canvas.create_text(self.label_width - 10, bottom - 6, text='%g V' % round(low, 1), fill=C.MUTED,
                               font=self.theme.font_axis, anchor=tk.SE)
            canvas.create_text(self.label_width - 10, top + 6, text='%g V' % round(high, 1), fill=C.MUTED,
                               font=self.theme.font_axis, anchor=tk.NE)
            points = []
            if self.spp > 2:  # several samples per pixel: smallest and largest value of each column
                for x in range(self.label_width, width - 4):
                    start = int(self.view_start + (x - self.label_width) * self.spp)
                    part = values[start:int(start + self.spp) + 1]
                    if part:
                        points += [x, y(min(part)), x, y(max(part))]
            else:
                end = min(len(values), int(self.view_start + self._plot_width() * self.spp) + 2)
                for index in range(max(0, int(self.view_start)), end):
                    points += [max(self.label_width, min(width - 4, self._x(index))), y(values[index])]
            if len(points) >= 4:
                canvas.create_line(*points, fill=C.INK, width=1)

        def _hexagon(self, x0, x1, top, bottom, fill, text, text_color, outline=''):
            canvas = self.canvas
            point = min(5.0, (x1 - x0) / 2.0)
            middle = (top + bottom) / 2.0
            canvas.create_polygon(x0, middle, x0 + point, top, x1 - point, top, x1, middle, x1 - point, bottom,
                                  x0 + point, bottom, fill=fill, outline=outline or fill)
            if text and self.font.measure(text) + 2 * point + 4 <= x1 - x0:
                canvas.create_text((x0 + x1) / 2.0, middle, text=text, fill=text_color, font=self.theme.font_axis)

        def _visible(self, starts, ends_at):
            """Index range of the items overlapping the view."""
            a = self.view_start
            b = a + self._plot_width() * self.spp
            first = max(0, bisect.bisect_right(starts, a) - 1)
            last = bisect.bisect_right(starts, b)
            return first, last

        def _draw_bits(self, width, row):
            decoded = self.decoded
            top, bottom = row[0] + 4, row[1] - 4
            starts, ends, flags = decoded['starts'], decoded['ends'], decoded['flags']
            first, last = self._visible(starts, ends)
            if last > first and (ends[first] - starts[first]) / self.spp < 3:  # too small for single bits
                self.canvas.create_line(self.label_width, (top + bottom) / 2, width - 4, (top + bottom) / 2, fill=C.LINE)
                return
            normal, stuff = C.SERIES_COLORS[6], C.SERIES_COLORS[0]
            for index in range(first, last):
                x0, x1 = self._x(starts[index]), self._x(ends[index])
                if x1 - x0 < 1.0:
                    continue
                flag = flags[index]
                if flag & 2:
                    self._hexagon(x0 + 0.5, x1 - 0.5, top, bottom, stuff, str(flag & 1), C.ON_ACCENT)
                else:
                    self._hexagon(x0 + 0.5, x1 - 0.5, top, bottom, normal, str(flag & 1), DARK_TEXT)

        def _draw_fields(self, width, row):
            decoded = self.decoded
            top, bottom = row[0] + 4, row[1] - 4
            fields = decoded['fields']
            first, last = self._visible(decoded['field_starts'], None)
            for index in range(first, min(last, len(fields))):
                start, end, label, detail, kind = fields[index]
                x0, x1 = self._x(start), self._x(end)
                if x1 < self.label_width or x1 - x0 < 1.0:
                    continue
                x0 = max(x0, self.label_width)
                if kind == 'error':
                    fill, ink = C.DANGER, C.ON_ACCENT
                else:
                    fill, ink = C.SERIES_COLORS[KIND_COLORS.get(kind, 7)], DARK_TEXT
                self._hexagon(x0 + 0.5, x1 - 0.5, top, bottom, fill, label, ink)

        # ------------------------------------------------------------ window

        def window_settings(self):
            settings = {'geometry': window_geometry(self.root), 'bitrate': self.bitrate.get(), 'fd': self.fd.get(),
                        'data_bitrate': self.data_bitrate.get(), 'sample_rate': self.sample_rate.get(),
                        'device': self.device.get(), 'port': self.port.get(), 'input': self.input.get(),
                        'threshold': self.threshold.get(), 'cursors': self.show_cursors,
                        'trigger': dict(self.trigger_setting),
                        'export_min_change': self.settings.get('export_min_change', '0.05')}
            for kind, (channel_key, label_key) in SETTING_KEYS.items():
                analog, digital = CHANNEL_GROUPS[kind]
                settings[channel_key] = [name for name in analog + digital if self.channel_sets[kind][name].get()]
                settings[label_key] = dict((name, variable.get().strip())
                                           for name, variable in self.label_sets[kind].items() if variable.get().strip())
            return settings

        def close(self):
            self.job += 1  # stops a running decoder
            if self.export_dialog is not None:
                self.export_dialog.close()
            if self.trigger_dialog is not None and self.trigger_dialog.window.winfo_exists():
                self.trigger_dialog.close()
            if self.recording is not None and not self.busy:
                threading.Thread(target=self._stop_work, args=(self.recording,), daemon=True).start()
            for job in (self.poll_job, self.decode_job, self.timer_job, self.label_job):
                if job is not None:
                    try:
                        self.root.after_cancel(job)
                    except tk.TclError:
                        pass
            if self.recording is None:
                self._forget_temp()
            self.root.destroy()


if tk is not None:

    class ExportDialog(object):
        """Choice of channels, variable names, range, analog resolution and start of the measurement."""

        def __init__(self, app):
            self.app = app
            capture = app.capture
            window = self.window = tk.Toplevel(app.root)
            apply_appearance(window)
            window.title(tr('In den Trace exportieren'))
            window.resizable(False, False)
            attach_dialog(window, app.root)
            theme = Theme(window)
            body = tk.Frame(window, background=C.APP_BG)
            body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            card, bar = theme.pane(body, tr('Kanäle → Umgebungsvariablen'))
            card.pack(fill=tk.X, pady=(0, 10))
            grid = ttk.Frame(card, padding=(12, 8))
            grid.pack(fill=tk.X)
            ttk.Label(grid, text=tr('Kanal')).grid(row=0, column=0, sticky=tk.W)
            ttk.Label(grid, text=tr('Umgebungsvariable')).grid(row=0, column=1, sticky=tk.W, padx=(12, 0))
            self.rows = []
            taken = set()
            channels = [name for name, _ in capture['analog']] + [entry[0] for entry in capture['digital']]
            for index, name in enumerate(channels, 1):
                label = app.label_of(name) or capture['labels'].get(name, '')
                chosen = tk.BooleanVar(value=True)
                default = variable_name('LA_' + (label or name), taken)
                taken.add(default)
                variable = tk.StringVar(value=default)
                text = ('%s  %s' % (name, label)).strip()
                ttk.Checkbutton(grid, text=text, variable=chosen).grid(row=index, column=0, sticky=tk.W, pady=2)
                ttk.Entry(grid, textvariable=variable, width=26).grid(row=index, column=1, padx=(12, 0), pady=2)
                self.rows.append((name, chosen, variable))
            options = ttk.Frame(body)
            options.pack(fill=tk.X)
            ranges = app._ranges()
            self.range = tk.StringVar(value='cursors' if 'cursors' in ranges else 'all')
            ttk.Label(options, text=tr('Bereich:')).grid(row=0, column=0, sticky=tk.NW, pady=2)
            for row, (key, text) in enumerate((('all', tr('Ganze Aufzeichnung')), ('view', tr('Sichtbarer Bereich')),
                                               ('cursors', tr('Zwischen Cursor A und B')))):
                button = ttk.Radiobutton(options, text=text, value=key, variable=self.range)
                button.grid(row=row, column=1, sticky=tk.W, padx=(8, 0), pady=1)
                if key not in ranges:
                    button.state(['disabled'])
            self.min_change = tk.StringVar(value=str(app.settings.get('export_min_change', '0.05')))
            row = 3
            if capture['analog']:
                ttk.Label(options, text=tr('Analog: Mindeständerung (V):')).grid(row=row, column=0, sticky=tk.W,
                                                                                 pady=(8, 2))
                ttk.Entry(options, textvariable=self.min_change, width=10).grid(row=row, column=1, sticky=tk.W,
                                                                               padx=(8, 0), pady=(8, 2))
                row += 1
            self.start = tk.StringVar(value=start_text(capture['start']))
            ttk.Label(options, text=tr('Messbeginn:')).grid(row=row, column=0, sticky=tk.W, pady=(8, 2))
            ttk.Entry(options, textvariable=self.start, width=26).grid(row=row, column=1, sticky=tk.W, padx=(8, 0),
                                                                      pady=(8, 2))
            hint = tr('aus der Aufzeichnung') if capture.get('start_known') else tr('geschätzt aus der Dateizeit')
            ttk.Label(options, text=hint, foreground=C.MUTED).grid(row=row + 1, column=1, sticky=tk.W, padx=(8, 0))
            ttk.Label(body, text=tr('Der Trace wird mit den CAN-Traces über den Messbeginn zusammengeführt.'),
                      foreground=C.MUTED).pack(anchor=tk.W, pady=(10, 0))
            buttons = ttk.Frame(body)
            buttons.pack(fill=tk.X, pady=(10, 0))
            ttk.Button(buttons, text=tr('Exportieren'), style='Accent.TButton', command=self.apply).pack(
                side=tk.RIGHT)
            ttk.Button(buttons, text=tr('Abbrechen'), command=self.close).pack(side=tk.RIGHT, padx=(0, 6))
            window.protocol('WM_DELETE_WINDOW', self.close)
            window.bind('<Escape>', lambda event: self.close())
            window.bind('<Return>', lambda event: self.apply())

        def apply(self):
            selection, names = [], set()
            for channel, chosen, variable in self.rows:
                if not chosen.get():
                    continue
                name = variable.get().strip()
                if not is_valid_name(name):
                    messagebox.showerror(tr('Eingabefehler'), tr('Ungültiger Name der Umgebungsvariable: "%s" (Buchstaben, '
                                         'Ziffern und _, höchstens 32 Zeichen, nicht mit einer Ziffer beginnen).') % name,
                                         parent=self.window)
                    return
                if name in names:
                    messagebox.showerror(tr('Eingabefehler'), tr('Der Name "%s" ist doppelt.') % name,
                                         parent=self.window)
                    return
                names.add(name)
                selection.append((channel, name))
            if not selection:
                messagebox.showerror(tr('Eingabefehler'), tr('Es ist kein Kanal gewählt.'), parent=self.window)
                return
            try:
                min_change = float(self.min_change.get().replace(',', '.'))
                if min_change < 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror(tr('Eingabefehler'), tr('Die Mindeständerung muss eine Zahl ab 0 sein.'),
                                     parent=self.window)
                return
            try:
                start = parse_start(self.start.get())
            except ValueError as error:
                messagebox.showerror(tr('Eingabefehler'), str(error), parent=self.window)
                return
            self.app.settings['export_min_change'] = self.min_change.get()
            key = self.range.get()
            self.close()
            self.app._run_export(selection, key, min_change, start)

        def close(self):
            if self.app.export_dialog is self:
                self.app.export_dialog = None
            self.window.destroy()
