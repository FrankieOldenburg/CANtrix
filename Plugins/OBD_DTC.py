#!/usr/bin/env python3
"""OBD Fehlerspeicher - Fehlercodes (DTCs) ueber OBD-II auslesen und loeschen, fuer alle Marken.

Plugin fuer den CANtrix (Python 3.6+, tkinter). Braucht python-OBD:
    pip3 install --user obd
und einen ELM327-kompatiblen Adapter (z. B. OBDLink MX+/SX/EX, ELM327 ueber USB,
Bluetooth oder WLAN-Seriell) an der OBD-Buchse, Zuendung an.

Aufruf:
    python3 OBD_DTC.py [--port PORT] [--baud BAUD] [--protocol ID] [--demo] [--dump]

Ausgelesen wird, was OBD-II (SAE J1979) fuer alle Hersteller vorschreibt:
  - Fehlercodes: gespeichert (Mode 03), ausstehend/aktueller Fahrzyklus (Mode 07),
    permanent (Mode 0A), je antwortendem Steuergeraet (Motor, Getriebe, ...)
  - Status (Mode 01 PID 01): Motorkontrollleuchte (MIL), Anzahl der Codes,
    Readiness der Ueberwachungen; Strecke/Zeit mit MIL, seit dem Loeschen
  - Freeze Frame (Mode 02): Code, der ihn ausgeloest hat, und Betriebswerte
  - Fahrzeug: VIN (Mode 09) mit Hersteller (WMI) und Modelljahr,
    Kalibrierungs-IDs; Adapter: Version, Spannung, Protokoll
Loeschen (Mode 04) loescht Fehlercodes, Freeze Frame und Readiness (nach Rueckfrage).

Beschreibungen: generische Codes (P0xxx, P2xxx, ...) aus python-OBD (englisch),
dazu der Bereich nach dem Aufbau des Codes (deutsch). Herstellerspezifische
Codes (P1xxx, B1xxx, C1xxx, U1xxx, ...) haben keine allgemeine Beschreibung;
dafuer braucht es die Unterlagen des Herstellers. Steuergeraete ausserhalb der
OBD-Kommunikation (Airbag, Komfort, ...) sind ueber OBD-II meist nicht erreichbar.

--demo zeigt Beispieldaten ohne Adapter, --dump liest einmal aus und gibt den
Bericht als Text aus (ohne Fenster). Die letzten Einstellungen (Port, Baudrate,
Protokoll) stehen in ~/.cantrix_obd_dtc.json. Hell/dunkel folgt dem CANtrix
(dark_mode in ~/.cantrix.json).

Im Plugin-Fenster des CANtrix: Skript "OBD_DTC.py", Modus "Ohne Trace".
"""

import argparse
import json
import os
import queue
import sys
import threading
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SETTINGS_PATH = os.path.join(os.path.expanduser('~'), '.cantrix_obd_dtc.json')
CANTRIX_SETTINGS = os.path.join(os.path.expanduser('~'), '.cantrix.json')

TITLE = 'OBD Fehlerspeicher'
INSTALL_HINT = 'python-OBD fehlt. Installation: pip3 install --user obd'

BAUDRATES = ['Automatisch', '9600', '38400', '57600', '115200', '230400', '500000']
PROTOCOLS = [
    ('Automatisch', None),
    ('1 – SAE J1850 PWM', '1'),
    ('2 – SAE J1850 VPW', '2'),
    ('3 – ISO 9141-2', '3'),
    ('4 – ISO 14230-4 KWP (5 Baud)', '4'),
    ('5 – ISO 14230-4 KWP (schnell)', '5'),
    ('6 – ISO 15765-4 CAN 11 Bit 500 k', '6'),
    ('7 – ISO 15765-4 CAN 29 Bit 500 k', '7'),
    ('8 – ISO 15765-4 CAN 11 Bit 250 k', '8'),
    ('9 – ISO 15765-4 CAN 29 Bit 250 k', '9'),
    ('A – SAE J1939 CAN 29 Bit 250 k', 'A'),
]
AUTO_PORT = 'Automatisch'

KINDS = [('stored', 'Gespeichert', 'Mode 03: bestätigter Fehler, schaltet ggf. die MIL ein'),
         ('pending', 'Ausstehend', 'Mode 07: im aktuellen/letzten Fahrzyklus erkannt, '
                                   'noch nicht bestätigt'),
         ('permanent', 'Permanent', 'Mode 0A: lässt sich nicht löschen, verschwindet erst, '
                                    'wenn die Überwachung den Fehler nicht mehr findet')]
KIND_TEXT = dict((k, t) for k, t, _d in KINDS)

# Freeze Frame (Mode 02): Mode-01-Befehle von python-OBD, die gelesen werden
FREEZE_PIDS = [
    ('FUEL_STATUS', 'Kraftstoffsystem'), ('ENGINE_LOAD', 'Motorlast'),
    ('COOLANT_TEMP', 'Kühlmitteltemperatur'), ('SHORT_FUEL_TRIM_1', 'Gemisch kurzfristig B1'),
    ('LONG_FUEL_TRIM_1', 'Gemisch langfristig B1'), ('INTAKE_PRESSURE', 'Saugrohrdruck'),
    ('RPM', 'Drehzahl'), ('SPEED', 'Geschwindigkeit'), ('INTAKE_TEMP', 'Ansauglufttemperatur'),
    ('MAF', 'Luftmasse'), ('THROTTLE_POS', 'Drosselklappe'),
]
COUNTERS = [
    ('DISTANCE_W_MIL', 'Strecke mit MIL'), ('RUN_TIME_MIL', 'Laufzeit mit MIL'),
    ('DISTANCE_SINCE_DTC_CLEAR', 'Strecke seit Löschen'),
    ('TIME_SINCE_DTC_CLEARED', 'Laufzeit seit Löschen'),
    ('WARMUPS_SINCE_DTC_CLEAR', 'Warmläufe seit Löschen'),
]
TEST_NAMES = {
    'MISFIRE_MONITORING': 'Verbrennungsaussetzer', 'FUEL_SYSTEM_MONITORING': 'Kraftstoffsystem',
    'COMPONENT_MONITORING': 'Komponenten', 'CATALYST_MONITORING': 'Katalysator',
    'HEATED_CATALYST_MONITORING': 'Kat-Heizung', 'EVAPORATIVE_SYSTEM_MONITORING': 'Tankentlüftung',
    'SECONDARY_AIR_SYSTEM_MONITORING': 'Sekundärluft',
    'OXYGEN_SENSOR_MONITORING': 'Lambdasonden', 'OXYGEN_SENSOR_HEATER_MONITORING': 'Sondenheizung',
    'EGR_VVT_SYSTEM_MONITORING': 'AGR / Nockenwellenverstellung',
    'NMHC_CATALYST_MONITORING': 'NMHC-Katalysator', 'NOX_SCR_AFTERTREATMENT_MONITORING': 'NOx / SCR',
    'BOOST_PRESSURE_MONITORING': 'Ladedruck', 'EXHAUST_GAS_SENSOR_MONITORING': 'Abgassensor',
    'PM_FILTER_MONITORING': 'Partikelfilter',
}

