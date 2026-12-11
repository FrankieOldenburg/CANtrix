"""Gemeinsame Teile der Oszilloskope ohne SCPI, die nur Abtastwerte liefern (Hantek 6022BE in CAN_Hantek.py,
PicoScope 2204A/2206B in CAN_PicoScope.py), für das Fenster "Oszilloskop" (CAN_Oscilloscope.py).

Nur Standardbibliothek, Python 3.6. Alle diese Geräte haben 8-Bit-Wandler: die Abtastwerte eines Kanals sind
Bytes (Code 0…255, CENTER = 0 V, `step` Volt je Stufe einschließlich Tastkopf-Faktor). SampleScope hält die
Einstellungen selbst (Schlüssel `SMP:…` der Profile aus CAN_ScopeProfiles.sample_profile) und baut aus einem Block
des Geräts (`block`, von den Unterklassen) ein Bild (Waveform, Trigger in der Bildmitte); Messungen, Triggerpegel
auf 50 %, Auto Scale (`overview` der Unterklasse) und Speichern (PNG, TXT, CSV) rechnet es aus den Abtastwerten.
Software-Trigger (`edges`): bytes.translate auf 0/1/2 (unter/zwischen/über dem Pegel mit Hysterese) und eine
Regex über das Ergebnis, damit auch Hunderttausende Abtastwerte schnell durchsucht sind.
"""
import math
import re
import struct
import zlib
from datetime import datetime
from pathlib import Path

from CAN_Language import tr

CENTER = 128  # code of 0 V
HYSTERESIS = 3  # codes
ENVELOPE = 2000  # min/max pairs per channel for drawing
MAX_WINDOW = 1 << 19  # samples per channel on the screen
PREFIX = 'SMP:'
DEFAULTS = {
    'SMP:TIMebase:SCALe': '0.001', 'SMP:TRIGger:SWEep': 'AUTO', 'SMP:TRIGger:SOURce': 'CH1',
    'SMP:TRIGger:SLOPe': 'POSitive', 'SMP:TRIGger:LEVel': '0',
    'SMP:CHANnel1:DISPlay': '1', 'SMP:CHANnel1:PROBe': '1', 'SMP:CHANnel1:SCALe': '1', 'SMP:CHANnel1:OFFSet': '0',
    'SMP:CHANnel2:DISPlay': '1', 'SMP:CHANnel2:PROBe': '1', 'SMP:CHANnel2:SCALe': '1', 'SMP:CHANnel2:OFFSet': '0',
}
PNG_COLORS = ('e9c93e', '8fbc51')  # channel colors of the saved picture (like the demo pictures of the devices)
EDGE = re.compile(b'\x00\x01*\x02')
SIGNED_TO_CODE = bytes((value + CENTER) & 0xff for value in range(256))  # high byte of an int16 -> code


def level_table(level, slope):
    """bytes.translate table: 0 = below, 2 = above the level (hysteresis), 1 between; falling swaps 0 and 2."""
    low, high = (0, 2) if slope > 0 else (2, 0)
    return bytes(low if code <= level - HYSTERESIS else high if code >= level + HYSTERESIS else 1
                 for code in range(256))


def edges(codes, level, slope=1, start=0):
    """Iterator over the indices where codes cross the level (with hysteresis) in the direction of slope."""
    marks = codes.translate(level_table(level, slope))
    for match in EDGE.finditer(marks, start):
        yield match.end() - 1


def level_code(volts, step):
    return int(round(CENTER + volts / step))


