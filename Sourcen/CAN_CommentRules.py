#!/usr/bin/env python3
"""Regeln für automatische Bemerkungen im CAN Trace Viewer ("Comment Rules").

Eine Regel gibt einen Text als Bemerkung aus, wenn
- eine Nachricht empfangen wird (kind 'message', über den Namen der Nachricht in der Datenbasis bzw. über die
  ID bei Nachrichten ohne Datenbasis),
- ein Signal einen Wert hat, der eine Bedingung erfüllt (kind 'signal'),
- eine Umgebungsvariable einen Wert hat, der eine Bedingung erfüllt (kind 'env').

Regel (dict): {'kind', 'message', 'id', 'signal', 'name', 'condition', 'value', 'where', 'text', 'enabled'}
Bedingung: 'any' (jeder Wert), '==', '!=', '<', '<=', '>', '>='. Der Wert ist eine Zahl (Dezimalkomma und 0x..
erlaubt; verglichen mit dem physikalischen Wert) oder ein Text der Wertetabelle (verglichen mit dem Rohwert);
Umgebungsvariablen mit nicht numerischem Wert nur mit == und != als Text.
'where' (nur Nachrichten- und Signalregeln): weitere Bedingungen an den Frame, mit && verknüpft (parse_where):
byte(n) == 0xCC, byte(n) & 0x01 (Bit gesetzt), (byte(n) & 0x0F) == 3, Signal == 4 (physikalisch),
Signal.raw == 4 (Rohwert); Vergleiche ==, !=, <, <=, >, >=.

Platzhalter im Text (format_text): %d, %x, %X, %o, %f, %e, %g, %s mit printf-Angaben wie %04X oder %.2f
(%d = physikalischer Wert gerundet, %x/%X/%o = Rohwert, %f/%e/%g = physikalischer Wert, %s = Text der
Wertetabelle bzw. Wert), dazu %v (Wert mit Einheit bzw. Werte-Text), %r (Rohwert dezimal), %u (Einheit),
%n (Name von Signal/Variable/Nachricht), %m (Nachricht), %i (ID), %t (Zeit in s), %b (Datenbytes), %% (%).
Werte des Frames mit Namen in geschweiften Klammern, mit printf-Angabe davor (frame_value): %.1f{PackCurrent}
(Signal der Nachricht, physikalisch), %X{Signal.raw}, %02X{byte(3)}, %g{t} (Zeit in s), %g{t*1000} (Zeit mal
Faktor), {id}, {dlc}, {value} (Wert der Umgebungsvariablen). Ohne Buchstaben: Werte-Text bzw. passende
Darstellung. Unbekannte Namen ergeben '?'.

Die Regeln stehen in einer Datei neben dem Trace: <Name des Traces ohne Endung>_rules.json (rules_path).
Bemerkungen aus Regeln werden nicht gespeichert, sondern bei der Anzeige berechnet (RuleSet.texts).

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import json
import math
import os
import re

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:  # pragma: no cover
    tk = None

from CAN_Common import (C, Theme, apply_appearance, ask_save_path, database_id, initial_geometry, js_number,
                        js_str, window_geometry)
from CAN_Language import set_text, tr

FORMAT = 'CANtrix comment rules'
VERSION = 1
SUFFIX = '_rules.json'
KINDS = ('message', 'signal', 'env')
CONDITIONS = ('any', '==', '!=', '<', '<=', '>', '>=')
CHECKED, UNCHECKED = '☑', '☐'
PLACEHOLDER_RE = re.compile(r'%(?:(%)|([-+0 #]*\d*(?:\.\d+)?)([diuoxXcfeEgGs]?)\{([^{}]+)\}'
                            r'|([-+0 #]*\d*(?:\.\d+)?)([dxXofeEgGs])|([vrunmitb]))')
PLACEHOLDER_HELP = ('Platzhalter: %d Wert ganzzahlig · %f Wert (z. B. %.2f) · %x/%X Rohwert hex (z. B. %04X) · '
                    '%r Rohwert · %s Werte-Text · %v Wert mit Einheit · %u Einheit · %n Name · %m Nachricht · '
                    '%i ID · %t Zeit · %b Datenbytes · %% Prozentzeichen · Werte des Frames: %.1f{Signal}, '
                    '%02X{byte(2)}, %g{t}')
WHERE_HELP = ('Zusätzlich (UND): z. B. byte(0) == 0xCC && byte(1) & 0x01 && DriveMode == 4 '
              '(Signal physikalisch, Signal.raw = Rohwert)')
COMPARISONS = ('==', '!=', '<=', '>=', '<', '>')


# ---------------------------------------------------------------- rules and files

def rules_path(trace_path):
    """demo_trace.asc -> demo_trace_rules.json (same folder)."""
    return os.path.splitext(trace_path)[0] + SUFFIX


def condition_text(condition):
    return tr('jeder Wert') if condition == 'any' else condition


def normalize_rule(item):
    """A valid rule (dict with all keys) or None."""
    if not isinstance(item, dict) or item.get('kind') not in KINDS:
        return None
    text = item.get('text')
    if not isinstance(text, str) or not text.strip():
        return None
    identifier = item.get('id')
    if isinstance(identifier, bool) or not isinstance(identifier, int):
        identifier = None
    rule = {'kind': item['kind'], 'message': str(item.get('message') or ''), 'id': identifier,
            'signal': str(item.get('signal') or ''), 'name': str(item.get('name') or ''),
            'condition': item.get('condition') if item.get('condition') in CONDITIONS else 'any',
            'value': str(item.get('value') if item.get('value') is not None else ''),
            'where': ' '.join(str(item.get('where') or '').split()),
            'text': ' '.join(text.split()), 'enabled': item.get('enabled') is not False}
    if rule['kind'] == 'env':
        rule['where'] = ''
    if rule['kind'] == 'message':
        rule['condition'], rule['value'] = 'any', ''
        if not rule['message'] and identifier is None:
            return None
    elif rule['kind'] == 'signal':
        if not rule['message'] or not rule['signal']:
            return None
    elif not rule['name']:
        return None
    if rule['condition'] != 'any' and not rule['value'].strip():
        return None
    return rule


def normalize_rules(items):
    rules = []
    for item in items or ():
        rule = normalize_rule(item)
        if rule is not None and rule not in rules:
            rules.append(rule)
    return rules


def read_rules_file(path):
    """Rules of a rules file. Raises OSError/ValueError."""
    with open(path, 'r', encoding='utf-8') as handle:
        data = json.load(handle)
    items = data.get('rules') if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError(tr('Die Datei enthält keine Regeln.'))
    return normalize_rules(items)


def read_rules(trace_path):
    """Rules of the rules file of a trace; None without a file (or with an unreadable one)."""
    path = rules_path(trace_path)
    if not os.path.exists(path):
        return None
    try:
        return read_rules_file(path)
    except (OSError, ValueError):
        return None


def write_rules_file(path, rules):
    data = {'format': FORMAT, 'version': VERSION, 'rules': normalize_rules(rules)}
    temporary = path + '.part'
    with open(temporary, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
    os.replace(temporary, path)


def write_rules(trace_path, rules):
    """Write the rules file of a trace; without rules an existing file is removed."""
    path = rules_path(trace_path)
    if not rules:
        if os.path.exists(path):
            os.remove(path)
        return
    write_rules_file(path, rules)


def merge_rules(lists):
    """The rules of several files (combined trace), each rule once."""
    rules = []
    for items in lists:
        for rule in items or ():
            if rule not in rules:
                rules.append(rule)
    return rules


def target_text(rule):
    """'Message', 'Message.Signal' or 'Variable' (with the ID for messages without a database)."""
    if rule['kind'] == 'message':
        if rule['message']:
            return rule['message']
        return '0x%X' % rule['id'] if rule['id'] is not None else '?'
    if rule['kind'] == 'signal':
        return '%s.%s' % (rule['message'], rule['signal'])
    return rule['name']


def rule_condition_text(rule):
    """Condition of a rule for the overview: value condition and 'where', joined with &&."""
    parts = []
    if rule['kind'] != 'message':
        parts.append(condition_text(rule['condition']) if rule['condition'] == 'any'
                     else '%s %s' % (rule['condition'], rule['value']))
    if rule.get('where'):
        parts.append(rule['where'])
    return ' && '.join(parts)


def kind_text(kind):
    return {'message': tr('Nachricht'), 'signal': tr('Signal'), 'env': tr('Umgebungsvariable')}.get(kind, kind)


def number(text):
    """Float of a text (decimal comma allowed, also hex 0x..), None if it is no finite number."""
    text = str(text if text is not None else '').strip().replace(',', '.')
    try:
        value = float(int(text, 16)) if text.lower().startswith('0x') else float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def compare(left, condition, right):
    if condition == 'any':
        return True
    if isinstance(left, str) or isinstance(right, str):
        if condition in ('==', '!='):
            return (str(left) == str(right)) == (condition == '==')
        return False
    close = abs(left - right) <= 1e-9 * max(1.0, abs(left), abs(right))
    if condition == '==':
        return close
    if condition == '!=':
        return not close
    if condition == '<':
        return left < right and not close
    if condition == '<=':
        return left < right or close
    if condition == '>':
        return left > right and not close
    return left > right or close


def _value_number(value):
    return '' if value is None else js_str(float('%.10g' % value))


_WHERE_TOKEN_RE = re.compile(r'\s*(0[xX][0-9a-fA-F]+|-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|[A-Za-z_]\w*(?:\.\w+)?'
                             r'|==|!=|<=|>=|[<>&()])')


class WhereAtom(object):
    """One condition of 'where': operand 'byte(n)', 'Signal' or 'Signal.raw', optional mask, comparison."""
    __slots__ = ('key', 'mask', 'op', 'value')

    def text(self):
        operand = self.key
        if self.mask is not None:
            operand = '%s & 0x%02X' % (operand, self.mask)
            if self.op is not None:
                operand = '(%s)' % operand
        if self.op is None:
            return operand
        value = self.value
        if self.key.startswith('byte(') or self.mask is not None:
            shown = '0x%02X' % int(value) if float(value).is_integer() and value >= 0 else _value_number(value)
        else:
            shown = _value_number(value)
        return '%s %s %s' % (operand, self.op, shown)


def _literal(text):
    value = number(text)
    if value is None:
        raise ValueError(tr('Ungültige Zusatzbedingung: %s') % text)
    return value


def parse_where(text):
    """Atoms (WhereAtom) of a 'where' text; raises ValueError (translated) for one it does not understand."""
    atoms = []
    for part in [item.strip() for item in str(text or '').split('&&')]:
        if not part:
            continue
        tokens, position = [], 0
        while position < len(part):
            match = _WHERE_TOKEN_RE.match(part, position)
            if match is None or not match.group(1):
                raise ValueError(tr('Ungültige Zusatzbedingung: %s') % part)
            tokens.append(match.group(1))
            position = match.end()
        atom = WhereAtom()
        atom.mask = atom.op = atom.value = None
        index = 0
        opened = tokens[:1] == ['(']
        if opened:
            index = 1
        try:
            name = tokens[index]
            if name == 'byte':
                if tokens[index + 1] != '(' or tokens[index + 3] != ')':
                    raise IndexError
                atom.key = 'byte(%d)' % int(_literal(tokens[index + 2]))
                index += 4
            elif re.match(r'^[A-Za-z_]\w*(?:\.(?:raw|phys))?$', name) and name != 'byte':
                atom.key = name[:-5] if name.endswith('.phys') else name
                index += 1
            else:
                raise IndexError
            if index < len(tokens) and tokens[index] == '&':
                atom.mask = int(_literal(tokens[index + 1]))
                index += 2
            if opened:
                if tokens[index] != ')':
                    raise IndexError
                index += 1
            if index < len(tokens):
                if tokens[index] not in COMPARISONS:
                    raise IndexError
                atom.op = tokens[index]
                atom.value = _literal(tokens[index + 1])
                index += 2
            if index != len(tokens) or (atom.op is None and atom.mask is None):
                raise IndexError
        except (IndexError, ValueError):
            raise ValueError(tr('Ungültige Zusatzbedingung: %s') % part)
        atoms.append(atom)
    return atoms


def where_text(atoms):
    return ' && '.join(atom.text() for atom in atoms)


def format_text(template, info):
    """The text of a rule with its placeholders replaced (see the module text); info: dict with name, message,
    id, time, data, raw, physical, text, unit, length (bits of the raw value)."""
    raw, physical = info.get('raw'), info.get('physical')
    value_text = info.get('text') or (_value_number(physical) if physical is not None else '')
    lookup = info.get('lookup')

    def replace(match):
        if match.group(1):
            return '%'
        if match.group(4):
            return _frame_placeholder(match.group(2) or '', match.group(3), match.group(4).strip(), lookup)
        letter = match.group(6)
        if letter:
            spec = match.group(5) or ''
            if letter == 's':
                return ('%' + spec + 's') % value_text
            if letter in 'xXo':
                if raw is None:
                    return ''
                value = int(raw)
                if value < 0 and info.get('length'):
                    value &= (1 << info['length']) - 1  # two's complement, as the Trace Viewer shows it
                elif value < 0:
                    return ('%' + spec + letter) % value
            elif letter == 'd':
                if physical is None:
                    return ''
                value = int(round(physical))
            else:
                if physical is None:
                    return ''
                value = physical
            try:
                return ('%' + spec + letter) % value
            except (TypeError, ValueError):
                return ''
        letter = match.group(7)
        if letter == 'v':
            if info.get('text'):
                return info['text']
            unit = info.get('unit') or ''
            return value_text + (' ' + unit if unit and value_text else '')
        if letter == 'r':
            return '' if raw is None else ('%d' % raw if float(raw).is_integer() else _value_number(raw))
        if letter == 'u':
            return info.get('unit') or ''
        if letter == 'n':
            return info.get('name') or ''
        if letter == 'm':
            return info.get('message') or ''
        if letter == 'i':
            return '' if info.get('id') is None else '0x%X' % info['id']
        if letter == 't':
            return '' if info.get('time') is None else '%.6f' % info['time']
        if letter == 'b':
            data = info.get('data')
            return '' if data is None else ' '.join('%02X' % byte for byte in data)
        return match.group(0)
    return PLACEHOLDER_RE.sub(replace, template)


def _frame_placeholder(spec, letter, key, lookup):
    """%<spec><letter>{key}: a value of the frame (see the module text), '?' if unknown."""
    found = lookup(key) if lookup is not None else None
    if found is None:
        return '?'
    value, text, default = found  # number (or None), text of the value table, default format
    if not letter or letter == 's':
        if text:
            return ('%' + spec + 's') % text
        if value is None:
            return '?'
        shown = default % value if default else _value_number(value)
        return ('%' + spec + 's') % shown
    if value is None:
        return '?'
    try:
        if letter in 'diuoxXc':
            number_ = int(round(value))
            if letter in 'oxX' and number_ < 0:
                number_ &= (1 << 64) - 1
            return ('%' + spec + letter) % number_
        return ('%' + spec + letter) % float(value)
    except (TypeError, ValueError, OverflowError):
        return '?'


class _Compiled(object):
    __slots__ = ('rule', 'value', 'raw')


def _signal_table(signal):
    return dict((item.get('name', ''), js_number(item.get('value', ''))) for item in signal.get('values') or ()
                if item.get('name'))


def compile_rule(rule, signal=None, variable=None):
    """Checks the value of a rule; returns a _Compiled. Raises ValueError (translated text). signal: the
    signal of the database (signal rules, for its value table), variable: the environment variable of the
    database (may be None)."""
    compiled = _Compiled()
    compiled.rule, compiled.value, compiled.raw = rule, None, False
    if rule['kind'] == 'message' or rule['condition'] == 'any':
        return compiled
    text = rule['value'].strip()
    value = number(text)
    if rule['kind'] == 'signal':
        if value is None:
            table = _signal_table(signal or {})
            if text not in table or not math.isfinite(table[text]):
                raise ValueError(tr('"%s" ist weder eine Zahl noch ein Wert der Wertetabelle.') % text)
            value, compiled.raw = table[text], True
    else:
        if value is None:
            table = dict((name, raw) for raw, name in ((variable or {}).get('values') or {}).items())
            if text in table:
                value = float(table[text])
        if value is None and rule['condition'] not in ('==', '!='):
            raise ValueError(tr('Mit <, <=, > und >= lassen sich nur Zahlen vergleichen.'))
        if value is None:
            value = text
    compiled.value = value
    return compiled


class RuleSet(object):
    """Compiled rules for the rows of the Trace Viewer. decoder(signal) gives a SignalDecoder (cached by the
    viewer); environment: the environment variables of the database (units, value tables). Rules with an
    unusable value or 'where' are left out (errors: {index: text})."""

    def __init__(self, rules, decoder, environment=None):
        self.decoder = decoder
        self.environment = environment or {}
        self.by_message, self.by_id, self.by_env = {}, {}, {}
        self.errors = {}
        self.where = {}  # id(rule) -> [WhereAtom]
        for index, rule in enumerate(rules or ()):
            if not rule.get('enabled', True):
                continue
            if rule['kind'] == 'env':
                try:
                    compiled = compile_rule(rule, None, self.environment.get(rule['name']))
                except ValueError as error:
                    self.errors[index] = str(error)
                    continue
                self.by_env.setdefault(rule['name'], []).append(compiled)
                continue
            try:
                self.where[id(rule)] = parse_where(rule.get('where'))
            except ValueError as error:
                self.errors[index] = str(error)
                continue
            if rule['kind'] == 'signal' or rule['message']:
                # signal rules are compiled with the signal of the frame's message (value table)
                self.by_message.setdefault(rule['message'], []).append(rule)
            else:
                self.by_id.setdefault(rule['id'], []).append(rule)
        self._signals = {}  # (id(message), signal name) -> (signal, {rule id: compiled or None})

    def __bool__(self):
        return bool(self.by_message or self.by_id or self.by_env)

    __nonzero__ = __bool__

    def texts(self, row):
        """Texts of the rules that match a row (frame or EnvEvent), in the order of the rules."""
        if getattr(row, 'is_env', False):
            entries = self.by_env.get(row.name)
            return self._env_texts(row, entries) if entries else []
        if getattr(row, 'is_error', False) or getattr(row, 'is_debug', False):
            return []
        message = row.message
        entries = list(self.by_message.get(message['name']) or ()) if message else []
        entries.extend(self.by_id.get(row.id) or ())
        if not entries:
            return []
        texts = []
        values = {}  # decoded values of this frame, shared by its rules
        for rule in entries:
            if not all(self._holds(row, message, atom, values) for atom in self.where.get(id(rule)) or ()):
                continue
            if rule['kind'] == 'message':
                name = message['name'] if message else ''
                info = {'name': name, 'message': name, 'id': row.id, 'time': row.time, 'data': row.data,
                        'lookup': self._lookup(row, message, values)}
                texts.append(format_text(rule['text'], info))
                continue
            text = self._signal_text(row, message, rule, values)
            if text is not None:
                texts.append(text)
        return texts

    # ---- values of a frame

    def _signal(self, message, name):
        key = (id(message), name)
        known = self._signals.get(key)
        if known is None:
            signal = next((item for item in (message or {}).get('signals') or () if item.get('name') == name),
                          None)
            known = self._signals[key] = (signal, {})
        return known

    def _decoded(self, row, message, name, values):
        """(raw, physical, status, signal, decoder) of a signal of the frame's message, None if missing."""
        if name in values:
            return values[name]
        signal = self._signal(message, name)[0] if message else None
        result = None
        if signal is not None:
            decoder = self.decoder(signal)
            decoded = decoder.decode(row) if decoder.valid else None
            if decoded is not None:
                result = decoded + (signal, decoder)
        values[name] = result
        return result

    def _operand(self, row, message, key, values):
        """Number of a 'where' operand: byte(n), Signal (physical) or Signal.raw; None if missing."""
        if key.startswith('byte('):
            index = int(key[5:-1])
            return row.data[index] if index < len(row.data) else None
        raw = key.endswith('.raw')
        decoded = self._decoded(row, message, key[:-4] if raw else key, values)
        if decoded is None:
            return None
        return decoded[0] if raw else decoded[1]

    def _holds(self, row, message, atom, values):
        current = self._operand(row, message, atom.key, values)
        if current is None:
            return False
        if atom.mask is not None:
            current = int(current) & atom.mask
            if atom.op is None:
                return current != 0
        return compare(float(current), atom.op, atom.value)

    def _lookup(self, row, message, values):
        def lookup(key):
            match = re.match(r'^t\s*(?:([*/])\s*([0-9.eE+-]+))?$', key)
            if match:
                factor = number(match.group(2)) if match.group(2) else 1.0
                if not factor:
                    return None
                time = row.time * factor if match.group(1) != '/' else row.time / factor
                return time, '', '%.6f' if not match.group(1) else None
            if key == 'id':
                return row.id, '', '0x%X'
            if key == 'dlc':
                return len(row.data), '', '%d'
            if re.match(r'^byte\(\d+\)$', key):
                value = self._operand(row, message, key, values)
                return None if value is None else (value, '', '%02X')
            raw = key.endswith('.raw')
            decoded = self._decoded(row, message, key[:-4] if raw else key, values)
            if decoded is None:
                return None
            if raw:
                return decoded[0], '', '%d'
            return decoded[1], decoded[2], None
        return lookup

    def _signal_text(self, row, message, rule, values):
        signal, compiled_rules = self._signal(message, rule['signal'])
        if signal is None:
            return None
        if id(rule) not in compiled_rules:
            try:
                compiled_rules[id(rule)] = compile_rule(rule, signal)
            except ValueError:
                compiled_rules[id(rule)] = None
        compiled = compiled_rules[id(rule)]
        if compiled is None:
            return None
        decoded = self._decoded(row, message, rule['signal'], values)
        if decoded is None:
            return None
        raw, physical, status, signal, decoder = decoded
        current = float(raw) if compiled.raw else physical
        if not math.isfinite(current) or not compare(current, rule['condition'], compiled.value):
            return None
        info = {'name': signal['name'], 'message': message['name'], 'id': row.id, 'time': row.time,
                'data': row.data, 'raw': raw, 'physical': physical, 'text': status, 'unit': signal.get('unit') or '',
                'length': decoder.length, 'lookup': self._lookup(row, message, values)}
        return format_text(rule['text'], info)

    def _env_texts(self, row, entries):
        variable = self.environment.get(row.name) or {}
        text = str(row.value).strip()
        physical = number(text)
        status = (variable.get('values') or {}).get(physical) if physical is not None else None
        texts = []
        for compiled in entries:
            rule = compiled.rule
            if rule['condition'] != 'any':
                if isinstance(compiled.value, str):
                    current = text
                elif physical is None:
                    continue
                else:
                    current = physical
                if not compare(current, rule['condition'], compiled.value):
                    continue

            def lookup(key, physical=physical, status=status, text=text):
                if key == 'value':
                    return physical, status or (text if physical is None else ''), None
                match = re.match(r'^t\s*(?:([*/])\s*([0-9.eE+-]+))?$', key)
                if match:
                    factor = number(match.group(2)) if match.group(2) else 1.0
                    if not factor:
                        return None
                    time = row.time * factor if match.group(1) != '/' else row.time / factor
                    return time, '', '%.6f' if not match.group(1) else None
                return None
            info = {'name': row.name, 'time': row.time, 'raw': physical, 'physical': physical,
                    'text': status or (text if physical is None else ''), 'unit': variable.get('unit') or '',
                    'lookup': lookup}
            texts.append(format_text(rule['text'], info))
        return texts


