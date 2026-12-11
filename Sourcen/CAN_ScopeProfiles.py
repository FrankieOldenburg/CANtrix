"""Oszilloskop: Geräteprofile – alles, was sich zwischen den unterstützten Oszilloskopen unterscheidet.

Übernommen aus dem Projekt "Oszilloskop" (scope_profiles.py), angepasst an Python 3.6 (keine dataclasses).
Die Beschriftungen (label, Abschnitts- und Auswahlnamen) sind deutsche Schlüssel; die Oberfläche übersetzt sie
mit tr() (CAN_Language.EN).

DSOX4024A commands follow the Keysight 4000 X-Series programmer's guide:
https://www.keysight.com/us/en/assets/9023-40025/miscellaneous/4k_X-Series_prog_guide.pdf
The other InfiniiVision 4000 X models, the 3000 T and the 6000 X (DSOX and MSOX) use the same command set; only
the number of channels and of WaveGens (3000 T: one, addressed as :WGEN) differ. Digital channels of the MSO
models are not shown. Not checked against their programmer's guides or real devices.
RTB2004 commands follow the R&S RTB2000 user manual (1333.1611), remote control chapter:
https://scdn.rohde-schwarz.com/ur/pws/dl_downloads/pdm/cl_manuals/user_manual/1333_1611_01/RTB_UserManual_de_12.pdf
RTB2002, RTM3002/RTM3004 and RTA4004 use the same command set (same R&S platform); only the number of channels
differs, and RTM/RTA have a 50 Ω input (coupling DC). Not checked against their manuals or real devices.
Hantek 6022BE (CAN_Hantek.py) and PicoScope 2000 (CAN_PicoScope.py) have no SCPI: the "commands" of their profiles
(sample_profile) are only keys of settings that CAN_ScopeSamples.SampleScope keeps itself.
"""
import math
import re

from CAN_Language import tr


ON_OFF = {"Aus": "0", "Ein": "1"}


class Setting(object):
    """One setting of a group: label (German key), SCPI command, choices {label: token} or number/text."""

    def __init__(self, label, command, choices=None, unit="", minimum=None, maximum=None, integer=False,
                 text=False, max_length=10):
        self.label, self.command, self.choices, self.unit = label, command, choices, unit
        self.minimum, self.maximum, self.integer, self.text = minimum, maximum, integer, text
        self.max_length = max_length

    def encode(self, value):
        value = value.strip()
        if self.choices:
            if value in self.choices:
                return self.choices[value]
            raise ValueError(tr("%s: Bitte einen Wert aus der Liste wählen.") % tr(self.label))
        if self.text:
            if len(value) > self.max_length or any(not 32 <= ord(c) < 127 for c in value):
                raise ValueError(tr("%s: Maximal %d druckbare ASCII-Zeichen.") % (tr(self.label), self.max_length))
            return '"' + value.replace('"', '""') + '"'
        number = parse_number(value, self.unit)
        if self.minimum is not None and number < self.minimum:
            raise ValueError(tr("%s: Minimum %s.") % (tr(self.label), ("%g %s" % (self.minimum, self.unit)).strip()))
        if self.maximum is not None and number > self.maximum:
            raise ValueError(tr("%s: Maximum %s.") % (tr(self.label), ("%g %s" % (self.maximum, self.unit)).strip()))
        if self.integer and not number.is_integer():
            raise ValueError(tr("%s: Eine ganze Zahl eingeben.") % tr(self.label))
        return f"{number:.12g}"

    def decode(self, response):
        value = response.strip()
        if self.choices:
            for label, token in self.choices.items():
                # SCPI returns the mandatory uppercase mnemonic (e.g. CHAN1).
                short = ''.join(c for c in token if not c.islower())
                if value.upper() in (token.upper(), short.upper()):
                    return label
                try:
                    if float(value) == float(token):
                        return label
                except ValueError:
                    pass
            return value  # Preserve unsupported firmware values without coercion.
        if self.text:
            return value.strip('"').replace('""', '"')
        try:
            return f"{float(value):.9g}"
        except ValueError:
            return value


