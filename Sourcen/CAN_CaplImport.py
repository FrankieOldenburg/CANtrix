#!/usr/bin/env python3
"""Regeln für automatische Bemerkungen (CAN_CommentRules) aus den Textausgaben eines CAPL-Programms (*.can).

analyze_capl(text, database) sucht in den Ereignissen "on message <Nachricht>" und "on envVar <Variable>" die
Aufrufe von writeLineEx/writeEx (und auf Wunsch write) und macht daraus Vorschläge (Proposal):
- Ziel: die Nachricht (Präfixe wie "CAN::" oder "CAN1." entfallen, "0x123" = ID) bzw. die Umgebungsvariable.
- Bedingungen der umgebenden if/else/switch, soweit sie nur vom Frame abhängen:
  this.byte(n) == v, this.byte(n) & m, (this.byte(n) & m) == v, this.Signal == v (Rohwert, wie in CAPL),
  this.Signal.phys < v, getValue(this) == v (Umgebungsvariable); auch über lokale Variablen, denen vorher ein
  solcher Wert zugewiesen wurde (rpm = this.MotorRPM.phys). Mehrere mit && werden alle übernommen, || ergibt
  mehrere Regeln, ein else-Zweig die Umkehrung einer einzelnen Bedingung. Ausgabeschalter der Form
  "Variable & KONSTANTE" (z. B. write_selected & W_CPD) entfallen ohne Hinweis. Bedingungen auf CAPL-Zustand
  (Zähler, Flags, Timer) lassen sich nicht übertragen: die Regel gilt dann ohne sie (Hinweis).
- Text: der Formatstring; Argumente werden zu Platzhaltern der Regeln: timeNow()/100000.0 und
  timeNowFloat()/100000.0 -> %g{t} (andere Teiler -> {t*Faktor}), timeNowNS()/1e9 -> {t}, this.Signal(.phys)
  -> {Signal}, this.Signal (Rohwert) -> {Signal.raw}, this.byte(n) -> {byte(n)}, this.id -> {id},
  this.dlc -> {dlc}, getValue(this) -> {value}. Andere Argumente (CAPL-Variablen) bleiben als ‹Ausdruck› im
  Text stehen (Hinweis).
Ausgaben in anderen Ereignissen (on timer, on start, on key, Funktionen) werden gezählt, aber nicht übernommen.

CaplImportDialog zeigt die Vorschläge mit Hinweisen; die gewählten gehen als Regeln an on_import(rules).

Nur Standardbibliothek, kompatibel mit Python 3.6.
"""
import re

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:  # pragma: no cover
    tk = None

from CAN_Common import C, Theme, apply_appearance, attach_dialog, initial_geometry, js_number, window_geometry
from CAN_Language import set_text, tr

WRITE_FUNCTIONS = {'writelineex': 2, 'writeex': 2, 'write': 0}  # name -> index of the format argument
CHECKED, UNCHECKED = '☑', '☐'
COMPARE = ('==', '!=', '<', '<=', '>', '>=')
INVERSE = {'==': '!=', '!=': '==', '<': '>=', '>=': '<', '>': '<=', '<=': '>'}
SWAPPED = {'==': '==', '!=': '!=', '<': '>', '>': '<', '<=': '>=', '>=': '<='}

_TOKEN_RE = re.compile(r'''
    (?P<ws>\s+)
  | (?P<comment>//[^\n]*|/\*.*?(?:\*/|\Z))
  | (?P<string>"(?:[^"\\\n]|\\.)*")
  | (?P<char>'(?:[^'\\\n]|\\.)*')
  | (?P<number>0[xX][0-9a-fA-F]+[uUlL]*|(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?[fFuUlL]*)
  | (?P<name>[A-Za-z_]\w*)
  | (?P<op>::|->|\+\+|--|<<=|>>=|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^]=|[-+*/%&|^~!<>=?:.,;(){}\[\]@$])
  | (?P<other>.)
''', re.S | re.X)


class Token(object):
    __slots__ = ('kind', 'text', 'line')

    def __init__(self, kind, text, line):
        self.kind, self.text, self.line = kind, text, line

    def __repr__(self):
        return self.text


