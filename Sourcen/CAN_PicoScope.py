"""PicoScope 2000 mit zwei Kanälen (2204A/2205A über den Treiber ps2000, 2206B/2207B/2208B über ps2000a) für das
Fenster "Oszilloskop" (CAN_Oscilloscope.py).

Nur Standardbibliothek (ctypes), Python 3.6. Pico legt das USB-Protokoll nicht offen: gebraucht werden die
Treiber-Bibliotheken des PicoSDK (oder von PicoScope 7, das sie mitbringt), gesucht von `library_files`
(Umgebungsvariable PICOSDK_LIB, Standardordner des SDK und der PicoScope-App, ctypes.util.find_library).
Signaturen und Konstanten nach Picos picosdk-python-wrappers (ps2000.py, ps2000a.py); die Verzögerung von
ps2000_set_trigger ist in Prozent des Blocks (−50 = Trigger in der Mitte), Richtung 0 steigend, 1 fallend.

Je Bild ein Block mit Hardware-Trigger in der Mitte (ps2000a: Vorlauf = halbe Blocklänge), Auto-Sweep über den
Auto-Trigger des Treibers, Normal über eine eigene Wartezeit (NORMAL_WAIT, danach Stop und "Warte auf Trigger").
Die Abtastwerte (int16, ±Maximalwert) kommen von 8-Bit-Wandlern: ihr oberes Byte ist der Wandlerwert
(`int16_codes`). Messbereich (±50 mV … ±20 V) je Kanal nach V/div, Offset und Tastkopf (`choose_range`), die
Zeitbasis fragt den Treiber (`interval`) nach der schnellsten, bei der das Bild in den Speicher und MAX_WINDOW
passt. Alles Weitere macht SampleScope (CAN_ScopeSamples.py).

DemoPico ersetzt den Treiber durch DemoDriver (Signale aus demo_volts, Hardware-Trigger nachgebildet).
Nicht mit einem echten Gerät und nicht gegen das echte PicoSDK geprüft.
"""
import array
import ctypes
import ctypes.util
import glob
import os
import random
import sys
import time

from CAN_Language import tr
from CAN_ScopeProfiles import PICO_DRIVERS, PROFILES
from CAN_ScopeSamples import DEFAULTS, DEMO_FREQUENCIES, MAX_WINDOW, PREFIX, SampleScope, demo_volts, \
    edge_at_middle, int16_codes, level_code, si_text

ADDRESS = 'PICOSCOPE'  # address field of the window for these devices
RANGES = ((2, .05), (3, .1), (4, .2), (5, .5), (6, 1.0), (7, 2.0), (8, 5.0), (9, 10.0), (10, 20.0))  # enum, ±V
PICO_OK = 0
PICO_NOT_FOUND = 3
VARIANT_INFO = 3
SERIAL_INFO = 4
PS2000_TRIGGER_NONE = 5
AUTO_TRIGGER_MS = 100  # Auto sweep: the driver triggers by itself after this time (at least twice the picture)
NORMAL_WAIT = 0.5  # Normal sweep: seconds to wait for a trigger before the picture shows "Warte auf Trigger"
POLL_SECONDS = 0.001
OVERVIEW_SPAN = .02  # seconds of the look of Auto Scale
PICO_DEFAULTS = dict(DEFAULTS, **{PREFIX + 'CHANnel1:COUPling': 'DC', PREFIX + 'CHANnel2:COUPling': 'DC'})
_libraries = {}


def is_pico(address):
    return address.strip().upper().replace(' ', '').startswith('PICO')


def library_files(name):
    """Possible paths of the driver library name (ps2000, ps2000a), existing ones first."""
    folders = [os.environ['PICOSDK_LIB']] if os.environ.get('PICOSDK_LIB') else []
    if sys.platform == 'darwin':
        filename = 'lib%s.dylib' % name
        folders.append('/Library/Frameworks/PicoSDK.framework/Libraries/lib%s' % name)
        for applications in ('/Applications', os.path.expanduser('~/Applications')):
            folders.extend(glob.glob(os.path.join(applications, 'PicoScope*.app', 'Contents', 'Resources')))
    elif os.name == 'nt':
        filename = '%s.dll' % name
        for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramW6432')):
            if base:
                folders.append(os.path.join(base, 'Pico Technology', 'SDK', 'lib'))
                folders.extend(glob.glob(os.path.join(base, 'Pico Technology', 'PicoScope*')))
    else:
        filename = 'lib%s.so' % name
        folders.append('/opt/picoscope/lib')
    paths = [os.path.join(folder, filename) for folder in folders]
    paths = [path for path in paths if os.path.isfile(path)]
    found = ctypes.util.find_library(name)
    if found and found not in paths:
        paths.append(found)
    return paths