def parse_number(text, unit=""):
    """Accept finite numbers, decimal comma and SI prefixes with optional units."""
    value = text.strip().replace(",", ".").replace("µ", "u").replace("μ", "u")
    match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([pnumkMG]?)\s*([A-Za-z%]*)", value)
    if not match:
        raise ValueError(tr("Ungültiger Zahlenwert: %r. Beispiel: 500m, 20 us oder 1e-3.") % text)
    suffix = match.group(3)
    if suffix and suffix.lower() != unit.lower():
        raise ValueError(tr("Erwartete Einheit: %s; erhalten: %s.") % (unit or tr("keine"), suffix))
    factor = {"": 1, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6, "G": 1e9}[match.group(2)]
    number = float(match.group(1)) * factor
    if not math.isfinite(number):
        raise ValueError(tr("Der Zahlenwert muss endlich sein."))
    return number


def choices(*tokens):
    return {token: token for token in tokens}


def dsox_sections(channels=4, wavegens=2):
    CHANNELS = tuple(f"CHANnel{n}" for n in range(1, channels + 1))
    generators = ("WGEN1", "WGEN2") if wavegens == 2 else ("WGEN",)
    result = {  # ordered (Python 3.6 keeps the insertion order)
        "Horizontal": [
            Setting("Modus", ":TIMebase:MODE", choices("MAIN", "WINDow", "XY", "ROLL")),
            Setting("Zeit / Division", ":TIMebase:SCALe", unit="s", minimum=1e-12),
            Setting("Zeitversatz", ":TIMebase:POSition", unit="s"),
            Setting("Referenz", ":TIMebase:REFerence", {"Links": "LEFT", "Mitte": "CENTer", "Rechts": "RIGHt"}),
            Setting("Feineinstellung", ":TIMebase:VERNier", ON_OFF),
            Setting("Zoom: Zeit / Div", ":TIMebase:WINDow:SCALe", unit="s", minimum=1e-12),
            Setting("Zoom: Versatz", ":TIMebase:WINDow:POSition", unit="s"),
        ],
        "Trigger": [
            Setting("Trigger-Typ", ":TRIGger:MODE", choices("EDGE", "GLITch", "PATTern", "TV", "DELay", "EBURst", "OR", "RUNT", "SHOLd", "TRANsition", "SBUS1", "SBUS2")),
            Setting("Sweep", ":TRIGger:SWEep", {"Auto": "AUTO", "Normal": "NORMal"}),
            Setting("Holdoff", ":TRIGger:HOLDoff", unit="s", minimum=0),
            Setting("Rauschunterdrückung", ":TRIGger:NREJect", ON_OFF),
            Setting("HF-Unterdrückung", ":TRIGger:HFReject", ON_OFF),
        ],
        "Flankentrigger": [
            Setting("Quelle", ":TRIGger:EDGE:SOURce", choices(*CHANNELS, "EXTernal", "LINE", *generators, "WMOD")),
            Setting("Flanke", ":TRIGger:EDGE:SLOPe", {"Steigend": "POSitive", "Fallend": "NEGative", "Beide": "EITHer", "Alternierend": "ALTernate"}),
            Setting("Pegel", ":TRIGger:EDGE:LEVel", unit="V"),
            Setting("Kopplung", ":TRIGger:EDGE:COUPling", choices("AC", "DC", "LFReject")),
        ],
        "Pulsbreitentrigger": [
            Setting("Quelle", ":TRIGger:GLITch:SOURce", choices(*CHANNELS)),
            Setting("Polarität", ":TRIGger:GLITch:POLarity", {"Positiv": "POSitive", "Negativ": "NEGative"}),
            Setting("Bedingung", ":TRIGger:GLITch:QUALifier", {"Größer als": "GREaterthan", "Kleiner als": "LESSthan", "Im Bereich": "RANGe"}),
            Setting("Größer als", ":TRIGger:GLITch:GREaterthan", unit="s", minimum=15e-9, maximum=10),
            Setting("Kleiner als", ":TRIGger:GLITch:LESSthan", unit="s", minimum=15e-9, maximum=10),
            Setting("Pegel", ":TRIGger:GLITch:LEVel", unit="V"),
        ],
        "Erfassung": [
            Setting("Erfassungstyp", ":ACQuire:TYPE", {"Normal": "NORMal", "Mittelwert": "AVERage", "Peak Detect": "PEAK", "High Resolution": "HRESolution"}),
            Setting("Mittelungen", ":ACQuire:COUNt", minimum=2, maximum=65536, integer=True),
            Setting("Modus", ":ACQuire:MODE", choices("RTIMe", "ETIMe", "SEGMented")),
            Setting("Segmente (Option)", ":ACQuire:SEGMented:COUNt", minimum=2, integer=True),
        ],
        "Anzeige": [
            Setting("Signalintensität", ":DISPlay:INTensity:WAVeform", unit="%", minimum=0, maximum=100, integer=True),
            Setting("Nachleuchten", ":DISPlay:PERSistence", {"Aus": "MINimum", "100 ms": "0.1", "1 s": "1", "5 s": "5", "10 s": "10", "Unendlich": "INFinite"}),
            Setting("Kanalbeschriftungen", ":DISPlay:LABel", ON_OFF),
        ],
        "Cursor": [
            Setting("Modus", ":MARKer:MODE", choices("OFF", "MANual", "WAVeform", "MEASurement")),
            Setting("Quelle X1 / Y1", ":MARKer:X1Y1source", choices(*CHANNELS)),
            Setting("Quelle X2 / Y2", ":MARKer:X2Y2source", choices(*CHANNELS)),
            Setting("X1", ":MARKer:X1Position", unit="s"),
            Setting("X2", ":MARKer:X2Position", unit="s"),
            Setting("Y1", ":MARKer:Y1Position", unit="V"),
            Setting("Y2", ":MARKer:Y2Position", unit="V"),
        ],
        "Voltmeter (Option)": [
            Setting("Aktiviert", ":DVM:ENABle", ON_OFF),
            Setting("Quelle", ":DVM:SOURce", choices(*CHANNELS)),
            Setting("Modus", ":DVM:MODE", choices("ACRMs", "DC", "DCRMs")),
            Setting("Auto Range", ":DVM:ARANge", ON_OFF),
        ],
    }
    for n in range(1, channels + 1):
        prefix = f":CHANnel{n}"
        result[f"Kanal {n}"] = [
            Setting("Kanal anzeigen", prefix + ":DISPlay", ON_OFF),
            Setting("Tastkopf-Faktor", prefix + ":PROBe", minimum=.001, maximum=10000),
            Setting("Eingangsimpedanz", prefix + ":IMPedance", {"1 MΩ": "ONEMeg", "50 Ω": "FIFTy"}),
            Setting("Kopplung", prefix + ":COUPling", choices("DC", "AC")),
            Setting("Spannung / Division", prefix + ":SCALe", unit="V", minimum=1e-12),
            Setting("Offset", prefix + ":OFFSet", unit="V"),
            Setting("Bandbreitenlimit", prefix + ":BWLimit", ON_OFF),
            Setting("Invertieren", prefix + ":INVert", ON_OFF),
            Setting("Feineinstellung", prefix + ":VERNier", ON_OFF),
            Setting("Beschriftung", prefix + ":LABel", text=True),
        ]
    for n in (1, 2):
        prefix = f":FUNCtion{n}"
        result[f"Math {n}"] = [
            Setting("Operation", prefix + ":OPERation", choices("ADD", "SUBTract", "MULTiply", "DIVide", "DIFF", "INTegrate", "FFT", "SQRT", "ABSolute", "SQUare", "LN", "LOG", "EXP", "TEN", "LOWPass", "HIGHpass", "AVERage", "SMOoth", "ENVelope", "LINear", "MAXHold", "MINHold")),
            Setting("Quelle 1", prefix + ":SOURce1", choices(*CHANNELS)),
            Setting("Quelle 2", prefix + ":SOURce2", choices(*CHANNELS)),
            Setting("Anzeigen", prefix + ":DISPlay", ON_OFF),
            Setting("Skalierung / Div", prefix + ":SCALe", minimum=1e-12),
            Setting("Offset", prefix + ":OFFSet"),
            Setting("FFT: Mitte", prefix + ":FFT:CENTer", unit="Hz"),
            Setting("FFT: Spannweite", prefix + ":FFT:SPAN", unit="Hz", minimum=1e-12),
        ]
        if n > wavegens:
            continue
        prefix = f":WGEN{n}" if wavegens == 2 else ":WGEN"
        result[f"WaveGen {n} (Option)" if wavegens == 2 else "WaveGen (Option)"] = [
            Setting("Signalform", prefix + ":FUNCtion", choices("SINusoid", "SQUare", "RAMP", "PULSe", "DC", "NOISe", "SINC", "EXPRise", "EXPFall", "CARDiac", "GAUSsian", "ARBitrary")),
            Setting("Last", prefix + ":OUTPut:LOAD", {"Hochohmig": "ONEMeg", "50 Ω": "FIFTy"}),
            Setting("Frequenz", prefix + ":FREQuency", unit="Hz", minimum=.1, maximum=20e6),
            Setting("Amplitude (Vpp)", prefix + ":VOLTage", unit="V", minimum=.01, maximum=10),
            Setting("Offset", prefix + ":VOLTage:OFFSet", unit="V", minimum=-10, maximum=10),
            Setting("Ausgang", prefix + ":OUTPut", ON_OFF),
        ]
    return result


