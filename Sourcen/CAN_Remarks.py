#!/usr/bin/env python3
"""Bemerkungen zu Zeilen eines CAN-Traces (CAN-Frames und Werte von Umgebungsvariablen).

Die Bemerkungen stehen in einer eigenen Datei neben dem Trace: <Name des Traces ohne Endung>_remarks.json
(remarks_path). Jede Bemerkung hält, woran sie hängt (Anker), damit sie beim Laden wieder der richtigen Zeile
zugeordnet wird, auch wenn der Trace in einem anderen Format gespeichert wurde:
- CAN-Frame: {'kind': 'frame', 'time', 'channel', 'id', 'text'}
- Umgebungsvariable: {'kind': 'env', 'time', 'name', 'text'}
Die Zeit ist die Zeit im Trace (Sekunden ab Beginn). resolve_remarks sucht je Anker die Zeile mit derselben
ID (bzw. demselben Namen) und der nächstgelegenen Zeit innerhalb von TOLERANCE; der Kanal wird bevorzugt,
passt keiner mit Kanal, zählt nur die ID.

Im Trace Viewer ist eine Bemerkung einem Schlüssel zugeordnet (remark_key): bei Frames das Frame-Objekt
selbst, bei Umgebungsvariablen ('ev', Name, Zeit).

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import bisect
import json
import os

FORMAT = 'CANtrix remarks'
VERSION = 1
SUFFIX = '_remarks.json'
TOLERANCE = 0.001  # s: time stamps of other formats are rounded (e.g. ASC to µs)


def remarks_path(trace_path):
    """demo_trace.asc -> demo_trace_remarks.json (same folder)."""
    return os.path.splitext(trace_path)[0] + SUFFIX


def remark_key(row):
    """Key of a frame or of an EnvEvent in the remarks of the Trace Viewer; None for other rows."""
    if getattr(row, 'is_env', False):
        return ('ev', row.name, row.time)
    if getattr(row, 'is_error', False) or getattr(row, 'is_debug', False):
        return None
    return row


def _valid(item):
    if not isinstance(item, dict) or not isinstance(item.get('text'), str) or not item['text'].strip():
        return False
    if not isinstance(item.get('time'), (int, float)) or isinstance(item.get('time'), bool):
        return False
    if item.get('kind') == 'frame':
        return isinstance(item.get('id'), int) and not isinstance(item.get('id'), bool)
    return item.get('kind') == 'env' and isinstance(item.get('name'), str)


def read_remarks(trace_path):
    """Anchors of the remarks file of a trace ([] without a file or with an unreadable one)."""
    try:
        with open(remarks_path(trace_path), 'r', encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    items = data.get('remarks') if isinstance(data, dict) else None
    return [dict(item, time=float(item['time']), channel=str(item.get('channel') or ''))
            for item in items or () if _valid(item)]


def write_remarks(trace_path, anchors):
    """Write the remarks file of a trace; without remarks an existing file is removed (it belonged to the
    trace that was just overwritten)."""
    path = remarks_path(trace_path)
    if not anchors:
        if os.path.exists(path):
            os.remove(path)
        return
    data = {'format': FORMAT, 'version': VERSION, 'trace': os.path.basename(trace_path),
            'remarks': sorted(anchors, key=lambda anchor: anchor['time'])}
    temporary = path + '.part'
    with open(temporary, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
    os.replace(temporary, path)


def shift_anchors(anchors, offset, part=0):
    """Anchors with the time moved by offset and the index of their file (traces combined from several
    files)."""
    return [dict(anchor, time=anchor['time'] + offset, part=part) for anchor in anchors]


def _nearest(times, time):
    """Index of the time nearest to `time` within TOLERANCE, None without one."""
    position = bisect.bisect_left(times, time)
    best = None
    for index in (position - 1, position):
        if 0 <= index < len(times) and abs(times[index] - time) <= TOLERANCE:
            if best is None or abs(times[index] - time) < abs(times[best] - time):
                best = index
    return best


def resolve_remarks(anchors, frames, environment, unresolved=None):
    """{remark key: text} of the anchors for the frames and environment values ({name: [(time, text)]}) of a
    trace. Anchors without a matching row are left out (appended to the list unresolved, if given); two
    remarks on one row are joined."""
    result = {}
    if not anchors:
        return result
    by_channel, by_id = {}, {}
    for frame in frames:
        by_channel.setdefault((str(frame.channel), frame.id), []).append(frame)
        by_id.setdefault(frame.id, []).append(frame)
    times = {}

    def lookup(groups, key, time):
        rows = groups.get(key)
        if not rows:
            return None
        cache_key = (id(groups), key)
        if cache_key not in times:
            rows.sort(key=lambda row: row.time)
            times[cache_key] = [row.time for row in rows]
        index = _nearest(times[cache_key], time)
        return None if index is None else rows[index]

    env_times = {}
    for anchor in anchors:
        key = None
        if anchor['kind'] == 'frame':
            frame = lookup(by_channel, (anchor.get('channel', ''), anchor['id']), anchor['time']) \
                or lookup(by_id, anchor['id'], anchor['time'])
            key = frame
        else:
            values = (environment or {}).get(anchor['name'])
            if values:
                if anchor['name'] not in env_times:
                    env_times[anchor['name']] = [value[0] for value in values]
                index = _nearest(env_times[anchor['name']], anchor['time'])
                if index is not None:
                    key = ('ev', anchor['name'], values[index][0])
        if key is None:
            if unresolved is not None:
                unresolved.append(anchor)
            continue
        text = anchor['text'].strip()
        result[key] = result[key] + ' | ' + text if key in result else text
    return result


def part_of_key(key, parts):
    """Index of the file (parts = 'traces' of a combined trace) a remark key belongs to, None if unknown.
    Frames carry it; a value of an environment variable is looked up in the unshifted values of each file."""
    if not parts:
        return None
    if not isinstance(key, tuple):
        index = getattr(key, 'part', 0)
        return index if 0 <= index < len(parts) else None
    name, time = key[1], key[2]
    for index, part in enumerate(parts):
        values = (part.get('environment') or {}).get(name)
        if values:
            local = time - part.get('offset', 0.0)
            position = bisect.bisect_left([value[0] for value in values], local - 1e-9)
            if position < len(values) and abs(values[position][0] - local) <= 1e-9:
                return index
    return None


def part_anchors(remarks, index, parts, unresolved=None):
    """Anchors for the remarks file of the file `index` of a (combined) trace: its remarks with the time of
    the file, plus its anchors that matched no row when loading (so they are not lost)."""
    offset = parts[index].get('offset', 0.0)
    mine = dict((key, text) for key, text in remarks.items() if part_of_key(key, parts) == index)
    anchors = anchors_of(mine)
    for anchor in anchors:
        anchor['time'] = round(anchor['time'] - offset, 6)
    for anchor in unresolved or ():
        if anchor.get('part', 0) == index:
            kept = dict(anchor, time=round(anchor['time'] - offset, 6))
            kept.pop('part', None)
            anchors.append(kept)
    return anchors


def anchors_of(remarks, begin=None, end=None):
    """Anchors of the remarks {remark key: text} for saving; with begin/end only those in the range, with the
    time moved to start at begin."""
    anchors = []
    shift = begin or 0.0
    for key, text in remarks.items():
        if not text:
            continue
        time = key[2] if isinstance(key, tuple) else key.time
        if begin is not None and not begin <= time <= end:
            continue
        if isinstance(key, tuple):
            anchors.append({'kind': 'env', 'time': round(time - shift, 6), 'name': key[1], 'text': text})
        else:
            anchors.append({'kind': 'frame', 'time': round(time - shift, 6), 'channel': str(key.channel),
                            'id': key.id, 'text': text})
    return anchors