# Aufbau des Codes: erster Buchstabe, dann generisch/herstellerspezifisch, dann Untersystem
SYSTEMS = {'P': 'Antrieb', 'C': 'Fahrwerk', 'B': 'Karosserie', 'U': 'Netzwerk'}
P_GROUPS = {
    '0': 'Kraftstoff-/Luftzumessung, Zusatzemissionen', '1': 'Kraftstoff- und Luftzumessung',
    '2': 'Kraftstoff- und Luftzumessung (Einspritzung)', '3': 'Zündung, Verbrennungsaussetzer',
    '4': 'Zusätzliche Abgasreinigung', '5': 'Geschwindigkeit, Leerlauf, Hilfseingänge',
    '6': 'Steuergerät und Ausgänge', '7': 'Getriebe', '8': 'Getriebe', '9': 'Getriebe',
    'A': 'Hybridantrieb', 'B': 'Hybridantrieb', 'C': 'Hybridantrieb',
}
U_GROUPS = {'0': 'Netzwerk (elektrisch)', '1': 'Netzwerk (Kommunikation)',
            '2': 'Netzwerk (Kommunikation)', '3': 'Netzwerk (Software)',
            '4': 'Netzwerk (Daten)'}

# Hersteller aus den ersten drei Zeichen der VIN (World Manufacturer Identifier)
WMI = {
    'WBA': 'BMW', 'WBS': 'BMW M', 'WBY': 'BMW i', 'WMW': 'MINI', 'WDB': 'Mercedes-Benz',
    'WDD': 'Mercedes-Benz', 'WDC': 'Mercedes-Benz', 'W1K': 'Mercedes-Benz',
    'W1N': 'Mercedes-Benz', 'W1V': 'Mercedes-Benz Transporter', 'WDF': 'Mercedes-Benz',
    'WVW': 'Volkswagen', 'WV1': 'Volkswagen Nutzfahrzeuge', 'WV2': 'Volkswagen Nutzfahrzeuge',
    'WVG': 'Volkswagen', 'WAU': 'Audi', 'WUA': 'Audi', 'TRU': 'Audi', 'WP0': 'Porsche',
    'WP1': 'Porsche', 'TMB': 'Škoda', 'VSS': 'SEAT/Cupra', 'W0L': 'Opel', 'W0V': 'Opel',
    'WF0': 'Ford', '1FA': 'Ford', '1FM': 'Ford', '1FT': 'Ford', 'VF1': 'Renault',
    'VF3': 'Peugeot', 'VR3': 'Peugeot', 'VF7': 'Citroën', 'VR7': 'Citroën', 'VR1': 'DS',
    'ZFA': 'Fiat', 'ZAR': 'Alfa Romeo', 'ZFF': 'Ferrari', 'ZHW': 'Lamborghini',
    'YV1': 'Volvo', 'YV4': 'Volvo', 'LVY': 'Volvo', 'YS3': 'Saab', 'SAJ': 'Jaguar',
    'SAL': 'Land Rover', 'SCC': 'Lotus', 'SCF': 'Aston Martin', 'SJN': 'Nissan',
    'JN1': 'Nissan', 'VNV': 'Nissan', 'JT': 'Toyota', 'SB1': 'Toyota', 'VNK': 'Toyota',
    'JTD': 'Toyota', 'JTE': 'Toyota', 'JTH': 'Lexus', 'JHM': 'Honda', 'SHH': 'Honda',
    'JMZ': 'Mazda', 'JMB': 'Mitsubishi', 'JF1': 'Subaru', 'JS': 'Suzuki', 'TSM': 'Suzuki',
    'KMH': 'Hyundai', 'TMA': 'Hyundai', 'NLH': 'Hyundai', 'KNA': 'Kia', 'KNE': 'Kia',
    'U5Y': 'Kia', 'UU1': 'Dacia', 'VGA': 'Dacia', '5YJ': 'Tesla', '7SA': 'Tesla',
    'LRW': 'Tesla', 'XP7': 'Tesla', 'LSV': 'SAIC/MG', 'LJ1': 'NIO', 'LGX': 'BYD',
    '1G1': 'Chevrolet', '1GC': 'Chevrolet', '1G6': 'Cadillac', '1GK': 'GMC',
    '2G1': 'Chevrolet', '3G1': 'Chevrolet', '1C4': 'Chrysler/Jeep', '1J4': 'Jeep',
    '1C3': 'Chrysler', '2C3': 'Chrysler', '1HG': 'Honda', '4T1': 'Toyota', '5N1': 'Nissan',
}
YEAR_CODES = 'ABCDEFGHJKLMNPRSTVWXY123456789'    # 30 Jahre, ab 1980 bzw. 2010

DEMO = {
    'port': 'Demo', 'protocol': 'ISO 15765-4 (CAN 11/500)', 'elm_version': 'ELM327 v1.5 (Demo)',
    'voltage': 12.6, 'vin': 'WBA8E9C50GK000000', 'calibration_ids': ['8648234A', '7614955C'],
    'mil': True, 'dtc_count': 2, 'ignition': 'Fremdzündung',
    'tests': [('MISFIRE_MONITORING', True, True), ('FUEL_SYSTEM_MONITORING', True, True),
              ('COMPONENT_MONITORING', True, True), ('CATALYST_MONITORING', True, False),
              ('HEATED_CATALYST_MONITORING', False, False),
              ('EVAPORATIVE_SYSTEM_MONITORING', True, False),
              ('SECONDARY_AIR_SYSTEM_MONITORING', False, False),
              ('OXYGEN_SENSOR_MONITORING', True, True),
              ('OXYGEN_SENSOR_HEATER_MONITORING', True, True),
              ('EGR_VVT_SYSTEM_MONITORING', True, True)],
    'dtcs': [('stored', 'Motor (7E8)', 'P0301', 'Cylinder 1 Misfire Detected'),
             ('stored', 'Getriebe (7E9)', 'P0700', 'Transmission Control System Malfunction'),
             ('pending', 'Motor (7E8)', 'P0420', 'Catalyst System Efficiency Below Threshold '
                                                 '(Bank 1)'),
             ('pending', 'Motor (7E8)', 'P1234', ''),
             ('permanent', 'Motor (7E8)', 'P0301', 'Cylinder 1 Misfire Detected')],
    'freeze_dtc': ('P0301', 'Cylinder 1 Misfire Detected'),
    'freeze': [('Kraftstoffsystem', 'Closed loop'), ('Motorlast', '38,4 %'),
               ('Kühlmitteltemperatur', '88 °C'), ('Drehzahl', '1.840 1/min'),
               ('Geschwindigkeit', '52 km/h'), ('Ansauglufttemperatur', '21 °C')],
    'counters': [('Strecke mit MIL', '37 km'), ('Laufzeit mit MIL', '41 min'),
                 ('Strecke seit Löschen', '1.284 km'), ('Warmläufe seit Löschen', '27')],
}