def decode_capl(data):
    """Text of a CAPL file (bytes): UTF-8 if declared or valid, otherwise Windows-1252."""
    head = data[:200].decode('ascii', 'replace')
    match = re.search(r'@!Encoding:(\d+)', head)
    if match and match.group(1) == '65001':
        return data.decode('utf-8', 'replace')
    if not match:
        try:
            return data.decode('utf-8')
        except UnicodeDecodeError:
            pass
    return data.decode('cp1252', 'replace')


def tokenize(text):
    tokens, line = [], 1
    for match in _TOKEN_RE.finditer(text):
        kind = match.lastgroup
        value = match.group()
        if kind not in ('ws', 'comment'):
            tokens.append(Token(kind, value, line))
        line += value.count('\n')
    return tokens


_SPACED = set(COMPARE) | {'&&', '||', '=', '?', ':', '&', '|'}


def _text(tokens):
    """Readable text of tokens (for hints)."""
    out, previous = '', None
    for token in tokens:
        if previous is not None and (token.text in _SPACED or previous.text in _SPACED or (
                token.kind in ('name', 'number', 'string') and previous.kind in ('name', 'number', 'string'))):
            out += ' '
        out += token.text
        previous = token
    return out


def _string_value(text):
    """Content of a C string literal."""
    body = text[1:-1]
    escapes = {'n': ' ', 't': ' ', 'r': '', '\\': '\\', '"': '"', "'": "'", '0': ''}
    return re.sub(r'\\(.)', lambda match: escapes.get(match.group(1), match.group(1)), body)


def _split(tokens, separator):
    """Tokens split at a separator outside of brackets."""
    parts, current, depth = [], [], 0
    for token in tokens:
        if token.text in ('(', '['):
            depth += 1
        elif token.text in (')', ']'):
            depth -= 1
        if depth == 0 and token.text == separator:
            parts.append(current)
            current = []
        else:
            current.append(token)
    parts.append(current)
    return parts


def _strip_parens(tokens):
    while len(tokens) >= 2 and tokens[0].text == '(' and tokens[-1].text == ')':
        depth = 0
        for index, token in enumerate(tokens):
            depth += token.text == '('
            depth -= token.text == ')'
            if depth == 0 and index < len(tokens) - 1:
                return tokens
        tokens = tokens[1:-1]
    return tokens


def _number(tokens):
    """Number of a literal (also negative, hex, char), None otherwise."""
    text = ''.join(token.text for token in tokens)
    if re.match(r"^'.'$", text):
        return float(ord(text[1]))
    text = re.sub(r'[uUlLfF]+$', '', text) if not text.lower().startswith('0x') else re.sub(r'[uUlL]+$', '', text)
    try:
        if re.match(r'^-?0[xX][0-9a-fA-F]+$', text):
            return float(int(text, 16))
        return float(text)
    except ValueError:
        return None


# ---------------------------------------------------------------- operands

class Operand(object):
    """A value that depends only on the frame: ('byte', n), ('signal', name, raw), ('value',), ('time', factor),
    ('id',), ('dlc',); with an optional mask."""

    def __init__(self, kind, name=None, raw=False, mask=None, factor=1.0):
        self.kind, self.name, self.raw, self.mask, self.factor = kind, name, raw, mask, factor

    def key(self):
        if self.kind == 'byte':
            return 'byte(%d)' % self.name
        if self.kind == 'signal':
            return self.name + ('.raw' if self.raw else '')
        if self.kind == 'time':
            return 't' if abs(self.factor - 1.0) < 1e-12 else 't*%s' % ('%.10g' % self.factor)
        return self.kind


class Handler(object):
    def __init__(self, kind, target, line):
        self.kind, self.target, self.line = kind, target, line  # kind 'message' | 'envVar' | other
        self.aliases = {}  # local variable -> tokens of the value assigned to it