def rtb_sections(channels=4, fifty_ohm=False):
    sources = {f"Kanal {n}": f"CH{n}" for n in range(1, channels + 1)}
    sources.update({"Extern": "EXTernanalog", "Netz": "LINE"})
    coupling = {"DC": "DCLimit", "AC": "ACLimit", "Masse": "GND"}
    if fifty_ohm:
        coupling["DC 50 Ω"] = "DC"
    result = {
        "Horizontal": [
            Setting("Zeit / Division", "TIMebase:SCALe", unit="s", minimum=1e-9, maximum=50),
            Setting("Zeitversatz", "TIMebase:POSition", unit="s"),
            Setting("Referenz", "TIMebase:REFerence", {"Links": "8.33", "Mitte": "50", "Rechts": "91.67"}),
        ],
        "Trigger": [
            Setting("Trigger-Typ", "TRIGger:A:TYPE", choices("EDGE", "WIDTh", "TV", "BUS", "LOGic", "LINE")),
            Setting("Sweep", "TRIGger:A:MODE", {"Auto": "AUTO", "Normal": "NORMal"}),
            Setting("Holdoff-Modus", "TRIGger:A:HOLDoff:MODE", {"Aus": "OFF", "Zeit": "TIME"}),
            Setting("Holdoff", "TRIGger:A:HOLDoff:TIME", unit="s", minimum=0),
        ],
        "Flankentrigger": [
            Setting("Quelle", "TRIGger:A:SOURce", sources),
            Setting("Flanke", "TRIGger:A:EDGE:SLOPe", {"Steigend": "POSitive", "Fallend": "NEGative", "Beide": "EITHer"}),
            *(Setting(f"Pegel Kanal {n}", f"TRIGger:A:LEVel{n}:VALue", unit="V") for n in range(1, channels + 1)),
            Setting("Pegel Extern", "TRIGger:A:LEVel5:VALue", unit="V"),
            Setting("Kopplung", "TRIGger:A:EDGE:COUPling", choices("DC", "AC", "LFReject")),
            Setting("HF-Filter", "TRIGger:A:EDGE:FILTer:HFReject", ON_OFF),
            Setting("Rauschunterdrückung", "TRIGger:A:EDGE:FILTer:NREJect", ON_OFF),
        ],
    }
    for n in range(1, channels + 1):
        prefix = f"CHANnel{n}"
        result[f"Kanal {n}"] = [
            Setting("Kanal anzeigen", prefix + ":STATe", ON_OFF),
            Setting("Tastkopf-Faktor", f"PROBe{n}:SETup:ATTenuation:MANual", minimum=.0001, maximum=10e6),
            Setting("Kopplung", prefix + ":COUPling", coupling),
            Setting("Spannung / Division", prefix + ":SCALe", unit="V", minimum=1e-12),
            Setting("Offset", prefix + ":OFFSet", unit="V"),
            Setting("Position (Div)", prefix + ":POSition", minimum=-5, maximum=5),
            Setting("Bandbreite", prefix + ":BANDwidth", {"Voll": "FULL", "20 MHz": "B20"}),
            Setting("Polarität", prefix + ":POLarity", {"Normal": "NORMal", "Invertiert": "INVerted"}),
            Setting("Beschriftung", prefix + ":LABel", text=True, max_length=8),
            Setting("Beschriftung anzeigen", prefix + ":LABel:STATe", ON_OFF),
        ]
    return result


