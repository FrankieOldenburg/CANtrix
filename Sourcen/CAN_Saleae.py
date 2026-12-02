"""Saleae Logic (Logic 8, Logic Pro 8, Logic Pro 16): Exporte der Software Logic 2 lesen und über deren
Automation-Schnittstelle aufzeichnen.

Lesen (nur Standardbibliothek, Python 3.6): "Export Raw Data" von Logic 2 als Binär- (`digital_N.bin`,
`analog_N.bin`, Format Version 0 und 1, little-endian) oder CSV-Dateien (`digital.csv`: eine Zeile je Flanke,
`analog.csv`: eine Zeile je Abtastwert). Digitale Kanäle bestehen dort aus Flankenzeiten, analoge aus Spannungen
mit eigener Abtastrate; `combine` legt alles auf eine gemeinsame Abtastrate wie in einer Sigrok-Datei.

Binärformat (www.saleae.com/support, "Binary export format - Logic 2"): Kopf `<SALEAE>`, int32 Version, int32 Typ
(0 digital, 1 analog). Digital v0: uint32 Anfangszustand, double Beginn, double Ende, uint64 Anzahl, double[] Zeiten.
Analog v0: double Beginn, uint64 Abtastrate, uint64 Downsample, uint64 Anzahl, float[] Volt. Version 1 enthält
mehrere Abschnitte (uint64 Anzahl): digital je Abschnitt uint32 Anfangszustand, double Abtastrate, double Beginn,
double Ende, uint64 Anzahl, double[] Zeiten; analog je Abschnitt double Beginn, double Triggerzeit, double Abtastrate,
int64 Downsample, uint64 Anzahl, float[] Volt.

Aufzeichnen braucht das Paket `logic2-automation` (erst bei Bedarf importiert) und ein laufendes Logic 2 mit
eingeschalteter Automation (Port 10430). Nur gegen eine nachgebildete Automation-Schnittstelle geprüft.
"""
import csv
import math
import os
import re
import shutil
import struct
import sys
import tempfile
from array import array

from CAN_Language import tr
from CAN_SigrokPico import MAX_BYTES, MAX_SAMPLES, write_sigrok

DIGITAL = ['D%d' % number for number in range(16)]  # named like the channels in Logic 2 (Channel 0 … 15)
ANALOG = ['A%d' % number for number in range(16)]
AUTOMATION_PORT = 10430
# Digital sample rates offered for recording; Logic 2 accepts only the rates it shows for the enabled channels,
# so a rejected rate is replaced by the next lower one.
DIGITAL_RATES = [500000000, 250000000, 125000000, 100000000, 50000000, 25000000, 12500000, 10000000, 6250000,
                 5000000, 3125000, 2000000, 1000000]
ANALOG_RATES = [50000000, 12500000, 6250000, 3125000, 1562500, 781250, 390625]
AUTO_RATE = 50000000
THRESHOLDS = ['Auto', '1.2', '1.8', '3.3']  # volts, Logic Pro 8/16 only
MAGIC = b'<SALEAE>'
MIN_GRID_RATE = 10000000  # exports without a sample rate: at least this, so that CAN can still be decoded


# ---------------------------------------------------------------- binary export

class Digital(object):
    """One digital channel: chunks [(initial state, begin, end, transition times, sample rate or None)]."""

    def __init__(self, name, chunks):
        self.name, self.chunks = name, chunks

    def begin(self):
        return min(chunk[1] for chunk in self.chunks)

    def end(self):
        return max(chunk[2] for chunk in self.chunks)


class Analog(object):
    """One analog channel: waveforms [(begin, sample rate after downsampling, array 'f' of volts)]."""

    def __init__(self, name, waves):
        self.name, self.waves = name, waves

    def begin(self):
        return min(wave[0] for wave in self.waves)

    def end(self):
        return max(begin + len(values) / rate for begin, rate, values in self.waves)

    def rate(self):
        return max(wave[1] for wave in self.waves)


def _floats(data, offset, count, code):
    values = array(code)
    size = values.itemsize
    values.frombytes(data[offset:offset + count * size])
    if len(values) != count:
        raise ValueError(tr('Die Saleae-Datei ist unvollständig.'))
    if sys.byteorder != 'little':
        values.byteswap()
    return values, offset + count * size