# --------------------------------------------------------------------------
# Hilfen
# --------------------------------------------------------------------------

def load_json(path):
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(values):
    try:
        with open(SETTINGS_PATH, 'w', encoding='utf-8') as handle:
            json.dump(values, handle, indent=2)
    except OSError:
        pass


def de_number(value, decimals=0):
    text = '{:,.{}f}'.format(value, decimals)
    return text.replace(',', '#').replace('.', ',').replace('#', '.')


def code_area(code):
    """Bereich nach dem Aufbau des Codes (deutsch) und ob er herstellerspezifisch ist."""
    if not code or len(code) != 5 or code[0] not in SYSTEMS:
        return '', False
    letter, kind, group = code[0], code[1], code[2].upper()
    if letter == 'P':
        maker = kind == '1' or (kind == '3' and group in '0123')
    else:
        maker = kind in '12'
    parts = [SYSTEMS[letter]]
    if letter == 'P' and kind in '012':
        parts.append(P_GROUPS.get(group, ''))
    elif letter == 'U' and kind in '03':
        parts.append(U_GROUPS.get(group, ''))
    if maker:
        parts.append('herstellerspezifisch')
    return ' – '.join(p for p in parts if p), maker


def vin_info(vin):
    """(Hersteller, Modelljahr als Text) aus der VIN. Der Jahresbuchstabe (10. Stelle)
    wiederholt sich alle 30 Jahre; eindeutig nur bei nordamerikanischen VINs (7. Stelle
    Buchstabe = ab 2010), sonst beide Jahre, die nicht in der Zukunft liegen."""
    if not vin or len(vin) != 17:
        return None, None
    vin = vin.upper()
    maker = WMI.get(vin[:3]) or WMI.get(vin[:2])
    index = YEAR_CODES.find(vin[9])
    if index < 0:
        return maker, None
    latest = datetime.now().year + 1
    years = [start + index for start in (1980, 2010) if start + index <= latest]
    if vin[0] in '12345' and len(years) == 2:      # Nordamerika
        years = [years[1]] if vin[6].isalpha() else [years[0]]
    return maker, ' oder '.join(str(y) for y in reversed(years)) or None


def ecu_name(tx_id, protocol_id):
    """Name des antwortenden Steuergeraets aus der Absenderadresse."""
    if tx_id is None:
        return 'Steuergerät'
    if protocol_id in ('6', '8'):          # CAN 11 Bit: 7E8 + n
        names = {0: 'Motor', 1: 'Getriebe'}
        return '%s (7E%X)' % (names.get(tx_id, 'Steuergerät'), 8 + tx_id)
    names = {0x10: 'Motor', 0x18: 'Getriebe', 0x11: 'Motor 2', 0x19: 'Getriebe 2',
             0x1A: 'Hybrid/Batterie', 0x28: 'Bremsen'}
    return '%s (%02X)' % (names.get(tx_id, 'Steuergerät'), tx_id)


def value_text(value):
    """Wert aus python-OBD (pint-Groesse, Zahl, Text) als deutscher Text."""
    if value is None:
        return '-'
    magnitude = getattr(value, 'magnitude', None)
    if magnitude is not None:
        unit = str(getattr(value, 'units', ''))
        unit = {'percent': '%', 'degree_Celsius': '°C', 'kilometer': 'km',
                'kilometer_per_hour': 'km/h', 'revolutions_per_minute': '1/min',
                'kilopascal': 'kPa', 'gram / second': 'g/s', 'gps': 'g/s',
                'minute': 'min', 'second': 's', 'count': '', 'volt': 'V'}.get(unit, unit)
        decimals = 0 if float(magnitude).is_integer() else 1
        return ('%s %s' % (de_number(magnitude, decimals), unit)).strip()
    if isinstance(value, (tuple, list)):
        return ', '.join(str(v) for v in value if v)
    return str(value)


# --------------------------------------------------------------------------
# Auslesen
# --------------------------------------------------------------------------

