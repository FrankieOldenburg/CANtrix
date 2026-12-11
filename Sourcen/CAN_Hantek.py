"""Hantek 6022BE: USB-Oszilloskop (Cypress FX2) für das Fenster "Oszilloskop" (CAN_Oscilloscope.py).

Nur Standardbibliothek, Python 3.6; der USB-Zugriff braucht python-libusb1 (Modul usb1, kommt mit
python-can-usbtingo, sonst pip3 install --user libusb1) und libusb, erst beim Verbinden importiert.

Das Gerät hat keinen eigenen Speicher für Programme: Nach jedem Einstecken meldet es sich als 04b4:6022 (bzw.
04b5:6022 nach dem Hantek-Treiber) und braucht eine Firmware. Verwendet wird die von sigrok
(fx2lafw-hantek-6022be.fw aus sigrok-firmware-fx2lafw; PulseView bringt sie mit, find_firmware sucht dort). Sie
wird wie in libsigrok (ezusb.c) geladen: CPUCS (0xe600) = 1, Datei ab Adresse 0 in Blöcken mit Request 0xa0,
CPUCS = 0. Danach meldet sich das Gerät neu als 1d50:608e mit bcdDevice 0x0001 (Descriptor in der Firmware).

Protokoll wie im libsigrok-Treiber hantek-6xxx: Vendor-Requests (bmRequestType 0x40, wValue/wIndex 0, ein
Datenbyte) 0xe0/0xe1 Verstärkung Kanal 1/2 (1, 2, 5, 10: Vollausschlag ±5 V / Verstärkung), 0xe2 Abtastrate
(HANTEK_RATES), 0xe3 = 1 Start, 0 Stop (jeder Request hält die Abtastung an). Daten: Bulk-Endpoint 0x86, je
Abtastwert ein Byte Kanal 1 und ein Byte Kanal 2, vorzeichenlos, 128 = 0 V. Keine Kalibrierung (Offset-Fehler
von einigen Stufen möglich).

Trigger, Zeitbasis, Skalierung und Messungen rechnet CANtrix aus den Abtastwerten (Software-Trigger: erste Flanke
mit Hysterese HYSTERESIS ab der halben Bildbreite, dort steht sie in der Bildmitte). Gelesen wird je Bild ein
Block (start, verwerfen von FLUSH_BYTES, lesen, stop). Ab 24 MS/s reicht USB 2.0 nicht für beide Kanäle
dauerhaft; die Firmware verliert dann Abtastwerte zwischen den USB-Paketen.

DemoHantek ersetzt die USB-Verbindung durch DemoUsb (erzeugte Signale), alles andere läuft wie mit dem Gerät.
Nicht mit einem echten Gerät geprüft.
"""
import math
import os
import random
import re
import struct
import time
import zlib
from datetime import datetime
from pathlib import Path

from CAN_Language import tr
from CAN_ScopeProfiles import HANTEK6022BE, HANTEK_RATES