def target_groups(messages, environment_names, unknown_ids=()):
    """Groups for the target selection: [(title, [(key, text, rule template, children)])].
    Messages with their signals, messages of the trace without a database (by ID), environment variables."""
    groups = []
    seen = set()
    items = []
    for message in sorted(messages or (), key=lambda item: _natural(item.get('name', ''))):
        name = message.get('name', '')
        if not name or name in seen:
            continue
        seen.add(name)
        identifier = database_id(message)
        children = [('sig:%s/%s' % (name, signal['name']), signal['name'],
                     {'kind': 'signal', 'message': name, 'id': identifier, 'signal': signal['name']}, ())
                    for signal in sorted(message.get('signals') or (), key=lambda item: _natural(item['name']))]
        title = name + (' (0x%X)' % identifier if identifier is not None else '')
        items.append(('msg:%s' % name, title, {'kind': 'message', 'message': name, 'id': identifier}, children))
    if items:
        groups.append((tr('Nachrichten'), items))
    unknown = [('id:%d' % identifier, '0x%X' % identifier, {'kind': 'message', 'message': '', 'id': identifier}, ())
               for identifier in sorted(set(unknown_ids))]
    if unknown:
        groups.append((tr('Nachrichten ohne Datenbasis'), unknown))
    variables = [('ev:%s' % name, name, {'kind': 'env', 'name': name}, ())
                 for name in sorted(set(environment_names), key=_natural)]
    if variables:
        groups.append((tr('Umgebungsvariablen'), variables))
    return groups