def read_binary(path, name=None):
    """One channel file of the binary export: Digital or Analog."""
    with open(path, 'rb') as handle:
        data = handle.read()
    if data[:8] != MAGIC or len(data) < 16:
        raise ValueError(tr('Keine Saleae-Binärdatei: %s') % os.path.basename(path))
    version, kind = struct.unpack_from('<ii', data, 8)
    if version not in (0, 1) or kind not in (0, 1):
        raise ValueError(tr('Nicht unterstützte Version der Saleae-Binärdatei: %s') % os.path.basename(path))
    offset = 16
    try:
        if kind == 0:
            chunks = []
            if version == 0:
                state, begin, end, count = struct.unpack_from('<IddQ', data, offset)
                times, offset = _floats(data, offset + 28, count, 'd')
                chunks.append((state & 1, begin, end, times, None))
            else:
                (total,) = struct.unpack_from('<Q', data, offset)
                offset += 8
                for _ in range(total):
                    state, rate, begin, end, count = struct.unpack_from('<IdddQ', data, offset)
                    times, offset = _floats(data, offset + 36, count, 'd')
                    chunks.append((state & 1, begin, end, times, rate or None))
            if not chunks:
                raise ValueError(tr('Die Saleae-Datei enthält keine Messdaten.'))
            return Digital(name or 'D', chunks)
        waves = []
        if version == 0:
            begin, rate, downsample, count = struct.unpack_from('<dQQQ', data, offset)
            values, offset = _floats(data, offset + 32, count, 'f')
            waves.append((begin, rate / float(downsample or 1), values))
        else:
            (total,) = struct.unpack_from('<Q', data, offset)
            offset += 8
            for _ in range(total):
                begin, _trigger, rate, downsample, count = struct.unpack_from('<dddqQ', data, offset)
                values, offset = _floats(data, offset + 40, count, 'f')
                waves.append((begin, rate / float(downsample or 1), values))
        waves = [wave for wave in waves if len(wave[2]) and wave[1] > 0]
        if not waves:
            raise ValueError(tr('Die Saleae-Datei enthält keine Messdaten.'))
        return Analog(name or 'A', waves)
    except struct.error:
        raise ValueError(tr('Die Saleae-Datei ist unvollständig.'))


def binary_files(folder):
    """{('digital'|'analog', number): path} of the channel files of a binary export in folder."""
    found = {}
    for entry in os.listdir(folder):
        match = re.fullmatch(r'(digital|analog)_(\d+)\.bin', entry, re.I)
        if match:
            found[(match.group(1).lower(), int(match.group(2)))] = os.path.join(folder, entry)
    return found


def read_binary_export(folder, rate=None):
    """All channel files of a binary export folder, combined (see combine)."""
    files = binary_files(folder)
    if not files:
        raise ValueError(tr('Im Ordner liegen keine Saleae-Exportdateien (digital_N.bin, analog_N.bin).'))
    channels = []
    for (kind, number), path in sorted(files.items(), key=lambda item: (item[0][0] != 'analog', item[0][1])):
        channels.append(read_binary(path, ('D%d' if kind == 'digital' else 'A%d') % number))
    return combine(channels, rate)


# ---------------------------------------------------------------- CSV export

def _channel_names(headers, prefix):
    """Names and labels of the CSV columns: "Channel 3" gives D3/A3, another name keeps its column index and
    becomes the label."""
    result = []
    for index, header in enumerate(headers):
        header = header.strip()
        match = re.fullmatch(r'(?:Channel|Kanal|Ch)\s*(\d+)', header, re.I)
        if match:
            result.append(('%s%d' % (prefix, int(match.group(1))), ''))
        else:
            result.append(('%s%d' % (prefix, index), header))
    return result


def read_csv_export(path, rate=None):
    """digital.csv and/or analog.csv of Logic 2 (the other one is taken from the same folder if it is there)."""
    folder = os.path.dirname(path)
    paths = [path]
    for other in ('digital.csv', 'analog.csv'):
        candidate = os.path.join(folder, other)
        if os.path.basename(path).lower() in ('digital.csv', 'analog.csv') and os.path.isfile(candidate) \
                and os.path.normcase(os.path.abspath(candidate)) != os.path.normcase(os.path.abspath(path)):
            paths.append(candidate)
    channels, labels = [], {}
    for current in paths:
        found, found_labels = _read_csv(current)
        channels += found
        labels.update(found_labels)
    result = combine(channels, rate)
    result['labels'] = labels
    return result