class Profile(object):
    """sections: {group: [Setting]} (ordered); actions: missing keys mean not offered for this model;
    channel_scale: command template with {n}; screen_prepare: commands sent before the screenshot query."""

    def __init__(self, model, sections, actions, channel_scale, screen_prepare, screen_query, setup_query,
                 error_query, capture_queries, measurements=False, configuration=False, channels=4, scpi=True):
        self.model, self.sections, self.actions, self.channel_scale = model, sections, actions, channel_scale
        self.channels, self.scpi = channels, scpi
        self.screen_prepare, self.screen_query, self.setup_query = screen_prepare, screen_query, setup_query
        self.error_query, self.capture_queries = error_query, capture_queries
        self.measurements, self.configuration = measurements, configuration

    @property
    def settings(self):
        return {field.command: field for group in self.sections.values() for field in group}


def capture_queries(general, channel, channels=4):
    queries = list(general)
    for n in range(1, channels + 1):
        queries.extend((f"Kanal {n}: {label}", command.format(n=n)) for label, command in channel)
    return tuple(queries)


def keysight_profile(model, channels, wavegens=2):
    """Keysight InfiniiVision 3000 T, 4000 X and 6000 X: same commands, channels from the model name."""
    return Profile(
        model=model,
        sections=dsox_sections(channels, wavegens),
        actions={
            "run": ":RUN", "stop": ":STOP", "single": ":SINGle", "autoscale": ":AUToscale",
            "force": ":TRIGger:FORCe", "find_level": ":TRIGger:LEVel:ASETup",
            "clear_persistence": ":DISPlay:CLEar",
        },
        channel_scale=":CHANnel{n}:SCALe",
        screen_prepare=(),
        screen_query=":DISPlay:DATA? PNG, COLor",
        setup_query=":SYSTem:SETup?",
        error_query=":SYSTem:ERRor?",
        capture_queries=capture_queries(
            [
                ("Zeitbasis-Modus", ":TIMebase:MODE?"),
                ("Zeitbasis [s/div]", ":TIMebase:SCALe?"),
                ("Zeitversatz [s]", ":TIMebase:POSition?"),
                ("Erfassungsmodus", ":ACQuire:TYPE?"),
                ("Trigger-Modus", ":TRIGger:MODE?"),
                ("Trigger-Sweep", ":TRIGger:SWEep?"),
            ],
            [
                ("Anzeige", ":CHANnel{n}:DISPlay?"), ("Skalierung [V/div]", ":CHANnel{n}:SCALe?"),
                ("Offset [V]", ":CHANnel{n}:OFFSet?"), ("Kopplung", ":CHANnel{n}:COUPling?"),
                ("Tastkopf-Faktor", ":CHANnel{n}:PROBe?"),
            ],
            channels,
        ),
        measurements=True,
        configuration=True,
        channels=channels,
    )