def _natural(text):
    return [(0, int(part), '') if part.isdigit() else (1, 0, part.casefold())
            for part in re.split(r'(\d+)', text) if part]


def target_key(rule):
    if rule['kind'] == 'signal':
        return 'sig:%s/%s' % (rule['message'], rule['signal'])
    if rule['kind'] == 'env':
        return 'ev:%s' % rule['name']
    return 'msg:%s' % rule['message'] if rule['message'] else 'id:%d' % (rule['id'] or 0)


# ---------------------------------------------------------------- window

if tk is not None:

    class CommentRulesWindow(object):
        """Window "CAN Trace Viewer – Comment Rules": choice of message, signal or environment variable,
        form for a rule, overview of the rules. source() gives a dict: 'messages' (of the database),
        'environment' (names of environment variables), 'unknown_ids' (IDs of the trace without a message),
        'db_environment', 'value_texts'(target) -> texts of the value table, 'signal'(rule) -> signal of the
        database, 'rule_errors' ({index: text}), 'trace_path'. on_change(rules) after every change (the viewer
        applies them and writes the rules file of the trace); "Laden…"/"Speichern unter…" use other files."""

        def __init__(self, parent, rules, source, on_change, settings, status=None, attach_menu=None):
            self.source, self.on_change = source, on_change
            self.settings = settings
            self.rules = [dict(rule) for rule in rules]
            self.target = None  # template of the chosen target (kind, message, id, signal, name)
            self.editing = None  # index of the rule shown in the form
            window = self.window = tk.Toplevel(parent)
            apply_appearance(window)
            window.title(tr('CAN Trace Viewer – Comment Rules'))
            window.geometry(initial_geometry(window, {'geometry': settings.get('rules_geometry')}, '900x680'))
            window.minsize(640, 560)
            theme = self.theme = Theme(window)
            theme.header(window, tr('Comment Rules'), tr('Bemerkungen automatisch aus Regeln'))
            self.status = tk.StringVar()
            set_text(self.status, status or 'Bereit')
            theme.footer(window, self.status)
            body = tk.Frame(window, background=C.APP_BG)
            body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

            self.search = tk.StringVar()
            self.target_label = tk.StringVar(value=tr('(keine Auswahl)'))
            self.condition = tk.StringVar(value=condition_text('any'))
            self.value = tk.StringVar()
            self.text = tk.StringVar()
            self.where = tk.StringVar()

            # overview of the rules (bottom)
            rules_card, bar = theme.pane(body, tr('Regeln'))
            rules_card.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True, pady=(10, 0))
            ttk.Button(bar, text=tr('Speichern unter…'), command=self.save_as).pack(side=tk.RIGHT, padx=4, pady=2)
            ttk.Button(bar, text=tr('Laden…'), command=self.load).pack(side=tk.RIGHT, padx=4, pady=2)
            ttk.Button(bar, text=tr('Aus CAPL (*.can)…'), command=self.import_capl).pack(side=tk.RIGHT, padx=4,
                                                                                       pady=2)
            frame = ttk.Frame(rules_card, padding=(4, 4, 0, 4))
            frame.pack(fill=tk.BOTH, expand=True)
            columns = (('active', 'Aktiv', 64, 'center'), ('kind', 'Art', 170, 'w'),
                       ('target', 'Ziel', 240, 'w'), ('condition', 'Bedingung', 220, 'w'),
                       ('text', 'Text', 300, 'w'))
            tree = self.rules_tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show='headings',
                                                  selectmode='browse', height=7)
            for name, title, width, anchor in columns:
                tree.heading(name, text=tr(title), anchor=anchor)
                tree.column(name, width=width, minwidth=40, anchor=anchor, stretch=name == 'text')
            tree.tag_configure('off', foreground=C.MUTED)
            tree.tag_configure('invalid', foreground=C.DANGER)
            scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=scroll.set)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scroll.pack(side=tk.RIGHT, fill=tk.Y)
            tree.bind('<<TreeviewSelect>>', self.on_rule_select)
            tree.bind('<Button-1>', self.on_rule_click)
            tree.bind('<Delete>', lambda event: self.remove())
            tree.bind('<BackSpace>', lambda event: self.remove())

            top = tk.Frame(body, background=C.APP_BG)  # keeps its height, the overview gets the rest
            top.pack(side=tk.TOP, fill=tk.X)
            # target selection (left)
            card, _ = theme.pane(top, tr('Nachricht, Signal oder Umgebungsvariable'))
            card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            search = ttk.Frame(card, padding=(12, 8, 12, 4))
            search.pack(fill=tk.X)
            ttk.Label(search, text='Search').pack(side=tk.LEFT)
            entry = ttk.Entry(search, textvariable=self.search)
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))
            frame = ttk.Frame(card, padding=(4, 0, 0, 4))
            frame.pack(fill=tk.BOTH, expand=True)
            targets = self.target_tree = ttk.Treeview(frame, show='tree', selectmode='browse', height=10)
            targets.tag_configure('group', font=theme.font_heading)
            targets.tag_configure('empty', foreground=C.MUTED)
            scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=targets.yview)
            targets.configure(yscrollcommand=scroll.set)
            targets.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scroll.pack(side=tk.RIGHT, fill=tk.Y)
            targets.bind('<<TreeviewSelect>>', self.on_target_select)
            self.search.trace_add('write', lambda *args: self.fill_targets())

            # form (right)
            form_card, _ = theme.pane(top, tr('Regel'))
            form_card.pack(side=tk.LEFT, fill=tk.BOTH, padx=(10, 0))
            form = ttk.Frame(form_card, padding=(12, 10))
            form.pack(fill=tk.BOTH, expand=True)
            ttk.Label(form, text=tr('Ziel:')).grid(row=0, column=0, sticky=tk.W, pady=3)
            ttk.Label(form, textvariable=self.target_label, font=theme.font_title).grid(
                row=0, column=1, columnspan=2, sticky=tk.W, padx=(8, 0), pady=3)
            ttk.Label(form, text=tr('Bedingung:')).grid(row=1, column=0, sticky=tk.W, pady=3)
            self.condition_box = ttk.Combobox(form, textvariable=self.condition, state='readonly', width=10,
                                              values=[condition_text(item) for item in CONDITIONS])
            self.condition_box.grid(row=1, column=1, sticky=tk.W, padx=(8, 0), pady=3)
            self.condition_box.bind('<<ComboboxSelected>>', lambda event: self._update_form_state())
            self.value_box = ttk.Combobox(form, textvariable=self.value, width=18)
            self.value_box.grid(row=1, column=2, sticky=tk.EW, padx=(8, 0), pady=3)
            ttk.Label(form, text=tr('Zusätzlich:')).grid(row=2, column=0, sticky=tk.W, pady=3)
            self.where_entry = ttk.Entry(form, textvariable=self.where, width=36)
            self.where_entry.grid(row=2, column=1, columnspan=2, sticky=tk.EW, padx=(8, 0), pady=3)
            theme.bind_tooltip(self.where_entry, lambda: tr(WHERE_HELP))
            ttk.Label(form, text=tr('Text:')).grid(row=3, column=0, sticky=tk.W, pady=3)
            text_entry = ttk.Entry(form, textvariable=self.text, width=36)
            text_entry.grid(row=3, column=1, columnspan=2, sticky=tk.EW, padx=(8, 0), pady=3)
            text_entry.bind('<Return>', lambda event: self.apply())
            form.columnconfigure(2, weight=1)
            hint = ttk.Label(form, text=tr(PLACEHOLDER_HELP), foreground=C.MUTED, font=theme.font_axis,
                             justify=tk.LEFT, wraplength=330)
            hint.grid(row=4, column=0, columnspan=3, sticky=tk.EW, pady=(6, 0))
            buttons = ttk.Frame(form)
            buttons.grid(row=5, column=0, columnspan=3, sticky=tk.EW, pady=(12, 0))
            ttk.Button(buttons, text=tr('Neu'), command=self.new).pack(side=tk.LEFT)
            self.remove_button = ttk.Button(buttons, text=tr('Entfernen'), command=self.remove)
            self.remove_button.pack(side=tk.LEFT, padx=(6, 0))
            self.apply_button = ttk.Button(buttons, text=tr('Hinzufügen'), style='Accent.TButton',
                                           command=self.apply)
            self.apply_button.pack(side=tk.RIGHT)

            window.protocol('WM_DELETE_WINDOW', self.close)
            window.bind('<Escape>', lambda event: self.close())
            if attach_menu is not None:
                attach_menu(window)
            self.on_close = None
            self.fill_targets()
            self.render_rules()
            self.new()
            entry.focus_set()

        # ---- data from the viewer

        def refresh_source(self):
            """The database or the trace changed: new targets."""
            self.fill_targets()
            self.render_rules()
            self._update_values()

        def set_rules(self, rules, status=None):
            """Rules changed outside (e.g. a trace with its own rules file was loaded)."""
            self.rules = [dict(rule) for rule in rules]
            self.render_rules()
            self.new()
            if status:
                self.set_status(*status)

        def set_status(self, template, *args):
            set_text(self.status, template, *args)

        # ---- targets

        def fill_targets(self):
            tree = self.target_tree
            tree.delete(*tree.get_children())
            source = self.source()
            self.templates = {}
            groups = target_groups(source.get('messages'), source.get('environment') or (),
                                   source.get('unknown_ids') or ())
            query = self.search.get().strip().casefold()
            chosen = target_key(dict(self._blank(), **self.target)) if self.target else None
            for index, (title, items) in enumerate(groups):
                group = 'group:%d' % index
                shown = []
                for key, text, template, children in items:
                    hit = not query or query in text.casefold()
                    kids = [child for child in children if hit or query in child[1].casefold()]
                    if hit or kids:
                        shown.append((key, text, template, kids))
                if not shown:
                    continue
                tree.insert('', tk.END, iid=group, text=title, tags=('group',),
                            open=bool(query) or len(groups) == 1 or any(
                                key == chosen or any(child[0] == chosen for child in kids)
                                for key, _, _, kids in shown))
                for key, text, template, kids in shown:
                    self.templates[key] = template
                    tree.insert(group, tk.END, iid=key, text=text,
                                open=bool(query and kids) or any(child[0] == chosen for child in kids))
                    for child_key, child_text, child_template, _ in kids:
                        self.templates[child_key] = child_template
                        tree.insert(key, tk.END, iid=child_key, text=child_text)
            if not groups:
                tree.insert('', tk.END, iid='__empty__', text=tr('Keine Datenbasis und kein Trace geladen.'),
                            tags=('empty',))
            if chosen and tree.exists(chosen):
                self._selecting = True
                tree.selection_set(chosen)
                tree.see(chosen)
                self._selecting = False

        def on_target_select(self, event=None):
            if getattr(self, '_selecting', False):
                return
            selection = self.target_tree.selection()
            if not selection or selection[0] not in self.templates:
                return
            self.target = dict(self.templates[selection[0]])
            self._show_target()

        def _show_target(self):
            if self.target is None:
                self.target_label.set(tr('(keine Auswahl)'))
            else:
                rule = dict(self._blank(), **self.target)
                self.target_label.set('%s: %s' % (kind_text(rule['kind']), target_text(rule)))
            self._update_values()
            self._update_form_state()

        def _update_values(self):
            texts = []
            if self.target and self.target.get('kind') != 'message':
                texts = self.source().get('value_texts', lambda target: [])(self.target)
            self.value_box.configure(values=texts)

        def _update_form_state(self):
            message = self.target is None or self.target.get('kind') == 'message'
            self.condition_box.state(['disabled'] if message else ['!disabled', 'readonly'])
            any_value = self._condition() == 'any'
            self.value_box.state(['disabled'] if message or any_value else ['!disabled'])
            env = self.target is not None and self.target.get('kind') == 'env'
            self.where_entry.state(['disabled'] if env else ['!disabled'])
            self.apply_button.configure(text=tr('Übernehmen') if self.editing is not None else tr('Hinzufügen'))
            self.remove_button.state(['!disabled'] if self.editing is not None else ['disabled'])

        def _condition(self):
            shown = self.condition.get()
            return next((item for item in CONDITIONS if condition_text(item) == shown), 'any')

        @staticmethod
        def _blank():
            return {'kind': 'message', 'message': '', 'id': None, 'signal': '', 'name': '', 'condition': 'any',
                    'value': '', 'where': '', 'text': '', 'enabled': True}

        # ---- form

        def new(self):
            """Empty form for a new rule (the chosen target stays)."""
            self.editing = None
            self.condition.set(condition_text('any'))
            self.value.set('')
            self.where.set('')
            self.text.set('')
            self.rules_tree.selection_remove(*self.rules_tree.selection())
            self._show_target()

        def preset(self, template, text=None):
            """Choose a target from outside (right click in the trace table). text: rule text taken over
            (the remark of the row); then the focus goes to the condition, which is all that is missing."""
            self.new()
            self.target = dict(template)
            self.search.set('')
            self.fill_targets()
            self._show_target()
            if text:
                self.text.set(text)
                self.set_status('Neue Regel mit der Bemerkung: Bedingung ergänzen und „Hinzufügen“ wählen.')
                field = self.where_entry if self.target.get('kind') == 'message' else self.condition_box
                field.focus_set()

        def apply(self):
            if self.target is None:
                messagebox.showerror(tr('Comment Rules'), tr('Bitte eine Nachricht, ein Signal oder eine '
                                                             'Umgebungsvariable wählen.'), parent=self.window)
                return
            if not self.text.get().strip():
                messagebox.showerror(tr('Comment Rules'), tr('Bitte einen Text angeben.'), parent=self.window)
                return
            rule = dict(self._blank(), **self.target)
            rule.update({'condition': self._condition(), 'value': self.value.get().strip(),
                         'text': self.text.get()})
            if rule['kind'] != 'env':
                try:
                    rule['where'] = where_text(parse_where(self.where.get()))
                except ValueError as error:
                    messagebox.showerror(tr('Comment Rules'), str(error), parent=self.window)
                    return
            if self.editing is not None:
                rule['enabled'] = self.rules[self.editing].get('enabled', True)
            if rule['kind'] != 'message' and rule['condition'] != 'any' and not rule['value']:
                messagebox.showerror(tr('Comment Rules'), tr('Bitte einen Wert angeben.'), parent=self.window)
                return
            rule = normalize_rule(rule)
            if rule is None:
                return
            source = self.source()
            try:
                compile_rule(rule, source.get('signal', lambda rule: None)(rule),
                             (source.get('db_environment') or {}).get(rule['name']))
            except ValueError as error:
                messagebox.showerror(tr('Comment Rules'), str(error), parent=self.window)
                return
            if self.editing is not None:
                self.rules[self.editing] = rule
                index = self.editing
                self.set_status('Regel geändert.')
            else:
                self.rules.append(rule)
                index = len(self.rules) - 1
                self.set_status('Regel hinzugefügt.')
            self.editing = None
            self._changed()
            self._select_rule(index)

        def remove(self):
            if self.editing is None:
                return
            del self.rules[self.editing]
            self.set_status('Regel entfernt.')
            self._changed()
            self.new()

        def _changed(self):
            self.render_rules()
            self.on_change([dict(rule) for rule in self.rules])

        # ---- overview

        def render_rules(self):
            tree = self.rules_tree
            tree.delete(*tree.get_children())
            source = self.source()
            for index, rule in enumerate(self.rules):
                condition = rule_condition_text(rule)
                tags = () if rule.get('enabled', True) else ('off',)
                if index in (source.get('rule_errors') or {}):
                    tags = ('invalid',)
                tree.insert('', tk.END, iid=str(index), tags=tags, values=(
                    CHECKED if rule.get('enabled', True) else UNCHECKED, kind_text(rule['kind']),
                    target_text(rule), condition, rule['text']))
            if self.editing is not None and tree.exists(str(self.editing)):
                tree.selection_set(str(self.editing))  # on_rule_select ignores the rule already shown

        def _select_rule(self, index):
            """Select a rule in the overview and show it in the form (Tk does not report a selection made by
            the program everywhere, so the form is filled directly)."""
            if self.rules_tree.exists(str(index)):
                self.rules_tree.selection_set(str(index))
                self.rules_tree.see(str(index))
                self.on_rule_select()

        def on_rule_click(self, event):
            tree = self.rules_tree
            row = tree.identify_row(event.y)
            if row and tree.identify_column(event.x) == '#1':
                index = int(row)
                self.rules[index]['enabled'] = not self.rules[index].get('enabled', True)
                self._changed()
                return 'break'
            return None

        def on_rule_select(self, event=None):
            selection = self.rules_tree.selection()
            if not selection or int(selection[0]) == self.editing or int(selection[0]) >= len(self.rules):
                return
            index = int(selection[0])
            rule = self.rules[index]
            self.editing = index
            self.target = dict((key, rule[key]) for key in ('kind', 'message', 'id', 'signal', 'name'))
            self.condition.set(condition_text(rule['condition']))
            self.value.set(rule['value'])
            self.where.set(rule.get('where', ''))
            self.text.set(rule['text'])
            self.fill_targets()
            self._show_target()

        # ---- files

        def _folder(self):
            path = self.source().get('trace_path')
            return os.path.dirname(path) if path else os.getcwd()

        def load(self):
            path = filedialog.askopenfilename(
                parent=self.window, title=tr('Regeln laden'), initialdir=self._folder(),
                filetypes=[(tr('Regeln') + ' (*%s)' % SUFFIX, '*.json'), (tr('Alle Dateien'), '*')])
            if not path:
                return
            try:
                rules = read_rules_file(path)
            except (OSError, ValueError) as error:
                messagebox.showerror(tr('Comment Rules'), tr('Regeln nicht gelesen: %s') % error,
                                     parent=self.window)
                return
            self.rules = rules
            self.set_status('Regeln geladen: %s', path)
            self._changed()
            self.new()

        def save_as(self):
            path = self.source().get('trace_path')
            stem = os.path.splitext(os.path.basename(path))[0] if path else 'CAN Trace'
            target = ask_save_path(parent=self.window, title=tr('Regeln speichern unter'),
                                   initialdir=self._folder(), initialfile=stem + SUFFIX,
                                   defaultextension='.json', filetypes=[(tr('Regeln') + ' (*.json)', '*.json')])
            if not target:
                return
            try:
                write_rules_file(target, self.rules)
            except OSError as error:
                messagebox.showerror(tr('Comment Rules'), tr('Regeln nicht gespeichert: %s') % error,
                                     parent=self.window)
                return
            self.set_status('Regeln gespeichert: %s', target)

        def import_capl(self):
            """Button "Aus CAPL (*.can)…": rules from the writeLineEx outputs of a CAPL program."""
            from CAN_CaplImport import CaplImportDialog, decode_capl
            from CAN_Common import workspace_dir
            folder = self.settings.get('capl_folder') or os.path.join(workspace_dir(), 'Nodes')
            if not os.path.isdir(folder):
                folder = self._folder()
            path = filedialog.askopenfilename(
                parent=self.window, title=tr('CAPL-Programm wählen'), initialdir=folder,
                filetypes=[(tr('CAPL-Programm') + ' (*.can)', '*.can'), (tr('Alle Dateien'), '*')])
            if not path:
                return
            self.settings['capl_folder'] = os.path.dirname(path)
            try:
                with open(path, 'rb') as handle:
                    text = decode_capl(handle.read())
            except OSError as error:
                messagebox.showerror(tr('Comment Rules'), tr('Datei nicht gelesen: %s') % error, parent=self.window)
                return
            source = self.source()
            database = {'messages': source.get('messages') or [], 'environment': source.get('db_environment') or {}}
            CaplImportDialog(self.window, path, text, database, self._capl_rules, self.settings)

        def _capl_rules(self, rules):
            added = [rule for rule in rules if rule not in self.rules]
            if not added:
                self.set_status('Keine neuen Regeln übernommen.')
                return
            self.rules.extend(added)
            self.set_status('%s Regeln aus CAPL übernommen.', str(len(added)))
            self._changed()
            self.new()
            self.rules_tree.see(str(len(self.rules) - 1))

        # ---- window

        def lift(self):
            self.window.deiconify()
            self.window.lift()
            self.window.focus_force()

        def remember_geometry(self):
            try:
                self.settings['rules_geometry'] = window_geometry(self.window)
            except tk.TclError:
                pass

        def language_changed(self):
            self.fill_targets()
            self.render_rules()
            self.condition_box.configure(values=[condition_text(item) for item in CONDITIONS])
            self._show_target()

        def close(self):
            self.remember_geometry()
            self.window.destroy()
            if self.on_close is not None:
                self.on_close()
