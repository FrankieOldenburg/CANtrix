"""Oszilloskop: Gerätezugriff für das Fenster "Oszilloskop" (CAN_Oscilloscope.py).

Übernommen aus dem Projekt "Oszilloskop" (scope_controls.py und oscilloscope_gui.py ohne Oberfläche), angepasst an
Python 3.6. Echte Geräte über PyVISA (pip3 install --user pyvisa pyvisa-py; erst beim Verbinden importiert);
der Demo-Modus braucht nur die Standardbibliothek. Alle Werte werden nur auf ausdrückliche Aktion gesendet,
optionale Gruppen nur auf Anforderung gelesen. Die Befehle kommen aus CAN_ScopeProfiles.
"""
import base64
import hashlib
import json
import math
import re
import struct
import zlib
from datetime import datetime
from pathlib import Path

from CAN_Language import tr
from CAN_ScopeProfiles import DSOX4024A, profile_for


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

class InstrumentError(RuntimeError):
    """The device rejected a command; the transport is still synchronized."""


class ControlMixin:
    profile = DSOX4024A  # Replaced on connect.

    def require_configuration(self):
        if not self.profile.configuration:
            raise RuntimeError(tr("Konfiguration speichern/laden wird für %s noch nicht unterstützt.") % self.profile.model)

    def save_configuration(self, path):
        self.require_configuration()
        if self.device is None:
            raise RuntimeError(tr("Keine Verbindung zum Oszilloskop."))
        setup = self.binary_query(self.profile.setup_query)
        if not setup:
            raise ValueError(tr("Das Gerät hat einen leeren Setup-Datenblock geliefert."))
        document = {
            "format": "oszilloscope-setup",
            "version": 1,
            "model": self.profile.model,
            "sha256": hashlib.sha256(setup).hexdigest(),
            "setup_base64": base64.b64encode(setup).decode("ascii"),
        }
        Path(path).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")

    def load_configuration(self, path):
        self.require_configuration()
        if self.device is None:
            raise RuntimeError(tr("Keine Verbindung zum Oszilloskop."))
        try:
            document = json.loads(Path(path).read_text(encoding="utf-8"))
            known = (document["format"], document["version"], document["model"]) == (
                "oszilloscope-setup", 1, self.profile.model)
            setup = base64.b64decode(document["setup_base64"], validate=True) if known else None
        except (KeyError, TypeError, ValueError, UnicodeError) as error:  # also JSON and Base64 errors
            raise ValueError(tr("Ungültige Konfigurationsdatei.")) from error
        if not known:
            raise ValueError(tr("Unbekanntes Konfigurationsformat oder Gerätemodell."))
        if not setup or hashlib.sha256(setup).hexdigest() != document["sha256"]:
            raise ValueError(tr("Der Setup-Datenblock ist leer oder beschädigt."))
        length = str(len(setup)).encode("ascii")
        header = b"#" + str(len(length)).encode("ascii") + length
        self.device.write_raw(b":SYSTem:SETup " + header + setup + b"\n")
        self.device.query("*OPC?")
        self.check_error(":SYSTem:SETup")

    def query_checked(self, command):
        response = self.device.query(command).strip()
        self.check_error(command)
        return response

    def check_error(self, command):
        error = self.device.query(self.profile.error_query).strip()
        if error.split(",", 1)[0].strip() not in ("0", "+0"):
            raise InstrumentError(tr("%s\nGerätemeldung: %s") % (command, error))

    def read_settings(self, fields):
        values, errors = {}, []
        for field in fields:
            try:
                values[field.command] = field.decode(self.query_checked(field.command + "?"))
            except InstrumentError as error:
                errors.append(str(error))
        return values, errors

    def apply_settings(self, changes):
        # Validate the entire edit before sending the first command.
        settings = self.profile.settings
        encoded = [(settings[key], settings[key].encode(value)) for key, value in changes.items()]
        values = {}
        for field, value in encoded:
            command = f"{field.command} {value}"
            try:
                self.device.write(command)
                self.check_error(command)
                values[field.command] = field.decode(self.query_checked(field.command + "?"))
            except InstrumentError as error:
                return values, [str(error) + "\n" + tr("Vorgang abgebrochen; vorherige Änderungen bleiben wirksam.")]
        return values, []

    def action(self, command):
        self.device.write(command)
        self.check_error(command)
        return command

    def screen(self):
        for command in self.profile.screen_prepare:
            self.device.write(command)
        png = self.binary_query(self.profile.screen_query)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(tr("Ungültige Bildschirmdaten vom Gerät."))
        return png

    def console(self, command, binary=False):
        command = command.strip()
        if not command or any(c in command for c in "\r\n;"):
            raise ValueError(tr("Genau einen SCPI-Befehl ohne Zeilenumbruch oder Semikolon eingeben."))
        if "?" in command.split(maxsplit=1)[0]:
            if binary:
                return self.binary_query(command)
            if re.fullmatch(r":?SYST(?:EM)?:ERR(?:OR)?\?", command, flags=re.IGNORECASE):
                return self.device.query(command).strip()
            return self.query_checked(command)
        if binary:
            raise ValueError(tr("Binärmodus ist nur für Abfragen vorgesehen."))
        return self.action(command)