def keysight_profiles():
    """All supported Keysight models: DSOX and MSOX of the 4000 X, 3000 T and 6000 X series."""
    series = (
        (("4022A", 2), ("4024A", 4), ("4032A", 2), ("4034A", 4), ("4052A", 2), ("4054A", 4), ("4104A", 4),
         ("4154A", 4)),
        (("3012T", 2), ("3014T", 4), ("3022T", 2), ("3024T", 4), ("3032T", 2), ("3034T", 4), ("3052T", 2),
         ("3054T", 4), ("3102T", 2), ("3104T", 4)),
        (("6002A", 2), ("6004A", 4)),
    )
    return [keysight_profile(kind + number, channels, 1 if number.endswith("T") else 2)
            for models in series for number, channels in models for kind in ("DSOX", "MSOX")]


def rohde_profile(model, channels, fifty_ohm=False):
    """R&S RTB2000, RTM3000 and RTA4000: same commands, number of channels from the model name."""
    return Profile(
        model=model,
        sections=rtb_sections(channels, fifty_ohm),
        actions={
            "run": "RUN", "stop": "STOP", "single": "SINGle", "autoscale": "AUToscale",
            "force": "*TRG", "find_level": "TRIGger:A:FINDlevel",
            "clear_persistence": "DISPlay:PERSistence:CLEar",
        },
        channel_scale="CHANnel{n}:SCALe",
        screen_prepare=("HCOPy:FORMat PNG",),
        screen_query="HCOPy:DATA?",
        setup_query="SYSTem:SET?",
        error_query="SYSTem:ERRor?",
        capture_queries=capture_queries(
            [
                ("Zeitbasis [s/div]", "TIMebase:SCALe?"),
                ("Zeitversatz [s]", "TIMebase:POSition?"),
                ("Erfassungsmodus", "ACQuire:TYPE?"),
                ("Trigger-Typ", "TRIGger:A:TYPE?"),
                ("Trigger-Sweep", "TRIGger:A:MODE?"),
                ("Trigger-Quelle", "TRIGger:A:SOURce?"),
            ],
            [
                ("Anzeige", "CHANnel{n}:STATe?"), ("Skalierung [V/div]", "CHANnel{n}:SCALe?"),
                ("Offset [V]", "CHANnel{n}:OFFSet?"), ("Kopplung", "CHANnel{n}:COUPling?"),
                ("Tastkopf-Faktor", "PROBe{n}:SETup:ATTenuation:MANual?"),
            ],
            channels,
        ),
        channels=channels,
    )