def _operand(tokens, handler, depth=0):
    """Operand of tokens (after resolving local variables), None if it depends on more than the frame."""
    tokens = _strip_parens(tokens)
    texts = [token.text for token in tokens]
    if len(tokens) == 1 and tokens[0].kind == 'name' and tokens[0].text in handler.aliases and depth < 5:
        return _operand(handler.aliases[tokens[0].text], handler, depth + 1)
    lower = [text.lower() for text in texts]
    # casts like (byte)this.byte(1), (int)this.Sig
    if len(tokens) > 3 and texts[0] == '(' and texts[2] == ')' and tokens[1].kind == 'name':
        return _operand(tokens[3:], handler, depth)
    if lower[:1] == ['this'] and len(texts) >= 3 and texts[1] == '.':
        member = lower[2]
        if member == 'byte' and len(texts) == 6 and texts[3] == '(' and texts[5] == ')':
            index = _number(tokens[4:5])
            return Operand('byte', int(index)) if index is not None else None
        if member in ('id', 'dlc') and len(texts) == 3:
            return Operand(member)
        if member in ('byte', 'word', 'dword', 'qword', 'time', 'dir', 'msgchannel', 'can', 'type', 'rtr',
                      'simulated', 'time_ns', 'fdf', 'brs', 'char', 'int', 'long'):
            return None
        if len(texts) == 3:
            return Operand('signal', tokens[2].text, raw=True)  # this.Signal: raw value in CAPL
        if len(texts) == 5 and texts[3] == '.' and lower[4] in ('phys', 'raw', 'raw64'):
            return Operand('signal', tokens[2].text, raw=lower[4] != 'phys')
        return None
    if lower in (['getvalue', '(', 'this', ')'], ['@', 'this'], ['$', 'this'], ['this']) and \
            handler.kind == 'envVar':
        return Operand('value')
    if lower[:1] in (['timenow'], ['timenowfloat'], ['timenowns'], ['timenowint64']):
        unit = 1e9 if lower[0] == 'timenowns' else 1e5  # ticks per second
        if texts[1:3] != ['(', ')']:
            return None
        rest = tokens[3:]
        if not rest:
            return Operand('time', factor=unit)
        if len(rest) >= 2 and rest[0].text in ('/', '*'):
            value = _number(rest[1:])
            if value:
                return Operand('time', factor=unit / value if rest[0].text == '/' else unit * value)
        return None
    # masks: x & m
    parts = _split(tokens, '&')
    if len(parts) == 2 and len(tokens) > 2:
        left, right = parts
        mask = _number(right)
        inner = _operand(left, handler, depth + 1)
        if mask is None:
            mask, inner = _number(left), _operand(right, handler, depth + 1)
        if mask is not None and inner is not None and inner.kind in ('byte', 'signal') and inner.mask is None:
            inner.mask = int(mask)
            if inner.kind == 'signal':
                inner.raw = True
            return inner
    return None


def _is_switch_flag(tokens):
    """Output switch like 'write_selected & W_CPD' (variable & CONSTANT): left out without a hint."""
    tokens = _strip_parens(tokens)
    return (len(tokens) == 3 and tokens[1].text == '&' and tokens[0].kind == 'name' and tokens[2].kind == 'name'
            and tokens[2].text.isupper() and tokens[0].text.lower() != 'this')


def _depends_on_frame(tokens):
    return any(token.text.lower() in ('this', 'getvalue') for token in tokens)


# ---------------------------------------------------------------- conditions

class Atom(object):
    """A transferable condition: operand, comparison (None = mask not 0) and value."""

    def __init__(self, operand, op, value):
        self.operand, self.op, self.value = operand, op, value

    def inverted(self):
        if self.op is None:
            return Atom(self.operand, '==', 0.0)
        return Atom(self.operand, INVERSE[self.op], self.value)


def _atom(tokens, handler):
    """Atom of a single comparison, None if not transferable."""
    tokens = _strip_parens(tokens)
    if tokens and tokens[0].text == '!':
        inner = _atom(tokens[1:], handler)
        return inner.inverted() if inner is not None and inner.op is None else (
            inner.inverted() if inner is not None else None)
    depth = 0
    for index, token in enumerate(tokens):
        if token.text in ('(', '['):
            depth += 1
        elif token.text in (')', ']'):
            depth -= 1
        elif depth == 0 and token.text in COMPARE:
            left, right = tokens[:index], tokens[index + 1:]
            operand, value, op = _operand(left, handler), _number(_strip_parens(right)), token.text
            if operand is None or value is None:
                operand, value, op = _operand(right, handler), _number(_strip_parens(left)), SWAPPED[token.text]
            if operand is None or value is None or operand.kind in ('time', 'id', 'dlc'):
                return None
            return Atom(operand, op, value)
    operand = _operand(tokens, handler)
    if operand is not None and (operand.mask is not None or operand.kind in ('byte', 'signal', 'value')):
        return Atom(operand, None if operand.mask is not None else '!=', 0.0)
    return None