def _read_csv(path):
    with open(path, newline='', encoding='utf-8-sig', errors='replace') as handle:
        rows = csv.reader(handle)
        headers = next(rows, None)
        if not headers:
            raise ValueError(tr('Die CSV-Datei ist leer: %s') % os.path.basename(path))
        lowered = [header.strip().lower() for header in headers]
        if 'time [s]' not in lowered:
            raise ValueError(tr('Keine Saleae-CSV-Datei (Spalte "Time [s]" fehlt): %s') % os.path.basename(path))
        time_column = lowered.index('time [s]')
        columns = [index for index, header in enumerate(lowered) if header not in ('time [s]', 'trigger [s]')]
        times, values = [], [[] for _ in columns]
        for row in rows:
            if len(row) <= time_column or not row[time_column].strip():
                continue
            times.append(float(row[time_column]))
            for slot, index in enumerate(columns):
                values[slot].append(row[index].strip() if index < len(row) else '')
    if not times:
        raise ValueError(tr('Die CSV-Datei enthält keine Messdaten: %s') % os.path.basename(path))
    base = os.path.basename(path).lower()
    if 'trigger [s]' in lowered or base.startswith('analog'):
        digital = False
    elif base.startswith('digital'):
        digital = True
    else:
        digital = all(cell in ('0', '1', 'X', 'x', '') for column in values for cell in column[:200])
    names = _channel_names([headers[index] for index in columns], 'D' if digital else 'A')
    channels, labels = [], {}
    for (name, label), column in zip(names, values):
        labels[name] = label
        if digital:
            channels.append(Digital(name, _csv_chunks(times, column)))
        else:
            numbers = array('f', (float(cell) if cell else math.nan for cell in column))
            step = (times[-1] - times[0]) / (len(times) - 1) if len(times) > 1 else 1e-6
            channels.append(Analog(name, [(times[0], 1.0 / step, numbers)]))
    return channels, labels


def _csv_chunks(times, column):
    """A digital column of the CSV export (one row per change of any channel): one chunk with its transitions."""
    state = None
    initial = 0
    changes = array('d')
    for time, cell in zip(times, column):
        if cell not in ('0', '1'):
            continue
        level = int(cell)
        if state is None:
            initial = level
        elif level != state:
            changes.append(time)
        state = level
    return [(initial, times[0], times[-1], changes, None)]


# ---------------------------------------------------------------- common sample rate

def _nice_rates():
    rates = set()
    for exponent in range(2, 9):
        for mantissa in (1, 1.25, 1.5625, 2, 2.5, 3.125, 4, 5, 6.25, 7.8125, 8):
            value = mantissa * 10 ** exponent
            if value == int(value) and value <= 500000000:
                rates.add(int(value))
    return sorted(rates | set(DIGITAL_RATES) | set(ANALOG_RATES))


NICE_RATES = _nice_rates()


def grid_rate(times):
    """Lowest common rate on whose sample grid all transition times lie (Logic 2 exports exact sample times), so the
    levels are shown without loss; None when there are too few transitions."""
    if len(times) < 2:
        return None
    first = times[0]
    probe = [times[index] - first for index in range(1, min(len(times), 20000))]
    for rate in NICE_RATES:
        if all(abs(offset * rate - round(offset * rate)) < 1e-3 for offset in probe):
            return rate
    smallest = min((b - a for a, b in zip(times, times[1:]) if b > a), default=None)
    return int(round(1.0 / smallest)) if smallest else None


def _levels(channel, start, rate, count):
    """Levels (bytes 0/1) of a Digital on the sample grid; a gap between chunks keeps the last level."""
    out = bytearray(count)
    fill = (b'\x00', b'\x01')
    for initial, begin, _end, times, _rate in sorted(channel.chunks, key=lambda chunk: chunk[1]):
        state = initial
        position = max(0, min(count, int(round((begin - start) * rate))))
        for time in times:
            index = max(0, min(count, int(round((time - start) * rate))))
            if index > position:
                out[position:index] = fill[state] * (index - position)
                position = index
            state ^= 1
        if position < count:
            out[position:count] = fill[state] * (count - position)  # until the next chunk or the end
    return bytes(out)