def load_library(name):
    """The driver library (cached), None if it is not installed."""
    if name not in _libraries:
        library = None
        for path in library_files(name):
            try:
                if os.name == 'nt':
                    folder = os.path.dirname(path)
                    if folder and hasattr(os, 'add_dll_directory'):
                        os.add_dll_directory(folder)  # the driver needs picoipp.dll from its folder
                    library = ctypes.WinDLL(path)
                else:
                    library = ctypes.CDLL(path)
                break
            except OSError:
                continue
        _libraries[name] = library
    return _libraries[name]


def sdk_missing():
    return RuntimeError(tr('Für PicoScopes werden die Treiber des PicoSDK benötigt (picotech.com: PicoSDK oder '
                           'PicoScope 7). Ordner auch über die Umgebungsvariable PICOSDK_LIB angebbar.'))


def choose_range(scale, offset, probe):
    """(enum, ±volts) of the smallest range that holds the screen (±4 div around the offset) at the input."""
    need = (abs(offset) + 4 * scale) / probe
    for code, volts in RANGES:
        if volts >= need:
            return code, volts
    return RANGES[-1]


def _function(library, name, arguments, result):
    function = getattr(library, name)
    function.argtypes, function.restype = arguments, result
    return function


class PicoDriver(object):
    """Common part of both drivers: search for the timebase. Subclasses: open, info, set_channel,
    interval(timebase, samples) -> (seconds, max samples) or None, run, close; maximum (ADC value)."""

    name = ''
    maximum = 32767
    linear = False  # ps2000: few timebases, tried one after the other

    def timebase(self, span):
        """(timebase, interval s, samples) with the fastest sampling at which the picture width span fits."""
        largest = self.interval(self.FAR_TIMEBASE, 2)
        limit = max(2, min(MAX_WINDOW, largest[1] if largest else MAX_WINDOW))
        target = span / limit

        def fits(timebase):
            result = self.interval(timebase, 2)
            return result is not None and result[0] >= target * (1 - 1e-9)

        if self.linear:
            valid = [timebase for timebase in range(self.LAST_TIMEBASE + 1) if self.interval(timebase, 2)]
            if not valid:
                raise RuntimeError(tr('PicoScope: keine gültige Zeitbasis.'))
            chosen = next((timebase for timebase in valid if fits(timebase)), valid[-1])
        else:
            low, high = 0, self.LAST_TIMEBASE
            while low < high:
                middle = (low + high) // 2
                if fits(middle):
                    high = middle
                else:
                    low = middle + 1
            chosen = low
        interval, most = self.interval(chosen, 2)
        count = max(2, min(limit, most or limit, int(round(span / interval))))
        return chosen, interval, count