class Condition(object):
    """Condition tokens of an if/case with the branch (negated = else)."""

    def __init__(self, tokens, negated=False, label=None):
        self.tokens, self.negated, self.label = tokens, negated, label


def _alternatives(conditions, handler):
    """[(atoms, hints)] for the conditions around an output: each entry is one rule (|| gives several)."""
    alternatives = [([], [])]
    for condition in conditions:
        tokens = condition.tokens
        text = _text(tokens)
        if condition.label == 'default':
            for atoms, hints in alternatives:
                hints.append(tr('default-Zweig von switch (%s) nicht übertragen') % text)
            continue
        if condition.negated:
            parts = _split(_strip_parens(tokens), '&&')
            atoms_ = [_atom(part, handler) for part in parts]
            usable = [part for part, atom in zip(parts, atoms_) if not _is_switch_flag(part)]
            if len(usable) == 1 and _atom(usable[0], handler) is not None and '||' not in [t.text for t in tokens]:
                atom = _atom(usable[0], handler).inverted()
                for atoms, hints in alternatives:
                    atoms.append(atom)
            elif usable:
                for atoms, hints in alternatives:
                    hints.append(_state_hint(tokens, negated=True))
            continue
        options = []  # disjunction of conjunctions
        for branch in _split(_strip_parens(tokens), '||'):
            atoms_, hints_ = [], []
            for part in _split(_strip_parens(branch), '&&'):
                if _is_switch_flag(part):
                    continue
                atom = _atom(part, handler)
                if atom is not None:
                    atoms_.append(atom)
                else:
                    hints_.append(_state_hint(part))
            options.append((atoms_, hints_))
        if len(options) > 1 and any(hints for _, hints in options):
            for atoms, hints in alternatives:
                hints.append(_state_hint(tokens))
            continue
        alternatives = [(atoms + more, hints + more_hints) for atoms, hints in alternatives
                        for more, more_hints in options]
    return alternatives


def _state_hint(tokens, negated=False):
    text = _text(_strip_parens(tokens))
    if _depends_on_frame(tokens):
        template = tr('else-Zweig von (%s) nicht übertragen') if negated else tr('Bedingung (%s) nicht übertragen')
    else:
        template = tr('else-Zweig von (%s) hängt vom CAPL-Zustand ab') if negated else \
            tr('Bedingung (%s) hängt vom CAPL-Zustand ab')
    return template % text


# ---------------------------------------------------------------- format strings

_SPEC_RE = re.compile(r'%([-+ #0]*)(\d+|\*)?(\.\d+|\.\*)?(I64|ll|l|h|L)?([diouxXeEfgGcs])')


def _argument(tokens, handler):
    """Placeholder key of a format argument, None if it depends on more than the frame."""
    operand = _operand(tokens, handler)
    if operand is None or operand.mask is not None:
        return None
    return operand.key()


def convert_format(fmt, args, handler):
    """(template of a rule, unknown argument texts) of a CAPL format string with its arguments."""
    out, unknown, position, index = [], [], 0, 0
    for match in re.finditer(r'%%|%[^%]?', fmt):
        out.append(fmt[position:match.start()].replace('{', '(').replace('}', ')'))
        position = match.end()
        if match.group() == '%%':
            out.append('%%')
            continue
        spec = _SPEC_RE.match(fmt, match.start())
        if spec is None:
            out.append('%%')  # not a conversion (e.g. a damaged character after %)
            position = match.start() + 1
            continue
        position = spec.end()
        flags, width, precision, _, letter = spec.groups()
        if width == '*' or precision == '.*':
            index += (width == '*') + (precision == '.*')
            width = '' if width == '*' else width
            precision = '' if precision == '.*' else precision
        argument = args[index] if index < len(args) else None
        index += 1
        key = _argument(argument, handler) if argument else None
        if key is None:
            shown = _text(argument) if argument else '?'
            unknown.append(shown)
            out.append('‹%s›' % shown)
            continue
        if letter == 's':
            letter = ''
        out.append('%' + (flags or '') + (width or '') + (precision or '') + letter + '{' + key + '}')
    out.append(fmt[position:].replace('{', '(').replace('}', ')'))
    return ''.join(out), unknown


# ---------------------------------------------------------------- parser

