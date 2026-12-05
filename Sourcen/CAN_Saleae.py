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

Gespeicherte Aufzeichnungen von Logic 2 (`.sal`, `read_sal`): ZIP mit `meta.json` (Version 15: Abtastrate in
captureSettings.connectedDevice.settings.sampleRate.digital, Beginn in captureStartTime, Kanalnamen in
rowsSettings, Dateien in binData) und je Kanal `digital-N.bin`/`analog-N.bin`. Das Format ist von Saleae nicht
dokumentiert und kann sich ändern; die digitalen Dateien wurden an einer Aufnahme eines Logic Pro 8 (Logic 2,
meta.json Version 15) nachvollzogen: Kopf `<SALEAE>`, int32 Version 1, int32 Typ 100, danach (ungepackt) uint8,
double Abtastrate, int64 Beginn in ms, double Bruchteil in ms. Dann Blöcke: uint32 Anfangspegel, uint64 erster und
uint64 letzter Abtastwert + 1, uint64 Nennlänge, uint64 Abtastrate, uint64 (1), uint64 Anzahl Bytes, RLE-Bytes, danach
Verwaltungsdaten (Index für die Anzeige). RLE: je Lauf ein Wert = Länge − 1, Big-Endian in 6 Bits im ersten Byte
(Bit 6: es folgen weitere Bytes, Bit 7: Rohdaten, kommt nicht vor) und 7 Bits in jedem weiteren (Bit 7: es folgen
weitere); jeder Lauf wechselt den Pegel. Die Blöcke werden über die Abtastrate gesucht und nur übernommen, wenn sie
lückenlos anschließen und ihre Läufe genau ihre Länge ergeben. Analoge Kanäle und unbekannte Versionen liest Logic 2
selbst über die Automation (`load_capture` + Export), falls es läuft.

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


class EmptyChannel(ValueError):
    """A channel file without any data (e.g. an enabled channel that was not recorded): skipped."""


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
                raise EmptyChannel(tr('Die Saleae-Datei enthält keine Messdaten.'))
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
            raise EmptyChannel(tr('Die Saleae-Datei enthält keine Messdaten.'))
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


def _binary_channels(folder):
    """All channel files of a binary export folder: Digital/Analog channels."""
    files = binary_files(folder)
    if not files:
        raise ValueError(tr('Im Ordner liegen keine Saleae-Exportdateien (digital_N.bin, analog_N.bin).'))
    return _read_channel_files(files)


def _read_channel_files(files):
    """Channels of binary export files {(kind, number): path}; empty channel files are skipped."""
    channels = []
    for (kind, number), path in sorted(files.items(), key=lambda item: (item[0][0] != 'analog', item[0][1])):
        try:
            channels.append(read_binary(path, ('D%d' if kind == 'digital' else 'A%d') % number))
        except EmptyChannel:
            continue
    if not channels:
        raise ValueError(tr('Die Saleae-Datei enthält keine Messdaten.'))
    return channels


def read_binary_export(folder, rate=None):
    """All channel files of a binary export folder, combined (see combine)."""
    return combine(_binary_channels(folder), rate)


# ---------------------------------------------------------------- Logic 2 capture (.sal)

SAL_VERSION = 1
SAL_DIGITAL = 100   # type of a digital channel file inside a .sal
KINDS = {'digital': 'D', 'analog': 'A'}


class SalFormatError(ValueError):
    """A .sal part this reader does not understand (Logic 2 may read it through the automation)."""


def _sal_runs(data, offset, size):
    """Run lengths (samples) of the RLE bytes data[offset:offset + size]."""
    runs = []
    position, stop = offset, offset + size
    while position < stop:
        byte = data[position]
        position += 1
        if byte & 0x80:
            raise SalFormatError('raw entry')
        value = byte & 0x3F
        more = byte & 0x40
        while more:
            if position >= stop:
                raise SalFormatError('truncated run')
            byte = data[position]
            position += 1
            value = (value << 7) | (byte & 0x7F)
            more = byte & 0x80
        runs.append(value + 1)
    return runs


