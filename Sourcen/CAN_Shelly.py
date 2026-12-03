"""Shelly The Pill with the Analog 0-30 V add-on as an input of the live recording.

The Pill (Gen3 firmware, RPC API) runs in the mode "analog_in": the add-on's voltage input is the component
voltmeter:200, its two digital inputs are input:201 and input:202. CANtrix connects through the device's
WebSocket RPC channel (ws://<host>/rpc), reads the full status once and then gets every change as NotifyStatus.
The values become environment variables of the recording (like the BLE Monitor). Only the standard library.
"""

import base64
import hashlib
import json
import os
import queue
import re
import socket
import struct
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
from tkinter import ttk

from CAN_Common import attach_dialog, Theme
from CAN_DbcEditor import write_generated_dbc
from CAN_Language import set_text, tr

# key, component, status field, label, DBC type, maximum, unit
PINS = (
    ('AIN', 'voltmeter:200', 'voltage', 'Analogeingang 0–30 V', 'float', '30', 'V'),
    ('DIN1', 'input:201', 'state', 'Digitaleingang 1', 'integer', '1', ''),
    ('DIN2', 'input:202', 'state', 'Digitaleingang 2', 'integer', '1', ''),
)
PILL_MODE = {'mode': 'analog_in', 'pin1_mode': 'digital_in', 'pin2_mode': 'digital_in'}
REPORT_LIMITS = (0.05, 5.0)  # report threshold of the voltmeter in V (attrs of voltmeter:200)
DEFAULT_REPORT = 0.05
HTTP_TIMEOUT = 3.0
PING_SECONDS = 10.0  # WebSocket ping while nothing arrives; the connection counts as lost after 3 of them
RETRY_SECONDS = 2.0
CLOCK_TOLERANCE = 2.0  # the time stamp of the Pill counts if it is this close to the clock of the PC
DBC_NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,31}')
HOST_TEXT = re.compile(r'[A-Za-z0-9.\-]+(:\d{1,5})?')
WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'


def normalize_shelly(value):
    """Valid configuration {'host', 'report_thr', 'pins': {key: name}[, 'database']} or None."""
    if not isinstance(value, dict):
        return None
    host = value.get('host')
    if not isinstance(host, str) or not HOST_TEXT.fullmatch(host.strip()):
        return None
    report = value.get('report_thr', DEFAULT_REPORT)
    if isinstance(report, bool) or not isinstance(report, (int, float)) \
            or not REPORT_LIMITS[0] <= report <= REPORT_LIMITS[1]:
        return None
    pins = value.get('pins')
    if not isinstance(pins, dict):
        return None
    enabled = {}
    for key, *_ in PINS:
        if key in pins:
            name = pins[key]
            if not isinstance(name, str) or not DBC_NAME.fullmatch(name) or name in enabled.values():
                return None
            enabled[key] = name
    result = {'host': host.strip(), 'report_thr': float(report), 'pins': enabled}
    if isinstance(value.get('database'), str) and value['database']:
        result['database'] = value['database']
    return result


def create_shelly_database(config, directory=None, config_name=''):
    if not config['pins']:
        return None
    fields = {}
    for key, component, field, label, kind, maximum, unit in PINS:
        if key in config['pins']:
            name = config['pins'][key]
            fields[name] = {'name': name, 'type': kind, 'minimum': '0', 'maximum': maximum, 'unit': unit,
                            'access': 'read', 'description': 'Shelly The Pill %s / %s (%s)' %
                            (config['host'], component, key)}
            if kind == 'integer':
                fields[name]['values'] = {0: 'Low', 1: 'High'}
    return write_generated_dbc(fields, 'Shelly', directory, config_name)


def value_text(field, value):
    """Text of a status value for the recording, None for a missing one (null)."""
    if value is None or isinstance(value, dict):
        return None
    if field == 'state':
        return '1' if value else '0'
    try:
        return ('%.3f' % float(value)).rstrip('0').rstrip('.') or '0'
    except (TypeError, ValueError):
        return None


def status_samples(status, names, wall):
    """[(wall, name, text)] of the configured components in a (partial) status {component: {field: value}}."""
    samples = []
    for key, component, field, *_ in PINS:
        name = names.get(key)
        part = status.get(component)
        if name and isinstance(part, dict) and field in part:
            text = value_text(field, part[field])
            if text is not None:
                samples.append((wall, name, text))
    return samples


def split_host(host, default_port=80):
    name, _, port = host.partition(':')
    return name, int(port) if port else default_port