ORIGINAL_IDS = ((0x04b4, 0x6022), (0x04b5, 0x6022))  # (vendor, product) without the sigrok firmware
FIRMWARE_ID = (0x1d50, 0x608e, 0x0001)  # (vendor, product, bcdDevice) with fx2lafw-hantek-6022be.fw
FIRMWARE_NAME = 'fx2lafw-hantek-6022be.fw'
FIRMWARE_CHUNK = 4096
CPUCS = 0xe600
VENDOR_OUT = 0x40
REQUEST_FIRMWARE = 0xa0
GAIN_REQUESTS = (0xe0, 0xe1)
SAMPLERATE_REQUEST = 0xe2
START_REQUEST = 0xe3
ENDPOINT = 0x86
INTERFACE = 0
CONFIGURATION = 1
GAINS = (10, 5, 2, 1)  # full scale at the input: ±5 V / gain
CENTER = 128  # code of 0 V
FLUSH_BYTES = 2048  # discarded after the start (old data in the FIFOs)
READ_CHUNK = 1 << 20
MAX_WINDOW = 1 << 19  # samples per channel on the screen
MIN_CAPTURE = 1 << 14  # samples per channel read at least (trigger search)
AUTO_MAX_RATE = 16e6  # "Auto" stays below the rates where USB 2.0 loses data
HYSTERESIS = 3  # codes
ENVELOPE = 2000  # min/max pairs per channel for drawing
RENUMERATION_SECONDS = 5.0
ADDRESS = 'HANTEK6022BE'  # address field of the window for this device
DEFAULTS = {
    'HT:TIMebase:SCALe': '0.001', 'HT:ACQuire:SRATe': 'AUTO', 'HT:TRIGger:SWEep': 'AUTO',
    'HT:TRIGger:SOURce': 'CH1', 'HT:TRIGger:SLOPe': 'POSitive', 'HT:TRIGger:LEVel': '0',
    'HT:CHANnel1:DISPlay': '1', 'HT:CHANnel1:PROBe': '1', 'HT:CHANnel1:SCALe': '1', 'HT:CHANnel1:OFFSet': '0',
    'HT:CHANnel2:DISPlay': '1', 'HT:CHANnel2:PROBe': '1', 'HT:CHANnel2:SCALe': '1', 'HT:CHANnel2:OFFSet': '0',
}
PNG_COLORS = ('e9c93e', '8fbc51')  # channel colors of the saved picture (like the demo pictures of the devices)


class FirmwareMissing(RuntimeError):
    """The device needs the firmware and no file is known."""


def is_hantek(address):
    return address.strip().upper().replace(' ', '').startswith('HANTEK')


def import_usb1():
    try:
        import usb1
    except ImportError:
        raise RuntimeError(tr('Für das Hantek 6022BE wird python-libusb1 benötigt (pip3 install --user libusb1) '
                              'und libusb (macOS: brew install libusb).'))
    return usb1


# ---------------------------------------------------------------- firmware

def firmware_candidates():
    """Places where sigrok (PulseView, sigrok-cli, packages) keeps its firmware."""
    home = Path.home()
    folders = []
    if os.environ.get('SIGROK_FIRMWARE_DIR'):
        folders.append(Path(os.environ['SIGROK_FIRMWARE_DIR']))
    for applications in (Path('/Applications'), home / 'Applications'):
        folders.append(applications / 'PulseView.app' / 'Contents' / 'share' / 'sigrok-firmware')
    for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)')):
        if base:
            folders.extend(Path(base) / 'sigrok' / program / 'share' / 'sigrok-firmware'
                           for program in ('PulseView', 'sigrok-cli'))
    folders.extend((Path('/opt/homebrew/share/sigrok-firmware'), Path('/usr/local/share/sigrok-firmware'),
                    Path('/usr/share/sigrok-firmware'), home / '.local' / 'share' / 'sigrok-firmware'))
    return [folder / FIRMWARE_NAME for folder in folders]


def find_firmware():
    for path in firmware_candidates():
        if path.is_file():
            return str(path)
    return None


def parse_ihex(text):
    """Intel HEX -> [(address, bytes)] (data records only, checksums checked)."""
    blocks, base = [], 0
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            if not line.startswith(':'):
                raise ValueError()
            record = bytes.fromhex(line[1:])
        except ValueError:
            raise ValueError(tr('Firmware: Zeile %s ist kein Intel-HEX-Datensatz.') % number)
        if len(record) < 5 or len(record) != record[0] + 5 or sum(record) & 0xff:
            raise ValueError(tr('Firmware: Prüfsumme oder Länge in Zeile %s falsch.') % number)
        kind, address, data = record[3], (record[1] << 8) | record[2], record[4:-1]
        if kind == 0:
            address += base
            if blocks and blocks[-1][0] + len(blocks[-1][1]) == address:
                blocks[-1] = (blocks[-1][0], blocks[-1][1] + data)
            else:
                blocks.append((address, data))
        elif kind == 1:
            break
        elif kind == 2:
            base = int.from_bytes(data, 'big') << 4
        elif kind == 4:
            base = int.from_bytes(data, 'big') << 16
    return blocks


