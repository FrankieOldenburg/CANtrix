"""Logic Analyzer: Kanäle als Umgebungsvariablen in einen Trace exportieren (nur Standardbibliothek, Python 3.6).

Je Kanal entsteht eine Umgebungsvariable: digitale Kanäle mit jeder Flanke (Wert 0/1, Wertetabelle Low/High),
analoge mit der Spannung in V, sobald sie sich um mindestens `min_change` ändert. Geschrieben werden eine ASC-Datei
nur mit diesen Werten (Traces/LogicAnalyzer, mit Messbeginn, damit CANtrix sie über die absolute Zeit mit den
CAN-Traces zusammenführt) und eine erzeugte Datenbasis mit den Variablen (Database/LogicAnalyzer, wie bei BLE und
TRACE32; vorhandene Variablen darin bleiben erhalten).
"""
import bisect
import datetime
import math
import os
import re
from pathlib import Path

from CAN_Common import parse_dbc_environment, workspace_dir
from CAN_DbcEditor import GENERATED_DATABASES, write_generated_dbc
from CAN_Language import tr
from CAN_TraceWriters import write_trace

CATEGORY = 'LogicAnalyzer'
MAX_EVENTS = 1000000  # values in one export (the trace viewer has to show them)
MAX_SCAN = 2000000  # analog samples looked at per channel (longer ranges are thinned out first)
DIGITAL_VALUES = {0.0: 'Low', 1.0: 'High'}
NAME_LENGTH = 32


def variable_name(text, taken=()):
    """Name of an environment variable from a channel name or label: letters, digits and _, not starting with a
    digit, at most NAME_LENGTH characters, different from the names in taken."""
    name = re.sub(r'[^A-Za-z0-9_]+', '_', text.strip()).strip('_') or 'Kanal'
    if name[0].isdigit():
        name = '_' + name
    name = name[:NAME_LENGTH]
    base, number = name, 2
    while name in taken:
        suffix = '_%d' % number
        name = base[:NAME_LENGTH - len(suffix)] + suffix
        number += 1
    return name


def is_valid_name(name):
    return re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,%d}' % (NAME_LENGTH - 1), name) is not None


def digital_events(levels, edges, first, last, rate):
    """[(seconds from first, '0'/'1')]: the level at first, then every edge up to last."""
    events = [(0.0, str(levels[first]))]
    for index in range(bisect.bisect_right(edges, first), len(edges)):
        edge = edges[index]
        if edge >= last:
            break
        events.append(((edge - first) / float(rate), str(levels[edge])))
    return events


def number_value(value):
    return '%.6g' % value


def analog_events(values, first, last, rate, min_change):
    """[(seconds from first, volts as text)]: the first value, then every change of at least min_change volts.
    Ranges with more than MAX_SCAN samples are thinned out evenly first."""
    step = max(1, int(math.ceil((last - first) / float(MAX_SCAN))))
    events, previous = [], None
    for offset, value in enumerate(values[first:last:step]):
        if value != value:  # NaN: no data
            continue
        if previous is None or abs(value - previous) >= min_change:
            events.append((offset * step / float(rate), number_value(value)))
            previous = value
    return events


def start_text(moment):
    """Start of the measurement as text for the dialog (local time, milliseconds)."""
    return datetime.datetime.fromtimestamp(moment).strftime('%d.%m.%Y %H:%M:%S.%f')[:-3]


def parse_start(text):
    """Unix time from 'dd.mm.yyyy hh:mm:ss[.fff]' or ISO 'yyyy-mm-dd hh:mm:ss[.fff]' (local time)."""
    text = text.strip()
    for pattern in ('%d.%m.%Y %H:%M:%S.%f', '%d.%m.%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S',
                    '%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S'):
        try:
            return datetime.datetime.strptime(text, pattern).timestamp()
        except ValueError:
            pass
    raise ValueError(tr('Messbeginn bitte als TT.MM.JJJJ hh:mm:ss.mmm angeben.'))