def _resample(channel, start, rate, count):
    """Volts of an Analog on the sample grid (each value holds until the next one)."""
    out = array('f', bytes(4 * count))
    for begin, source_rate, values in sorted(channel.waves, key=lambda wave: wave[0]):
        first = max(0, min(count, int(round((begin - start) * rate))))
        factor = rate / source_rate
        length = min(count - first, int(round(len(values) * factor)))
        if length <= 0:
            continue
        whole = int(round(factor))
        if abs(factor - whole) < 1e-9 and whole >= 1:  # repeat every value: per byte column in C
            raw = values[:(length + whole - 1) // whole].tobytes()
            block = bytearray(len(raw) * whole)
            for repeat in range(whole):
                for byte in range(4):
                    block[repeat * 4 + byte::4 * whole] = raw[byte::4]
            piece = array('f', bytes(block[:4 * length]))
        elif factor < 1 and abs(1 / factor - round(1 / factor)) < 1e-9:  # every n-th value
            piece = values[::int(round(1 / factor))][:length]
        else:
            piece = array('f', (values[min(len(values) - 1, int(index / factor))] for index in range(length)))
        length = min(length, len(piece))
        out[first:first + length] = piece[:length]  # same length: the array keeps its size
        if first + length < count:  # hold the last value until the next waveform
            out[first + length:count] = array('f', [values[-1]]) * (count - first - length)
    return out


def combine(channels, rate=None):
    """Digital and Analog channels on one sample grid like in a Sigrok file: {'rate', 'digital': [(name, levels)],
    'analog': [(name, array 'f')], 'truncated'}. rate: known digital sample rate (else from the data)."""
    digital = [channel for channel in channels if isinstance(channel, Digital)]
    analog = [channel for channel in channels if isinstance(channel, Analog)]
    if not digital and not analog:
        raise ValueError(tr('Die Saleae-Datei enthält keine Messdaten.'))
    rates = [rate] if rate and digital else []
    for channel in digital:
        if not rates:
            rates += [chunk[4] for chunk in channel.chunks if chunk[4]]
    start = min(channel.begin() for channel in digital + analog)
    end = max(channel.end() for channel in digital + analog)
    duration = max(end - start, 0.0)
    width = len(digital) + 4 * len(analog)
    limit = min(MAX_SAMPLES, MAX_BYTES // max(1, width))
    if digital and not rates:  # all transitions together, so every channel lies on the grid
        found = grid_rate(sorted(time for channel in digital for chunk in channel.chunks
                                 for time in chunk[3][:20000]))
        if found:  # a whole multiple stays on the grid; finer for the CAN decoder if the memory allows
            factor = max(1, int(math.ceil(MIN_GRID_RATE / float(found))))
            while factor > 1 and duration * found * factor > limit:
                factor -= 1
            rates.append(found * factor)
    rates += [channel.rate() for channel in analog]
    common = max(rates) if rates else (int(min(1000000, 1000000 / duration)) if duration > 0 else 1000)
    common = max(1, int(round(common)))
    count = int(round(duration * common)) + 1
    truncated = count > limit
    count = min(count, limit)
    return {'rate': common, 'truncated': truncated,
            'digital': [(channel.name, _levels(channel, start, common, count)) for channel in digital],
            'analog': [(channel.name, _resample(channel, start, common, count)) for channel in analog]}


def read_export(path, rate=None):
    """A Logic 2 export chosen in the file dialog: a .bin file (the whole folder is read) or a .csv file."""
    if path.lower().endswith('.csv'):
        return read_csv_export(path, rate)
    result = read_binary_export(os.path.dirname(path) or '.', rate)
    result['labels'] = {}
    return result


def is_export(path):
    name = os.path.basename(path).lower()
    return name.endswith('.csv') or re.fullmatch(r'(digital|analog)_\d+\.bin', name) is not None


def export_to_sigrok(source, path, rate=None):
    """Reads a Logic 2 export and writes it as Sigrok file; returns notes."""
    data = read_export(source, rate)
    labels = data.get('labels', {})
    full = lambda name: ('%s %s' % (name, labels.get(name, ''))).strip()
    write_sigrok(path, data['rate'], [(full(name), levels) for name, levels in data['digital']],
                 [(full(name), values) for name, values in data['analog']])
    return [tr('Die Aufzeichnung wurde gekürzt (zu viele Daten).')] if data['truncated'] else []


# ---------------------------------------------------------------- recording

def _automation():
    try:
        from saleae import automation
    except ImportError:
        raise RuntimeError(tr('Für Saleae Logic fehlt das Paket logic2-automation (Installation: '
                              'pip3 install --user logic2-automation). Dazu muss Logic 2 laufen und unter '
                              '"Preferences" die Automation eingeschaltet sein.'))
    return automation


def _text(error):
    return str(error).strip() or error.__class__.__name__


class SaleaeRecording(object):
    """One recording with Logic 2: the constructor starts it (manual capture), stop() ends it, exports the raw data
    and writes the Sigrok file."""

    def __init__(self, channels, rate, threshold=None):
        """channels: names out of DIGITAL and ANALOG; rate: digital sample rate (analog: chosen to fit)."""
        automation = _automation()
        self.digital = [number for number, name in enumerate(DIGITAL) if name in channels]
        self.analog = [number for number, name in enumerate(ANALOG) if name in channels]
        if not self.digital and not self.analog:
            raise RuntimeError(tr('Es ist kein Kanal gewählt.'))
        self.notes = []
        self.error = None
        self.capture = None
        try:
            self.manager = automation.Manager.connect(port=AUTOMATION_PORT, connect_timeout_seconds=5.0)
        except Exception as error:
            raise RuntimeError(tr('Keine Verbindung zu Logic 2 (%s). Logic 2 starten und unter "Preferences" die '
                                  'Automation einschalten (Port %d).') % (_text(error), AUTOMATION_PORT))
        try:
            device = self._device(automation)
            self._start(automation, device, rate, threshold)
        except Exception:
            self.close()
            raise

    def _device(self, automation):
        types = automation.DeviceType
        usable = (types.LOGIC_8, types.LOGIC_PRO_8, types.LOGIC_PRO_16)
        devices = [device for device in self.manager.get_devices() if device.device_type in usable]
        if not devices:
            devices = [device for device in self.manager.get_devices(include_simulation_devices=True)
                       if device.device_type in usable]
            if devices:
                self.notes.append(tr('Kein Saleae-Gerät angeschlossen: aufgezeichnet wurde mit der Simulation von '
                                     'Logic 2.'))
        if not devices:
            raise RuntimeError(tr('Logic 2 meldet kein Logic 8, Logic Pro 8 oder Logic Pro 16.'))
        device = next((device for device in devices if device.device_type == types.LOGIC_PRO_16), devices[0])
        count = 16 if device.device_type == types.LOGIC_PRO_16 else 8
        if max(self.digital + self.analog) >= count:
            raise RuntimeError(tr('Das Gerät hat nur die Kanäle 0 bis %d.') % (count - 1))
        return device

    def _start(self, automation, device, rate, threshold):
        """Starts with the wished rate; Logic 2 rejects rates it does not offer for the channels, then the next
        lower ones are tried."""
        digital_rates = [rate] + [value for value in DIGITAL_RATES if value < rate] if self.digital else [None]
        last = None
        for digital_rate in digital_rates:
            fitting = ANALOG_RATES if digital_rate is None else \
                [value for value in ANALOG_RATES if value <= digital_rate and digital_rate % value == 0] + \
                [value for value in ANALOG_RATES if value <= digital_rate and digital_rate % value]
            for analog_rate in (fitting if self.analog else [None]):
                configuration = automation.LogicDeviceConfiguration(
                    enabled_digital_channels=self.digital, enabled_analog_channels=self.analog,
                    digital_sample_rate=digital_rate, analog_sample_rate=analog_rate,
                    digital_threshold_volts=threshold)
                try:
                    self.capture = self.manager.start_capture(
                        device_id=device.device_id, device_configuration=configuration,
                        capture_configuration=automation.CaptureConfiguration(
                            capture_mode=automation.ManualCaptureMode()))
                except automation.InvalidRequestError as error:
                    last = error
                    continue
                self.rate = digital_rate
                if digital_rate is not None and digital_rate != rate:
                    self.notes.append(tr('Logic 2 bietet %s MHz für diese Kanäle nicht an; aufgezeichnet wurde mit '
                                         '%s MHz.') % ('%g' % (rate / 1e6), '%g' % (digital_rate / 1e6)))
                return
        raise RuntimeError(tr('Logic 2 hat die Aufzeichnung abgelehnt: %s') % _text(last))

    def finished(self):
        """The end of a manual capture is reported only by stop()."""
        return False

    def stop(self, path):
        """Ends the recording and writes it to path; returns a list of notes."""
        folder = tempfile.mkdtemp(prefix='cansaleae')
        try:
            try:
                self.capture.stop()
            except Exception as error:  # e.g. the buffer was full: the data so far can still be exported
                self.notes.append(tr('Logic 2 meldet: %s') % _text(error))
            self.capture.export_raw_data_binary(folder, digital_channels=self.digital, analog_channels=self.analog)
            files = binary_files(folder)
            if not files:
                raise RuntimeError(tr('Logic 2 hat keine Messdaten exportiert.'))
            return self.notes + export_to_sigrok(next(iter(files.values())), path, self.rate)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
            self.close()

    def close(self):
        capture, manager = self.capture, getattr(self, 'manager', None)
        self.capture = self.manager = None
        for action in ((capture.close if capture is not None else None),
                       (manager.close if manager is not None else None)):
            if action is not None:
                try:
                    action()
                except Exception:
                    pass