def software_trigger(codes, count, level, slope):
    """Start of the shown samples with the first edge from half the picture on in the middle, None without."""
    if not HYSTERESIS <= level <= 255 - HYSTERESIS:
        return None
    for index in edges(codes, level, slope, max(0, count // 2 - 1)):
        if index >= count // 2 and index - count // 2 + count <= len(codes):
            return index - count // 2
        return None
    return None


def edge_at_middle(codes, level, slope):
    """True if the samples cross the level in the direction of slope at their middle (hardware trigger:
    distinguishes a triggered block from an auto-triggered one): mean just before and just after the middle."""
    middle, width = len(codes) // 2, max(2, min(32, len(codes) // 200))
    before, after = codes[max(0, middle - width):middle], codes[middle:middle + width]
    if not before or not after:
        return False
    before, after = sum(before) / float(len(before)), sum(after) / float(len(after))
    if slope < 0:
        before, after, level = -before, -after, -level
    return before < after and before <= level + .5 and after >= level - .5


def int16_codes(raw):
    """Codes of little-endian int16 samples of an 8-bit converter (the high byte is the converter value)."""
    return bytes(raw[1::2]).translate(SIGNED_TO_CODE)


def nice_value(value):
    """Smallest value of the 1-2-5 series that is not smaller than value."""
    if value <= 0:
        return 1.0
    exponent = math.floor(math.log10(value))
    for step in (1, 2, 5, 10):
        candidate = step * 10.0 ** exponent
        if candidate >= value * (1 - 1e-9):
            return candidate
    return 10.0 ** (exponent + 1)


def rate_text(rate):
    if rate >= 1e9:
        return '%g GS/s' % round(rate / 1e9, 4)
    return '%g MS/s' % round(rate / 1e6, 4) if rate >= 1e6 else '%g kS/s' % round(rate / 1e3, 4)


def si_text(value, unit):
    if value == 0:
        return '0 ' + unit
    for factor, prefix in ((1, ''), (1e-3, 'm'), (1e-6, 'µ'), (1e-9, 'n')):
        if abs(value) >= factor * 0.9999:
            return '%g %s%s' % (round(value / factor, 6), prefix, unit)
    return '%g %s' % (value, unit)


class WaveChannel(object):
    """Shown samples of one channel. step: volts per code at the probe tip; detail: e.g. range or gain (text)."""

    def __init__(self, number, shown, scale, offset, probe, step, codes, detail=''):
        self.number, self.shown, self.scale, self.offset = number, shown, scale, offset
        self.probe, self.step, self.codes, self.detail = probe, step, codes, detail
        self.clipped = bool(codes) and (min(codes) == 0 or max(codes) == 255)
        count = len(codes)
        buckets = min(ENVELOPE, count)
        self.starts, self.lows, self.highs = [], [], []  # sample index, min/max volts per bucket
        for bucket in range(buckets):
            first, last = bucket * count // buckets, (bucket + 1) * count // buckets
            part = codes[first:last]
            self.starts.append(first)
            self.lows.append(self.volts(min(part)))
            self.highs.append(self.volts(max(part)))

    def volts(self, code):
        return (code - CENTER) * self.step


class Waveform(object):
    """One picture: channels (WaveChannel) of the shown samples, trigger in the middle of the screen.
    state: 'triggered', 'auto' (no edge, untriggered), 'forced', 'waiting' (Normal: old picture kept)."""

    def __init__(self, rate, scale, channels, state, trigger, captured, count):
        self.rate, self.scale, self.channels, self.state = rate, scale, channels, state
        self.trigger, self.captured, self.count = trigger, captured, count

    def time_of(self, index):
        """Time of a sample relative to the middle of the screen (trigger)."""
        return (index - self.count // 2) / self.rate

    def waiting(self):
        return Waveform(self.rate, self.scale, self.channels, 'waiting', self.trigger, self.captured, self.count)


def measure_codes(channel, rate):
    """[(label, value or None, unit)] like the SCPI measurements of the window (MEASUREMENTS)."""
    codes = channel.codes if channel is not None else b''
    if not codes:
        return [(label, None, unit) for label, unit in (('Frequenz', 'Hz'), ('Periode', 's'),
                                                         ('Spitze–Spitze', 'V'), ('Minimum', 'V'),
                                                         ('Maximum', 'V'))]
    low, high = min(codes), max(codes)
    frequency = period = None
    if high - low >= 4 * HYSTERESIS:
        found = list(edges(codes, (low + high) // 2))
        if len(found) >= 2:
            period = (found[-1] - found[0]) / float(len(found) - 1) / rate
            frequency = 1.0 / period
    return [('Frequenz', frequency, 'Hz'), ('Periode', period, 's'),
            ('Spitze–Spitze', (high - low) * channel.step, 'V'), ('Minimum', channel.volts(low), 'V'),
            ('Maximum', channel.volts(high), 'V')]


def waveform_png(wave, width=1000, height=560):
    """PNG of the waveform in the look of an oscilloscope screen (10 x 8 divisions), without text."""
    background, grid, axis = bytes.fromhex('091217'), bytes.fromhex('20343b'), bytes.fromhex('3a5560')
    pixels = bytearray(background * (width * height))

    def put(x, y, color):
        if 0 <= x < width and 0 <= y < height:
            index = (y * width + x) * 3
            pixels[index:index + 3] = color

    for number in range(11):
        x = min(width - 1, round(number * width / 10.0))
        for y in range(height):
            put(x, y, axis if number == 5 else grid)
    for number in range(9):
        y = min(height - 1, round(number * height / 8.0))
        for x in range(width):
            put(x, y, axis if number == 4 else grid)
    span = 10 * wave.scale
    for channel in wave.channels:
        if not channel.shown or not channel.starts:
            continue
        color = bytes.fromhex(PNG_COLORS[channel.number - 1])

        def row(volts):
            return round(height / 2.0 - (volts - channel.offset) / channel.scale * height / 8.0)

        previous = None
        for start, low, high in zip(channel.starts, channel.lows, channel.highs):
            x = round(width / 2.0 + wave.time_of(start) / span * width)
            top, bottom = row(high), row(low)
            if previous is not None:  # connect to the last column
                top, bottom = min(top, previous[1]), max(bottom, previous[0])
            for column in (x, x + 1):
                for y in range(max(0, top), min(height - 1, bottom) + 1):
                    put(column, y, color)
            previous = (row(high), row(low))
    rows = b''.join(b'\x00' + bytes(pixels[y * width * 3:(y + 1) * width * 3]) for y in range(height))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def demo_volts(channel, phase):
    """Signals of the demo devices at a phase (0…1 of a period): CH1 a 1 kHz square wave 0…3.3 V with RC edges,
    CH2 a 2.5 kHz sine ±1.5 V."""
    if channel == 0:
        return 3.3 * (1 - math.exp(-phase / .02)) if phase < .5 else 3.3 * math.exp(-(phase - .5) / .02)
    return 1.5 * math.sin(2 * math.pi * phase)


DEMO_FREQUENCIES = (1000.0, 2500.0)


class SampleScope(object):
    """Scope without SCPI that delivers samples, with the interface the window expects of a scope
    (CAN_ScopeDevice.Oscilloscope): profile, device, connect/disconnect, read_settings/apply_settings, action,
    screen, capture; additionally measure and the acquisition state running (Run/Single) for the window's
    continuous pictures (streaming). Subclasses: connect/disconnect, block(span, settings, trigger, force) ->
    (rate, [codes per channel], [step per channel], state, [detail per channel]) or None (no trigger yet),
    overview() -> (rate, [codes], [step]) with the full input range (Auto Scale)."""

    streaming = True
    DEFAULTS = DEFAULTS
    FILE_STEM = 'Scope'

    def __init__(self, profile):
        self.profile = profile
        self.device = None
        self.identity = self.resource = ''
        self.values = dict(self.DEFAULTS)
        self.running = self.single = self.force = False
        self.wave = None

    def _reset(self):
        self.running = self.single = self.force = False
        self.wave = None

    # ---- settings (kept here; used for the next picture)

    def number(self, key):
        return float(self.values[PREFIX + key])

    def read_settings(self, fields):
        return dict((field.command, field.decode(self.values[field.command])) for field in fields), []

    def apply_settings(self, changes):
        settings = self.profile.settings
        encoded = [(key, settings[key].encode(value)) for key, value in changes.items()]  # all checked first
        for key, value in encoded:
            self.values[key] = value.strip('"')
        return dict((key, settings[key].decode(self.values[key])) for key, _ in encoded), []

    def channel_settings(self, number):
        prefix = 'CHANnel%d:' % number
        return dict(shown=self.values[PREFIX + prefix + 'DISPlay'] not in ('0', 'OFF'),
                    scale=self.number(prefix + 'SCALe'), offset=self.number(prefix + 'OFFSet'),
                    probe=self.number(prefix + 'PROBe'),
                    coupling=self.values.get(PREFIX + prefix + 'COUPling', 'DC'))

    def trigger_settings(self):
        return dict(source=2 if self.values[PREFIX + 'TRIGger:SOURce'] == 'CH2' else 1,
                    slope=-1 if self.values[PREFIX + 'TRIGger:SLOPe'].upper().startswith('NEG') else 1,
                    level=self.number('TRIGger:LEVel'), sweep=self.values[PREFIX + 'TRIGger:SWEep'])

    def action(self, command):
        if command == 'RUN':
            self.running, self.single = True, False
        elif command == 'STOP':
            self.running = self.single = False
        elif command == 'SINGLE':
            self.running = self.single = True
        elif command == 'FORCE':
            self.force = True
        elif command == 'FINDLEVEL':
            self.find_level()
        elif command == 'AUTOSCALE':
            self.autoscale()
        return command

    # ---- pictures

    def screen(self):
        """Read one block and return the Waveform (also while stopped: "Bild aktualisieren")."""
        if self.device is None:
            raise RuntimeError(tr('Keine Verbindung zum Oszilloskop.'))
        scale = self.number('TIMebase:SCALe')
        settings = [self.channel_settings(number) for number in (1, 2)]
        trigger = self.trigger_settings()
        force, self.force = self.force, False
        result = self.block(10 * scale, settings, trigger, force)
        if result is None:  # Normal: no trigger yet
            if self.wave is None:
                return Waveform(1.0, scale, [], 'waiting', trigger, datetime.now().astimezone(), 2)
            return self.wave.waiting()
        rate, codes, steps, state, details = result
        channels = [WaveChannel(number, setting['shown'], setting['scale'], setting['offset'], setting['probe'],
                                step, data, detail)
                    for number, setting, step, data, detail in zip((1, 2), settings, steps, codes, details)]
        self.wave = Waveform(rate, scale, channels, state, trigger, datetime.now().astimezone(), len(codes[0]))
        if self.single:
            self.running = self.single = False
        return self.wave

    def _last_wave(self):
        return self.wave if self.wave is not None and self.wave.channels else self.screen()

    def measure(self, channel):
        """Measurements of 'CHANnel1'/'CHANnel2' in the last picture."""
        wave = self._last_wave()
        number = 2 if channel.endswith('2') else 1
        return measure_codes(wave.channels[number - 1] if wave.channels else None, wave.rate)

    def find_level(self):
        """Trigger level in the middle between minimum and maximum of the trigger source."""
        wave = self._last_wave()
        if wave.channels:
            channel = wave.channels[wave.trigger['source'] - 1]
            if channel.codes:
                middle = channel.volts((min(channel.codes) + max(channel.codes)) / 2.0)
                self.values[PREFIX + 'TRIGger:LEVel'] = '%.4g' % middle

    def autoscale(self):
        """Scale, offset, time base and trigger from a look at both channels with the full input range."""
        rate, samples, steps = self.overview()
        best = None
        for number, codes, step in zip((1, 2), samples, steps):
            prefix = PREFIX + 'CHANnel%d:' % number
            probe = self.number('CHANnel%d:PROBe' % number)
            low, high = min(codes), max(codes)
            middle = (low + high) / 2.0
            swing = (high - low) * step
            self.values[prefix + 'SCALe'] = '%g' % nice_value(max(swing / 6.0, 0.01 * probe))
            self.values[prefix + 'OFFSet'] = '%.4g' % ((middle - CENTER) * step if swing > 8 * step else 0)
            self.values[prefix + 'DISPlay'] = '1'
            if best is None or high - low > best[0]:
                best = (high - low, number, codes, int(round(middle)), (middle - CENTER) * step)
        swing, number, codes, middle, level = best
        self.values[PREFIX + 'TRIGger:SOURce'] = 'CH%d' % number
        self.values[PREFIX + 'TRIGger:LEVel'] = '%.4g' % level
        self.values[PREFIX + 'TRIGger:SWEep'] = 'AUTO'
        if PREFIX + 'ACQuire:SRATe' in self.values:
            self.values[PREFIX + 'ACQuire:SRATe'] = 'AUTO'
        found = list(edges(codes, middle)) if swing >= 4 * HYSTERESIS else []
        if len(found) >= 2:
            period = (found[-1] - found[0]) / float(len(found) - 1) / rate
            self.values[PREFIX + 'TIMebase:SCALe'] = '%g' % nice_value(3 * period / 10.0)
        else:
            self.values[PREFIX + 'TIMebase:SCALe'] = '0.001'

    # ---- files

    def capture(self, directory):
        """PNG (picture), TXT (settings) and CSV (samples in volts) of the last picture."""
        wave = self._last_wave()
        if not wave.channels:
            raise RuntimeError(tr('Noch kein Bild erfasst.'))
        captured = wave.captured
        folder = Path(directory).expanduser() / captured.strftime('Screenshots_%Y-%m-%d')
        folder.mkdir(parents=True, exist_ok=True)
        stem = '%s_%s' % (self.FILE_STEM, captured.strftime('%Y-%m-%d_%H-%M-%S_%f'))
        lines = ['%s – Bild und Einstellungen' % self.profile.model, 'Aufnahme: %s' % captured.isoformat(),
                 'Gerät: %s' % self.identity, '', 'Abtastrate: %s' % rate_text(wave.rate),
                 'Zeit / Division: %s' % si_text(wave.scale, 's'), 'Abtastwerte je Kanal: %d' % wave.count,
                 'Trigger: Kanal %(source)d, %(edge)s, Pegel %(level)g V, Sweep %(sweep)s, Zustand %(state)s' % dict(
                     wave.trigger, edge='steigend' if wave.trigger['slope'] > 0 else 'fallend', state=wave.state), '']
        for channel in wave.channels:
            lines.append('Kanal %d: %s, %s/div, Offset %g V, Tastkopf %gx%s%s' % (
                channel.number, 'an' if channel.shown else 'aus', si_text(channel.scale, 'V'), channel.offset,
                channel.probe, ', ' + channel.detail if channel.detail else '',
                ', übersteuert' if channel.clipped else ''))
        rows = ['time_s;ch1_V;ch2_V']
        first, second = wave.channels
        for index, (a, b) in enumerate(zip(first.codes, second.codes)):
            rows.append('%.9g;%.6g;%.6g' % (wave.time_of(index), first.volts(a), second.volts(b)))
        created = []
        try:
            for suffix, content in (('.png', waveform_png(wave)), ('.txt', '\n'.join(lines).encode('utf-8')),
                                    ('.csv', '\n'.join(rows).encode('utf-8'))):
                path = folder / (stem + suffix)
                with path.open('xb') as stream:
                    created.append(path)
                    stream.write(content)
        except Exception:
            for path in created:
                try:
                    path.unlink()
                except OSError:
                    pass
            raise
        return tuple(created)

    def console(self, command, binary=False):
        raise RuntimeError(tr('Dieses Oszilloskop versteht keine SCPI-Befehle.'))