def read_firmware(path):
    """Chunks [(address, bytes)] of a firmware file (binary from address 0 as sigrok's .fw, or Intel HEX).
    Only the sigrok firmware of the 6022BE is accepted: its USB descriptor must announce 1d50:608e, 0x0001."""
    data = Path(path).read_bytes()
    if data[:1] == b':':
        blocks = parse_ihex(data.decode('ascii', 'replace'))
    else:
        blocks = [(0, data)]
    if not blocks or any(address + len(block) > 0x10000 for address, block in blocks):
        raise ValueError(tr('Firmware: leer oder größer als 64 KiB.'))
    image = b''.join(block for _, block in blocks)
    descriptor = struct.pack('<HHH', *FIRMWARE_ID)
    if not any(image[index + 8:index + 14] == descriptor for index in
               (match.start() for match in re.finditer(b'\x12\x01', image))):
        raise ValueError(tr('Die Datei ist nicht die sigrok-Firmware des Hantek 6022BE (%s).') % FIRMWARE_NAME)
    return [(address + offset, block[offset:offset + FIRMWARE_CHUNK]) for address, block in blocks
            for offset in range(0, len(block), FIRMWARE_CHUNK)]


def upload_firmware(usb1, device, chunks):
    """Load the firmware into the RAM of the FX2 (the device leaves the bus and comes back with FIRMWARE_ID)."""
    handle = device.open()
    try:
        try:
            handle.setConfiguration(CONFIGURATION)
        except usb1.USBError:
            pass
        handle.controlWrite(VENDOR_OUT, REQUEST_FIRMWARE, CPUCS, 0, b'\x01', 1000)
        for address, data in chunks:
            handle.controlWrite(VENDOR_OUT, REQUEST_FIRMWARE, address, 0, data, 1000)
        try:
            handle.controlWrite(VENDOR_OUT, REQUEST_FIRMWARE, CPUCS, 0, b'\x00', 1000)
        except usb1.USBError:
            pass  # the CPU starts and may disconnect before the answer
    finally:
        try:
            handle.close()
        except Exception:
            pass


def scan(context):
    """(devices with the firmware, devices without) on the bus."""
    loaded, original = [], []
    for device in context.getDeviceIterator(skip_on_error=True):
        ids = (device.getVendorID(), device.getProductID())
        if ids + (device.getbcdDevice(),) == FIRMWARE_ID:
            loaded.append(device)
        elif ids in ORIGINAL_IDS:
            original.append(device)
    return loaded, original


def device_text(device, loaded):
    return tr('Hantek 6022BE (USB %s-%s, %s)') % (
        device.getBusNumber(), device.getDeviceAddress(),
        tr('Firmware geladen') if loaded else tr('ohne Firmware'))


def hantek_devices():
    """Texts of the connected 6022BE ([] without usb1 or libusb)."""
    try:
        usb1 = import_usb1()
        context = usb1.USBContext()
        if hasattr(context, 'open'):
            context.open()
    except Exception:
        return []
    try:
        loaded, original = scan(context)
        return [device_text(device, True) for device in loaded] + \
            [device_text(device, False) for device in original]
    finally:
        context.close()


class UsbLink(object):
    """Open device: control requests and bulk reads. timeout: ms (set by the window)."""

    def __init__(self, context, handle):
        self.context, self.handle = context, handle
        self.timeout = 15000

    def control(self, request, value):
        self.handle.controlWrite(VENDOR_OUT, request, 0, 0, bytes((value,)), 1000)

    def read(self, length, timeout):
        return self.handle.bulkRead(ENDPOINT, length, timeout)

    def close(self):
        try:
            self.handle.releaseInterface(INTERFACE)
        except Exception:
            pass
        try:
            self.handle.close()
        finally:
            self.context.close()


# ---------------------------------------------------------------- samples

def choose_gain(scale, offset, probe):
    """Highest gain whose range holds the screen (±4 div around the offset) at the input."""
    need = (abs(offset) + 4 * scale) / probe
    for gain in GAINS:
        if 5.0 / gain >= need:
            return gain
    return GAINS[-1]