class Output(object):
    """A write call: handler, conditions around it, format string and arguments."""

    def __init__(self, handler, conditions, function, fmt, args, line):
        self.handler, self.conditions, self.function = handler, conditions, function
        self.fmt, self.args, self.line = fmt, args, line


class _Parser(object):
    def __init__(self, tokens, functions):
        self.tokens, self.position = tokens, 0
        self.functions = functions
        self.outputs, self.skipped = [], {}

    def peek(self, offset=0):
        index = self.position + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def take(self):
        token = self.peek()
        self.position += 1
        return token

    def group(self, opening='(', closing=')'):
        """Tokens inside the next (...) (or {...})."""
        if self.peek() is None or self.peek().text != opening:
            return []
        self.take()
        depth, inner = 1, []
        while self.peek() is not None:
            token = self.take()
            if token.text == opening:
                depth += 1
            elif token.text == closing:
                depth -= 1
                if depth == 0:
                    break
            inner.append(token)
        return inner

    def run(self):
        while self.peek() is not None:
            token = self.peek()
            if token.text.lower() == 'on' and self.peek(1) is not None and self.peek(1).kind == 'name':
                self.take()
                kind = self.take().text
                header = []
                while self.peek() is not None and self.peek().text != '{':
                    header.append(self.take())
                handler = self._handler(kind, header, token.line)
                self.block(handler, [])
            elif token.text == '{':
                self.block(Handler('other', None, token.line), [])  # variables, includes, functions
            else:
                self.take()

    @staticmethod
    def _handler(kind, header, line):
        kind_lower = kind.lower()
        texts = [token.text for token in header]
        if kind_lower == 'message' and texts and texts != ['*'] and '-' not in texts and ',' not in texts:
            parts = [token for token in header if token.kind in ('name', 'number')]
            target = parts[-1].text if parts else ''
            return Handler('message', target, line)
        if kind_lower == 'envvar' and len(header) == 1:
            return Handler('envVar', header[0].text, line)
        return Handler('other', 'on %s %s' % (kind, _text(header)), line)

    def block(self, handler, conditions):
        if self.peek() is None or self.peek().text != '{':
            return
        self.take()
        while self.peek() is not None and self.peek().text != '}':
            self.statement(handler, conditions)
        if self.peek() is not None:
            self.take()

    def statement(self, handler, conditions):
        token = self.peek()
        if token is None:
            return
        word = token.text
        if word == '{':
            self.block(handler, conditions)
        elif word == 'if':
            self.take()
            condition = self.group()
            self.statement(handler, conditions + [Condition(condition)])
            if self.peek() is not None and self.peek().text == 'else':
                self.take()
                self.statement(handler, conditions + [Condition(condition, negated=True)])
        elif word == 'switch':
            self.take()
            subject = self.group()
            self.switch(handler, conditions, subject)
        elif word in ('for', 'while'):
            self.take()
            self.group()
            if self.peek() is not None and self.peek().text == ';':
                self.take()
            else:
                self.statement(handler, conditions)
        elif word == 'do':
            self.take()
            self.statement(handler, conditions)
            if self.peek() is not None and self.peek().text == 'while':
                self.take()
                self.group()
            if self.peek() is not None and self.peek().text == ';':
                self.take()
        elif word in ('else', ';', ')'):
            self.take()
        else:
            self.expression(handler, conditions)

    def switch(self, handler, conditions, subject):
        if self.peek() is None or self.peek().text != '{':
            return
        self.take()
        current = None
        while self.peek() is not None and self.peek().text != '}':
            word = self.peek().text
            if word == 'case':
                self.take()
                value = []
                while self.peek() is not None and self.peek().text != ':':
                    value.append(self.take())
                self.take()
                compare = list(subject) + [Token('op', '==', 0)] + value
                current = Condition(compare)
            elif word == 'default' and self.peek(1) is not None and self.peek(1).text == ':':
                self.take()
                self.take()
                current = Condition(subject, label='default')
            else:
                self.statement(handler, conditions + ([current] if current else []))
        if self.peek() is not None:
            self.take()

    def expression(self, handler, conditions):
        tokens, depth = [], 0
        while self.peek() is not None:
            token = self.peek()
            if depth == 0 and token.text in (';', '}'):
                if token.text == ';':
                    self.take()
                break
            self.take()
            if token.text in ('(', '[', '{'):
                depth += 1
            elif token.text in (')', ']', '}'):
                depth -= 1
            tokens.append(token)
        self._assignment(tokens, handler)
        self._calls(tokens, handler, conditions)

    @staticmethod
    def _assignment(tokens, handler):
        """name = value (also with a type in front): remembered when the value depends on the frame."""
        for start in (0, 1, 2):
            if len(tokens) > start + 2 and tokens[start].kind == 'name' and tokens[start + 1].text == '=':
                value = tokens[start + 2:]
                if _depends_on_frame(value):
                    handler.aliases[tokens[start].text] = value
                else:
                    handler.aliases.pop(tokens[start].text, None)
                return

    def _calls(self, tokens, handler, conditions):
        for index, token in enumerate(tokens):
            name = token.text.lower()
            if token.kind != 'name' or name not in WRITE_FUNCTIONS or name not in self.functions:
                continue
            if index + 1 >= len(tokens) or tokens[index + 1].text != '(':
                continue
            depth, inner = 0, []
            for item in tokens[index + 1:]:
                if item.text == '(':
                    depth += 1
                    if depth == 1:
                        continue
                elif item.text == ')':
                    depth -= 1
                    if depth == 0:
                        break
                inner.append(item)
            args = _split(inner, ',')
            position = WRITE_FUNCTIONS[name]
            if len(args) <= position:
                continue
            fmt_tokens = args[position]
            if not fmt_tokens or any(item.kind != 'string' for item in fmt_tokens):
                continue  # not a literal format string
            fmt = ''.join(_string_value(item.text) for item in fmt_tokens)
            if handler.kind not in ('message', 'envVar'):
                label = handler.target or tr('außerhalb von Ereignissen')
                self.skipped[label] = self.skipped.get(label, 0) + 1
                continue
            self.outputs.append(Output(handler, list(conditions), token.text, fmt, args[position + 1:], token.line))