def read_sal_digital(data, name):
    """One digital channel file of a .sal: Digital with one chunk (transition times from the capture start)."""
    if data[:8] != MAGIC or len(data) < 41:
        raise SalFormatError('header')
    version, kind = struct.unpack_from('<ii', data, 8)
    if version != SAL_VERSION or kind != SAL_DIGITAL:
        raise SalFormatError('version %d, type %d' % (version, kind))
    (rate,) = struct.unpack_from('<d', data, 17)
    if not rate > 0:
        raise SalFormatError('sample rate')
    marker = struct.pack('<Q', int(round(rate)))
    times = array('d')
    initial = None
    level = None
    expected = 0
    search = 41
    while True:
        found = data.find(marker, search)
        if found < 0:
            break
        search = found + 1
        if found < 28 or found + 32 > len(data):
            continue
        state, first, last, _nominal = struct.unpack_from('<IQQQ', data, found - 28)
        _one, size = struct.unpack_from('<QQ', data, found + 8)
        if first != expected or last <= first or state > 1 or found + 24 + size > len(data):
            continue
        try:
            runs = _sal_runs(data, found + 24, size)
        except SalFormatError:
            continue
        if sum(runs) != last - first:
            continue
        if initial is None:
            initial = level = state
        elif state != level:  # transition exactly at the start of the block
            times.append(first / rate)
            level = state
        position = first
        for run in runs[:-1]:
            position += run
            times.append(position / rate)
            level ^= 1
        expected = last
        search = found + 24 + size
    if initial is None:
        raise SalFormatError('no blocks')
    return Digital(name, [(initial, 0.0, expected / rate, times, rate)])


def _sal_meta(archive):
    import json
    names = [name for name in archive.namelist() if name.replace('\\', '/').split('/')[-1].lower() == 'meta.json']
    try:
        meta = json.loads(archive.read(min(names, key=len)).decode('utf-8-sig'))
    except (KeyError, ValueError):
        raise ValueError(tr('Keine Aufzeichnung von Logic 2 (meta.json fehlt).'))
    if not isinstance(meta, dict):
        raise ValueError(tr('Keine Aufzeichnung von Logic 2 (meta.json fehlt).'))
    data = meta.get('data') or {}
    settings = ((data.get('captureSettings') or {}).get('connectedDevice') or {}).get('settings') or {}
    rate = (settings.get('sampleRate') or {}).get('digital')
    stamp = data.get('captureStartTime') or {}
    start = None
    if stamp.get('unixTimeMilliseconds'):
        start = (stamp['unixTimeMilliseconds'] + (stamp.get('fractionalMilliseconds') or 0.0)) / 1000.0
    labels = {}
    for row in data.get('rowsSettings') or []:
        channel = row.get('channel') or {}
        prefix = KINDS.get(str(channel.get('type', '')).lower())
        number = channel.get('deviceChannel')
        label = (row.get('name') or '').strip()
        if prefix and isinstance(number, int) and label and label != 'Channel %d' % number:
            labels['%s%d' % (prefix, number)] = label
    # channel files: from binData, else (or in addition) by their names in the archive
    members = {name.replace('\\', '/').lstrip('./').lower(): name for name in archive.namelist()}
    files = {}
    for entry in meta.get('binData') or []:
        if not isinstance(entry, dict):
            continue
        prefix = KINDS.get(str(entry.get('type', '')).lower())
        member = members.get(str(entry.get('file', '')).replace('\\', '/').lstrip('./').lower())
        if prefix and isinstance(entry.get('index'), int) and member:
            files[(prefix, entry['index'])] = member
    for lower, member in members.items():
        match = re.fullmatch(r'(?:.*/)?(digital|analog)[-_ ]?(\d+)\.bin', lower)
        if match:
            files.setdefault((KINDS[match.group(1)], int(match.group(2))), member)
    return {'rate': rate, 'start': start, 'labels': labels, 'name': data.get('name'),
            'files': [(prefix, number, member) for (prefix, number), member in sorted(files.items())],
            'version': meta.get('version'), 'members': sorted(archive.namelist())}