def volts_per_code(gain, probe):
    return 10.0 / gain / 256 * probe


def level_table(level, slope):
    """bytes.translate table: 0 = below, 2 = above the level (hysteresis), 1 between; falling swaps 0 and 2."""
    low, high = (0, 2) if slope > 0 else (2, 0)
    return bytes(low if code <= level - HYSTERESIS else high if code >= level + HYSTERESIS else 1
                 for code in range(256))


EDGE = re.compile(b'\x00\x01*\x02')


def edges(codes, level, slope=1, start=0):
    """Iterator over the indices where codes cross the level (with hysteresis) in the direction of slope."""
    marks = codes.translate(level_table(level, slope))
    for match in EDGE.finditer(marks, start):
        yield match.end() - 1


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


class WaveChannel(object):
    def __init__(self, number, shown, scale, offset, probe, gain, codes):
        self.number, self.shown, self.scale, self.offset = number, shown, scale, offset
        self.probe, self.gain, self.codes = probe, gain, codes
        self.step = volts_per_code(gain, probe)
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


def rate_text(rate):
    return '%g MS/s' % (rate / 1e6) if rate >= 1e6 else '%g kS/s' % (rate / 1e3)


def si_text(value, unit):
    if value == 0:
        return '0 ' + unit
    for factor, prefix in ((1, ''), (1e-3, 'm'), (1e-6, 'µ'), (1e-9, 'n')):
        if abs(value) >= factor * 0.9999:
            return '%g %s%s' % (round(value / factor, 6), prefix, unit)
    return '%g %s' % (value, unit)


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


# ---------------------------------------------------------------- picture file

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


# ---------------------------------------------------------------- device