class DemoDevice:
    """Small in-memory SCPI/VISA stand-in used by the GUI demo mode (Keysight commands)."""

    def __init__(self, profile=DSOX4024A):
        self.model, self.channels = profile.model, profile.channels
        self.read_termination = "\n"
        self.write_termination = "\n"
        self.chunk_size = 1024 * 1024
        self.timeout = 15000
        self.error = '0,"No error"'
        self.running = True
        self.values = {
            ":TIMebase:MODE": "MAIN", ":TIMebase:SCALe": "1e-3",
            ":TIMebase:POSition": "0", ":TIMebase:REFerence": "CENT",
            ":TIMebase:VERNier": "0", ":TRIGger:MODE": "EDGE",
            ":TRIGger:SWEep": "AUTO", ":TRIGger:HOLDoff": "0",
            ":TRIGger:NREJect": "0", ":TRIGger:HFReject": "0",
            ":TRIGger:EDGE:SOURce": "CHAN1", ":TRIGger:EDGE:SLOPe": "POS",
            ":TRIGger:EDGE:LEVel": "0", ":TRIGger:EDGE:COUPling": "DC",
            ":ACQuire:TYPE": "NORM", ":ACQuire:COUNt": "2",
            ":ACQuire:MODE": "RTIM", ":ACQuire:SEGMented:COUNt": "10",
            ":DISPlay:INTensity:WAVeform": "80", ":DISPlay:PERSistence": "MIN",
            ":DISPlay:LABel": "1", ":DVM:ENABle": "0", ":DVM:SOURce": "CHAN1",
            ":DVM:MODE": "DC", ":DVM:ARANge": "1",
        }
        for channel in range(1, self.channels + 1):
            prefix = f":CHANnel{channel}"
            self.values.update({
                f"{prefix}:DISPlay": "1", f"{prefix}:PROBe": "1",
                f"{prefix}:IMPedance": "ONEM", f"{prefix}:COUPling": "DC",
                f"{prefix}:SCALe": "1", f"{prefix}:OFFSet": "0",
                f"{prefix}:BWLimit": "0", f"{prefix}:INVert": "0",
                f"{prefix}:VERNier": "0", f"{prefix}:LABel": f'"CH{channel}"',
            })
        self.values.update({
            ":FUNCtion1:OPERation": "ADD", ":FUNCtion1:SOURce1": "CHAN1",
            ":FUNCtion1:SOURce2": "CHAN2", ":FUNCtion1:DISPlay": "0",
            ":FUNCtion1:SCALe": "1", ":FUNCtion1:OFFSet": "0",
            ":FUNCtion2:OPERation": "FFT", ":FUNCtion2:SOURce1": "CHAN1",
            ":FUNCtion2:SOURce2": "CHAN2", ":FUNCtion2:DISPlay": "0",
            ":FUNCtion2:SCALe": "1", ":FUNCtion2:OFFSet": "0",
        })
        for prefix in (":WGEN1", ":WGEN2", ":WGEN"):
            self.values.update({
                f"{prefix}:FUNCtion": "SIN", f"{prefix}:OUTPut:LOAD": "ONEM", f"{prefix}:FREQuency": "1000",
                f"{prefix}:VOLTage": "1", f"{prefix}:VOLTage:OFFSet": "0", f"{prefix}:OUTPut": "0",
            })

    def close(self):
        pass

    def write(self, command):
        command = command.strip()
        upper = command.upper()
        if upper in (":RUN", "RUN"):
            self.running = True
        elif upper in (":STOP", "STOP"):
            self.running = False
        elif upper in (":SINGLE", ":SING", "SINGLE"):
            self.running = False
        elif upper.startswith(":AUTOSCALE"):
            for channel in range(1, self.channels + 1):
                self.values[f":CHANnel{channel}:SCALe"] = "1"
                self.values[f":CHANnel{channel}:OFFSet"] = "0"
        elif upper.startswith(":TRIGGER:FORCE") or upper.startswith(":TRIG:FORCE"):
            self.running = False
        elif upper.startswith(":TRIGGER:LEVEL:ASETUP") or upper.startswith(":TRIG:LEVEL:ASET"):
            self.values[":TRIGger:EDGE:LEVel"] = "0"
        elif " " in command:
            key, value = command.split(None, 1)
            key = key.rstrip()
            if key.upper().endswith(":LABEL"):
                value = value.strip()
            self.values[key] = value
        self.error = '0,"No error"'

    def query(self, command):
        command = command.strip()
        upper = command.upper()
        if upper == "*IDN?":
            return "KEYSIGHT TECHNOLOGIES,%s,DEMO,1.0\n" % self.model.replace("SOX", "SO-X ")
        if upper == "*OPT?":
            return "DEMO,NO-HARDWARE\n"
        if upper in (":SYST:ERR?", ":SYSTEM:ERROR?"):
            result, self.error = self.error, '0,"No error"'
            return result + "\n"
        if upper == ":SYSTEM:SETUP?":
            return "DEMO-SETUP\n"
        if upper.startswith(":MEASURE:") or upper.startswith(":MEAS: "):
            return self.measurement(command) + "\n"
        if upper.endswith("?"):
            key = command[:-1]
            return self.values.get(key, self.values.get(key.upper(), "0")) + "\n"
        self.error = '-113,"Undefined header"'
        return "\n"

    def query_binary_values(self, command, **_kwargs):
        if command.upper().startswith(":DISPLAY:DATA?") or command.upper().startswith(":DISP:DATA?"):
            return list(self.make_png())
        if command.upper().startswith(":SYSTEM:SETUP?") or command.upper().startswith(":SYST:SETUP?"):
            return list(json.dumps({"values": self.values, "running": self.running}).encode("utf-8"))
        self.error = '-113,"Undefined header"'
        return []

    def write_raw(self, data):
        prefix = b":SYSTem:SETup #"
        if not data.startswith(prefix):
            self.error = '-113,"Undefined header"'
            return
        digits = data[len(prefix)] - ord("0")
        start = len(prefix) + 1
        length = int(data[start:start + digits])
        payload = data[start + digits:start + digits + length]
        if len(payload) != length or data[start + digits + length:] != b"\n":
            self.error = '-109,"Missing parameter"'
            return
        snapshot = json.loads(payload)
        self.values = snapshot["values"]
        self.running = snapshot["running"]
        self.error = '0,"No error"'

    def measurement(self, command):
        upper = command.upper()
        if "FREQUENCY" in upper:
            return "1000"
        if "PERIOD" in upper:
            return "0.001"
        if "VPP" in upper:
            return "2.0"
        if "VMIN" in upper:
            return "-1.0"
        if "VMAX" in upper:
            return "1.0"
        return "0"

    def channel_trace(self, channel):
        prefix = f":CHANnel{channel}"
        if channel > self.channels:
            return 1, 0, False
        return (float(self.values[f"{prefix}:SCALe"] or 1), float(self.values[f"{prefix}:OFFSet"] or 0),
                self.values[f"{prefix}:DISPlay"] not in ("0", "OFF"))

    def make_png(self):
        width, height = 1000, 560
        pixels = bytearray(bytes.fromhex("091217") * (width * height))

        def rgb(value):
            value = value.lstrip("#")
            return bytes.fromhex(value)

        def point(x, y, value):
            if 0 <= x < width and 0 <= y < height:
                index = (y * width + x) * 3
                pixels[index:index + 3] = rgb(value)

        def line(x1, y1, x2, y2, value, thickness=1):
            steps = max(abs(x2 - x1), abs(y2 - y1), 1)
            for step in range(steps + 1):
                fraction = step / steps
                x = round(x1 + (x2 - x1) * fraction)
                y = round(y1 + (y2 - y1) * fraction)
                for dx in range(-thickness // 2, thickness // 2 + 1):
                    for dy in range(-thickness // 2, thickness // 2 + 1):
                        point(x + dx, y + dy, value)

        for x in range(0, 1001, 100):
            line(x, 0, x, 559, "#20343b")
        for y in range(0, 561, 70):
            line(0, y, 999, y, "#20343b")
        colors = ("#e9c93e", "#8fbc51", "#5da9db", "#df737b")
        for channel, color in enumerate(colors):
            points = []
            scale, offset, shown = self.channel_trace(channel + 1)
            for x in range(1000):
                y = 280 - (130 / max(scale, 0.01)) * math.sin(x / 90 + channel * .7) - offset * 30
                points.append((x, round(y)))
            if shown:
                for first, second in zip(points, points[1:]):
                    line(*first, *second, color, 3)
        rows = b"".join(b"\x00" + pixels[row * width * 3:(row + 1) * width * 3] for row in range(height))
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        return PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")

    def __getattr__(self, name):
        # pyvisa resources expose these simple attributes; the demo accepts them.
        if name in ("write_termination", "read_termination", "chunk_size", "timeout"):
            return self.__dict__.get(name)
        raise AttributeError(name)


class DemoRtbDevice(DemoDevice):
    """The same stand-in speaking the R&S commands (RTB2000, RTM3000, RTA4000)."""

    def __init__(self, profile):
        super().__init__(profile)
        self.values = {
            "TIMebase:SCALe": "1e-3", "TIMebase:POSition": "0", "TIMebase:REFerence": "50",
            "ACQuire:TYPE": "REF", "TRIGger:A:TYPE": "EDGE", "TRIGger:A:MODE": "AUTO",
            "TRIGger:A:HOLDoff:MODE": "OFF", "TRIGger:A:HOLDoff:TIME": "0",
            "TRIGger:A:SOURce": "CH1", "TRIGger:A:EDGE:SLOPe": "POS",
            "TRIGger:A:EDGE:COUPling": "DC", "TRIGger:A:EDGE:FILTer:HFReject": "0",
            "TRIGger:A:EDGE:FILTer:NREJect": "0",
        }
        self.values.update({f"TRIGger:A:LEVel{n}:VALue": "0" for n in list(range(1, self.channels + 1)) + [5]})
        for channel in range(1, self.channels + 1):
            prefix = f"CHANnel{channel}"
            self.values.update({
                f"{prefix}:STATe": "1", f"PROBe{channel}:SETup:ATTenuation:MANual": "1",
                f"{prefix}:COUPling": "DCL", f"{prefix}:SCALe": "1", f"{prefix}:OFFSet": "0",
                f"{prefix}:POSition": "0", f"{prefix}:BANDwidth": "FULL",
                f"{prefix}:POLarity": "NORM", f"{prefix}:LABel": f'"CH{channel}"',
                f"{prefix}:LABel:STATe": "0",
            })

    def write(self, command):
        command = command.strip()
        upper = command.upper()
        self.error = '0,"No error"'
        if upper == "RUN":
            self.running = True
        elif upper in ("STOP", "SINGLE", "*TRG"):
            self.running = False
        elif upper == "AUTOSCALE":
            for channel in range(1, self.channels + 1):
                self.values[f"CHANnel{channel}:SCALe"] = "1"
                self.values[f"CHANnel{channel}:OFFSet"] = "0"
        elif upper == "TRIGGER:A:FINDLEVEL":
            self.values.update({f"TRIGger:A:LEVel{n}:VALue": "0" for n in list(range(1, self.channels + 1)) + [5]})
        elif upper in ("DISPLAY:PERSISTENCE:CLEAR", "HCOPY:FORMAT PNG"):
            pass
        else:
            key, _, value = command.partition(" ")
            if key in self.values and value:
                self.values[key] = value
            else:
                self.error = '-113,"Undefined header"'

    def query(self, command):
        command = command.strip()
        if command == "*IDN?":
            return f"Rohde&Schwarz,{self.model},DEMO,1.0\n"
        if command == "*OPT?":
            return "DEMO,NO-HARDWARE\n"
        if command == "*OPC?":
            return "1\n"
        if command.upper() in ("SYSTEM:ERROR?", "SYST:ERR?"):
            result, self.error = self.error, '0,"No error"'
            return result + "\n"
        if command.endswith("?") and command[:-1] in self.values:
            return self.values[command[:-1]] + "\n"
        self.error = '-113,"Undefined header"'
        return "\n"

    def query_binary_values(self, command, **_kwargs):
        if command == "HCOPy:DATA?":
            return list(self.make_png())
        if command == "SYSTem:SET?":
            return list(json.dumps({"values": self.values, "running": self.running}).encode("utf-8"))
        self.error = '-113,"Undefined header"'
        return []

    def channel_trace(self, channel):
        prefix = f"CHANnel{channel}"
        if channel > self.channels:
            return 1, 0, False
        return (float(self.values[f"{prefix}:SCALe"]), float(self.values[f"{prefix}:OFFSet"]),
                self.values[f"{prefix}:STATe"] not in ("0", "OFF"))


class DemoOscilloscope(ControlMixin):
    """Oscilloscope-compatible wrapper that never opens a VISA resource."""

    def __init__(self, profile=DSOX4024A):
        self.profile = profile
        self.manager = None
        self.device = None
        self.identity = ""
        self.resource = ""

    def connect(self, _address="", _backend="@py"):
        self.disconnect()
        self.manager = None
        self.device = DemoRtbDevice(self.profile) if self.profile.model.startswith("RT") else DemoDevice(self.profile)
        self.identity = self.device.query("*IDN?").strip()
        self.resource = f"DEMO::{self.profile.model}::INSTR"
        return self.identity

    def disconnect(self):
        self.device = self.manager = None

    def binary_query(self, command):
        previous = self.device.read_termination
        self.device.read_termination = None
        try:
            return bytes(self.device.query_binary_values(command, datatype="B", container=bytes, header_fmt="ieee", expect_termination=True))
        finally:
            self.device.read_termination = previous

    def capture(self, directory):
        # Reuse the production save path and its filename/rollback behavior.
        return Oscilloscope.capture(self, directory)


class Oscilloscope(ControlMixin):
    """A real device over PyVISA (LAN: IP address or VISA resource; USB: VISA resource)."""

    def __init__(self):
        self.manager = None
        self.device = None
        self.identity = ""
        self.resource = ""

    def connect(self, address, backend):
        try:
            import pyvisa
        except ImportError:
            raise RuntimeError(tr("Für die Verbindung zum Oszilloskop wird PyVISA benötigt "
                                  "(pip3 install --user pyvisa pyvisa-py)."))

        self.disconnect()
        address = address.strip()
        if not address:
            raise ValueError(tr("Bitte IP-Adresse, Hostname oder VISA-Adresse eingeben."))
        resource = address if "::" in address else f"TCPIP0::{address}::inst0::INSTR"
        try:
            self.manager = pyvisa.ResourceManager(backend)
            self.device = self.manager.open_resource(resource, open_timeout=10000)
            self.device.timeout = 15000
            self.device.write_termination = "\n"
            self.device.read_termination = "\n"
            self.device.chunk_size = 1024 * 1024
            self.identity = self.device.query("*IDN?").strip()
            self.profile = profile_for(self.identity)
            self.resource = resource
            return self.identity
        except Exception:
            self.disconnect()
            raise

    def disconnect(self):
        device, manager = self.device, self.manager
        self.device = self.manager = None
        try:
            if device is not None:
                device.close()
        finally:
            if manager is not None:
                manager.close()

    def binary_query(self, command):
        # Ignore embedded line endings; PyVISA reads the IEEE block length.
        previous = self.device.read_termination
        self.device.read_termination = None
        try:
            return bytes(self.device.query_binary_values(
                command, datatype="B", container=bytes, header_fmt="ieee",
                expect_termination=True,
            ))
        finally:
            self.device.read_termination = previous

    def capture(self, directory):
        if self.device is None:
            raise RuntimeError(tr("Keine Verbindung zum Oszilloskop."))
        captured = datetime.now().astimezone()
        # No STOP/RUN or other acquisition changes: capture the current display.
        png = self.screen()
        setup = self.binary_query(self.profile.setup_query)
        if not setup:
            raise ValueError(tr("Das Gerät hat einen leeren Setup-Datenblock geliefert."))
        lines = [
            f"{self.profile.model} – Screenshot und Geräteeinstellungen",
            f"Aufnahme: {captured.isoformat()}", f"Gerät: {self.identity}",
            f"VISA-Adresse: {self.resource}", "",
            "Lesbare Grundeinstellungen (SCPI-Antworten):",
        ]
        for label, command in self.profile.capture_queries:
            lines.append(f"{label} ({command}): {self.device.query(command).strip()}")
        lines.extend([
            "", f"Vollständiger binärer Setup-Datenblock ({self.profile.setup_query}), Base64:",
            "BEGIN SETUP BASE64", base64.b64encode(setup).decode("ascii"),
            "END SETUP BASE64", "",
            "Screenshot und Einstellungen werden nacheinander abgefragt. Während der",
            "Aufnahme keine Einstellungen am Gerät ändern. Die Erfassung läuft weiter.",
        ])
        folder = Path(directory).expanduser() / captured.strftime("Screenshots_%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"{self.profile.model}_{captured:%Y-%m-%d_%H-%M-%S_%f}"
        image_path, text_path = folder / f"{stem}.png", folder / f"{stem}.txt"
        created = []
        try:
            for path, content in [(image_path, png), (text_path, "\n".join(lines).encode("utf-8"))]:
                with path.open("xb") as stream:
                    created.append(path)
                    stream.write(content)
        except Exception:
            for path in created:
                try:
                    path.unlink()
                except OSError:
                    pass
            raise
        return image_path, text_path