class ObdReader(object):
    """Verbindung ueber python-OBD (erst hier importiert)."""

    def __init__(self, port, baud, protocol):
        import obd
        self.obd = obd
        obd.logger.setLevel(obd.logging.CRITICAL)
        self.connection = obd.OBD(portstr=port or None,
                                  baudrate=int(baud) if baud else None,
                                  protocol=protocol, fast=False, timeout=1.0)
        if not self.connection.is_connected():
            status = self.connection.status()
            self.connection.close()
            raise RuntimeError('Keine Verbindung zum Fahrzeug (%s). Adapter eingesteckt, '
                               'Zündung an?' % status)
        self._commands()

    def _commands(self):
        obd = self.obd
        from obd import OBDCommand
        from obd.decoders import parse_dtc
        from obd.protocols import ECU

        def by_ecu(messages):
            result = []
            for message in messages:
                data = message.data
                # Nach SAE J1979 folgt auf CAN dem Modus die Anzahl der Codes; manche
                # Steuergeraete (und Emulatoren) lassen sie weg: dann ist die Laenge ungerade
                data = data[2:] if len(data) % 2 == 0 else data[1:]
                for n in range(1, len(data), 2):
                    code = parse_dtc((data[n - 1], data[n]))
                    if code is not None:
                        result.append((message.tx_id, code[0], code[1]))
            return result
        self.dtc_commands = {
            'stored': OBDCommand('DTC_03', 'Gespeicherte DTCs', b'03', 0, by_ecu, ECU.ALL, False),
            'pending': OBDCommand('DTC_07', 'Ausstehende DTCs', b'07', 0, by_ecu, ECU.ALL, False),
            'permanent': OBDCommand('DTC_0A', 'Permanente DTCs', b'0A', 0, by_ecu, ECU.ALL,
                                    False),
        }
        def vin_text(messages):
            data = b''.join(bytes(m.data[2:]) for m in messages)
            text = ''.join(chr(b) for b in data if 0x20 < b < 0x7F)
            return text[-17:] if len(text) >= 17 else (text or None)

        def calibration_ids(messages):
            ids = []
            for message in messages:
                data = bytes(message.data[2:])
                if len(data) % 16:          # vorn die Anzahl der Eintraege
                    data = data[len(data) % 16:]
                for n in range(0, len(data), 16):
                    text = ''.join(chr(b) for b in data[n:n + 16] if 0x20 < b < 0x7F)
                    if text and text not in ids:
                        ids.append(text)
            return ids
        self.vin_command = OBDCommand('VIN_TEXT', 'VIN', b'0902', 0, vin_text, ECU.ALL, False)
        self.calibration_command = OBDCommand('CALID_TEXT', 'Kalibrierungs-IDs', b'0904', 0,
                                              calibration_ids, ECU.ALL, False)
        self.freeze_commands = []
        for name, label in FREEZE_PIDS:
            base = getattr(obd.commands, name, None)
            if base is None:
                continue

            def strip_frame(messages, decode=base.decode):
                for message in messages:      # 42 PID Frame Daten -> 42 PID Daten
                    message.data = message.data[:2] + message.data[3:]
                return decode(messages)
            command = OBDCommand('FF_' + name, label, b'02' + base.command[2:] + b'00',
                                 base.bytes + 1 if base.bytes else 0, strip_frame,
                                 ECU.ENGINE, True)
            self.freeze_commands.append((base, label, command))

    def _query(self, command, force=False):
        if not force and not self.connection.supports(command):
            return None
        response = self.connection.query(command, force=force)
        return None if response.is_null() else response

    def read(self, progress=lambda text: None):
        obd = self.obd
        connection = self.connection
        result = {'port': connection.port_name(), 'protocol': connection.protocol_name(),
                  'errors': []}
        protocol_id = connection.protocol_id()
        progress('Adapter')
        version = self._query(obd.commands.ELM_VERSION, force=True)
        result['elm_version'] = str(version.value) if version else None
        voltage = self._query(obd.commands.ELM_VOLTAGE, force=True)
        result['voltage'] = getattr(voltage.value, 'magnitude', None) if voltage else None
        progress('Fahrzeug')
        # VIN und Kalibrierungs-IDs selbst dekodieren: python-OBD schneidet die VIN
        # bei mehrteiligen Antworten ab
        vin = self._query(self.vin_command, force=True) if \
            self.connection.supports(obd.commands.VIN) else None
        if vin and vin.value:
            result['vin'] = vin.value
        ids = self._query(self.calibration_command, force=True) if \
            self.connection.supports(obd.commands.CALIBRATION_ID) else None
        if ids and ids.value:
            result['calibration_ids'] = ids.value
        progress('Status')
        status = self._query(obd.commands.STATUS)
        if status and status.value:
            value = status.value
            result['mil'] = bool(value.MIL)
            result['dtc_count'] = value.DTC_count
            result['ignition'] = {'spark': 'Fremdzündung', 'compression': 'Selbstzündung'}.get(
                value.ignition_type, value.ignition_type)
            from obd.codes import BASE_TESTS, SPARK_TESTS, COMPRESSION_TESTS
            names = BASE_TESTS + (COMPRESSION_TESTS if value.ignition_type == 'compression'
                                  else SPARK_TESTS)
            tests = []
            for name in names:
                test = getattr(value, name, None) if name else None
                if test is not None and name not in [t[0] for t in tests]:
                    tests.append((name, bool(test.available), bool(test.complete)))
            result['tests'] = tests
        counters = []
        for name, label in COUNTERS:
            command = getattr(obd.commands, name, None)
            response = self._query(command) if command is not None else None
            if response is not None:
                counters.append((label, value_text(response.value)))
        result['counters'] = counters
        dtcs = []
        for kind, label, _hint in KINDS:
            progress('Fehlercodes: ' + label)
            response = self._query(self.dtc_commands[kind], force=True)
            for tx_id, code, text in (response.value if response else []) or []:
                dtcs.append((kind, ecu_name(tx_id, protocol_id), code, text or ''))
        result['dtcs'] = dtcs
        progress('Freeze Frame')
        freeze = self._query(obd.commands.FREEZE_DTC)
        if freeze and freeze.value and freeze.value[0] not in (None, '', 'P0000'):
            result['freeze_dtc'] = tuple(freeze.value)
            values = []
            for base, label, command in self.freeze_commands:
                if not connection.supports(base):
                    continue
                response = self._query(command, force=True)
                if response is not None and response.value is not None:
                    values.append((label, value_text(response.value)))
            result['freeze'] = values
        return result

    def clear(self):
        self.connection.query(self.obd.commands.CLEAR_DTC, force=True)   # antwortet ohne Daten
        return True

    def close(self):
        self.connection.close()


class DemoReader(object):
    def read(self, progress=lambda text: None):
        result = dict(DEMO)
        result['errors'] = []
        if getattr(self, 'cleared', False):
            result.update(mil=False, dtc_count=0, freeze=[], counters=[],
                          dtcs=[d for d in DEMO['dtcs'] if d[0] == 'permanent'])
            result.pop('freeze_dtc', None)
        return result

    def clear(self):
        self.cleared = True
        return True

    def close(self):
        pass


def connect(port, baud, protocol, demo):
    if demo:
        return DemoReader()
    try:
        import obd   # noqa: F401
    except ImportError:
        raise RuntimeError(INSTALL_HINT)
    return ObdReader(port, baud, protocol)


def report(result, when):
    """Bericht als Text."""
    lines = ['%s – %s' % (TITLE, when.strftime('%d.%m.%Y %H:%M:%S')), '']
    maker, year = vin_info(result.get('vin'))
    lines.append('Fahrzeug')
    lines.append('  VIN:            %s' % (result.get('vin') or '-'))
    lines.append('  Hersteller:     %s' % (maker or '-'))
    lines.append('  Modelljahr:     %s' % (year or '-'))
    if result.get('calibration_ids'):
        lines.append('  Kalibrierung:   %s' % ', '.join(result['calibration_ids']))
    lines.append('  Protokoll:      %s' % (result.get('protocol') or '-'))
    lines.append('  Adapter:        %s an %s' % (result.get('elm_version') or '-',
                                                  result.get('port') or '-'))
    if result.get('voltage') is not None:
        lines.append('  Spannung:       %s V' % de_number(result['voltage'], 1))
    lines.append('')
    lines.append('Status')
    if 'mil' in result:
        lines.append('  MIL:                    %s' % ('AN' if result['mil'] else 'aus'))
        lines.append('  Codes laut ECU:         %d' % result['dtc_count'])
    for label, text in result.get('counters', []):
        lines.append('  %-24s%s' % (label + ':', text))
    if result.get('tests'):
        lines.append('  Readiness:')
        for name, available, complete in result['tests']:
            if available:
                lines.append('    %-30s %s' % (TEST_NAMES.get(name, name),
                                               'bereit' if complete else 'NICHT bereit'))
    lines.append('')
    lines.append('Fehlercodes')
    if not result.get('dtcs'):
        lines.append('  keine')
    for kind, ecu, code, text in result.get('dtcs', []):
        area, _maker = code_area(code)
        lines.append('  %-6s %-12s %-18s %s%s' % (code, KIND_TEXT[kind], ecu, text or '-',
                                                 ('  [%s]' % area) if area else ''))
    if result.get('freeze_dtc'):
        lines.append('')
        lines.append('Freeze Frame (%s)' % result['freeze_dtc'][0])
        for label, text in result.get('freeze', []):
            lines.append('  %-24s%s' % (label + ':', text))
    for error in result.get('errors', []):
        lines.append('Hinweis: ' + error)
    return '\n'.join(lines) + '\n'