# ---------------------------------------------------------------- proposals

class Proposal(object):
    """A proposed rule with hints; count = writes with the same result (e.g. to several pages)."""

    def __init__(self, rule, hints, line, event):
        self.rule, self.hints, self.line, self.event = rule, hints, line, event
        self.count = 1
        self.chosen = not any(hint[0] == 'condition' for hint in hints)

    def hint_text(self):
        return ' · '.join(text for _, text in self.hints)


def _message_target(name):
    """Name or ID of 'on message' without bus prefixes (CAN::Msg, CAN1.Msg, CAN_FD_IPB_41::Msg)."""
    if re.match(r'^0[xX][0-9a-fA-F]+[xX]?$', name) or name.isdigit():
        return None, int(name.rstrip('xX'), 0) if name.lower().startswith('0x') else int(name)
    return name, None


def _find_message(database, name, identifier):
    for message in (database or {}).get('messages') or ():
        if name is not None and message.get('name') == name:
            return message
    return None


def _atom_where(atom, message):
    """'where' text of an atom of a message handler, None if it is no frame condition."""
    operand = atom.operand
    if operand.kind not in ('byte', 'signal'):
        return None
    key = operand.key()
    value = atom.value
    if operand.kind == 'signal' and not operand.raw and message is not None:
        pass  # physical value, compared as it is
    if operand.mask is not None:
        text = '%s & 0x%02X' % (key, operand.mask)
        if atom.op is None:
            return text
        text = '(%s)' % text
    else:
        text = key
    if operand.kind == 'byte' or operand.mask is not None:
        shown = '0x%02X' % int(value) if float(value).is_integer() and value >= 0 else js_number(value)
    else:
        shown = ('%d' % value) if float(value).is_integer() else ('%.10g' % value)
    return '%s %s %s' % (text, atom.op, shown)