class Ps2000a(PicoDriver):
    """PicoScope 2206B, 2207B, 2208B (driver ps2000a, functions return PICO_STATUS)."""

    name = 'ps2000a'
    FAR_TIMEBASE = 1 << 20
    LAST_TIMEBASE = (1 << 32) - 1

    def __init__(self, library):
        c = ctypes
        status = c.c_uint32
        self.library = library
        self._open = _function(library, 'ps2000aOpenUnit', [c.POINTER(c.c_int16), c.c_char_p], status)
        self._close = _function(library, 'ps2000aCloseUnit', [c.c_int16], status)
        self._info = _function(library, 'ps2000aGetUnitInfo',
                               [c.c_int16, c.c_char_p, c.c_int16, c.POINTER(c.c_int16), c.c_uint32], status)
        self._maximum = _function(library, 'ps2000aMaximumValue', [c.c_int16, c.POINTER(c.c_int16)], status)
        self._channel = _function(library, 'ps2000aSetChannel',
                                  [c.c_int16, c.c_int32, c.c_int16, c.c_int32, c.c_int32, c.c_float], status)
        self._timebase = _function(library, 'ps2000aGetTimebase2',
                                   [c.c_int16, c.c_uint32, c.c_int32, c.POINTER(c.c_float), c.c_int16,
                                    c.POINTER(c.c_int32), c.c_uint32], status)
        self._trigger = _function(library, 'ps2000aSetSimpleTrigger',
                                  [c.c_int16, c.c_int16, c.c_int32, c.c_int16, c.c_int32, c.c_uint32, c.c_int16],
                                  status)
        self._run = _function(library, 'ps2000aRunBlock',
                              [c.c_int16, c.c_int32, c.c_int32, c.c_uint32, c.c_int16, c.c_void_p, c.c_uint32,
                               c.c_void_p, c.c_void_p], status)
        self._ready = _function(library, 'ps2000aIsReady', [c.c_int16, c.POINTER(c.c_int16)], status)
        self._buffer = _function(library, 'ps2000aSetDataBuffer',
                                 [c.c_int16, c.c_int32, c.c_void_p, c.c_int32, c.c_uint32, c.c_int32], status)
        self._values = _function(library, 'ps2000aGetValues',
                                 [c.c_int16, c.c_uint32, c.POINTER(c.c_uint32), c.c_uint32, c.c_int32, c.c_uint32,
                                  c.POINTER(c.c_int16)], status)
        self._stop = _function(library, 'ps2000aStop', [c.c_int16], status)
        self.handle = None

    def check(self, status, what):
        if status != PICO_OK:
            raise RuntimeError(tr('PicoScope: %s fehlgeschlagen (Status 0x%X).') % (what, status))

    def open(self):
        handle = ctypes.c_int16()
        status = self._open(ctypes.byref(handle), None)
        if status == PICO_NOT_FOUND:
            return False
        self.check(status, 'OpenUnit')
        self.handle = handle.value
        maximum = ctypes.c_int16()
        self.check(self._maximum(self.handle, ctypes.byref(maximum)), 'MaximumValue')
        self.maximum = maximum.value
        return True

    def info(self, line):
        text, size = ctypes.create_string_buffer(64), ctypes.c_int16()
        if self._info(self.handle, text, 64, ctypes.byref(size), line) != PICO_OK:
            return ''
        return text.value.decode('ascii', 'replace')

    def set_channel(self, channel, dc, range_code):
        self.check(self._channel(self.handle, channel, 1, 1 if dc else 0, range_code, 0.0), 'SetChannel')

    def interval(self, timebase, samples):
        nanoseconds, most = ctypes.c_float(), ctypes.c_int32()
        if self._timebase(self.handle, timebase, samples, ctypes.byref(nanoseconds), 0, ctypes.byref(most), 0):
            return None
        return nanoseconds.value * 1e-9, most.value

    def run(self, count, timebase, trigger, auto_ms, deadline):
        """Samples of both channels (little-endian int16 bytes); trigger: None or (channel, threshold, rising).
        None if nothing came before the deadline (Normal without trigger)."""
        if trigger is None:
            self.check(self._trigger(self.handle, 0, 0, 0, 2, 0, 0), 'SetSimpleTrigger')
        else:
            channel, threshold, rising = trigger
            self.check(self._trigger(self.handle, 1, channel, threshold, 2 if rising else 3, 0, auto_ms),
                       'SetSimpleTrigger')
        before = count // 2
        self.check(self._run(self.handle, before, count - before, timebase, 0, None, 0, None, None), 'RunBlock')
        try:
            ready = ctypes.c_int16(0)
            while True:
                self.check(self._ready(self.handle, ctypes.byref(ready)), 'IsReady')
                if ready.value:
                    break
                if time.time() > deadline:
                    return None
                time.sleep(POLL_SECONDS)
            buffers = [(ctypes.c_int16 * count)() for _ in range(2)]
            for channel, buffer in enumerate(buffers):
                self.check(self._buffer(self.handle, channel, buffer, count, 0, 0), 'SetDataBuffer')
            received, overflow = ctypes.c_uint32(count), ctypes.c_int16()
            self.check(self._values(self.handle, 0, ctypes.byref(received), 1, 0, 0, ctypes.byref(overflow)),
                       'GetValues')
            return [ctypes.string_at(buffer, 2 * received.value) for buffer in buffers]
        finally:
            self._stop(self.handle)

    def close(self):
        if self.handle is not None:
            handle, self.handle = self.handle, None
            self._close(handle)