def http_rpc(host, method, params=None, timeout=HTTP_TIMEOUT):
    """Call an RPC method over HTTP and return its result; RPC errors raise OSError."""
    body = json.dumps({'id': 1, 'method': method, 'params': params or {}}).encode('utf-8')
    request = urllib.request.Request('http://%s/rpc' % host, body, {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            reply = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as error:
        try:
            reply = json.loads(error.read().decode('utf-8'))
        except ValueError:
            raise OSError('HTTP %s' % error.code)
    except (urllib.error.URLError, socket.timeout) as error:
        raise OSError(str(getattr(error, 'reason', error)))
    except ValueError:
        raise OSError(tr('Ungültige Antwort des Geräts'))
    if not isinstance(reply, dict):
        raise OSError(tr('Ungültige Antwort des Geräts'))
    if 'error' in reply:
        error = reply['error'] if isinstance(reply['error'], dict) else {}
        raise OSError('%s (%s)' % (error.get('message', '?'), error.get('code', '?')))
    return reply.get('result')


def check_device(host):
    """Device facts for the dialog: {'id', 'model', 'version', 'app', 'auth', 'mode_ok', 'pill', 'components',
    'report_thr', 'values': {key: text}}."""
    info = http_rpc(host, 'Shelly.GetDeviceInfo')
    components = {}
    offset = 0
    while True:  # the answer comes in pages
        page = http_rpc(host, 'Shelly.GetComponents', {'offset': offset})
        items = page.get('components') or []
        components.update((item.get('key'), item) for item in items)
        offset += len(items)
        if not items or offset >= page.get('total', 0):
            break
    pill = (components.get('pill') or {}).get('config') or {}
    statuses = dict((key, item.get('status') or {}) for key, item in components.items())
    values = dict((name, text) for _, name, text in
                  status_samples(statuses, dict((key, key) for key, *_ in PINS), 0.0))
    voltmeter = (components.get('voltmeter:200') or {}).get('config') or {}
    return {'id': info.get('id', ''), 'model': info.get('model', ''), 'version': info.get('ver', ''),
            'app': info.get('app', ''), 'auth': bool(info.get('auth_en')), 'pill': pill,
            'mode_ok': all(pill.get(key) == value for key, value in PILL_MODE.items())
            and all(component in components for _, component, *_ in PINS),
            'components': sorted(key for key in components if key), 'report_thr': voltmeter.get('report_thr'),
            'values': values}


def setup_pill(host):
    """Put The Pill into the mode of the Analog 0-30 V add-on; True if it has to restart."""
    result = http_rpc(host, 'Pill.SetConfig', {'config': dict(PILL_MODE)}) or {}
    return bool(result.get('restart_required'))


def set_report_threshold(host, report):
    http_rpc(host, 'Voltmeter.SetConfig', {'id': 200, 'config': {'report_thr': report}})


class WebSocket(object):
    """Minimal WebSocket client (RFC 6455) for the text frames of the Shelly RPC channel."""

    def __init__(self, host, path='/rpc', timeout=5.0):
        name, port = split_host(host)
        self.sock = socket.create_connection((name, port), timeout)
        key = base64.b64encode(os.urandom(16)).decode('ascii')
        request = ('GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                   'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (path, host, key))
        self.sock.sendall(request.encode('ascii'))
        self.buffer = b''
        while b'\r\n\r\n' not in self.buffer:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError(tr('Verbindung vom Gerät geschlossen'))
            self.buffer += chunk
            if len(self.buffer) > 65536:
                raise OSError(tr('Ungültige Antwort des Geräts'))
        head, self.buffer = self.buffer.split(b'\r\n\r\n', 1)
        lines = head.decode('latin-1').split('\r\n')
        if ' 101 ' not in lines[0] + ' ':
            raise OSError(tr('WebSocket abgelehnt: %s') % lines[0])
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode('ascii')).digest()).decode('ascii')
        headers = dict((line.split(':', 1)[0].strip().lower(), line.split(':', 1)[1].strip())
                       for line in lines[1:] if ':' in line)
        if headers.get('sec-websocket-accept') != accept:
            raise OSError(tr('Ungültige Antwort des Geräts'))
        self._fragments = []

    def _send(self, opcode, payload):
        mask = os.urandom(4)
        length = len(payload)
        if length < 126:
            header = struct.pack('!BB', 0x80 | opcode, 0x80 | length)
        elif length < 65536:
            header = struct.pack('!BBH', 0x80 | opcode, 0x80 | 126, length)
        else:
            header = struct.pack('!BBQ', 0x80 | opcode, 0x80 | 127, length)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.sock.sendall(header + mask + masked)

    def send_text(self, text):
        self._send(0x1, text.encode('utf-8'))

    def ping(self):
        self._send(0x9, b'cantrix')

    def _read(self, count):
        while len(self.buffer) < count:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise OSError(tr('Verbindung vom Gerät geschlossen'))
            self.buffer += chunk
        data, self.buffer = self.buffer[:count], self.buffer[count:]
        return data

    def receive(self, timeout):
        """Next text message, None if nothing arrived within `timeout` seconds."""
        while True:
            if not self.buffer:
                self.sock.settimeout(timeout)
                try:
                    chunk = self.sock.recv(65536)
                except socket.timeout:
                    return None
                if not chunk:
                    raise OSError(tr('Verbindung vom Gerät geschlossen'))
                self.buffer += chunk
            self.sock.settimeout(5.0)  # the rest of a started frame follows (a timeout there is an error)
            first, second = struct.unpack('!BB', self._read(2))
            length = second & 0x7F
            if length == 126:
                length = struct.unpack('!H', self._read(2))[0]
            elif length == 127:
                length = struct.unpack('!Q', self._read(8))[0]
            mask = self._read(4) if second & 0x80 else None
            payload = self._read(length)
            if mask:
                payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
            opcode = first & 0x0F
            if opcode == 0x8:
                raise OSError(tr('Verbindung vom Gerät geschlossen'))
            if opcode == 0x9:
                self._send(0xA, payload)
            elif opcode == 0xA:
                self.last_pong = time.time()
            elif opcode in (0x0, 0x1, 0x2):
                self._fragments.append(payload)
                if first & 0x80:
                    message, self._fragments = b''.join(self._fragments), []
                    return message.decode('utf-8', 'replace')

    def close(self):
        try:
            self._send(0x8, struct.pack('!H', 1000))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class ShellyReader(threading.Thread):
    """Reads the inputs of The Pill over WebSocket and puts ('samples', [(wall, name, text)]) and
    ('status', state, text, args) into `out_queue`; connects again after a loss until stop(). Changes carry the
    measurement time of the Pill (`ts`), the first values of a connection their reception."""

    def __init__(self, config, out_queue):
        threading.Thread.__init__(self, daemon=True)
        self.host = config['host']
        self.names = dict(config['pins'])
        self.out = out_queue
        self._stop_event = threading.Event()
        self.source = 'cantrix-%s' % base64.b16encode(os.urandom(3)).decode('ascii').lower()

    def stop(self):
        self._stop_event.set()

    def _status(self, state, text, *args):
        self.out.put(('status', state, text, args))

    def run(self):
        while not self._stop_event.is_set():
            self._status('idle', 'Verbinde mit %s …', self.host)
            socket_ = None
            try:
                socket_ = WebSocket(self.host)
                self._session(socket_)
            except (OSError, ValueError) as error:
                if self._stop_event.is_set():
                    break
                self._status('error', 'Shelly %s: %s – neuer Versuch', self.host, str(error) or type(error).__name__)
                self._stop_event.wait(RETRY_SECONDS)
            finally:
                if socket_ is not None:
                    socket_.close()
        self._status(None, '')

    def _session(self, websocket):
        # Requests with "src" subscribe this channel to the notifications of the device. Shelly.GetStatus leaves
        # out the components of the add-on (ids from 200), so each one is asked for itself.
        requests = {}
        for number, (key, component, *_) in enumerate(PINS, 1):
            if key in self.names:
                kind, _, ident = component.partition(':')
                requests[number] = component
                websocket.send_text(json.dumps({'id': number, 'src': self.source, 'method':
                                                '%s.GetStatus' % kind.capitalize(), 'params': {'id': int(ident)}}))
        websocket.last_pong = time.time()
        quiet = time.time()
        self._last = 0.0
        missing = []
        while not self._stop_event.is_set():
            text = websocket.receive(0.5)
            now = time.time()
            if text is None:
                if now - quiet > PING_SECONDS:
                    if now - websocket.last_pong > 3 * PING_SECONDS:
                        raise OSError(tr('Keine Antwort'))
                    websocket.ping()
                    quiet = now
                continue
            quiet = websocket.last_pong = now
            try:
                message = json.loads(text)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            component = requests.pop(message.get('id'), None)
            if component is not None:
                if 'error' in message:
                    missing.append(component)
                else:
                    self._put(status_samples({component: message.get('result') or {}}, self.names,
                                             self._moment(None, now)))
                if not requests:
                    if missing:
                        self._status('error', 'Shelly %s: %s fehlt – The Pill im Modus „analog_in“?',
                                     self.host, ', '.join(missing))
                    else:
                        self._status('connected', 'Verbunden mit %s (%s)', self.host, message.get('src', ''))
            elif message.get('method') in ('NotifyStatus', 'NotifyFullStatus'):
                params = message.get('params') or {}
                self._put(status_samples(params, self.names, self._moment(params.get('ts'), now)))

    def _moment(self, stamp, now):
        """Time of a notification: the measurement time of the Pill (`ts`, Unix time from its NTP clock), if it
        is plausible, else the reception; never before the previous value."""
        moment = now
        if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) and abs(now - stamp) < CLOCK_TOLERANCE:
            moment = float(stamp)
        moment = max(moment, self._last)
        self._last = moment
        return moment

    def _put(self, samples):
        if samples:
            self.out.put(('samples', samples))