def analyze_capl(text, database=None, functions=('writelineex', 'writeex')):
    """Proposals (list of Proposal) and statistics {outputs, skipped: {event: count}} of a CAPL text."""
    parser = _Parser(tokenize(text), set(functions))
    parser.run()
    proposals, seen = [], {}
    for output in parser.outputs:
        handler = output.handler
        args = output.args
        template, unknown = convert_format(output.fmt, args, handler)
        template = ' '.join(template.split())
        if not template.strip():
            continue
        if handler.kind == 'message':
            name, identifier = _message_target(handler.target)
            message = _find_message(database, name, identifier)
            event = 'on message %s' % handler.target
        else:
            name, identifier, message = handler.target, None, None
            event = 'on envVar %s' % handler.target
        for atoms, condition_hints in _alternatives(output.conditions, handler):
            hints = [('condition', hint) for hint in condition_hints]
            rule = {'text': template, 'enabled': True}
            if handler.kind == 'message':
                rule.update({'kind': 'message', 'message': name or '', 'id': identifier})
                wheres = []
                for atom in atoms:
                    where = _atom_where(atom, message)
                    if where is None:
                        hints.append(('condition', tr('Bedingung nicht übertragen')))
                    else:
                        wheres.append(where)
                rule['where'] = ' && '.join(wheres)
                if database and database.get('messages') and name and message is None:
                    hints.append(('target', tr('Nachricht "%s" nicht in der Datenbasis') % name))
                elif message is not None:
                    names = set(signal.get('name') for signal in message.get('signals') or ())
                    missing = sorted(set(re.findall(r'\{([A-Za-z_]\w*)(?:\.raw)?\}', template + ' ' + rule['where']))
                                     - names - {'t', 'id', 'dlc'})
                    missing += sorted(set(re.findall(r'(?:^|&& )\(?([A-Za-z_]\w*)(?:\.raw)? ', rule['where']))
                                      - names - {'byte'} - set(missing))
                    if missing:
                        hints.append(('target', tr('Signale nicht in der Nachricht: %s') % ', '.join(missing)))
            else:
                rule.update({'kind': 'env', 'name': name, 'condition': 'any', 'value': ''})
                values = [atom for atom in atoms if atom.operand.kind == 'value' and atom.op is not None]
                if values:
                    rule['condition'] = values[0].op
                    rule['value'] = '%.10g' % values[0].value
                if len(values) > 1 or len(values) != len(atoms):
                    hints.append(('condition', tr('Bedingung nicht übertragen')))
            if unknown:
                hints.append(('value', tr('Werte aus CAPL-Variablen: %s') % ', '.join(unknown)))
            signature = repr(sorted(rule.items()))
            if signature in seen:
                seen[signature].count += 1
                continue
            proposal = Proposal(rule, hints, output.line, event)
            seen[signature] = proposal
            proposals.append(proposal)
    return proposals, {'outputs': len(parser.outputs), 'skipped': parser.skipped}


# ---------------------------------------------------------------- dialog