class Ps2000(PicoDriver):
    """PicoScope 2204A, 2205A (driver ps2000, functions return 0 on failure)."""

    name = 'ps2000'
    linear = True
    FAR_TIMEBASE = 10
    LAST_TIMEBASE = 31

    def __init__(self, library):
        c = ctypes
        self.library = library
        self._open = _function(library, 'ps2000_open_unit', [], c.c_int16)
        self._close = _function(library, 'ps2000_close_unit', [c.c_int16], c.c_int16)
        self._info = _function(library, 'ps2000_get_unit_info', [c.c_int16, c.c_char_p, c.c_int16, c.c_int16],
                               c.c_int16)
        self._channel = _function(library, 'ps2000_set_channel', [c.c_int16] * 5, c.c_int16)
        self._timebase = _function(library, 'ps2000_get_timebase',
                                   [c.c_int16, c.c_int16, c.c_int32, c.POINTER(c.c_int32), c.POINTER(c.c_int16),
                                    c.c_int16, c.POINTER(c.c_int32)], c.c_int16)
        self._trigger = _function(library, 'ps2000_set_trigger', [c.c_int16] * 6, c.c_int16)
        self._run = _function(library, 'ps2000_run_block',
                              [c.c_int16, c.c_int32, c.c_int16, c.c_int16, c.POINTER(c.c_int32)], c.c_int16)
        self._ready = _function(library, 'ps2000_ready', [c.c_int16], c.c_int16)
        self._values = _function(library, 'ps2000_get_values',
                                 [c.c_int16, c.c_void_p, c.c_void_p, c.c_void_p, c.c_void_p, c.POINTER(c.c_int16),
                                  c.c_int32], c.c_int32)
        self._stop = _function(library, 'ps2000_stop', [c.c_int16], c.c_int16)
        self.handle = None

    def failed(self, what):
        return RuntimeError(tr('PicoScope: %s fehlgeschlagen.') % what)

    def open(self):
        handle = self._open()
        if handle == 0:
            return False
        if handle < 0:
            raise self.failed('ps2000_open_unit')
        self.handle = handle
        return True

    def info(self, line):
        text = ctypes.create_string_buffer(64)
        if self._info(self.handle, text, 64, line) <= 0:
            return ''
        return text.value.decode('ascii', 'replace')

    def set_channel(self, channel, dc, range_code):
        if not self._channel(self.handle, channel, 1, 1 if dc else 0, range_code):
            raise self.failed('ps2000_set_channel')

    def interval(self, timebase, samples):
        nanoseconds, units, most = ctypes.c_int32(), ctypes.c_int16(), ctypes.c_int32()
        if not self._timebase(self.handle, timebase, samples, ctypes.byref(nanoseconds), ctypes.byref(units), 1,
                              ctypes.byref(most)):
            return None
        return nanoseconds.value * 1e-9, most.value

    def run(self, count, timebase, trigger, auto_ms, deadline):
        if trigger is None:
            ok = self._trigger(self.handle, PS2000_TRIGGER_NONE, 0, 0, 0, 0)
        else:
            channel, threshold, rising = trigger
            ok = self._trigger(self.handle, channel, threshold, 0 if rising else 1, -50, auto_ms)
        if not ok:
            raise self.failed('ps2000_set_trigger')
        indisposed = ctypes.c_int32()
        if not self._run(self.handle, count, timebase, 1, ctypes.byref(indisposed)):
            raise self.failed('ps2000_run_block')
        try:
            while True:
                ready = self._ready(self.handle)
                if ready < 0:
                    raise self.failed('ps2000_ready')
                if ready:
                    break
                if time.time() > deadline:
                    return None
                time.sleep(POLL_SECONDS)
            buffers = [(ctypes.c_int16 * count)() for _ in range(2)]
            overflow = ctypes.c_int16()
            received = self._values(self.handle, buffers[0], buffers[1], None, None, ctypes.byref(overflow), count)
            if received <= 0:
                raise self.failed('ps2000_get_values')
            return [ctypes.string_at(buffer, 2 * received) for buffer in buffers]
        finally:
            self._stop(self.handle)

    def close(self):
        if self.handle is not None:
            handle, self.handle = self.handle, None
            self._close(handle)


DRIVERS = (Ps2000a, Ps2000)


def open_driver():
    """The first PicoScope found (ps2000a, then ps2000), opened."""
    libraries = [(driver, load_library(driver.name)) for driver in DRIVERS]
    if not any(library for _, library in libraries):
        raise sdk_missing()
    for driver, library in libraries:
        if library is None:
            continue
        device = driver(library)
        if device.open():
            return device
    raise RuntimeError(tr('Kein PicoScope gefunden. Ist es angeschlossen und von keinem anderen Programm '
                          '(PicoScope 7) geöffnet?'))