RTB2002 = rohde_profile("RTB2002", 2)
RTB2004 = rohde_profile("RTB2004", 4)
RTM3002 = rohde_profile("RTM3002", 2, fifty_ohm=True)
RTM3004 = rohde_profile("RTM3004", 4, fifty_ohm=True)
RTA4004 = rohde_profile("RTA4004", 4, fifty_ohm=True)

# Hantek 6022BE: sample rates of the sigrok firmware fx2lafw-hantek-6022be (label, Hz, byte sent with request 0xe2).
HANTEK_RATES = (("48 MS/s", 48e6, 48), ("30 MS/s", 30e6, 30), ("24 MS/s", 24e6, 24), ("16 MS/s", 16e6, 16),
                ("12 MS/s", 12e6, 12), ("8 MS/s", 8e6, 8), ("4 MS/s", 4e6, 4), ("2 MS/s", 2e6, 2),
                ("1 MS/s", 1e6, 1), ("500 kS/s", 500e3, 50), ("200 kS/s", 200e3, 20), ("100 kS/s", 100e3, 10))


def sample_profile(model, rates=None, coupling=False, minimum_scale=100e-9):
    """Scope without SCPI that delivers samples (CAN_ScopeSamples.SampleScope: Hantek 6022BE, PicoScope 2000):
    two channels; trigger, time base, scale and offset are applied by CANtrix. rates: HANTEK_RATES-like tuple for a
    choice of the sample rate (otherwise always the highest that fits), coupling: AC/DC per channel."""
    horizontal = [Setting("Zeit / Division", "SMP:TIMebase:SCALe", unit="s", minimum=minimum_scale, maximum=.2)]
    if rates:
        rate_choices = {"Auto": "AUTO"}
        rate_choices.update((label, str(code)) for label, _, code in rates)
        horizontal.append(Setting("Abtastrate", "SMP:ACQuire:SRATe", rate_choices))
    sections = {
        "Horizontal": horizontal,
        "Trigger": [
            Setting("Sweep", "SMP:TRIGger:SWEep", {"Auto": "AUTO", "Normal": "NORMal"}),
        ],
        "Flankentrigger": [
            Setting("Quelle", "SMP:TRIGger:SOURce", {"Kanal 1": "CH1", "Kanal 2": "CH2"}),
            Setting("Flanke", "SMP:TRIGger:SLOPe", {"Steigend": "POSitive", "Fallend": "NEGative"}),
            Setting("Pegel", "SMP:TRIGger:LEVel", unit="V"),
        ],
    }
    for n in (1, 2):
        prefix = f"SMP:CHANnel{n}"
        sections[f"Kanal {n}"] = [
            Setting("Kanal anzeigen", prefix + ":DISPlay", ON_OFF),
            Setting("Tastkopf-Faktor", prefix + ":PROBe", minimum=.001, maximum=1000),
            Setting("Spannung / Division", prefix + ":SCALe", unit="V", minimum=1e-3, maximum=1000),
            Setting("Offset", prefix + ":OFFSet", unit="V"),
        ] + ([Setting("Kopplung", prefix + ":COUPling", choices("DC", "AC"))] if coupling else [])
    return Profile(
        model=model, sections=sections,
        actions={"run": "RUN", "stop": "STOP", "single": "SINGLE", "autoscale": "AUTOSCALE", "force": "FORCE",
                 "find_level": "FINDLEVEL"},
        channel_scale="SMP:CHANnel{n}:SCALe", screen_prepare=(), screen_query=None, setup_query=None,
        error_query=None, capture_queries=(), measurements=True, channels=2, scpi=False)