if tk is not None:

    class CaplImportDialog(object):
        """Preview of the rules found in a CAPL file: check the wanted ones, "Übernehmen" calls
        on_import(rules)."""

        def __init__(self, parent, path, text, database, on_import, settings):
            from CAN_CommentRules import normalize_rule, rule_condition_text, target_text
            self._normalize, self._condition_text, self._target_text = normalize_rule, rule_condition_text, \
                target_text
            self.path, self.text, self.database, self.on_import = path, text, database, on_import
            self.settings = settings
            window = self.window = tk.Toplevel(parent)
            apply_appearance(window)
            attach_dialog(window, parent)
            window.title(tr('Regeln aus CAPL'))
            window.geometry(initial_geometry(window, {'geometry': settings.get('capl_geometry')}, '1100x640'))
            window.minsize(700, 400)
            theme = Theme(window)
            import os
            theme.header(window, tr('Regeln aus CAPL'), os.path.basename(path))
            self.status = tk.StringVar()
            theme.footer(window, self.status)
            body = tk.Frame(window, background=C.APP_BG)
            body.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
            buttons = ttk.Frame(body)
            buttons.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))
            ttk.Button(buttons, text=tr('Übernehmen'), style='Accent.TButton', command=self.apply).pack(
                side=tk.RIGHT)
            ttk.Button(buttons, text=tr('Abbrechen'), command=self.close).pack(side=tk.RIGHT, padx=(0, 6))
            ttk.Button(buttons, text=tr('Alle'), command=lambda: self.choose('all')).pack(side=tk.LEFT)
            ttk.Button(buttons, text=tr('Keine'), command=lambda: self.choose('none')).pack(side=tk.LEFT,
                                                                                            padx=(6, 0))
            ttk.Button(buttons, text=tr('Ohne Hinweis zur Bedingung'), command=lambda: self.choose('exact')).pack(
                side=tk.LEFT, padx=(6, 0))
            self.include_write = tk.BooleanVar(value=False)
            ttk.Checkbutton(buttons, text=tr('auch write()'), variable=self.include_write,
                            command=self.analyze).pack(side=tk.LEFT, padx=(16, 0))
            self.summary = tk.StringVar()
            ttk.Label(body, textvariable=self.summary, foreground=C.MUTED, wraplength=1000, justify=tk.LEFT).pack(
                side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
            card, _ = theme.pane(body, tr('Gefundene Ausgaben'))
            card.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            frame = ttk.Frame(card, padding=(4, 4, 0, 4))
            frame.pack(fill=tk.BOTH, expand=True)
            columns = (('use', '', 32, 'center'), ('event', 'Ereignis', 200, 'w'),
                       ('condition', 'Bedingung', 170, 'w'), ('text', 'Text', 300, 'w'),
                       ('hint', 'Hinweis', 240, 'w'), ('line', 'Zeile', 70, 'e'))
            tree = self.tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show='headings',
                                            selectmode='browse')
            for name, title, width, anchor in columns:
                tree.heading(name, text=tr(title) if title else '', anchor=anchor)
                tree.column(name, width=width, minwidth=30, anchor=anchor, stretch=name in ('text', 'hint'))
            tree.tag_configure('hint', foreground=C.WARNING)
            vscroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=vscroll.set)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            vscroll.pack(side=tk.RIGHT, fill=tk.Y)
            tree.bind('<Button-1>', self.on_click)
            tree.bind('<space>', self.on_space)
            window.protocol('WM_DELETE_WINDOW', self.close)
            window.bind('<Escape>', lambda event: self.close())
            self.analyze()

        def analyze(self):
            functions = ('writelineex', 'writeex') + (('write',) if self.include_write.get() else ())
            self.proposals, stats = analyze_capl(self.text, self.database, functions)
            skipped = sum(stats['skipped'].values())
            summary = tr('%d Ausgaben in on message/on envVar, daraus %d Regeln.') % (
                stats['outputs'], len(self.proposals))
            if skipped:
                summary += ' ' + tr('%d Ausgaben in anderen Ereignissen (Timer, Start, Funktionen …) lassen sich '
                                    'nicht übertragen.') % skipped
            summary += ' ' + tr('Ausgabeschalter wie „write_selected & W_CPD“ entfallen. Vorausgewählt sind '
                                'Regeln, deren Bedingungen vollständig übertragen wurden.')
            self.summary.set(summary)
            self.render()

        def render(self):
            tree = self.tree
            tree.delete(*tree.get_children())
            for index, proposal in enumerate(self.proposals):
                rule = proposal.rule
                event = proposal.event + (' (%d×)' % proposal.count if proposal.count > 1 else '')
                condition = self._condition_text(dict({'condition': 'any', 'value': ''}, **rule))
                tree.insert('', tk.END, iid=str(index), tags=('hint',) if proposal.hints else (), values=(
                    CHECKED if proposal.chosen else UNCHECKED, event, condition, rule['text'],
                    proposal.hint_text(), proposal.line))
            self._count()

        def _count(self):
            set_text(self.status, '%s von %s Regeln ausgewählt', sum(1 for item in self.proposals if item.chosen),
                     len(self.proposals))

        def on_click(self, event):
            row = self.tree.identify_row(event.y)
            if row and self.tree.identify_column(event.x) == '#1':
                self._toggle(row)
                return 'break'
            return None

        def on_space(self, event):
            row = self.tree.focus()
            if row:
                self._toggle(row)
            return 'break'

        def _toggle(self, row):
            proposal = self.proposals[int(row)]
            proposal.chosen = not proposal.chosen
            self.tree.set(row, 'use', CHECKED if proposal.chosen else UNCHECKED)
            self._count()

        def choose(self, which):
            for proposal in self.proposals:
                proposal.chosen = which == 'all' or (
                    which == 'exact' and not any(kind == 'condition' for kind, _ in proposal.hints))
            self.render()

        def apply(self):
            rules = []
            for proposal in self.proposals:
                if proposal.chosen:
                    rule = self._normalize(proposal.rule)
                    if rule is not None:
                        rules.append(rule)
            self.close()
            self.on_import(rules)

        def close(self):
            try:
                self.settings['capl_geometry'] = window_geometry(self.window)
            except tk.TclError:
                pass
            self.window.destroy()