def pico_devices():
    """Texts for the device search: units of ps2000a (enumerated), ps2000 only as a hint ([] without SDK)."""
    found = []
    library = load_library('ps2000a')
    if library is not None:
        try:
            enumerate_units = _function(library, 'ps2000aEnumerateUnits',
                                        [ctypes.POINTER(ctypes.c_int16), ctypes.c_char_p,
                                         ctypes.POINTER(ctypes.c_int16)], ctypes.c_uint32)
            count, serials, length = ctypes.c_int16(), ctypes.create_string_buffer(256), ctypes.c_int16(256)
            if enumerate_units(ctypes.byref(count), serials, ctypes.byref(length)) == PICO_OK and count.value:
                found.extend(tr('PicoScope 2000 (ps2000a, %s)') % serial
                             for serial in serials.value.decode('ascii', 'replace').split(',') if serial)
        except (AttributeError, OSError):
            pass
    if load_library('ps2000') is not None:
        found.append(tr('PicoScope 2204A/2205A (ps2000, wird beim Verbinden gesucht)'))
    return found


class PicoScope(SampleScope):
    """PicoScope 2000 with two channels (SampleScope): range and coupling per channel, hardware trigger."""

    DEFAULTS = PICO_DEFAULTS
    FILE_STEM = 'PicoScope'

    def __init__(self):
        SampleScope.__init__(self, PROFILES['2206B'])
        self.sent = {}
        self.timebases = {}

    def _open_driver(self):
        return open_driver()

    def connect(self, address='', backend=None):
        self.disconnect()
        driver = self._open_driver()
        model = driver.info(VARIANT_INFO).strip().upper()
        if model not in PICO_DRIVERS or PICO_DRIVERS[model] != driver.name:
            driver.close()
            raise RuntimeError(tr('PicoScope %s wird nicht unterstützt (unterstützt: %s).') % (
                model or '?', ', '.join(PICO_DRIVERS)))
        self.profile = PROFILES[model]
        self.resource = driver.info(SERIAL_INFO) or '?'
        self.device = driver
        self._reset()
        self.sent, self.timebases = {}, {}
        self.identity = 'Pico Technology,%s,%s,%s' % (model, self.resource, driver.name)
        return self.identity

    def disconnect(self):
        driver, self.device = self.device, None
        self.running = False
        if driver is not None:
            driver.close()

    def _channels(self, ranges, couplings):
        for channel, (range_code, _), coupling in zip((0, 1), ranges, couplings):
            wanted = (range_code, coupling)
            if self.sent.get(channel) != wanted:
                self.device.set_channel(channel, coupling != 'AC', range_code)
                self.sent[channel] = wanted

    def _timebase(self, span):
        if span not in self.timebases:
            self.timebases[span] = self.device.timebase(span)
        return self.timebases[span]

    def _steps(self, ranges, probes):
        return [volts * probe * 256.0 / self.device.maximum for (_, volts), probe in zip(ranges, probes)]

    def block(self, span, settings, trigger, force):
        driver = self.device
        ranges = [choose_range(setting['scale'], setting['offset'], setting['probe']) for setting in settings]
        self._channels(ranges, [setting['coupling'] for setting in settings])
        timebase, interval, count = self._timebase(span)
        source = trigger['source'] - 1
        probe = settings[source]['probe']
        threshold = int(round(trigger['level'] / probe / ranges[source][1] * driver.maximum))
        usable = not force and abs(threshold) < driver.maximum * .99
        normal = trigger['sweep'] != 'AUTO' and not force
        if normal and not usable:
            time.sleep(.05)  # the level is outside the range: never triggers
            return None
        auto_ms = 0 if normal else int(min(32000, max(AUTO_TRIGGER_MS, 2000 * span)))
        deadline = time.time() + 2 * span + (NORMAL_WAIT if normal else auto_ms / 1000.0 + 5)
        raw = driver.run(count, timebase, (source, threshold, trigger['slope'] > 0) if usable else None, auto_ms,
                         deadline)
        if raw is None:
            if normal:
                return None
            raise TimeoutError(tr('Keine Daten vom PicoScope.'))
        codes = [int16_codes(data) for data in raw]
        steps = self._steps(ranges, [setting['probe'] for setting in settings])
        if force:
            state = 'forced'
        elif normal:  # the driver waited for the trigger
            state = 'triggered'
        elif usable and edge_at_middle(codes[source], level_code(trigger['level'], steps[source]), trigger['slope']):
            state = 'triggered'
        else:
            state = 'auto'
        details = [tr('Bereich ±%s') % si_text(volts, 'V') for _, volts in ranges]
        return 1.0 / interval, codes, steps, state, details

    def overview(self):
        ranges = [RANGES[-1]] * 2
        self._channels(ranges, [self.values[PREFIX + 'CHANnel%d:COUPling' % n] for n in (1, 2)])
        timebase, interval, count = self._timebase(OVERVIEW_SPAN)
        raw = self.device.run(count, timebase, None, 0, time.time() + 5)
        if raw is None:
            raise TimeoutError(tr('Keine Daten vom PicoScope.'))
        probes = [self.number('CHANnel%d:PROBe' % n) for n in (1, 2)]
        return 1.0 / interval, [int16_codes(data) for data in raw], self._steps(ranges, probes)