HANTEK6022BE = sample_profile("6022BE", rates=HANTEK_RATES)
# PicoScope 2000 with two channels (CAN_PicoScope.py): driver ps2000 or ps2000a of the PicoSDK.
PICO_DRIVERS = {"2204A": "ps2000", "2205A": "ps2000", "2206B": "ps2000a", "2207B": "ps2000a", "2208B": "ps2000a"}
PICO_PROFILES = [sample_profile(model, coupling=True, minimum_scale=10e-9) for model in PICO_DRIVERS]
PROFILES = {profile.model: profile for profile in keysight_profiles() + [RTB2002, RTB2004, RTM3002, RTM3004, RTA4004,
                                                                         HANTEK6022BE] + PICO_PROFILES}
DSOX4024A = PROFILES["DSOX4024A"]
# One model per series and number of channels for the demo mode.
DEMO_MODELS = ("DSOX4024A", "DSOX4022A", "MSOX3054T", "DSOX6004A", "RTB2002", "RTB2004", "RTM3002", "RTM3004",
               "RTA4004", "6022BE", "2204A", "2206B")
SUPPORTED = "Keysight InfiniiVision 3000 T, 4000 X, 6000 X; R&S RTB2000, RTM3000, RTA4000"
# Also recognised when the *IDN? answer adds something to the model name (e.g. "RTM3004-B1").
MODEL_PREFIX = re.compile(r"(RT[BMA]\d{4}|[DM]SOX\d{4}[AT])")


def profile_for(identity):
    """Select the profile from an *IDN? answer."""
    fields = identity.split(",")
    model = re.sub(r"[^A-Z0-9]", "", fields[1].upper()) if len(fields) >= 2 else ""
    match = MODEL_PREFIX.match(model)
    if match and match.group(1) in PROFILES:
        model = match.group(1)
    if model not in PROFILES or not PROFILES[model].scpi:
        raise ValueError(tr("Nicht unterstütztes Gerät (erwartet %s): %s") % (SUPPORTED, identity))
    return PROFILES[model]