def _sal_through_logic2(path, digital, analog):
    """The capture opened by Logic 2 and exported as binary files (all channels): Digital/Analog channels."""
    automation = _automation()
    try:
        manager = automation.Manager.connect(port=AUTOMATION_PORT, connect_timeout_seconds=5.0)
    except Exception as error:
        raise RuntimeError(tr('Keine Verbindung zu Logic 2 (%s). Logic 2 starten und unter "Preferences" die '
                              'Automation einschalten (Port %d).') % (_text(error), AUTOMATION_PORT))
    folder = tempfile.mkdtemp(prefix='cansaleae')
    capture = None
    try:
        capture = manager.load_capture(os.path.abspath(path))
        capture.export_raw_data_binary(folder, digital_channels=digital, analog_channels=analog)
        files = binary_files(folder)
        if not files:
            raise RuntimeError(tr('Logic 2 hat keine Messdaten exportiert.'))
        return _read_channel_files(files)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        for action in ((capture.close if capture is not None else None), manager.close):
            if action is not None:
                try:
                    action()
                except Exception:
                    pass


def _sal_channels(path):
    """Channels of a capture saved by Logic 2 (.sal): {'channels', 'rate', 'labels', 'start', 'notes'}.
    Digital channels are read directly; analog channels (format unknown) and unknown versions through Logic 2."""
    import zipfile
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as error:
        raise ValueError(tr('Keine Aufzeichnung von Logic 2: %s') % _text(error))
    notes = []
    with archive:
        meta = _sal_meta(archive)
        digital_files = [entry for entry in meta['files'] if entry[0] == 'D']
        analog_files = [entry for entry in meta['files'] if entry[0] == 'A']
        if not meta['files']:
            raise ValueError(tr('In der Logic-2-Aufzeichnung stehen keine Kanaldateien (meta.json Version %s, '
                                'Inhalt: %s).') % (meta['version'], ', '.join(meta['members'][:20])))
        channels, problem, failed = [], None, []
        for _prefix, number, name in digital_files:
            try:
                channels.append(read_sal_digital(archive.read(name), 'D%d' % number))
            except (SalFormatError, KeyError, struct.error) as error:
                problem = error
                failed.append('D%d (%s)' % (number, _text(error)))
    if problem is not None or analog_files:
        try:
            channels = _sal_through_logic2(path, [entry[1] for entry in digital_files],
                                           [entry[1] for entry in analog_files])
        except Exception as error:
            if not channels:
                raise ValueError(tr('Diese Logic-2-Aufzeichnung kann CANtrix nicht selbst lesen; über Logic 2 '
                                    'ging es auch nicht: %s') % _text(error) +
                                 ('\n\n' + tr('Nicht lesbar: %s') % ', '.join(failed) if failed else ''))
            if failed:
                notes.append(tr('Diese Kanäle fehlen: %s. Logic 2 war nicht erreichbar (%s).')
                             % (', '.join(failed), _text(error)))
            if analog_files:
                notes.append(tr('Die analogen Kanäle fehlen: sie lassen sich nur über Logic 2 lesen (%s).')
                             % _text(error))
    if not channels:
        raise ValueError(tr('Die Saleae-Datei enthält keine Messdaten.'))
    return {'channels': channels, 'rate': meta['rate'], 'labels': meta['labels'], 'start': meta['start'],
            'notes': notes}


def read_sal(path, rate=None, window=None):
    """A capture saved by Logic 2 (.sal): like combine, plus 'labels', 'start' (Unix time) and 'notes'."""
    loaded = _sal_channels(path)
    if rate:
        loaded['rate'] = rate
    return finish(loaded, window)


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


def _csv_channels(path):
    """digital.csv and/or analog.csv of Logic 2 (the other one is taken from the same folder if it is there):
    (channels, labels)."""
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
    return channels, labels


def read_csv_export(path, rate=None):
    """digital.csv and/or analog.csv of Logic 2, combined (see combine) with 'labels'."""
    channels, labels = _csv_channels(path)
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
        if begin < start:  # the window starts inside the waveform: drop the values before it
            skip = int(round((start - begin) * source_rate))
            if skip >= len(values):
                if len(values):
                    out[0:count] = array('f', [values[-1]]) * count
                continue
            values = values[skip:]
            begin += skip / float(source_rate)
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


