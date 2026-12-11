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

Trigger, Zeitbasis, Skalierung, Messungen und Speichern macht SampleScope (CAN_ScopeSamples.py); hier nur das
Gerät und der Software-Trigger (erste Flanke ab der halben Bildbreite, dort steht sie in der Bildmitte). Gelesen
wird je Bild ein Block (start, verwerfen von FLUSH_BYTES, lesen, stop). Ab 24 MS/s reicht USB 2.0 nicht für beide Kanäle
dauerhaft; die Firmware verliert dann Abtastwerte zwischen den USB-Paketen.

DemoHantek ersetzt die USB-Verbindung durch DemoUsb (erzeugte Signale), alles andere läuft wie mit dem Gerät.
Nicht mit einem echten Gerät geprüft.
"""
import os
import random
import re
import struct
import time
from pathlib import Path

from CAN_Language import tr
from CAN_ScopeProfiles import HANTEK6022BE, HANTEK_RATES
from CAN_ScopeSamples import CENTER, DEFAULTS, MAX_WINDOW, PREFIX, SampleScope, demo_volts, DEMO_FREQUENCIES, \
    level_code, software_trigger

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
FLUSH_BYTES = 2048  # discarded after the start (old data in the FIFOs)
READ_CHUNK = 1 << 20
MIN_CAPTURE = 1 << 14  # samples per channel read at least (trigger search)
AUTO_MAX_RATE = 16e6  # "Auto" stays below the rates where USB 2.0 loses data
RENUMERATION_SECONDS = 5.0
ADDRESS = 'HANTEK6022BE'  # address field of the window for this device
HANTEK_DEFAULTS = dict(DEFAULTS, **{PREFIX + 'ACQuire:SRATe': 'AUTO'})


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


# ---------------------------------------------------------------- device

def choose_gain(scale, offset, probe):
    """Highest gain whose range holds the screen (±4 div around the offset) at the input."""
    need = (abs(offset) + 4 * scale) / probe
    for gain in GAINS:
        if 5.0 / gain >= need:
            return gain
    return GAINS[-1]


def volts_per_code(gain, probe):
    return 10.0 / gain / 256 * probe


class Hantek6022(SampleScope):
    """Hantek 6022BE (SampleScope): gain and sample rate on the device, software trigger."""

    DEFAULTS = HANTEK_DEFAULTS
    FILE_STEM = 'Hantek6022BE'

    def __init__(self):
        SampleScope.__init__(self, HANTEK6022BE)
        self.firmware = None  # path, set by the window before connect
        self.sent = {}  # request -> value last sent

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
                try:
                    chunks = read_firmware(self.firmware)
                except (OSError, ValueError) as error:
                    raise FirmwareMissing(str(error))
                upload_firmware(usb1, original[0], chunks)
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
        self._reset()
        self.sent = {}
        self.identity = 'Hantek,6022BE,%s,sigrok fx2lafw' % self.resource
        return self.identity

    def disconnect(self):
        device, self.device = self.device, None
        self.running = False
        if device is not None:
            device.close()

    # ---- acquisition

    def plan(self, span):
        """(rate, request value, shown samples, read samples) for the picture width span (s)."""
        token = self.values[PREFIX + 'ACQuire:SRATe']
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

    def acquire(self, rate, code, total, gains):
        """Samples of both channels (bytes, bytes) of one block."""
        link = self.device
        if link is None:
            raise RuntimeError(tr('Keine Verbindung zum Oszilloskop.'))
        for request, gain in zip(GAIN_REQUESTS, gains):
            self._send(request, gain)
        self._send(SAMPLERATE_REQUEST, code)
        timeout = int(max(link.timeout, 2 * total / rate * 1000 + 2000))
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

    def block(self, span, settings, trigger, force):
        rate, code, count, total = self.plan(span)
        gains = [choose_gain(setting['scale'], setting['offset'], setting['probe']) for setting in settings]
        steps = [volts_per_code(gain, setting['probe']) for gain, setting in zip(gains, settings)]
        samples = self.acquire(rate, code, total, gains)
        source = trigger['source'] - 1
        start = None if force else software_trigger(samples[source], count,
                                                    level_code(trigger['level'], steps[source]), trigger['slope'])
        if start is not None:
            state = 'triggered'
        elif force:
            state, start = 'forced', 0
        elif trigger['sweep'] == 'AUTO':
            state, start = 'auto', 0
        else:
            return None
        return (rate, [codes[start:start + count] for codes in samples], steps, state,
                [tr('Verstärkung %s') % gain for gain in gains])

    def overview(self):
        rate, total = 1e6, 1 << 16
        samples = self.acquire(rate, 1, total, (1, 1))
        return rate, samples, [volts_per_code(1, self.number('CHANnel%d:PROBe' % number)) for number in (1, 2)]


# ---------------------------------------------------------------- demo

class DemoUsb(object):
    """Stands in for UsbLink with the signals of demo_volts."""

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
            length = int(round(rate / DEMO_FREQUENCIES[channel]))
            values = []
            for index in range(length):
                volts = demo_volts(channel, index / float(length))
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