def collect(capture, selection, first, last, min_change, labels=None):
    """{variable name: [(seconds, text)]} and {variable name: database fields} of the chosen channels.
    selection: [(channel name, variable name)]; labels: {channel name: label} for the description."""
    rate = capture['rate']
    digital = dict((name, (levels, edges)) for name, levels, edges in capture['digital'])
    analog = dict(capture['analog'])
    environment, fields, count = {}, {}, 0
    for channel, variable in selection:
        label = (labels or {}).get(channel, '')
        description = 'Logic Analyzer %s%s' % (channel, ' (%s)' % label if label else '')
        if channel in digital:
            levels, edges = digital[channel]
            events = digital_events(levels, edges, first, min(last, len(levels)), rate)
            fields[variable] = {'name': variable, 'type': 'integer', 'minimum': '0', 'maximum': '1', 'unit': '',
                                'initial': '0', 'access': 'read', 'nodes': '', 'description': description,
                                'values': dict(DIGITAL_VALUES)}
        elif channel in analog:
            events = analog_events(analog[channel], first, min(last, len(analog[channel])), rate, min_change)
            numbers = [float(text) for _, text in events] or [0.0]
            fields[variable] = {'name': variable, 'type': 'float', 'minimum': number_value(min(numbers)),
                                'maximum': number_value(max(numbers)), 'unit': 'V', 'initial': '0', 'access': 'read',
                                'nodes': '', 'description': description, 'values': {}}
        else:
            continue
        environment[variable] = events
        count += len(events)
        if count > MAX_EVENTS:
            raise ValueError(tr('Zu viele Werte für den Trace (über %s). Bitte einen kleineren Bereich wählen oder '
                                'bei analogen Kanälen eine größere Mindeständerung.') % '{:,}'.format(MAX_EVENTS))
    if not environment:
        raise ValueError(tr('Es ist kein Kanal gewählt.'))
    return environment, fields, count


def merge_fields(path, fields):
    """Variables already in the generated database stay; analog ranges grow with the new values."""
    merged = {}
    if path and os.path.isfile(path):
        merged = parse_dbc_environment(Path(path).read_text(encoding='latin-1'))
    for name, new in fields.items():
        old = merged.get(name)
        if old is not None and old.get('type') == new['type'] == 'float':
            try:
                new = dict(new, minimum=number_value(min(float(old['minimum']), float(new['minimum']))),
                           maximum=number_value(max(float(old['maximum']), float(new['maximum']))))
            except (TypeError, ValueError):
                pass
        merged[name] = new
    return merged


def database_path(config_name='', directory=None):
    folder = Path(directory) if directory is not None else Path(workspace_dir()) / 'Database' / CATEGORY
    stem = GENERATED_DATABASES[CATEGORY]
    return str(folder / ('%s-%s.dbc' % (stem, config_name) if config_name else stem + '.dbc'))


def export(capture, selection, first, last, start, min_change=0.05, config_name='', labels=None,
           trace_directory=None, database_directory=None):
    """Write the trace and the database; returns (trace path, database path, number of values).
    first, last: sample range; start: Unix time of sample `first`."""
    environment, fields, count = collect(capture, selection, first, last, min_change, labels)
    folder = Path(trace_directory) if trace_directory is not None else Path(workspace_dir()) / 'Traces' / CATEGORY
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[^\w.-]+', '_', os.path.splitext(capture.get('name') or 'logic')[0]).strip('_') or 'logic'
    stamp = datetime.datetime.fromtimestamp(start).strftime('%Y-%m-%d_%H-%M-%S')
    trace = str(folder / ('%s-%s.asc' % (stem, stamp)))
    database = write_generated_dbc(merge_fields(database_path(config_name, database_directory), fields), CATEGORY,
                                   database_directory, config_name)
    write_trace(trace, 'asc', [], environment, start)
    return trace, database, count