def grid(channels, rate=None, duration=None):
    """Common sample grid of the channels: {'rate', 'begin', 'end', 'limit' (samples that fit into memory)}.
    rate: known digital sample rate (else from the data); duration: length of the part to be shown (for the
    choice of a grid rate when the channels bring none)."""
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
    if duration is None:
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
    return {'rate': max(1, int(round(common))), 'begin': start, 'end': end, 'limit': limit}


def combine(channels, rate=None, window=None):
    """Digital and Analog channels on one sample grid like in a Sigrok file: {'rate', 'digital': [(name, levels)],
    'analog': [(name, array 'f')], 'truncated', 'begin'}. rate: known digital sample rate (else from the data);
    window: (begin, end) in the time of the channels, else everything (cut at the memory limit)."""
    digital = [channel for channel in channels if isinstance(channel, Digital)]
    analog = [channel for channel in channels if isinstance(channel, Analog)]
    info = grid(channels, rate, None if window is None else max(window[1] - window[0], 0.0))
    common, start, end = info['rate'], info['begin'], info['end']
    if window is not None:
        start = min(max(window[0], start), end)
        end = max(min(window[1], end), start)
    count = int(round((end - start) * common)) + 1
    truncated = count > info['limit']
    count = min(count, info['limit'])
    return {'rate': common, 'truncated': truncated, 'begin': start,
            'digital': [(channel.name, _levels(channel, start, common, count)) for channel in digital],
            'analog': [(channel.name, _resample(channel, start, common, count)) for channel in analog]}


# ---------------------------------------------------------------- loading in two steps (with a chosen range)

def load_channels(path, rate=None):
    """A Logic 2 capture (.sal) or export, not yet on a sample grid: {'channels', 'rate', 'labels', 'start'
    (Unix time of the time 0 of the channels, or None), 'notes'}. Cheap: digital channels are edge times."""
    lower = path.lower()
    if lower.endswith('.sal'):
        loaded = _sal_channels(path)
        if rate:
            loaded['rate'] = rate
        return loaded
    if lower.endswith('.csv'):
        channels, labels = _csv_channels(path)
    else:
        channels, labels = _binary_channels(os.path.dirname(path) or '.'), {}
    return {'channels': channels, 'rate': rate, 'labels': labels, 'start': None, 'notes': []}


def _first_edge(channels):
    firsts = [chunk[3][0] for channel in channels if isinstance(channel, Digital)
              for chunk in channel.chunks if len(chunk[3])]
    return min(firsts) if firsts else None


def range_info(loaded):
    """None when the whole capture fits into memory, else what the range dialog needs: {'begin', 'end',
    'rate', 'longest' (seconds that fit), 'first' (first edge or None), 'start' (Unix time of time 0)}."""
    channels = loaded['channels']
    info = grid(channels, loaded['rate'])
    if (info['end'] - info['begin']) * info['rate'] + 1 <= info['limit']:
        return None
    longest = (info['limit'] - 1) / float(info['rate'])
    # the rate may depend on the length (exports without a rate): take the one for the longest part
    info = grid(channels, loaded['rate'], longest)
    longest = (info['limit'] - 1) / float(info['rate'])
    return {'begin': info['begin'], 'end': info['end'], 'rate': info['rate'], 'longest': longest,
            'first': _first_edge(channels), 'start': loaded['start']}