# ---------------------------------------------------------------- demo

class DemoDriver(PicoDriver):
    """Stands in for the driver of a model: timebases, memory, ranges and the trigger in the middle of the block
    like the device (2204A: ps2000, 10 ns × 2^n, 8 kS; 2206B: ps2000a, 2^n / 500 MHz, then (n − 2) / 62.5 MHz,
    32 MS). Signals from demo_volts."""

    def __init__(self, model):
        self.model = model
        self.name = PICO_DRIVERS[model]
        self.linear = self.name == 'ps2000'
        self.FAR_TIMEBASE, self.LAST_TIMEBASE = (10, 31) if self.linear else (1 << 20, (1 << 32) - 1)
        self.maximum = 32767 if self.linear else 32512
        self.ranges = {0: 10, 1: 10}
        self.random = random.Random(2206)
        self.patterns = {}
        self.handle = 1

    def open(self):
        return True

    def info(self, line):
        return {VARIANT_INFO: self.model, SERIAL_INFO: 'DEMO'}.get(line, '')

    def set_channel(self, channel, dc, range_code):
        self.ranges[channel] = range_code

    def interval(self, timebase, samples):
        if self.linear:
            if timebase > 23:
                return None
            interval, memory = 10e-9 * 2 ** timebase, 8000
        else:
            if timebase == 0:  # 500 MS/s only with one channel
                return None
            interval = 2 ** timebase / 500e6 if timebase < 3 else (timebase - 2) / 62.5e6
            memory = 32 << 20
        return (interval, memory) if samples <= memory else None

    def _pattern(self, channel, interval):
        volts = dict(RANGES)[self.ranges[channel]]
        key = (channel, interval, volts)
        if key not in self.patterns:
            length = max(2, int(round(1.0 / interval / DEMO_FREQUENCIES[channel])))
            values, clean = array.array('h'), []  # samples with noise, without (for the trigger search)
            for index in range(length):
                exact = demo_volts(channel, index / float(length)) / volts * 127
                clean.append(int(round(exact * self.maximum / 127.0)))
                code = min(127, max(-128, int(round(exact + self.random.uniform(-1, 1)))))
                values.append(code * 256 if not self.linear else int(round(code * self.maximum / 127.0)))
            self.patterns[key] = values, clean
        return self.patterns[key]

    def run(self, count, timebase, trigger, auto_ms, deadline):
        interval = self.interval(timebase, count)[0]
        patterns = [self._pattern(channel, interval) for channel in (0, 1)]
        start = self.random.randrange(1 << 30)
        if trigger is not None:
            channel, threshold, rising = trigger
            values = patterns[channel][1]
            crossings = [index for index in range(len(values))
                         if (values[index - 1] < threshold <= values[index] if rising
                             else values[index - 1] > threshold >= values[index])]
            if crossings:
                start = crossings[0] - count // 2
            elif auto_ms == 0:
                time.sleep(max(0.0, min(.05, deadline - time.time())))
                return None
        result = []
        source = trigger[0] if trigger is not None else 0
        for channel, (values, _) in enumerate(patterns):
            length = len(values)
            phase = (start if channel == source else start + 7919) % length  # the other signal is not in step
            repeated = values * ((phase + count) // length + 1)
            result.append(repeated[phase:phase + count].tobytes())
        return result

    def close(self):
        self.handle = None


class DemoPico(PicoScope):
    """A PicoScope 2204A or 2206B without hardware (demo mode of the window)."""

    def __init__(self, model='2206B'):
        PicoScope.__init__(self)
        self.model = model

    def _open_driver(self):
        return DemoDriver(self.model)