class ShellyDialog(object):
    """Modal settings of The Pill; `result` is the new configuration after OK."""

    def __init__(self, parent, config):
        self.result = None
        config = normalize_shelly(config)
        window = self.window = tk.Toplevel(parent)
        window.title(tr('Shelly The Pill'))
        attach_dialog(window, parent)
        window.resizable(False, False)
        theme = Theme(window)
        theme.header(window, tr('Shelly The Pill'))
        self.host = tk.StringVar(value=config['host'] if config else '')
        self.report = tk.StringVar(value=('%g' % (config['report_thr'] if config else DEFAULT_REPORT)))
        self.device_status = tk.StringVar()
        self.validation = tk.StringVar()
        self.device_report = None
        self.results = queue.Queue()

        body = ttk.Frame(window, padding=12)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text=tr('IP-Adresse / Host')).grid(row=0, column=0, sticky=tk.W, padx=(0, 10))
        ttk.Entry(body, textvariable=self.host, width=24).grid(row=0, column=1, sticky=tk.W)
        self.test_button = ttk.Button(body, text=tr('Gerät prüfen'), command=self.test)
        self.test_button.grid(row=0, column=2, padx=(8, 0))
        self.setup_button = ttk.Button(body, text=tr('Pill einrichten'), command=self.setup)
        self.setup_button.grid(row=0, column=3, padx=(8, 0))
        self.setup_button.state(['disabled'])
        ttk.Label(body, textvariable=self.device_status, wraplength=470, justify=tk.LEFT).grid(
            row=1, column=0, columnspan=4, sticky=tk.W, pady=(6, 10))
        ttk.Label(body, text=tr('Meldeschwelle analog (V)')).grid(row=2, column=0, sticky=tk.W, padx=(0, 10))
        ttk.Spinbox(body, from_=REPORT_LIMITS[0], to=REPORT_LIMITS[1], increment=0.05, textvariable=self.report,
                    width=8).grid(row=2, column=1, sticky=tk.W)

        pins = ttk.Frame(body)
        pins.grid(row=3, column=0, columnspan=4, sticky=tk.EW, pady=(12, 0))
        for column, label in enumerate((tr('Aktiv'), tr('Komponente'), tr('Funktion'), tr('Umgebungsvariable'))):
            ttk.Label(pins, text=label).grid(row=0, column=column, sticky=tk.W, padx=(0, 10), pady=(0, 4))
        self.pins = {}
        selected = config['pins'] if config else None
        for row, (key, component, field, label, *_) in enumerate(PINS, 1):
            enabled = tk.BooleanVar(value=selected is None or key in selected)
            name = tk.StringVar(value=(selected or {}).get(key, 'IO_Pill_' + key))
            entry = ttk.Entry(pins, textvariable=name, width=22)
            self.pins[key] = (enabled, name)
            ttk.Checkbutton(pins, variable=enabled,
                            command=lambda flag=enabled, field=entry: self.update_pin(flag, field)).grid(
                                row=row, column=0, sticky=tk.W)
            ttk.Label(pins, text=component).grid(row=row, column=1, sticky=tk.W, padx=(0, 10), pady=4)
            ttk.Label(pins, text=tr(label)).grid(row=row, column=2, sticky=tk.W, padx=(0, 10))
            entry.grid(row=row, column=3, sticky=tk.EW)
            self.update_pin(enabled, entry)
        ttk.Label(body, text=tr('Die Werte werden während der Live-Aufzeichnung über WebSocket gelesen; '
                                'Zeitstempel = Messzeit der Pill.'), wraplength=470, justify=tk.LEFT).grid(
            row=4, column=0, columnspan=4, sticky=tk.W, pady=(10, 0))

        actions = ttk.Frame(window, padding=(12, 0, 12, 12))
        actions.pack(fill=tk.X)
        ttk.Label(actions, textvariable=self.validation, wraplength=470).pack(anchor=tk.W)
        ttk.Button(actions, text=tr('Abbrechen'), command=window.destroy).pack(side=tk.RIGHT)
        self.ok_button = ttk.Button(actions, text='OK', style='Accent.TButton', command=self.accept)
        self.ok_button.pack(side=tk.RIGHT, padx=(0, 8))
        window.bind('<Escape>', lambda event: window.destroy())
        window.bind('<Return>', lambda event: self.accept())
        if self.host.get():
            self.test()
        window.grab_set()
        window.wait_window()

    def update_pin(self, enabled, entry):
        entry.state(['!disabled'] if enabled.get() else ['disabled'])

    def _run(self, work, done):
        """`work()` in a thread, `done(ok, result)` afterwards in the GUI thread."""
        for button in (self.test_button, self.setup_button, self.ok_button):
            button.state(['disabled'])

        def thread():
            try:
                self.results.put((True, work()))
            except Exception as error:  # shown in the dialog
                self.results.put((False, str(error) or type(error).__name__))

        def poll():
            try:
                ok, result = self.results.get_nowait()
            except queue.Empty:
                if self.window.winfo_exists():
                    self.window.after(100, poll)
                return
            if not self.window.winfo_exists():
                return
            self.test_button.state(['!disabled'])
            self.ok_button.state(['!disabled'])
            done(ok, result)

        threading.Thread(target=thread, daemon=True).start()
        self.window.after(100, poll)

    def _host(self):
        host = self.host.get().strip()
        if not HOST_TEXT.fullmatch(host):
            set_text(self.device_status, 'Bitte die IP-Adresse oder den Hostnamen der Pill eingeben.')
            return None
        return host

    def test(self):
        host = self._host()
        if host:
            set_text(self.device_status, 'Gerät wird geprüft …')
            self._run(lambda: check_device(host), self._tested)

    def _tested(self, ok, info):
        if not ok:
            set_text(self.device_status, 'Gerät nicht erreichbar: %s', info)
            return
        self.device_report = info['report_thr']
        if info['mode_ok']:
            values = ', '.join('%s = %s' % (key, info['values'][key]) for key, *_ in PINS if key in info['values'])
            set_text(self.device_status, '%s · Firmware %s · Analog-Add-on 0–30 V bereit · %s',
                     info['id'], info['version'], values)
            self.setup_button.state(['disabled'])
        else:
            set_text(self.device_status, '%s · Firmware %s · Modus %s: nicht für das Analog-Add-on eingerichtet '
                     '(„Pill einrichten“)', info['id'], info['version'], info['pill'].get('mode') or '?')
            self.setup_button.state(['!disabled'])
        if info['auth']:
            set_text(self.validation, 'Die Pill verlangt ein Passwort; das wird nicht unterstützt.')

    def setup(self):
        host = self._host()
        if host:
            set_text(self.device_status, 'Pill wird eingerichtet …')
            self._run(lambda: setup_pill(host), self._set_up)

    def _set_up(self, ok, restart):
        if not ok:
            set_text(self.device_status, 'Einrichten fehlgeschlagen: %s', restart)
        elif restart:
            set_text(self.device_status, 'Eingerichtet. Die Pill muss neu starten (Shelly-App oder Weboberfläche).')
        else:
            self.test()

    def accept(self):
        try:
            report = float(self.report.get().replace(',', '.'))
            if not REPORT_LIMITS[0] <= report <= REPORT_LIMITS[1]:
                raise ValueError
        except ValueError:
            set_text(self.validation, 'Die Meldeschwelle muss zwischen 0,05 und 5 V liegen.')
            return
        host = self._host()
        if host is None:
            return
        pins = dict((key, name.get().strip()) for key, (enabled, name) in self.pins.items() if enabled.get())
        result = normalize_shelly({'host': host, 'report_thr': report, 'pins': pins})
        if result is None:
            set_text(self.validation, 'Bitte eindeutige DBC-Namen eingeben (maximal 32 Zeichen).')
            return
        if 'AIN' in pins and self.device_report is not None and abs(self.device_report - report) > 1e-6:
            set_text(self.validation, 'Meldeschwelle wird gesetzt …')

            def done(ok, error):
                if not ok:
                    set_text(self.validation, 'Meldeschwelle konnte nicht gesetzt werden: %s', error)
                    return
                self.result = result
                self.window.destroy()

            self._run(lambda: set_report_threshold(host, report), done)
            return
        self.result = result
        self.window.destroy()