def activity(loaded, begin, end, bins):
    """Overview for the range dialog: [(name, label, [share 0..1 per bin])]: digital channels by the number of
    edges per bin (logarithmic), analog ones by the spread of the values per bin; each row scaled to its largest bin."""
    span = max(end - begin, 1e-12)
    rows = []
    for channel in loaded['channels']:
        counts = [0.0] * bins
        if isinstance(channel, Digital):
            for chunk in channel.chunks:
                for time in chunk[3]:
                    index = int((time - begin) / span * bins)
                    if 0 <= index < bins:
                        counts[index] += 1
        else:
            low = [None] * bins
            high = [None] * bins
            for wave_begin, wave_rate, values in channel.waves:
                step = max(1, len(values) // 200000)
                for position in range(0, len(values), step):
                    index = int((wave_begin + position / wave_rate - begin) / span * bins)
                    if 0 <= index < bins:
                        value = values[position]
                        if low[index] is None or value < low[index]:
                            low[index] = value
                        if high[index] is None or value > high[index]:
                            high[index] = value
            counts = [0.0 if a is None else b - a for a, b in zip(low, high)]
        if isinstance(channel, Digital):  # logarithmic, so that single edges stay visible next to bursts
            counts = [math.log1p(value) for value in counts]
        largest = max(counts) or 1.0
        rows.append((channel.name, loaded['labels'].get(channel.name, ''), [value / largest for value in counts]))
    return rows


def finish(loaded, window=None):
    """The loaded channels on one sample grid (see combine), plus 'labels', 'start' (Unix time of the first sample
    or None) and 'notes'. Without window a capture too long for the memory starts shortly before its first edge."""
    channels, rate = loaded['channels'], loaded['rate']
    notes = list(loaded['notes'])
    if window is None:
        info = range_info(loaded)
        first = info and info['first']
        if info and first is not None and first - 0.001 > info['begin']:
            cut = math.floor((first - 0.001) * info['rate']) / info['rate']  # 1 ms before, on the sample grid
            window = (cut, info['end'])
            notes.append(tr('Die Aufzeichnung ist zu lang für den Speicher: die ersten %s s ohne Flanken wurden '
                            'übersprungen.') % ('%.3f' % (cut - info['begin'])).replace('.', ','))
    result = combine(channels, rate, window)
    result['labels'] = loaded['labels']
    result['start'] = None if loaded['start'] is None else loaded['start'] + result['begin']
    result['notes'] = notes
    return result


def read_export(path, rate=None, window=None):
    """A Logic 2 export or capture chosen in the file dialog: a .bin file (the whole folder is read), a .csv file
    or a .sal capture; see finish."""
    return finish(load_channels(path, rate), window)


def is_export(path):
    name = os.path.basename(path).lower()
    return name.endswith(('.csv', '.sal')) or re.fullmatch(r'(digital|analog)_\d+\.bin', name) is not None


def export_to_sigrok(source, path, rate=None):
    """Reads a Logic 2 export and writes it as Sigrok file; returns notes."""
    data = read_export(source, rate)
    labels = data.get('labels', {})
    full = lambda name: ('%s %s' % (name, labels.get(name, ''))).strip()
    write_sigrok(path, data['rate'], [(full(name), levels) for name, levels in data['digital']],
                 [(full(name), values) for name, values in data['analog']])
    return data.get('notes', []) + ([tr('Die Aufzeichnung wurde gekürzt (zu viele Daten).')]
                                    if data['truncated'] else [])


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


def test_device():
    """Checks the connection to Logic 2 and lists the devices it reports. Returns (ok, text)."""
    automation = _automation()
    try:
        manager = automation.Manager.connect(port=AUTOMATION_PORT, connect_timeout_seconds=5.0)
    except Exception as error:
        raise RuntimeError(tr('Keine Verbindung zu Logic 2 (%s). Logic 2 starten und unter "Preferences" die '
                              'Automation einschalten (Port %d).') % (_text(error), AUTOMATION_PORT))
    try:
        types = automation.DeviceType
        usable = (types.LOGIC_8, types.LOGIC_PRO_8, types.LOGIC_PRO_16)
        names = {types.LOGIC_8: 'Logic 8', types.LOGIC_PRO_8: 'Logic Pro 8', types.LOGIC_PRO_16: 'Logic Pro 16'}
        devices = [device for device in manager.get_devices() if device.device_type in usable]
        lines = ['%s (%s)' % (names[device.device_type], device.device_id) for device in devices]
        if devices:
            return True, tr('Logic 2 erreichbar (Port %d).\nGefunden:\n%s') % (AUTOMATION_PORT, '\n'.join(lines))
        simulated = [device for device in manager.get_devices(include_simulation_devices=True)
                     if device.device_type in usable]
        if simulated:
            return True, tr('Logic 2 erreichbar (Port %d), aber kein Saleae-Gerät angeschlossen: aufgezeichnet wird '
                            'mit der Simulation von Logic 2.') % AUTOMATION_PORT
        return False, tr('Logic 2 meldet kein Logic 8, Logic Pro 8 oder Logic Pro 16.')
    finally:
        try:
            manager.close()
        except Exception:
            pass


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