# --------------------------------------------------------------------------
# Fenster
# --------------------------------------------------------------------------

LIGHT = {'BG': '#f1f5f9', 'SURFACE': '#ffffff', 'SURFACE_ALT': '#f8fafc', 'LINE': '#e2e8f0',
         'INK': '#1e293b', 'MUTED': '#64748b', 'SUBTLE': '#94a3b8', 'ACCENT': '#4f46e5',
         'ACCENT_HOVER': '#4338ca', 'SELECT': '#e0e7ff', 'SUCCESS': '#059669',
         'WARNING': '#b45309', 'DANGER': '#dc2626', 'ON_ACCENT': '#fdfdff'}
DARK = {'BG': '#0f172a', 'SURFACE': '#1e293b', 'SURFACE_ALT': '#243146', 'LINE': '#334155',
        'INK': '#e2e8f0', 'MUTED': '#94a3b8', 'SUBTLE': '#64748b', 'ACCENT': '#6366f1',
        'ACCENT_HOVER': '#818cf8', 'SELECT': '#353d72', 'SUCCESS': '#34d399',
        'WARNING': '#fbbf24', 'DANGER': '#f87171', 'ON_ACCENT': '#fdfdff'}


class App(object):
    def __init__(self, tk, ttk, font, root, options):
        self.tk = tk
        self.ttk = ttk
        self.root = root
        self.reader = None
        self.result = None
        self.read_time = None
        self.busy = False
        self.jobs = queue.Queue()
        self.answers = queue.Queue()
        dark = load_json(CANTRIX_SETTINGS).get('dark_mode', True) is not False
        self.c = DARK if dark else LIGHT
        family = font.nametofont('TkDefaultFont').actual('family')
        self.f_text = font.Font(family=family, size=12)
        self.f_small = font.Font(family=family, size=11)
        self.f_bold = font.Font(family=family, size=12, weight='bold')
        self.f_title = font.Font(family=family, size=13, weight='bold')
        self.f_head = font.Font(family=family, size=17, weight='bold')
        self.f_big = font.Font(family=family, size=20, weight='bold')
        self.f_mono = font.Font(family='Menlo' if sys.platform == 'darwin' else 'Consolas',
                                size=12, weight='bold')
        settings = load_json(SETTINGS_PATH)
        self.port_var = tk.StringVar(value=options.port or settings.get('port') or AUTO_PORT)
        self.baud_var = tk.StringVar(value=str(options.baud or settings.get('baud') or
                                               BAUDRATES[0]))
        protocol = options.protocol or settings.get('protocol')
        self.protocol_var = tk.StringVar(value=next((label for label, key in PROTOCOLS
                                                     if key == protocol), PROTOCOLS[0][0]))
        self.demo_var = tk.BooleanVar(value=bool(options.demo))
        root.title(TITLE)
        root.configure(bg=self.c['BG'])
        root.geometry('1280x820')
        root.minsize(980, 620)
        self._style()
        self._build()
        self._refresh_ports()
        self._update_buttons()
        threading.Thread(target=self._worker, daemon=True).start()
        root.after(100, self._poll)
        root.protocol('WM_DELETE_WINDOW', self.close)

    # -- Aufbau ------------------------------------------------------------

    def _style(self):
        c, ttk = self.c, self.ttk
        style = ttk.Style(self.root)
        try:
            style.theme_use('clam')
        except self.tk.TclError:
            pass
        style.configure('.', background=c['SURFACE'], foreground=c['INK'], font=self.f_text,
                        bordercolor=c['LINE'], lightcolor=c['SURFACE'], darkcolor=c['SURFACE'],
                        troughcolor=c['SURFACE_ALT'], focuscolor=c['SURFACE'])
        style.configure('TButton', background=c['SURFACE_ALT'], foreground=c['INK'],
                        padding=(10, 5), bordercolor=c['LINE'])
        style.map('TButton', background=[('active', c['LINE']), ('disabled', c['SURFACE'])],
                  foreground=[('disabled', c['SUBTLE'])])
        style.configure('Accent.TButton', background=c['ACCENT'], foreground=c['ON_ACCENT'],
                        bordercolor=c['ACCENT'])
        style.map('Accent.TButton', background=[('active', c['ACCENT_HOVER']),
                                                ('disabled', c['SURFACE_ALT'])],
                  foreground=[('disabled', c['SUBTLE'])])
        style.configure('Danger.TButton', foreground=c['DANGER'])
        style.configure('TCombobox', fieldbackground=c['SURFACE_ALT'], background=c['SURFACE_ALT'],
                        foreground=c['INK'], arrowcolor=c['MUTED'], padding=4)
        style.map('TCombobox', fieldbackground=[('readonly', c['SURFACE_ALT'])],
                  foreground=[('readonly', c['INK'])],
                  selectbackground=[('readonly', c['SURFACE_ALT'])],
                  selectforeground=[('readonly', c['INK'])])
        style.configure('TCheckbutton', background=c['BG'], foreground=c['INK'])
        style.map('TCheckbutton', background=[('active', c['BG'])],
                  indicatorcolor=[('selected', c['ACCENT']), ('!selected', c['SURFACE_ALT'])])
        style.configure('Treeview', background=c['SURFACE'], fieldbackground=c['SURFACE'],
                        foreground=c['INK'], rowheight=28, borderwidth=0, font=self.f_text)
        style.map('Treeview', background=[('selected', c['SELECT'])],
                  foreground=[('selected', c['INK'])])
        style.configure('Treeview.Heading', background=c['SURFACE_ALT'], foreground=c['MUTED'],
                        relief='flat', font=self.f_small, padding=(6, 4))
        style.map('Treeview.Heading', background=[('active', c['LINE'])])
        style.configure('Vertical.TScrollbar', background=c['LINE'], troughcolor=c['SURFACE'],
                        bordercolor=c['SURFACE'], arrowcolor=c['MUTED'])
        self.root.option_add('*TCombobox*Listbox.background', c['SURFACE'])
        self.root.option_add('*TCombobox*Listbox.foreground', c['INK'])
        self.root.option_add('*TCombobox*Listbox.selectBackground', c['SELECT'])
        self.root.option_add('*TCombobox*Listbox.selectForeground', c['INK'])

    def _card(self, parent, title):
        c, tk = self.c, self.tk
        frame = tk.Frame(parent, bg=c['SURFACE'], highlightthickness=1,
                         highlightbackground=c['LINE'])
        head = tk.Frame(frame, bg=c['SURFACE'])
        head.pack(fill='x', padx=14, pady=(10, 4))
        tk.Label(head, text=title, bg=c['SURFACE'], fg=c['INK'], font=self.f_title).pack(
            side='left')
        note = tk.Label(head, text='', bg=c['SURFACE'], fg=c['MUTED'], font=self.f_small)
        note.pack(side='right')
        body = tk.Frame(frame, bg=c['SURFACE'])
        body.pack(fill='both', expand=True, padx=14, pady=(0, 12))
        frame.note = note
        frame.body = body
        return frame

    def _build(self):
        c, tk, ttk = self.c, self.tk, self.ttk
        root = self.root
        head = tk.Frame(root, bg=c['BG'])
        head.pack(side='top', fill='x', padx=16, pady=(12, 4))
        tk.Label(head, text=TITLE, bg=c['BG'], fg=c['INK'], font=self.f_head).pack(side='left')
        tk.Label(head, text='  OBD-II für alle Marken (python-OBD, ELM327)', bg=c['BG'],
                 fg=c['MUTED'], font=self.f_text).pack(side='left')

        bar = tk.Frame(root, bg=c['BG'])
        bar.pack(side='top', fill='x', padx=16, pady=(4, 10))

        def label(text):
            tk.Label(bar, text=text, bg=c['BG'], fg=c['MUTED'], font=self.f_small).pack(
                side='left', padx=(0, 4))
        label('Port')
        self.port_box = ttk.Combobox(bar, textvariable=self.port_var, width=26)
        self.port_box.pack(side='left')
        self.ports_button = ttk.Button(bar, text='↻', width=3, command=self._refresh_ports)
        self.ports_button.pack(side='left', padx=(4, 12))
        label('Baudrate')
        self.baud_box = ttk.Combobox(bar, textvariable=self.baud_var, values=BAUDRATES, width=11)
        self.baud_box.pack(side='left', padx=(0, 12))
        label('Protokoll')
        self.protocol_box = ttk.Combobox(bar, textvariable=self.protocol_var, state='readonly',
                                         values=[p[0] for p in PROTOCOLS], width=31)
        self.protocol_box.pack(side='left', padx=(0, 12))
        self.demo_check = ttk.Checkbutton(bar, text='Demo', variable=self.demo_var)
        self.demo_check.pack(side='left')
        self.save_button = ttk.Button(head, text='Bericht speichern…', command=self.save_report)
        self.save_button.pack(side='right')
        self.clear_button = ttk.Button(head, text='Fehler löschen…', style='Danger.TButton',
                                       command=self.clear_codes)
        self.clear_button.pack(side='right', padx=(0, 8))
        self.read_button = ttk.Button(head, text='Auslesen', style='Accent.TButton',
                                      command=self.read_codes)
        self.read_button.pack(side='right', padx=(0, 8))
        self.connect_button = ttk.Button(head, text='Verbinden', command=self.toggle_connection)
        self.connect_button.pack(side='right', padx=(0, 8))


        self.status = tk.Label(root, anchor='w', bg=c['BG'], fg=c['MUTED'], font=self.f_small,
                               text='Adapter an die OBD-Buchse stecken, Zündung an, dann '
                                    '"Verbinden".')
        self.status.pack(side='bottom', fill='x', padx=16, pady=(4, 8))

        body = tk.Frame(root, bg=c['BG'])
        body.pack(side='top', fill='both', expand=True, padx=16)
        left = tk.Frame(body, bg=c['BG'], width=380)
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        right = tk.Frame(body, bg=c['BG'])
        right.pack(side='left', fill='both', expand=True, padx=(12, 0))

        self.vehicle_card = self._card(left, 'Fahrzeug')
        self.vehicle_card.pack(fill='x')
        self.status_card = self._card(left, 'Status')
        self.status_card.pack(fill='x', pady=(12, 0))

        self.dtc_card = self._card(right, 'Fehlercodes')
        self.dtc_card.pack(fill='both', expand=True)
        columns = ('kind', 'ecu', 'description', 'area')
        tree = self.tree = ttk.Treeview(self.dtc_card.body, columns=columns, selectmode='browse',
                                           height=6)
        tree.heading('#0', text='Code', anchor='w')
        tree.heading('kind', text='Art', anchor='w')
        tree.heading('ecu', text='Steuergerät', anchor='w')
        tree.heading('description', text='Beschreibung (python-OBD)', anchor='w')
        tree.heading('area', text='Bereich', anchor='w')
        tree.column('#0', width=90, stretch=False)
        tree.column('kind', width=110, stretch=False)
        tree.column('ecu', width=140, stretch=False)
        tree.column('description', width=320)
        tree.column('area', width=260)
        for kind, color in (('stored', c['DANGER']), ('pending', c['WARNING']),
                            ('permanent', c['ACCENT_HOVER'])):
            tree.tag_configure(kind, foreground=color)
        tree.tag_configure('none', foreground=c['SUBTLE'])
        scroll = ttk.Scrollbar(self.dtc_card.body, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        tree.pack(side='left', fill='both', expand=True)
        tree.bind('<<TreeviewSelect>>', lambda _e: self._show_selection())
        self.detail = tk.Label(right, text='', bg=c['BG'], fg=c['MUTED'], font=self.f_small,
                               anchor='w', justify='left', wraplength=820)
        self.detail.pack(fill='x', pady=(6, 0))

        bottom = tk.Frame(right, bg=c['BG'])
        bottom.pack(fill='x', pady=(8, 0))
        self.ready_card = self._card(bottom, 'Readiness')
        self.ready_card.pack(side='right', fill='y', padx=(12, 0))
        self.ready_card.configure(width=340)
        self.freeze_card = self._card(bottom, 'Freeze Frame')
        self.freeze_card.pack(side='left', fill='both', expand=True)
        self._fill_empty()

    def _rows(self, card, rows, columns=1):
        """Zeilen (Beschriftung, Wert, Farbe) in eine Karte."""
        c, tk = self.c, self.tk
        for child in card.body.winfo_children():
            child.destroy()
        for index, (label, value, color) in enumerate(rows):
            row, col = divmod(index, columns)
            tk.Label(card.body, text=label, bg=c['SURFACE'], fg=c['MUTED'], font=self.f_text,
                     anchor='w').grid(row=row, column=2 * col, sticky='w', pady=1,
                                      padx=(0 if col == 0 else 24, 12))
            card.body.grid_rowconfigure(row, minsize=26)
            tk.Label(card.body, text=value, bg=c['SURFACE'], fg=color or c['INK'],
                     font=self.f_bold, anchor='e').grid(row=row, column=2 * col + 1, sticky='e',
                                                         pady=1)
        for col in range(columns):
            card.body.grid_columnconfigure(2 * col + 1, weight=1)

    def _fill_empty(self):
        c = self.c
        self._rows(self.vehicle_card, [('VIN', '-', None), ('Hersteller', '-', None),
                                       ('Modelljahr', '-', None), ('Protokoll', '-', None),
                                       ('Adapter', '-', None), ('Spannung', '-', None)])
        self._rows(self.status_card, [('Kontrollleuchte (MIL)', '-', None),
                                      ('Anzahl Codes (Mode 01)', '-', None)])
        self._rows(self.ready_card, [('Noch nicht ausgelesen', '', c['SUBTLE'])])
        self._rows(self.freeze_card, [('Noch nicht ausgelesen', '', c['SUBTLE'])])
        self.tree.delete(*self.tree.get_children())
        self.dtc_card.note.configure(text='')

    # -- Anzeige -------------------------------------------------------------

    def show(self, result):
        c = self.c
        maker, year = vin_info(result.get('vin'))
        voltage = result.get('voltage')
        vin = result.get('vin') or '-'
        self._rows(self.vehicle_card, [
            ('VIN', vin, None),
            ('Hersteller', maker or ('unbekannt (%s)' % vin[:3] if vin != '-' else '-'), None),
            ('Modelljahr', year or '-', None),
            ('Kalibrierung', ', '.join(result.get('calibration_ids') or []) or '-', None),
            ('Protokoll', result.get('protocol') or '-', None),
            ('Adapter', result.get('elm_version') or '-', None),
            ('Spannung', '-' if voltage is None else '%s V' % de_number(voltage, 1),
             c['DANGER'] if voltage is not None and voltage < 11.5 else None),
        ])
        rows = []
        if 'mil' in result:
            rows.append(('Kontrollleuchte (MIL)', 'AN' if result['mil'] else 'aus',
                         c['DANGER'] if result['mil'] else c['SUCCESS']))
            rows.append(('Anzahl Codes (Mode 01)', str(result['dtc_count']),
                         c['DANGER'] if result['dtc_count'] else c['SUCCESS']))
            if result.get('ignition'):
                rows.append(('Motor', result['ignition'], None))
        else:
            rows.append(('Status (Mode 01)', 'nicht verfügbar', c['SUBTLE']))
        for label, text in result.get('counters', []):
            rows.append((label, text, None))
        self._rows(self.status_card, rows)

        tests = [t for t in result.get('tests', []) if t[1]]
        if tests:
            ready = sum(1 for t in tests if t[2])
            self.ready_card.note.configure(text='%d von %d bereit' % (ready, len(tests)))
            self._rows(self.ready_card, [(TEST_NAMES.get(n, n), 'bereit' if done else 'nicht bereit',
                                          c['SUCCESS'] if done else c['WARNING'])
                                         for n, _a, done in tests])
        else:
            self.ready_card.note.configure(text='')
            self._rows(self.ready_card, [('Keine Angaben', '', c['SUBTLE'])])

        tree = self.tree
        tree.delete(*tree.get_children())
        self.codes = {}
        counts = dict((k, 0) for k, _t, _d in KINDS)
        for index, (kind, ecu, code, text) in enumerate(result.get('dtcs', [])):
            area, maker_code = code_area(code)
            description = text or ('herstellerspezifisch, keine allgemeine Beschreibung'
                                   if maker_code else '-')
            iid = tree.insert('', 'end', text=code, values=(KIND_TEXT[kind], ecu, description,
                                                            area), tags=(kind,))
            self.codes[iid] = (kind, ecu, code, description, area, maker_code)
            counts[kind] += 1
        if not result.get('dtcs'):
            tree.insert('', 'end', text='–', values=('', '', 'Keine Fehlercodes gespeichert', ''),
                        tags=('none',))
        self.dtc_card.note.configure(text='  '.join('%s: %d' % (t, counts[k])
                                                    for k, t, _d in KINDS))
        self.detail.configure(text='Rot = gespeichert (Mode 03), gelb = ausstehend (Mode 07), '
                                   'violett = permanent (Mode 0A). Zeile anklicken für Details.')

        if result.get('freeze_dtc'):
            code, text = result['freeze_dtc'][0], result['freeze_dtc'][1]
            self.freeze_card.note.configure(text='Betriebswerte beim Speichern des Codes')
            rows = [('Ausgelöst durch', code, c['DANGER'])]
            rows += [(label, value.split(', ')[0], None) for label, value in result.get('freeze', [])]
            self._rows(self.freeze_card, rows)
        else:
            self.freeze_card.note.configure(text='')
            self._rows(self.freeze_card, [('Kein Freeze Frame gespeichert', '', c['SUBTLE'])])

    def _show_selection(self):
        selection = self.tree.selection()
        if not selection or selection[0] not in getattr(self, 'codes', {}):
            return
        kind, ecu, code, description, area, maker_code = self.codes[selection[0]]
        hint = dict((k, d) for k, _t, d in KINDS)[kind]
        text = '%s (%s, %s): %s.  %s' % (code, KIND_TEXT[kind], ecu, description, hint)
        if area:
            text += '  Bereich: %s.' % area
        if maker_code:
            maker = vin_info((self.result or {}).get('vin'))[0]
            text += '  Herstellerspezifischer Code: Bedeutung in den Unterlagen %s nachsehen.' % (
                'von ' + maker if maker else 'des Herstellers')
        self.detail.configure(text=text)

    # -- Aktionen ------------------------------------------------------------

    def _settings(self):
        port = self.port_var.get().strip()
        baud = self.baud_var.get().strip()
        protocol = dict(PROTOCOLS).get(self.protocol_var.get())
        save_settings({'port': port, 'baud': baud, 'protocol': protocol})
        return (None if port in ('', AUTO_PORT) else port.split(' ')[0],
                None if not baud.isdigit() else int(baud), protocol)

    def _refresh_ports(self):
        ports = [AUTO_PORT]
        try:
            from serial.tools import list_ports
            for info in sorted(list_ports.comports(), key=lambda p: p.device):
                ports.append(info.device)
        except ImportError:
            pass
        self.port_box.configure(values=ports)

    def toggle_connection(self):
        if self.reader is not None:
            self._run(self._disconnect_job, 'Trenne …')
            return
        port, baud, protocol = self._settings()
        demo = self.demo_var.get()
        self._run(lambda progress: self._connect_job(port, baud, protocol, demo, progress),
                  'Verbinde mit %s …' % ('Demo' if demo else (port or 'automatisch gesuchtem Port')))

    def read_codes(self):
        self._run(self._read_job, 'Lese aus …')

    def clear_codes(self):
        from tkinter import messagebox
        if not messagebox.askyesno(
                TITLE, 'Fehlercodes löschen (OBD Mode 04)?\n\n'
                       'Gelöscht werden gespeicherte und ausstehende Codes, der Freeze Frame '
                       'und die Readiness der Überwachungen (sie müssen danach neu durchlaufen '
                       'werden, z. B. für die Abgasuntersuchung). Permanente Codes bleiben.\n\n'
                       'Nur bei Zündung an und stehendem Motor ausführen.',
                icon='warning', parent=self.root, default='no'):
            return
        self._run(self._clear_job, 'Lösche Fehlercodes …')

    def save_report(self):
        if not self.result:
            return
        from tkinter import filedialog
        name = 'OBD Fehlerspeicher - %s' % self.read_time.strftime('%d-%m-%Y - %H_%M_%S')
        vin = self.result.get('vin')
        if vin:
            name += ' - %s' % vin
        path = filedialog.asksaveasfilename(parent=self.root, title='Bericht speichern',
                                            initialdir=ROOT, initialfile=name,
                                            filetypes=[('Text', '*.txt')])
        if not path:
            return
        if not path.lower().endswith('.txt'):
            path += '.txt'
        try:
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(report(self.result, self.read_time))
            self.status.configure(text='Bericht gespeichert: %s' % path, fg=self.c['MUTED'])
        except OSError as error:
            self.status.configure(text='Speichern fehlgeschlagen: %s' % error, fg=self.c['DANGER'])

    # -- Hintergrund ---------------------------------------------------------

    def _run(self, job, text):
        if self.busy:
            return
        self.busy = True
        self.status.configure(text=text, fg=self.c['MUTED'])
        self._update_buttons()
        self.jobs.put(job)

    def _worker(self):
        while True:
            job = self.jobs.get()
            if job is None:
                return
            try:
                answer = job(lambda text: self.answers.put(('progress', text)))
            except Exception as error:   # noqa: BLE001 - wird angezeigt
                answer = ('error', '%s' % error if isinstance(error, RuntimeError)
                          else '%s: %s' % (type(error).__name__, error))
            self.answers.put(answer)

    def _connect_job(self, port, baud, protocol, demo, progress):
        progress('Verbinde …')
        reader = connect(port, baud, protocol, demo)
        return ('connected', reader)

    def _disconnect_job(self, progress):
        if self.reader is not None:
            self.reader.close()
        return ('disconnected', None)

    def _read_job(self, progress):
        result = self.reader.read(lambda text: progress('Lese %s …' % text))
        return ('read', result)

    def _clear_job(self, progress):
        self.reader.clear()
        progress('Gelöscht, lese neu …')
        return ('cleared', self.reader.read(lambda text: progress('Lese %s …' % text)))

    def _poll(self):
        try:
            while True:
                kind, value = self.answers.get_nowait()
                self._answer(kind, value)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _answer(self, kind, value):
        c = self.c
        if kind == 'progress':
            self.status.configure(text=value, fg=c['MUTED'])
            return
        self.busy = False
        if kind == 'error':
            self.status.configure(text=value, fg=c['DANGER'])
        elif kind == 'connected':
            self.reader = value
            self.status.configure(text='Verbunden. "Auslesen" liest den Fehlerspeicher.',
                                  fg=c['SUCCESS'])
            self._update_buttons()
            self.read_codes()
            return
        elif kind == 'disconnected':
            self.reader = None
            self.status.configure(text='Getrennt.', fg=c['MUTED'])
        elif kind in ('read', 'cleared'):
            self.result = value
            self.read_time = datetime.now()
            self.show(value)
            count = len(value.get('dtcs', []))
            text = '%s um %s: %s.' % ('Gelöscht und neu ausgelesen' if kind == 'cleared'
                                      else 'Ausgelesen', self.read_time.strftime('%H:%M:%S'),
                                      '%d Fehlercode%s' % (count, '' if count == 1 else 's')
                                      if count else 'keine Fehlercodes')
            self.status.configure(text=text, fg=c['DANGER'] if count else c['SUCCESS'])
        self._update_buttons()

    def _update_buttons(self):
        connected = self.reader is not None
        busy = self.busy

        def state(button, enabled):
            button.state(['!disabled'] if enabled else ['disabled'])
        state(self.connect_button, not busy)
        self.connect_button.configure(text='Trennen' if connected else 'Verbinden')
        state(self.read_button, connected and not busy)
        state(self.clear_button, connected and not busy)
        state(self.save_button, bool(self.result) and not busy)
        for widget in (self.port_box, self.baud_box, self.ports_button, self.demo_check):
            state(widget, not connected and not busy)
        self.protocol_box.state(['disabled'] if connected or busy else ['!disabled', 'readonly'])

    def close(self):
        self.jobs.put(None)
        if self.reader is not None:
            try:
                self.reader.close()
            except Exception:   # noqa: BLE001 - beim Beenden egal
                pass
        self.root.destroy()


# --------------------------------------------------------------------------
# Start
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description='OBD Fehlerspeicher - DTCs über OBD-II '
                                                 '(python-OBD, ELM327)')
    parser.add_argument('--port', help='serieller Port des Adapters (Standard: automatisch)')
    parser.add_argument('--baud', type=int, help='Baudrate (Standard: automatisch)')
    parser.add_argument('--protocol', help='ELM327-Protokoll 1-9/A (Standard: automatisch)')
    parser.add_argument('--demo', action='store_true', help='Beispieldaten ohne Adapter')
    parser.add_argument('--dump', action='store_true',
                        help='einmal auslesen und als Text ausgeben (ohne Fenster)')
    args = parser.parse_args(argv)

    if args.dump:
        try:
            reader = connect(args.port, args.baud, args.protocol, args.demo)
            try:
                result = reader.read(lambda text: print('… ' + text, file=sys.stderr))
            finally:
                reader.close()
        except Exception as error:   # noqa: BLE001 - wird ausgegeben
            print('Fehler: %s' % error, file=sys.stderr)
            return 1
        sys.stdout.write(report(result, datetime.now()))
        return 0

    import tkinter as tk
    from tkinter import ttk, font
    root = tk.Tk()
    App(tk, ttk, font, root, args)
    root.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