class Hantek6022(object):
    """Hantek 6022BE with the interface the window expects of a scope (CAN_ScopeDevice.Oscilloscope):
    profile, device, connect/disconnect, read_settings/apply_settings, action, screen, capture; additionally
    measure and the acquisition state running (Run/Single) for the window's continuous pictures."""

    streaming = True

    def __init__(self):
        self.profile = HANTEK6022BE
        self.device = None
        self.identity = self.resource = ''
        self.firmware = None  # path, set by the window before connect
        self.values = dict(DEFAULTS)
        self.running = self.single = self.force = False
        self.wave = None
        self.sent = {}  # request -> value last sent

    # ---- connection

    def connect(self, address='', backend=None):
        usb1 = import_usb1()
        self.disconnect()
        context = usb1.USBContext()
        if hasattr(context, 'open'):
            context.open()
        try:
            loaded, original = scan(context)
            if not loaded:
                if not original:
                    raise RuntimeError(tr('Kein Hantek 6022BE gefunden. Ist es angeschlossen? (Windows: '
                                          'WinUSB-Treiber mit Zadig installieren.)'))
                if not self.firmware:
                    raise FirmwareMissing(tr('Das Hantek 6022BE braucht die Firmware %s (sigrok).') % FIRMWARE_NAME)
                upload_firmware(usb1, original[0], read_firmware(self.firmware))
                deadline = time.time() + RENUMERATION_SECONDS
                while not loaded and time.time() < deadline:
                    time.sleep(0.3)
                    loaded, _ = scan(context)
                if not loaded:
                    raise RuntimeError(tr('Das Hantek 6022BE hat sich nach dem Laden der Firmware nicht neu '
                                          'gemeldet. Bitte aus- und wieder einstecken.'))
            device = loaded[0]
            handle = device.open()
            try:
                try:
                    handle.setConfiguration(CONFIGURATION)
                except usb1.USBError:
                    pass  # already configured (macOS refuses a second time)
                handle.claimInterface(INTERFACE)
            except Exception:
                handle.close()
                raise
            self.resource = 'USB %s-%s' % (device.getBusNumber(), device.getDeviceAddress())
        except Exception:
            context.close()
            raise
        self.device = UsbLink(context, handle)
        return self._connected()

    def _connected(self):
        self.sent = {}
        self.running = self.single = self.force = False
        self.wave = None
        self.identity = 'Hantek,6022BE,%s,sigrok fx2lafw' % self.resource
        return self.identity

    def disconnect(self):
        device, self.device = self.device, None
        self.running = False
        if device is not None:
            device.close()

    # ---- settings (kept here; used for the next picture)

    def number(self, key):
        return float(self.values[key])

    def read_settings(self, fields):
        return dict((field.command, field.decode(self.values[field.command])) for field in fields), []

    def apply_settings(self, changes):
        settings = self.profile.settings
        encoded = [(key, settings[key].encode(value)) for key, value in changes.items()]  # all checked first
        for key, value in encoded:
            self.values[key] = value.strip('"')
        return dict((key, settings[key].decode(self.values[key])) for key, _ in encoded), []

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

    # ---- acquisition

    def plan(self):
        """(rate, request value, shown samples, read samples) of the current settings."""
        span = 10 * self.number('HT:TIMebase:SCALe')
        token = self.values['HT:ACQuire:SRATe']
        rates = [(rate, code) for _, rate, code in HANTEK_RATES]
        if token == 'AUTO':
            fitting = [(rate, code) for rate, code in rates if rate <= AUTO_MAX_RATE and rate * span <= MAX_WINDOW]
            rate, code = fitting[0] if fitting else rates[-1]
        else:
            rate, code = next(((rate, code) for rate, code in rates if str(code) == token), rates[-1])
        count = max(2, min(MAX_WINDOW, int(round(rate * span))))
        total = -(-max(2 * count, MIN_CAPTURE) // 256) * 256  # 2 bytes per sample, whole USB packets
        return rate, code, count, total

    def _send(self, request, value):
        if self.sent.get(request) != value:
            self.device.control(request, value)
            self.sent[request] = value

    def _channel_settings(self, number):
        prefix = 'HT:CHANnel%d:' % number
        scale, offset = self.number(prefix + 'SCALe'), self.number(prefix + 'OFFSet')
        probe = self.number(prefix + 'PROBe')
        return self.values[prefix + 'DISPlay'] not in ('0', 'OFF'), scale, offset, probe

    def acquire(self, rate, code, total, gains):
        """Samples of both channels (bytes, bytes) of one block."""
        link = self.device
        if link is None:
            raise RuntimeError(tr('Keine Verbindung zum Oszilloskop.'))
        for request, gain in zip(GAIN_REQUESTS, gains):
            self._send(request, gain)
        self._send(SAMPLERATE_REQUEST, code)
        timeout = int(max(link.timeout, 2 * total / rate * 1000 + 2000))
        self.sent.pop(START_REQUEST, None)
        link.control(START_REQUEST, 1)
        try:
            flushed = 0
            while flushed < FLUSH_BYTES:
                flushed += len(link.read(FLUSH_BYTES - flushed, timeout)) or FLUSH_BYTES
            data = bytearray()
            while len(data) < 2 * total:
                chunk = link.read(min(READ_CHUNK, 2 * total - len(data)), timeout)
                if not chunk:
                    raise TimeoutError(tr('Keine Daten vom Hantek 6022BE.'))
                data += chunk
        finally:
            link.control(START_REQUEST, 0)
        data = bytes(data[:2 * total])
        return data[0::2], data[1::2]

    def screen(self):
        """Read one block and return the Waveform (also while stopped: "Bild aktualisieren")."""
        rate, code, count, total = self.plan()
        settings = [self._channel_settings(number) for number in (1, 2)]
        gains = [choose_gain(scale, offset, probe) for _, scale, offset, probe in settings]
        samples = self.acquire(rate, code, total, gains)
        source = 1 if self.values['HT:TRIGger:SOURce'] == 'CH2' else 0
        slope = -1 if self.values['HT:TRIGger:SLOPe'].upper().startswith('NEG') else 1
        level = self.number('HT:TRIGger:LEVel')
        _, _, _, probe = settings[source]
        code_level = int(round(CENTER + level / volts_per_code(gains[source], probe)))
        start = None
        if not self.force and HYSTERESIS <= code_level <= 255 - HYSTERESIS:
            for index in edges(samples[source], code_level, slope, max(0, count // 2 - 1)):
                if index >= count // 2 and index - count // 2 + count <= total:
                    start = index - count // 2
                break
        if start is not None:
            state = 'triggered'
        elif self.force:
            state, start = 'forced', 0
        elif self.values['HT:TRIGger:SWEep'] == 'AUTO':
            state, start = 'auto', 0
        else:
            state = 'waiting'
        self.force = False
        trigger = dict(source=source + 1, slope=slope, level=level, sweep=self.values['HT:TRIGger:SWEep'])
        if state == 'waiting':
            if self.wave is None:
                return Waveform(rate, self.number('HT:TIMebase:SCALe'), [], state, trigger, datetime.now(), count)
            return self.wave.waiting()
        channels = [WaveChannel(number, shown, scale, offset, probe, gain, codes[start:start + count])
                    for number, (shown, scale, offset, probe), gain, codes in zip((1, 2), settings, gains, samples)]
        self.wave = Waveform(rate, self.number('HT:TIMebase:SCALe'), channels, state, trigger,
                             datetime.now().astimezone(), count)
        if self.single:
            self.running = self.single = False
        return self.wave

    def _last_wave(self):
        return self.wave if self.wave is not None and self.wave.channels else self.screen()

    def measure(self, channel):
        """Measurements of 'CHANnel1'/'CHANnel2' in the last picture."""
        wave = self._last_wave()
        number = 2 if channel.endswith('2') else 1
        return measure_codes(wave.channels[number - 1], wave.rate) if wave.channels else measure_codes(None, 1)

    def find_level(self):
        """Trigger level in the middle between minimum and maximum of the trigger source."""
        wave = self._last_wave()
        if wave.channels:
            channel = wave.channels[wave.trigger['source'] - 1]
            if channel.codes:
                middle = channel.volts((min(channel.codes) + max(channel.codes)) / 2.0)
                self.values['HT:TRIGger:LEVel'] = '%.4g' % middle

    def autoscale(self):
        """Scale, offset, time base and trigger from a look at both channels with the full input range."""
        rate, code = 1e6, 1
        total = 1 << 16
        first = self.acquire(rate, code, total, (1, 1))
        best = None
        for number, codes in zip((1, 2), first):
            prefix = 'HT:CHANnel%d:' % number
            probe = self.number(prefix + 'PROBe')
            step = volts_per_code(1, probe)
            low, high = min(codes), max(codes)
            middle = (low + high) / 2.0
            swing = (high - low) * step
            self.values[prefix + 'SCALe'] = '%g' % nice_value(max(swing / 6.0, 0.01 * probe))
            self.values[prefix + 'OFFSet'] = '%.4g' % ((middle - CENTER) * step if swing > 8 * step else 0)
            self.values[prefix + 'DISPlay'] = '1'
            if best is None or high - low > best[0]:
                best = (high - low, number, codes, int(round(middle)), (middle - CENTER) * step)
        _, number, codes, middle, level = best
        self.values['HT:TRIGger:SOURce'] = 'CH%d' % number
        self.values['HT:TRIGger:LEVel'] = '%.4g' % level
        self.values['HT:TRIGger:SWEep'] = 'AUTO'
        self.values['HT:ACQuire:SRATe'] = 'AUTO'
        found = list(edges(codes, middle)) if best[0] >= 4 * HYSTERESIS else []
        if len(found) >= 2:
            period = (found[-1] - found[0]) / float(len(found) - 1) / rate
            self.values['HT:TIMebase:SCALe'] = '%g' % nice_value(3 * period / 10.0)
        elif len(found) == 1 or not found:
            self.values['HT:TIMebase:SCALe'] = '0.001'

    # ---- files

    def capture(self, directory):
        """PNG (picture), TXT (settings) and CSV (samples in volts) of the last picture."""
        wave = self._last_wave()
        if not wave.channels:
            raise RuntimeError(tr('Noch kein Bild erfasst.'))
        captured = wave.captured if wave.captured.tzinfo else wave.captured.astimezone()
        folder = Path(directory).expanduser() / captured.strftime('Screenshots_%Y-%m-%d')
        folder.mkdir(parents=True, exist_ok=True)
        stem = 'Hantek6022BE_%s' % captured.strftime('%Y-%m-%d_%H-%M-%S_%f')
        lines = ['Hantek 6022BE – Bild und Einstellungen', 'Aufnahme: %s' % captured.isoformat(),
                 'Gerät: %s' % self.identity, '', 'Abtastrate: %s' % rate_text(wave.rate),
                 'Zeit / Division: %s' % si_text(wave.scale, 's'), 'Abtastwerte je Kanal: %d' % wave.count,
                 'Trigger: Kanal %(source)d, %(edge)s, Pegel %(level)g V, Sweep %(sweep)s, Zustand %(state)s' % dict(
                     wave.trigger, edge='steigend' if wave.trigger['slope'] > 0 else 'fallend', state=wave.state), '']
        for channel in wave.channels:
            lines.append('Kanal %d: %s, %s/div, Offset %g V, Tastkopf %gx, Verstärkung %d%s' % (
                channel.number, 'an' if channel.shown else 'aus', si_text(channel.scale, 'V'), channel.offset,
                channel.probe, channel.gain, ', übersteuert' if channel.clipped else ''))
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
        raise RuntimeError(tr('Das Hantek 6022BE versteht keine SCPI-Befehle.'))


# ---------------------------------------------------------------- demo

class DemoUsb(object):
    """Stands in for UsbLink: CH1 a 1 kHz square wave 0…3.3 V with rounded edges, CH2 a 2.5 kHz sine ±1.5 V."""

    def __init__(self):
        self.timeout = 15000
        self.gains = {0xe0: 1, 0xe1: 1}
        self.code = 1
        self.position = 0
        self.patterns = {}
        self.random = random.Random(6022)

    def control(self, request, value):
        if request in self.gains:
            if value not in GAINS:
                raise ValueError('gain %r' % value)
            self.gains[request] = value
        elif request == SAMPLERATE_REQUEST:
            if value not in [code for _, _, code in HANTEK_RATES]:
                raise ValueError('rate %r' % value)
            self.code = value
        elif request == START_REQUEST and value == 1:
            self.position = self.random.randrange(1 << 30)  # signals and acquisition are not in step

    def _pattern(self, channel, rate, gain):
        key = (channel, rate, gain)
        if key not in self.patterns:
            frequency = 1000.0 if channel == 0 else 2500.0
            length = int(round(rate / frequency))
            values = []
            for index in range(length):
                phase = index / float(length)
                if channel == 0:  # RC edges with a time constant of 2 % of the period
                    volts = 3.3 * (1 - math.exp(-phase / .02)) if phase < .5 else 3.3 * math.exp(-(phase - .5) / .02)
                else:
                    volts = 1.5 * math.sin(2 * math.pi * phase)
                code = CENTER + volts / (10.0 / gain) * 256 + self.random.uniform(-1, 1)
                values.append(min(255, max(0, int(round(code)))))
            self.patterns[key] = bytes(values)
        return self.patterns[key]

    def read(self, length, timeout):
        rate = next(rate for _, rate, code in HANTEK_RATES if code == self.code)
        count = length // 2
        out = bytearray(2 * count)
        for channel, request in enumerate(GAIN_REQUESTS):
            pattern = self._pattern(channel, rate, self.gains[request])
            start = self.position % len(pattern)
            repeated = pattern * ((start + count) // len(pattern) + 1)
            out[channel::2] = repeated[start:start + count]
        self.position += count
        return bytes(out)

    def close(self):
        pass


class DemoHantek(Hantek6022):
    """The 6022BE without hardware (demo mode of the window)."""

    def connect(self, address='', backend=None):
        self.disconnect()
        self.device = DemoUsb()
        self.resource = 'DEMO'
        return self._connected()
