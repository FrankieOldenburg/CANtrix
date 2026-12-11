# CANtrix

Der CANtrix ist ein Werkzeug zum Analysieren von CAN- und CAN-FD-Botschaften. Er läuft unter Windows und macOS. Für den Start aus dem Quellcode wird Python 3 mit Tkinter benötigt. Für Live-Aufnahmen und TRACE32 kommen je nach Schnittstelle weitere Pakete hinzu. Alle Daten bleiben auf dem eigenen Rechner.

- **Database Editor:** zeigt CAN-Datenbasen (DBC, ARXML, HTML-Message-Catalogue) mit Nachrichten, Signalen, Bitlayout und Busstruktur.
- **Trace Viewer:** öffnet CAN-Traces (ASC, BLF, MF4, TRC, candump, BUSMASTER, SLCAN, CSV, PCAP; siehe „Unterstützte Trace-Formate“), dekodiert die Signale mit der Datenbasis und zeigt ihren Verlauf als Grafik mit Zoom und Cursor.
- **Panel Viewer:** zeigt Vector-Panels (`.xvp` aus dem CANalyzer/CANoe Panel Designer) mit Werten aus dem Trace: Zeigerinstrument, Zahlenfelder, Auswahlfelder, LEDs und Balken, verknüpft mit Signalen oder Umgebungsvariablen.
- **Logic Analyzer:** zeichnet digitale und analoge Signale mit einem sigrok-pico oder einem Saleae Logic (über Logic 2) auf oder die CAN-RX-Leitung mit einem USBtingo (mit CAN-Dekodierung) und öffnet Sigrok-Dateien (`.sr`) sowie Aufzeichnungen (`.sal`) und Exporte von Saleae Logic 2.
- **Plugins:** startet eigene Python-Skripte, auf Wunsch mit dem geladenen Trace.
- **Konfigurationen:** Datenbasis, Trace, Panel, Fensteranordnung und Plugins lassen sich als `.canconfig` speichern und wieder laden.


© 2026 Frank Hoheisel


## Erste Schritte

1. CANtrix starten (Kapitel „Start“). Solange nichts geladen ist, zeigt das Hauptfenster unter der Statusübersicht die **Ersten Schritte**.
2. Eine Datenbasis (DBC, ARXML oder HTML) und einen oder mehrere CAN-Traces hinzufügen oder mit "Demo-Konfiguration laden" die mitgelieferte Beispielkonfiguration öffnen.
3. Über die Symbole in der Kopfleiste oder das Menü "Ansicht" die Fenster öffnen: Database Editor (Nachrichten und Signale), Trace Viewer (Trace-Tabelle), Graph Viewer (Signalverläufe) und Panel Viewer (Vector-Panels).
4. Für eine Live-Aufzeichnung unter "Einstellungen > CAN-Interface…" die Schnittstelle wählen, mit dem Umschalter auf **Live** wechseln und **Start** drücken (Kapitel „Live-Aufzeichnung“).
5. "Datei > Konfiguration speichern" hält Dateien, Fenster und Ansichten für das nächste Mal fest.

Jeden Menübefehl findet Cmd/Ctrl+K („Befehl suchen“) über ein paar Buchstaben seines Namens.

Die Hilfe ist so gegliedert:

- **Installation:** Python-Pakete, Start, App bauen.
- **Hauptfenster und Konfiguration:** Menüs, Kopfleiste, Statusübersicht, Datenbasen, CAN-Traces, Konfigurationen, Darstellung und Sprache.
- **Database Editor:** Datenbasen ansehen und DBC-Dateien bearbeiten.
- **Traces analysieren:** Trace Viewer und Graph Viewer, Comment Rules, Panel Viewer.
- **Live-Aufzeichnung:** CAN-Interface und weitere Quellen (OBDLink, Vector I/O, Shelly The Pill, TRACE32).
- **Werkzeuge:** Generator, Logic Analyzer, BLE Monitor, Oszilloskop.
- **Plugins:** eigene Python-Skripte.
- **Unterstützte Datenbasis-Formate** und **Unterstützte Trace-Formate** zum Nachschlagen.

## Installation

Die Aufzeichnung im Trace Viewer (Datenquelle "Live") benötigt Python-CAN. Mit folgenden Befehl kann Python-CAN im Terminal Fenster installiert werden.

```bash
pip3 install --user python-can
```

Je nach CAN-Gerät (Auswahl unter "Einstellungen > CAN-Interface… > Schnittstelle") wird zusätzlich benötigt:

- **Vector-Geräte (VN, VX, VH, … – jedes Modell, das der Vector-Treiber unterstützt):** der Vector-Treiber (Vector XL Driver Library, vxlapi64.dll), nur unter Windows.
- **USBtingo:** das Plugin `python-can-usbtingo` und unter macOS die Bibliothek libusb (Windows bringt sie mit); ein eigener Treiber ist nicht nötig.
- **OBDLink MX+ / ELM327:** `pyserial` und ein serieller Port des Adapters.
- **sigrok-pico (Logic Analyzer):** `pyserial` und ein Raspberry Pi Pico mit der Firmware sigrok-pico, siehe Kapitel „Logic Analyzer“.
- **Saleae Logic (Logic Analyzer):** das Paket `logic2-automation` (`pip3 install --user logic2-automation`, braucht Python 3.7 oder neuer) und die Software Logic 2 von Saleae mit eingeschalteter Automation, siehe Kapitel „Logic Analyzer“. Zum Öffnen von Logic-2-Exporten und der digitalen Kanäle von `.sal`-Dateien ist nichts nötig; analoge Kanäle einer `.sal`-Datei liest CANtrix über das laufende Logic 2.
- **TRACE32 (Variablen im Trace Viewer):** das Paket `lauterbach-trace32-rcl` (`pip3 install --user lauterbach-trace32-rcl`), siehe Kapitel „TRACE32-Variablen“.
- **Oszilloskop:** die Pakete `pyvisa` und `pyvisa-py` (`pip3 install --user pyvisa pyvisa-py`), für USB zusätzlich eine VISA-Installation (z. B. Keysight IO Libraries oder NI-VISA); `Pillow` skaliert das Gerätebild stufenlos (optional). Für das Hantek 6022BE stattdessen `libusb1` (kommt mit `python-can-usbtingo`), libusb (macOS: `brew install libusb`) und die Firmware von sigrok, für ein PicoScope 2000 die Treiber von Pico Technology (PicoSDK oder PicoScope 7). Siehe Kapitel „Oszilloskop“.

```bash
pip3 install --user python-can-usbtingo
brew install libusb   # nur macOS
```

Ist `brew` nicht im PATH (Apple Silicon), funktioniert `/opt/homebrew/bin/brew install libusb`. Ohne libusb meldet "Verbindung testen" "cannot find a suitable libusb-1.0".

Die Installationsskripte installieren `python-can` sowie die optionalen Pakete `python-can-usbtingo`, `pyserial`, `lauterbach-trace32-rcl`, `bleak` (BLE Monitor), `pyvisa`, `pyvisa-py` und `Pillow` (Oszilloskop) sowie `logic2-automation` (Saleae Logic).

Alternativ per Doppelklick:

- Windows: Batch/01 - install_python-can_Windows.bat
- macOS: Batch/01 - install_python-can_MacOS.command (beim ersten Start ggf. Rechtsklick > Öffnen, falls macOS die Datei blockiert)

Die Verzeichnisstruktur für eigene Dateien (`Database`, `Nodes`, `Panel`, `Plugins`, `Traces`) legt ein Skript an; vorhandene Ordner bleiben unverändert:

- Windows: Batch/00 - create_folders_Windows.bat
- macOS: Batch/00 - create_folders_MacOS.command

### Start

```bash
python3 Sourcen/CANtrix.py
```

Oder per Doppelklick:

- Windows: Batch/02 - start_CANtrix_Windows.bat
- macOS: Batch/02 - start_CANtrix_MacOS.command (beim ersten Start ggf. Rechtsklick > Öffnen, falls macOS die Datei blockiert)

Optional kann eine Konfiguration übergeben werden, z. B. `"Batch\02 - start_CANtrix_Windows.bat" meine.canconfig`

### Arbeitsordner

Eigene Dateien (Datenbasen, Traces, Panels, CAPL-Programme, Plugins und Konfigurationen) liegen im Arbeitsordner mit den Unterordnern `Database`, `Traces`, `Panel`, `Nodes` und `Plugins`. Dort legt CANtrix auch erzeugte Dateien ab, z. B. die Datenbasen für Shelly, BLE oder TRACE32.

- **Aus den Quellen gestartet** ist der Arbeitsordner der Projektordner.
- **Als App bzw. EXE** ist es der Ordner `Dokumente/CANtrix`. Beim ersten Start legt CANtrix ihn an und kopiert die Beispiele hinein (Demo-Datenbasen, -Traces und -Panels, das Plugin „OBD Fehlerspeicher“ (`Plugins/OBD_DTC.py`) und `Demo_config.canconfig`). Vorhandene Dateien werden nie überschrieben, und gelöschte Beispiele kommen nicht von selbst wieder. Neue Beispiele einer späteren Version kommen dazu.
- Liegt neben der App bzw. EXE schon ein Ordner `Database` (z. B. nach dem Entpacken von `CANtrix.zip`), arbeitet CANtrix in diesem Ordner.

"Datei > Arbeitsordner im Finder zeigen" (Windows: "… im Explorer zeigen") zeigt den Ordner an, "Datei > Beispiele wiederherstellen" kopiert fehlende Beispiele erneut. Unter "Einstellungen > Arbeitsordner wählen…" lässt sich ein anderer Ordner wählen; er gilt ab dem nächsten Start und auch für den Start aus den Quellen.

### App und EXE bauen

Die Skripte unter `Batch/03` bauen die App oder EXE für das jeweilige Betriebssystem. Unter `Batch/05` entsteht zusätzlich `CANtrix.zip`. Der macOS-Lauf baut die App lokal und holt die Windows-EXE über GitHub Actions. Dafür muss `gh` angemeldet sein. GitHub baut den gepushten Stand des Branches. Die `05`-Skripte räumen ihre temporären Arbeitsdateien beim Beenden auf. Die Beispiele kommen in die App bzw. EXE (nur Dateien, die im Git stehen), siehe „Arbeitsordner“.

## Hauptfenster und Konfiguration

Das Hauptfenster lädt alle Dateien und hält sie für die übrigen Fenster bereit; eine Konfiguration speichert, was geladen und geöffnet ist.

### Hauptfenster

Datenbasen, CAN-Traces und Panel werden nur im Hauptfenster geöffnet, über das Menü "Datei" oder die Symbole in der Kopfleiste. Database Editor, Trace Viewer und Panel Viewer werden über das Menü "Ansicht" geöffnet und verwenden alle dieselben Datenbasen und denselben Trace.

Die Menüs:

- **Datei:** Konfiguration neu, laden, speichern, die zuletzt verwendeten Konfigurationen, "Konfiguration bearbeiten…" (Fenster "Konfiguration") sowie Datenbasen, CAN-Traces und Panel.
- **Ansicht:** Hauptfenster, Database Editor (Cmd/Ctrl+1), Trace Viewer (Cmd/Ctrl+2), Graph Viewer (Cmd/Ctrl+3), Panel Viewer (Cmd/Ctrl+4), dazu "Gedockte Ansicht" und "In die Menüleiste" bzw. "In den Infobereich (Systemtray)".
- **Werkzeuge:** Generator (Cmd/Ctrl+5), Logic Analyzer (Cmd/Ctrl+6), BLE Monitor (Cmd/Ctrl+7) und Oszilloskop (Cmd/Ctrl+8).
- **Messung:** Start und Stop (wie der Umschalter in der Kopfleiste), die Datenquelle Trace oder Live, "CAN-Kanal auswählen…" und das Untermenü "Trigger": je Logic Analyzer und Oszilloskop, ob sein Trigger scharf ist (mit Bedingung), aus ist oder das Fenster geschlossen ist; ein Klick öffnet das Fenster mit seinem Trigger-Dialog, "Alle Trigger ausschalten" schaltet beide ab.
- **Einstellungen:** zuerst die Quellen der Live-Aufzeichnung (CAN-Interface, Vector I/O, Shelly The Pill, TRACE32), danach die Darstellung (Dark Mode, Sprache, Panel Größe immer optimal, Trixie anzeigen).
- **Plugins** und **Info** ("Befehl suchen…", "Trixie fragen…", Hilfe, Update, Über CANtrix).

**Befehl suchen (Cmd/Ctrl+K):** In jedem Fenster öffnet Cmd/Ctrl+K ein Suchfenster mit allen Menübefehlen, auch den Fenstern, Werkzeugen, Plugins, Einstellungen und zuletzt verwendeten Konfigurationen. Beim Tippen bleiben nur die passenden Befehle stehen (z. B. „kanal“, „dark“, „logic“), daneben steht das Menü, in dem der Befehl liegt, und sein Tastenkürzel; eingeschaltete Einstellungen tragen ein Häkchen. Pfeiltasten wählen, Enter führt aus, Esc schließt. Zurzeit nicht ausführbare Befehle (z. B. Stop ohne Aufzeichnung) sind grau.

**Trixie fragen:** "Info > Trixie fragen…" oder ein Klick auf Trixies Sprechblase (mit "Einstellungen > Trixie anzeigen") öffnet ein Fenster für Fragen in eigenen Worten, z. B. „Wie lade ich eine Datenbasis?“ oder „Trace-Formate“. Trixie sucht in dieser Hilfe und in den Menübefehlen; die Treffer stehen mit Kapitel bzw. Menü in einer Liste, darunter ein Auszug mit den gefundenen Wörtern. Enter oder Doppelklick schlägt den Abschnitt in der Hilfe auf (die Wörter sind dort markiert) bzw. führt den Menübefehl aus. Den besten Treffer nennt Trixie in ihrer Sprechblase.

Die Symbole unter "CANtrix" in der Kopfleiste:

- Die ersten drei erstellen eine neue Konfiguration, laden eine Konfiguration und speichern sie (ohne geladene Konfiguration wird nach dem Dateinamen gefragt).
- Die nächsten drei öffnen das Fenster "Konfiguration" bei den Datenbasen bzw. den CAN-Traces und ein Panel.
- Die Symbole rechts davon öffnen Database Editor, Trace Viewer (Tabelle), Graph Viewer (Grafik) und Panel Viewer. Das Werkzeugkasten-Symbol klappt ein Menü mit den Werkzeugen Generator, Logic Analyzer, BLE Monitor und Oszilloskop auf.
- Danach folgt der Umschalter Start/Stop: im Ruhezustand bei Trace das grüne Dreieck (Trace abspielen), bei Live der rote Punkt (Aufzeichnung starten); während des Abspielens bzw. der Aufzeichnung hervorgehoben das Quadrat zum Beenden. Es folgt der Umschalter für die Datenquelle: Er zeigt die aktive Quelle, Trace (Seite) oder Live (Funkwellen, hervorgehoben), daneben steht "Trace" bzw. "Live"; ein Klick wechselt zur anderen. Ein nicht bedienbares Symbol bleibt grau.
- Das Auswahlfeld daneben wählt den CAN-Kanal, den Trace Viewer und Panel Viewer zeigen ("Alle Kanäle" oder ein Kanal des Traces; dasselbe wie "Messung > CAN-Kanal auswählen…").
- Rechts stehen Zeitschieber, Zeit, Tempo und der Haken "Cursor des Trace Viewers folgen". Sie gelten nur für den Zustand Trace und sind bei Live ausgeblendet.

![Hauptfenster mit Status & Zusammenfassung](Screenshots/de/main.png)

Die Statusübersicht lässt sich anklicken: Fährt die Maus über eine Zeile, wird sie hinterlegt und rechts steht, was ein Klick öffnet. Konfiguration → Fenster "Konfiguration", Plugins → Seite "Plugins", Datenbasis → "Datenbasen…", Trace → "CAN-Traces…", Panel → Seite "Panels", CAN-Kanal → "CAN-Kanal auswählen…", Verbindung → "CAN-Interface…", Shelly → "Shelly The Pill…", Aktive Quellen → Seite "Quellen", Trigger → Menü der Trigger.

Die Zeile **Aktive Quellen** nennt, was gerade Daten in die Live-Aufzeichnung liefert: CAN mit der Schnittstelle (z. B. "CAN (Vector)") und Vector I/O während der Aufzeichnung, Shelly, ein laufender BLE-Scan und TRACE32; sonst steht dort "Keine". Ist ein Trigger scharf, steht je Trigger eine Zeile **Trigger** mit Fenster und Bedingung darunter.

Solange weder eine Konfiguration noch Datenbasen, Traces oder Panels geladen sind, stehen unter der Übersicht die **Ersten Schritte**: "Datenbasis hinzufügen" und "Trace öffnen" öffnen das Fenster "Konfiguration" gleich mit der Dateiauswahl, "Demo-Konfiguration laden" lädt `Demo_config.canconfig` aus dem Programmordner (nur wenn sie vorhanden ist).

Ist ein Symbol-Button grau, nennt sein Tooltip in einer zweiten Zeile den Grund, z. B. "Kein Trace zum Abspielen geladen" beim Start-Symbol oder "Nur im Zustand Live" beim Papierkorb des Trace Viewers.

### Datenbasen

Eine Konfiguration kann mehrere Datenbasen enthalten. "Datei > Datenbasen…" (Cmd/Ctrl+D) oder das Symbol in der Kopfleiste öffnet die Registerkarte "Datenbasen" im Fenster "Konfiguration": oben die Liste mit Datei, CAN-Kanal, Inhalt (Anzahl der Nachrichten und Signale) und Pfad, unten das Formular.

- "Auswählen…" fügt eine oder mehrere Dateien als neue Datenbasen hinzu; sie bekommen den im Formular gewählten CAN-Kanal.
- Zum Ändern eine Zeile anklicken, Datei oder CAN-Kanal ändern und "Übernehmen" wählen; "Entfernen" nimmt sie aus der Liste, "Neu" leert das Formular.
- CAN-Kanal "Alle Kanäle": Die Datenbasis gilt für alle Frames. Mit einem Kanal gilt sie nur für die Frames dieses Kanals und hat dort Vorrang. So lassen sich z. B. zwei Busse mit gleichen IDs, aber verschiedenen Nachrichten auswerten.
- Jede Änderung gilt sofort für alle Fenster; gespeichert wird die Liste mit der Konfiguration. Unveränderte Dateien werden dabei nicht neu eingelesen.
- Im Hauptfenster steht jede Datenbasis mit ihrem Kanal und Inhalt; eine Datei, die nicht gelesen werden konnte, ist rot markiert. Der Database Editor gruppiert die Nachrichten nach Datenbasis.

### CAN-Traces

Eine Konfiguration kann mehrere CAN-Traces enthalten, die nach dem Laden als ein einziger Trace behandelt werden. "Datei > CAN-Traces…" (Cmd/Ctrl+O) oder das Symbol in der Kopfleiste öffnet die Registerkarte "CAN-Traces" im Fenster "Konfiguration", aufgebaut wie die Datenbasen: oben die Liste mit Datei, Inhalt (Frames, Startzeit, Beginn im Gesamt-Trace) und Pfad, unten das Formular mit Datei, "Auswählen…" (auch mehrere Dateien), Neu, Hinzufügen/Übernehmen, Entfernen.

- Traces mit Startzeit (z. B. die `date`-Zeile in ASC) werden über die absolute Zeit ausgerichtet: Der früheste beginnt bei 0 s, die anderen entsprechend später. So passen aufeinanderfolgende Aufzeichnungen ebenso wie gleichzeitige von verschiedenen Bussen zusammen, die Reihenfolge in der Liste spielt dann keine Rolle.
- Ein Trace ohne Startzeit (z. B. SLCAN) schließt an das Ende des vorherigen in der Liste an.
- Frames und Werte von Umgebungsvariablen aller Traces werden nach Zeit zusammengeführt; Trace Viewer, Panel Viewer und Status zeigen einen Trace. Im Hauptfenster steht jede Datei mit Frames, Startzeit und Beginn im Gesamt-Trace.
- Jede Änderung gilt sofort; gespeichert wird die Liste mit der Konfiguration. Unveränderte Dateien werden nicht neu eingelesen.
- Bei mehreren Traces oder einem gewählten Zeitbereich erzeugt der Plugin-Modus **Trace übergeben** eine temporäre ASC-Datei mit den entsprechenden Daten.

### Konfigurationen

Über das Menü "Datei" lassen sich Datenbasis, Trace, Panel, Plugins und Fenstereinstellungen als Konfiguration (`.canconfig`) speichern und wieder laden. Mit "Neue Konfiguration" beginnt man leer. Die letzten 5 Konfigurationen stehen im Menü "Datei" direkt zur Auswahl.

"Datei > Konfiguration bearbeiten…" öffnet das Fenster "Konfiguration" mit den Registerkarten:

- **Datenbasen** und **CAN-Traces** (siehe oben).
- **Panels:** alle Panels der Konfiguration, auch die ohne offenes Fenster (Spalte "Fenster": Offen/Geschlossen). "Hinzufügen…" lädt weitere Panels, "Fenster öffnen" (oder Doppelklick) zeigt ein Panel, "Entfernen" nimmt es aus der Konfiguration. Ein geschlossenes Panel-Fenster bleibt in der Konfiguration und wird beim Laden nicht geöffnet.
- **Plugins** (siehe Kapitel „Plugins“).
- **Quellen:** die Eingänge der Live-Aufzeichnung (CAN-Interface, Vector I/O, Shelly The Pill, TRACE32) mit ihrer aktuellen Einstellung; "Einstellen…" öffnet den jeweiligen Dialog. Das CAN-Interface gilt für alle Konfigurationen, die anderen gehören zur Konfiguration.

Alle Änderungen gelten sofort, in die Datei kommen sie erst mit "Konfiguration speichern" (auch als Button im Fenster). Solange es ungespeicherte Änderungen gibt, steht im Fenstertitel ein `*`; vor "Neue Konfiguration", dem Laden einer anderen Konfiguration und dem Beenden fragt CANtrix, ob sie gespeichert werden sollen. Fenstergrößen und -positionen zählen dabei nicht als Änderung.

### Darstellung und Sprache

- "Ansicht > In die Menüleiste" (macOS) bzw. "Ansicht > In den Infobereich (Systemtray)" (Windows) blendet alle Fenster aus und zeigt das CANtrix-Symbol in der Menüleiste bzw. im Infobereich. Sein Menü öffnet Hauptfenster, Database Editor, Trace Viewer, Graph Viewer, Panel Viewer, Generator, Logic Analyzer und die Plugins der Konfiguration. Darunter stehen Start, Stop, Trace und Live sowie das Untermenü "Einstellungen" (mit "CAN-Kanal auswählen…"). Jedes Fenster öffnet sich dabei einzeln, ohne das Hauptfenster. Eine gedockte Ansicht ist so lange aufgehoben und wird beim Verlassen wiederhergestellt; offene Fenster werden dabei neu geöffnet (eine vorhandene Live-Aufzeichnung geht nach Rückfrage verloren). Unter macOS verschwindet das Dock-Symbol, solange kein Fenster offen ist. Das Schließen des Hauptfensters blendet es dann nur aus; beendet wird über "Beenden". "Menüleiste verlassen" bzw. "Infobereich verlassen" holt die Fenster zurück. CANtrix startet immer normal.
- "Ansicht > Gedockte Ansicht" zeigt die Statusübersicht, Database Editor, Trace Viewer und Panel Viewer nicht als eigene Fenster, sondern als Fenster innerhalb des Hauptfensters. Sie lassen sich an der Titelleiste verschieben, an Rändern und Ecken in der Größe ändern, mit dem Quadrat maximieren (auch per Doppelklick auf die Titelleiste) und mit dem Kreuz schließen; ein Klick holt ein Fenster nach vorn. Die Statusübersicht kommt über "Ansicht > Hauptfenster" zurück. Position und Größe der Fenster einschließlich der Statusübersicht werden pro Konfiguration gespeichert. Beim Umschalten werden offene Fenster in der anderen Form neu geöffnet (eine laufende Aufzeichnung oder das Abspielen endet dabei). Hilfsfenster wie die Signalauswahl bleiben eigene Fenster.
- "Einstellungen > Dark Mode" wechselt alle Fenster zwischen hellem und dunklem Design. Standard ist der Dark Mode.
- "Einstellungen > Sprache" schaltet die Oberfläche zwischen Deutsch und Englisch um. Solange dort nichts gewählt wurde, richtet sich die Sprache nach dem Betriebssystem: Deutsch bei deutscher Systemsprache, sonst Englisch (auch wenn sich die Systemsprache nicht feststellen lässt).
- Beide Einstellungen bleiben für den nächsten Start gespeichert.

Unter "Info > Hilfe" erscheint diese Beschreibung im Programm.

## Database Editor

Der Database Editor zeigt die Nachrichten der Datenbasis mit ihren Signalen (Startbit, Länge, Faktor, Offset, Werte-Texte, Beschreibung …) und das Bitlayout jeder Nachricht. Nach den Nachrichten folgt der Eintrag "Environment variables" mit den Umgebungsvariablen einer DBC (Typ, Minimum, Maximum, Einheit, Startwert, Beschreibung, Werte-Texte, Zugriff und Knoten).

**Bearbeiten (nur DBC-Dateien):** Der Database Editor zeigt ARXML- und HTML-Datenbasen nur an (schreibgeschützt).

Bei genau zwei geladenen Datenbasen zeigt **Nur Unterschiede anzeigen** die abweichenden Nachrichten und Signale. Nachrichten werden anhand der CAN-ID verglichen, Signale anhand ihres Namens. **Grün** kennzeichnet hinzugefügte, **Rot** entfernte und **Blau** geänderte Einträge. Die Datei mit dem jüngeren Änderungszeitstempel gilt als neuer Stand. Bei gleichen oder fehlenden Zeitstempeln bleiben einseitig vorhandene Einträge ungefärbt. Die Farblegende erscheint beim Überfahren der Checkbox mit der Maus.

**Speichern als DBC…** exportiert die Datenbasis der ausgewählten Nachricht, des Signals oder der Umgebungsvariablen. Ohne Auswahl wird die erste geladene Datenbasis verwendet. Bei einer DBC wird der vollständige Text einschließlich ungespeicherter Änderungen kopiert. HTML und ARXML werden aus den eingelesenen Nachrichten, Signalen, Wertetabellen und verfügbaren Knotenangaben konvertiert.

Bei der Konvertierung gehen Informationen außerhalb des eingelesenen Modells verloren, etwa zusätzliche Knoten, herstellerspezifische Attribute und die Bus- oder PDU-Hierarchie. Namen werden bei Bedarf in eindeutige DBC-Bezeichner mit bis zu 32 Zeichen umgewandelt. Fehlende Angaben zu Signalen werden mit Little Endian, unsigned, Faktor 1, Offset 0 und Grenzen 0 ergänzt. Wertetabellen übernehmen ganzzahlige Werte. Ohne Angabe zum Frameformat wird CAN FD ab mehr als acht Datenbytes und Extended CAN bei IDs über 0x7FF abgeleitet. Doppelte CAN-IDs desselben Adressierungsformats oder ungültige Signalpositionen werden mit einer Fehlermeldung gemeldet.

**Speichern als ARXML…** exportiert die Nachrichten und Signale derselben Auswahl als AUTOSAR R22-11. Der Export erzeugt CAN-Cluster, physische Kanäle, Frames, I-PDUs und Signalzuordnungen. Er übernimmt Bitposition, Länge, Byte-Reihenfolge, Vorzeichen und verfügbare lineare Skalierung, Grenzen und Einheiten. Nachrichten ohne Busangabe landen im Cluster „CAN“.

Der ARXML-Export lässt Wertetabellen, Kommentare, Umgebungsvariablen, ECU-Zuordnungen und Multiplexierungsregeln weg. Die Bitpositionen der Signale bleiben erhalten. Bei fehlender Byte-Reihenfolge wird Little Endian verwendet. Wenn das Frameformat fehlt, wird CAN FD aus einer Nutzlast von mehr als acht Bytes und die Extended-Adressierung aus der ID abgeleitet. Doppelte IDs im selben Cluster und Adressierungsformat führen zu einem Fehler.

- Unter der Kopfleiste: "New" (legt eine neue, leere DBC-Datei an und fügt sie den Datenbasen hinzu), "Save" (schreibt alle geänderten Dateien), "Undo"/"Redo" (auch Cmd/Ctrl+Z und Cmd/Ctrl+Y).
- Links "New message" und "New variable". Über der Signaltabelle "Edit…", "New signal", "Duplicate" und "Delete" für die Auswahl (Nachricht, Signal oder Umgebungsvariable). Ein Doppelklick auf Baumeintrag oder Tabellenzeile öffnet "Edit…". Bei mehreren Datenbasen gilt der Befehl für die Datei der Auswahl, "New message" und "New variable" ohne Auswahl für die erste DBC-Datei.
- Im Bitlayout wählt ein Klick auf ein Bit das Signal. Das gewählte Signal lässt sich mit der Maus verschieben (Ziehen) oder in der Länge ändern (Umschalt+Ziehen); Intel- und Motorola-Signale werden dabei richtig behandelt. Die neue Lage wird erst beim Loslassen übernommen, und nur, wenn das Signal in die Nachricht passt.
- IDs über 0x7FF gelten als Extended-IDs und bekommen das Extended-Flag (Bit 31) wie in DBC-Dateien üblich.
- Geändert werden nur die betroffenen Zeilen der Datei. Alles andere (Attribute, Knotenliste, Signalgruppen, Kommentare, Reihenfolge) bleibt unverändert. Wird eine Nachrichten-ID oder ein Signalname geändert, werden Kommentare, Werte-Texte und Attribute, die darauf verweisen, mitgeändert. Neue Sender, Empfänger und Zugriffsknoten werden in `BU_` eingetragen. Nicht kopiert oder umbenannt werden Verweise in Signalgruppen (`SIG_GROUP_`) und relationalen Attributen (`BA_REL_`). Hat eine Datei gemischte Zeilenenden, schreibt der Editor einheitlich die vorherrschenden.
- Gespeichert wird erst mit "Save". Vor dem ersten Speichern einer Datei legt der Editor `<Datei>.bak` an. Danach liest der Analyzer die Datenbasen neu ein, sodass Trace Viewer, Panel Viewer und Status die Änderung sehen. Beim Schließen des Fensters, beim Laden einer anderen Konfiguration und beim Beenden fragt der Analyzer nach ungespeicherten Änderungen.

![Database Editor mit Signaltabelle und Bitlayout](Screenshots/de/database_viewer.png)

## Traces analysieren

Trace Viewer, Graph Viewer und Panel Viewer zeigen denselben Trace, ob aus Dateien geladen oder live aufgezeichnet; Comment Rules ergänzen die Trace-Tabelle um automatische Bemerkungen.

### Trace Viewer

Trace-Tabelle und Grafik sind zwei getrennte Fenster, die über "Ansicht > Trace Viewer" und "Ansicht > Graph Viewer" (oder die Symbole in der Kopfleiste) geöffnet werden. Beide arbeiten mit denselben Daten, derselben Signalauswahl und denselben Cursorn; man kann auch nur eines davon öffnen. Geschlossen wird jedes Fenster für sich.

Aufbau der Titelzeile des Trace-Bereichs: links die Zahl der Frames und das Auswahlfeld "Ansicht" mit dem Stift zum Umbenennen, rechts die Menü-Buttons "Zeilen ▾" (Umgebungsvariablen, CAN-Fehler, TRACE32) und "Spalten ▾" (Uhrzeit, Beschreibung, Bemerkungen) sowie der Umschalter "Fixed-Position". Darunter stehen "Filter" und das Textfeld, die Seitenwahl und rechts die Symbole für Comment Rules (Sprechblase), Speichern unter… (Diskette) und Aufzeichnung löschen (Papierkorb, nur Live). Im Graph Viewer stehen über der Grafik die Symbole Fit X, Fit Y, Fit all, Zoom X, Zoom Y (Lupe mit Achse), 2. Cursor und Fehlerwerte; eingeschaltete sind hervorgehoben. Jedes Symbol zeigt beim Darüberfahren einen Tooltip.

Die Trace-Tabelle zeigt neben den CAN-Frames auf Wunsch auch die Werte der Umgebungsvariablen aus dem Trace ("Zeilen ▾ > Umgebungsvariablen", anfangs aus) und CAN-Fehler ("Zeilen ▾ > CAN-Fehler", anfangs aus). Zuerst zu den Umgebungsvariablen: z. B. die digitalen und analogen Ein- und Ausgänge eines VN1600 (`ev IO_VN1600_1_DIN0 = 1`, `ev IO_VN1600_1_AIN = 12.44`). Sie stehen zeitlich zwischen den Frames, in der Spalte ID steht "EV", in der Spalte Daten der Wert, mit Einheit oder Werte-Text aus der Datenbasis (z. B. `12.44 V`, `Active (1)`). In der Übersicht hat jede Variable eine Zeile mit ihrem letzten Wert und der Anzahl der Werte. Der Filter findet sie über ihren Namen; die Auswahl des CAN-Kanals blendet sie nicht aus, da sie zu keinem Kanal gehören. Die Signalauswahl für die Grafik bietet sie unabhängig von dieser Einstellung an.

CAN-Fehler (Error Frames) stehen rot zeitlich zwischen den Frames: in der Spalte ID "ERR", in der Spalte Daten die Beschreibung (z. B. `Error Frame ECC: 10100010` oder bei SocketCAN `Error Frame: Bus off`). Sie gehören zu einem Kanal und folgen deshalb dem CAN-Kanal-Filter; in der Übersicht hat jeder Kanal eine Zeile mit der Anzahl. Gelesen werden sie aus Vector ASC (`ErrorFrame`), BLF, candump und PCAP/PCAPNG; beim Speichern kommen sie nur in ASC mit. Die Frame-Zahl zählt weder Umgebungsvariablen noch Fehler.

![Trace Viewer und Graph Viewer: Trace-Tabelle mit Umgebungsvariablen, aufgeklappter Nachricht und Bemerkungen aus Regeln, Grafik mit zwei Cursorn](Screenshots/de/trace_viewer.png)

Über "Signalauswahl" in der Titelzeile des Graph Viewers öffnet sich ein eigenes Fenster mit allen Signalen, nach Botschaften gruppiert (Name und ID, anfangs zugeklappt). Danach folgen die Gruppe "Digitale und analoge Signale" (Umgebungsvariablen der Ein- und Ausgänge, z. B. `IO_VN1600_1_DIN0`, `IO_VN1600_1_AIN`) und, falls vorhanden, die Gruppe "Umgebungsvariablen" mit allen übrigen. Ein Klick auf ein Signal nimmt es in die Grafik auf oder entfernt es; die Suche zeigt nur passende Signale und klappt ihre Gruppen auf. "Zurücksetzen" entfernt alle Signale aus der Grafik. Mit dem Auswahlfeld "Ansicht" in der Titelzeile der Grafik lassen sich bis zu 5 Grafik-Ansichten anlegen, es ist immer nur eine sichtbar. Jede hat eigene Signale, Zoom und Cursor, alles wird in der Konfiguration gespeichert. Ebenso hat der Trace-Bereich ein Auswahlfeld "Ansicht" mit bis zu 5 Trace-Ansichten (je eigene Darstellung, Filter, Seite, Zeilen, Spalten und aufgeklappte Nachrichten). Der Stift neben dem Auswahlfeld gibt der gezeigten Ansicht einen Namen, z. B. "Motor" oder "Fahrwerk"; das Auswahlfeld zeigt dann Nummer und Name. Ein leerer Name lässt nur die Nummer stehen. Die Namen werden mit der Konfiguration gespeichert. Umgebungsvariablen lassen sich auch in der Trace-Tabelle über die Spalte "Grafik" an- und abwählen. Ein einzelnes Signal lässt sich auch direkt in der Grafik entfernen: Rechtsklick in seine Spur, dann "„Name“ aus der Grafik entfernen".

![Signalauswahl nach Botschaften gruppiert](Screenshots/de/signal_selection.png)

In der Grafik setzt ein Klick den Cursor; seine Zeit steht unter der Grafik. Mit den Lupen-Symbolen "Zoom X" (Standard) und "Zoom Y" über der Grafik wird gewählt, welche Achse Mausrad und Ziehen zoomen: bei "Zoom X" die Zeitachse, bei "Zoom Y" die Werteachse der Kurve unter der Maus. Shift+Mausrad zoomt jeweils die andere Achse. "Fit X", "Fit Y" und "Fit all" stellen die Achsen wieder ein. Die Wahl wird mit der Konfiguration gespeichert.

Das Symbol "2. Cursor" (zwei Linien mit Fähnchen) schaltet einen zweiten Cursor (gelb) hinzu. An ihm steht neben dem Wert jedes Signals die Differenz zum ersten Cursor (z. B. `9422 rpm (Δ +5817 rpm)`), unter der Grafik die Zeiten beider Cursor und ihre Differenz Δt. Ist er aktiv, versetzt ein Klick den näher gelegenen Cursor; ein Rechtsklick (unter macOS auch Ctrl+Klick) öffnet ein Menü, dessen Eintrag "2. Cursor hier setzen" immer den zweiten Cursor setzt und ihn bei Bedarf einschaltet. Beide Cursor werden mit der Konfiguration gespeichert.

Das Symbol "Fehlerwerte" (Kurve über rotem Band) über der Grafik hinterlegt rot, wo ein Signal einen Fehlerwert hat: alle Bits gesetzt (`0xFF`, `0xFFFF`, allgemein der größte Rohwert) bei vorzeichenlosen Signalen ab 8 Bit. Der Bereich reicht von dieser Botschaft bis zur nächsten mit einem gültigen Wert. Die Einstellung wird mit der Konfiguration gespeichert.

"Grafik in die Zwischenablage kopieren" im selben Menü legt die Zeichenfläche als Bild in die Zwischenablage (macOS und Windows), so wie sie angezeigt wird (Zoom, Cursor, hell oder dunkel). Müsste man zu weiteren Signalen rollen, werden die Spuren für das Bild so gestaucht, dass alle darauf sind. Die Zeile mit den Cursorzeiten unter der Grafik gehört nicht dazu.

Mit "Spalten ▾ > Uhrzeit" zeigt die Tabelle ganz links zusätzlich Datum und Uhrzeit jedes Frames (`dd.mm.jjjj hh:mm:ss.xxx`), daneben weiterhin die Zeit in Sekunden. Standardmäßig ist das aus; die Einstellung wird mit der Konfiguration gespeichert. Die absolute Zeit ergibt sich aus dem Messbeginn im Trace (bei ASC die Zeile `date`, z. B. `date Tue Aug 11 01:32:42.560 pm 2026`) plus der Zeit des Frames; auch negative Zeitstempel werden berücksichtigt. Enthält der Trace keinen Messbeginn (z. B. SLCAN), steht dort "—".

Mit "Spalten ▾ > Beschreibung" zeigt die Tabelle ganz rechts eine zusätzliche Spalte "Beschreibung" mit den Kommentaren aus der Datenbasis: bei Nachrichten die Beschreibung der Nachricht, bei Signalen die des Signals, bei Umgebungsvariablen die der Variablen. Die Spalte ist standardmäßig aus; die Einstellung wird mit der Konfiguration gespeichert (je Trace-Ansicht).

Eigene Bemerkungen zu CAN-Frames und Werten von Umgebungsvariablen stehen in der Spalte "Bemerkung" direkt nach "Daten". Ein Doppelklick in diese Spalte (oder Rechtsklick > "Bemerkung bearbeiten…") öffnet ein Eingabefeld; Enter übernimmt, Escape verwirft, ein leerer Text oder "Bemerkung löschen" entfernt die Bemerkung. Das Textfeld über der Tabelle findet auch Bemerkungen. Mit "Spalten ▾ > Bemerkungen" lässt sich die Spalte ausblenden (standardmäßig an, gespeichert je Trace-Ansicht). Gespeichert werden die Bemerkungen mit "Speichern unter…" (Disketten-Symbol) in einer eigenen Datei neben dem Trace: `<Name des Traces>_remarks.json` (z. B. `fahrt.asc` → `fahrt_remarks.json`; bei einem gewählten Bereich nur dessen Bemerkungen). Beim Laden eines Traces wird diese Datei mitgelesen und jede Bemerkung über Zeitstempel, ID und Kanal bzw. Name der Umgebungsvariablen wieder der richtigen Zeile zugeordnet, auch wenn der Trace in einem anderen Format gespeichert wurde. Bei einem geladenen Trace wird jede Änderung sofort in dessen Bemerkungsdatei geschrieben (bei mehreren Traces in die Datei des Traces, aus dem die Zeile stammt); Bemerkungen zu einer Live-Aufzeichnung werden erst mit "Speichern unter…" gespeichert. Bemerkungen, die automatisch aus Regeln entstehen, beschreibt das Kapitel „Comment Rules“.

Mit dem Auswahlfeld in der Kopfleiste des Hauptfensters oder unter "Messung > CAN-Kanal auswählen…" wird der CAN-Kanal gewählt, den der Trace Viewer anzeigt (oder "Alle Kanäle"). Die Auswahl wird in der Konfiguration gespeichert. Enthält ein geladener Trace nur einen Kanal, wird dieser automatisch gewählt.

### Comment Rules

Mit Regeln entstehen Bemerkungen automatisch, z. B. "Sportmodus" bei jedem Frame, in dem das Signal `DriveMode` den Wert `Sport` hat. Das Symbol "Comment Rules" (Sprechblase) in der Werkzeugleiste des Trace-Bereichs öffnet dafür das Fenster "CAN Trace Viewer – Comment Rules"; ein erneuter Klick holt es nach vorn.

![Comment Rules: Auswahl, Formular und Übersicht der Regeln](Screenshots/de/comment_rules.png)

Aufbau des Fensters:

- Links "Nachricht, Signal oder Umgebungsvariable": alle Nachrichten der Datenbasis mit ihren Signalen, Nachrichten des Traces ohne Datenbasis (unter ihrer ID) und die Umgebungsvariablen, mit Suchfeld. Ein Klick wählt das Ziel der Regel.
- Rechts "Regel": Ziel, Bedingung, Wert, "Zusätzlich" (weitere Bedingungen, siehe unten) und Text. "Hinzufügen" legt eine neue Regel an, "Übernehmen" ändert die gewählte, "Entfernen" löscht sie, "Neu" leert das Formular.
- Unten "Regeln": die Übersicht mit Art, Ziel, Bedingung und Text; in ihrer Titelzeile "Aus CAPL (*.can)…", "Laden…" und "Speichern unter…". Ein Klick auf eine Zeile zeigt die Regel im Formular, ein Klick auf das Häkchen in der Spalte "Aktiv" schaltet sie aus und ein (ausgeschaltete sind grau, Regeln mit unbrauchbarem Wert rot).

Arten von Regeln:

- Nachricht: bei jedem Empfang der Nachricht wird der Text ausgegeben.
- Signal: der Text erscheint, wenn der Wert des Signals die Bedingung erfüllt: "jeder Wert", `==`, `!=`, `<`, `<=`, `>` oder `>=`. Der Wert ist eine Zahl (verglichen mit dem physikalischen Wert; Dezimalkomma und `0x..` erlaubt) oder ein Text der Wertetabelle (verglichen mit dem Rohwert, das Auswahlfeld bietet die Texte an).
- Umgebungsvariable: wie beim Signal; Werte, die keine Zahl sind, nur mit `==` und `!=`.

Das Feld "Zusätzlich" (nur Nachrichten und Signale) nimmt weitere Bedingungen an den Frame, mit `&&` verknüpft; alle müssen erfüllt sein:

- `byte(0) == 0xCC`: Datenbyte (ab 0) mit `==`, `!=`, `<`, `<=`, `>`, `>=`
- `byte(1) & 0x01`: mindestens eines der Bits der Maske gesetzt; `(byte(2) & 0x0F) == 3`: maskierter Wert
- `PackCurrent < -100`: Signal der Nachricht, physikalischer Wert; `DriveMode.raw == 4`: Rohwert

Beispiel: Nachricht `BatteryStatus`, zusätzlich `PackCurrent < -100 && StateOfCharge > 50`.

Platzhalter im Text (mit printf-Angaben wie `%04X` oder `%.2f`):

- `%d` Wert ganzzahlig (gerundet), `%f`/`%e`/`%g` physikalischer Wert
- `%x`/`%X`/`%o` Rohwert hexadezimal bzw. oktal (negative Werte im Zweierkomplement), `%r` Rohwert dezimal
- `%s` Text der Wertetabelle bzw. Wert, `%v` Wert mit Einheit bzw. Werte-Text, `%u` Einheit
- `%n` Name von Signal, Variable oder Nachricht, `%m` Nachricht, `%i` ID (z. B. `0x100`), `%t` Zeit in Sekunden, `%b` Datenbytes
- `%%` Prozentzeichen
- Werte des Frames mit Namen in geschweiften Klammern, die printf-Angabe davor: `%.1f{PackCurrent}` (Signal der Nachricht, physikalisch), `%X{DriveMode.raw}` (Rohwert), `%02X{byte(2)}` (Datenbyte), `%g{t}` (Zeit in s), `%.0f{t*1000}` (Zeit in ms), `%{id}`, `%{dlc}`, bei Umgebungsvariablen `%.2f{value}`. Ohne Buchstaben (`%{DriveMode}`) erscheint der Text der Wertetabelle bzw. der Wert; Unbekanntes ergibt `?`.

Beispiele mit dem Demo-Trace: `Sportmodus %s (Rohwert %r)` → `Sportmodus Sport (Rohwert 4)`; `Drehzahl hoch: %d rpm` mit `MotorRPM > 8000` → `Drehzahl hoch: 9422 rpm`; `Bedienung %i: %b` für die Nachricht `DashboardControl` → `Bedienung 0x300: 00 00 00 00`; `Rekuperation %.1f{PackCurrent} A bei %.0f{StateOfCharge} %%` für `BatteryStatus` mit der Zusatzbedingung oben → `Rekuperation -100.2 A bei 82 %`.

Regeln aus einem CAPL-Programm: "Aus CAPL (*.can)…" liest ein CAPL-Programm (z. B. aus dem Ordner `Nodes`) und schlägt aus seinen Textausgaben (`writeLineEx`, `writeEx`, auf Wunsch auch `write`) Regeln vor. Das Fenster "Regeln aus CAPL" listet je Ausgabe Ereignis, Bedingung, Text, Hinweis und Zeile in der Datei; ein Klick auf das Kästchen wählt sie an oder ab, "Übernehmen" fügt die gewählten zu den Regeln hinzu (vorhandene gleiche Regeln werden nicht verdoppelt).

![Regeln aus CAPL: Vorschau mit Bedingungen und Hinweisen](Screenshots/de/capl_import.png)

Was übertragen wird:

- Ereignis: `on message <Nachricht>` wird eine Nachrichtenregel (Präfixe wie `CAN::` oder `CAN1.` entfallen, `on message 0x51E` gilt der ID), `on envVar <Variable>` eine Regel der Umgebungsvariablen. Ausgaben in anderen Ereignissen (`on timer`, `on start`, `on key`, Funktionen) haben keinen Bezug zum Trace und werden nur gezählt.
- Bedingungen der umgebenden `if`/`else`/`switch`, soweit sie nur vom Frame abhängen: `this.byte(n) == v`, `this.byte(n) & m`, `this.Signal == v` (Rohwert wie in CAPL, deshalb `Signal.raw`), `this.Signal.phys < v`, `getValue(this) == v` – auch über lokale Variablen (`rpm = this.MotorRPM.phys; if (rpm > 8000)`). `&&` wird übernommen, `||` ergibt mehrere Regeln, ein `else` die Umkehrung einer einzelnen Bedingung, `case 4:` den Vergleich mit 4.
- Text: der Formatstring, die Argumente als Platzhalter: `timeNow()/100000.0` → `%g{t}`, `this.PackCurrent.phys` → `%.1f{PackCurrent}`, `this.byte(2)` → `%x{byte(2)}`, `getValue(this)` → `%d{value}`.

Was nicht geht und als Hinweis erscheint: Bedingungen auf CAPL-Variablen (Zähler, Zustände, Timer, z. B. „nur bei Wechsel des Fahrmodus“) – die Regel gilt dann ohne diese Bedingung und ist nicht vorausgewählt; Werte aus CAPL-Variablen im Text stehen als `‹Ausdruck›` da. Ausgabeschalter der Form `Variable & KONSTANTE` (z. B. `if (write_selected & W_CPD)`) entfallen ohne Hinweis. Vorausgewählt sind die Regeln, deren Bedingungen vollständig übertragen wurden ("Ohne Hinweis zur Bedingung" stellt das wieder her, "Alle"/"Keine" wählen alles bzw. nichts).

Die Texte der Regeln stehen in der Spalte "Bemerkung" der Trace-Tabelle, hinter einer eigenen Bemerkung (getrennt durch `|`); treffen mehrere Regeln zu, stehen alle da. Das Textfeld über der Tabelle findet sie. Sie werden beim Anzeigen berechnet und nicht in die Bemerkungsdatei geschrieben; Bearbeiten in der Spalte ändert nur die eigene Bemerkung. Die Regeln gelten auch für die Live-Aufzeichnung. Ein Rechtsklick auf eine Zeile der Trace-Tabelle (Nachricht, Signal oder Umgebungsvariable) bietet "Regel für Bemerkung anlegen…" an und öffnet das Fenster mit diesem Ziel. Hat die Zeile eine eigene Bemerkung, übernimmt "Mit Bemerkung als neue Regel übernehmen…" zusätzlich deren Text in das Formular; es fehlt nur noch die Bedingung (bei Signalen und Umgebungsvariablen Bedingung und Wert, bei Nachrichten das Feld "Zusätzlich"), dann "Hinzufügen".

Gespeichert werden die Regeln bei jeder Änderung neben dem Trace in `<Name des Traces>_rules.json` (z. B. `fahrt.asc` → `fahrt_rules.json`; bei mehreren Traces neben jedem; ohne Regeln wird die Datei entfernt). Beim Laden eines Traces wird sie mitgelesen; hat ein Trace keine solche Datei, bleiben die bisherigen Regeln aktiv. "Laden…" und "Speichern unter…" im Fenster nehmen beliebige Regeldateien, z. B. um dieselben Regeln für andere Traces zu nutzen. "Speichern unter…" des Traces schreibt die Regeln neben den neuen Trace. Ohne geladenen Trace (nur Live-Aufzeichnung) werden die Regeln nur mit "Speichern unter…" im Fenster gespeichert.

### Panel Viewer

Mit "Datei > Panel öffnen…" wird ein Vector-Panel (`.xvp`) geladen und im Panel Viewer angezeigt. Seine Elemente zeigen die Werte der verknüpften Signale und Umgebungsvariablen (z. B. `ev IO_VN1600_1_AIN = 12.44` im Trace) zu einem Zeitpunkt. Der Zeitpunkt wird so gewählt (Abspielen, Zeitschieber und Cursor-Folgen funktionieren auch ohne geladenes Panel; dann bleibt der Panel Viewer geschlossen und das Hauptfenster hält die Zeit, der Trace Viewer folgt ihr):

Panel-Buttons eines Panels (z. B. "config") öffnen beim Anklicken die dort hinterlegten Panels, jedes in einem eigenen Panel-Viewer-Fenster. Die Dateien werden im Ordner des Panels mit dem Button gesucht. Ein bereits geöffnetes Panel kommt nach vorn.

Es können mehrere Panels gleichzeitig geöffnet werden (Mehrfachauswahl im Dateidialog oder "Panel öffnen…" mehrmals): jedes bekommt ein eigenes Panel-Viewer-Fenster und wird in der Konfiguration gespeichert. Alle Panels zeigen dieselbe Zeit; Zeitschieber, Start/Stop und Cursor-Folgen gehören zum ersten (obersten) offenen Panel. Wird ein Panel-Fenster geschlossen, bleibt sein Panel in der Konfiguration; herausnehmen lässt es sich im Fenster "Konfiguration" (Registerkarte "Panels"). Auf der Kommandozeile kann `-p` mehrfach angegeben werden.

- mit dem Zeitschieber im Hauptfenster (daneben die Zeit),
- per "Start" und "Stop" im Hauptfenster (Zustand "Trace"; das Tempo (0,5× bis 1000× oder ∞ = unendlich, springt sofort ans Ende; Standard 100×) steht daneben im Hauptfenster, die Leertaste startet und hält ebenfalls an; das Abspielen beginnt immer am Anfang des Traces),
- oder, bei gesetztem Haken "Cursor des Trace Viewers folgen" (ebenfalls im Hauptfenster), am Cursor der Grafik im Trace Viewer.

Trace und Grafik im Trace Viewer folgen der Zeit: Beim Abspielen zeigt die Tabelle nur die Frames bis zur aktuellen Zeit (und blättert mit), die Grafik nur die Kurven bis dahin (die Zeitachse bleibt gleich). Nach "Stop" ist wieder alles zu sehen. Wird der Zeitschieber bewegt, wird nichts ausgeblendet: In der Grafik wandert nur der Cursor, die Tabelle springt zu dieser Zeit und zeigt die Zeile in der Mitte. Ein neuer Trace, der Wechsel der Datenquelle oder das Schließen des Panel Viewers hebt das auf. In der Ansicht "Fixed-Position" (eine Zeile je Nachricht) werden immer alle Frames gezeigt.

Ist im Hauptfenster "Live" gewählt, zeigt der Panel Viewer stattdessen die Nachrichten, die der Trace Viewer gerade aufzeichnet (jeweils den zuletzt empfangenen Wert); Zeitschieber und Abspielen sind dann gesperrt. Live stehen auch die aus einer TRACE32-Watch-Datei erzeugten Umgebungsvariablen zur Verfügung.

Fährt man mit der Maus über ein Element, steht in der Statusleiste, womit es verknüpft ist und welchen Wert es hat.

![Panel Viewer mit Werten aus dem Demo-Trace](Screenshots/de/panel_viewer.png)

## Live-Aufzeichnung

Im Hauptfenster schaltet **Trace/Live** den Trace Viewer und den Panel Viewer zwischen geladenem Trace und Live-Aufzeichnung um. **Start** öffnet bei Bedarf den Trace Viewer und startet die Aufzeichnung über Vector, USBtingo oder OBDLink / ELM327. Tabelle und Grafik folgen der Aufzeichnung, bis du zurückblätterst oder zoomst. **Fit X** stellt das Folgen wieder her. Der Recorder hält bis zu 100.000 CAN-Frames. Beim Wechsel zu **Trace** endet die Aufzeichnung. Sie bleibt bis zum nächsten Start unter **Live** sichtbar. Das Papierkorb-Symbol im Trace Viewer leert die Live-Aufzeichnung auch während der Aufnahme und setzt die Zeitbasis zurück.

### CAN-Interface

Unter **Einstellungen → CAN-Interface…** wählst du Schnittstelle und Bitraten. Bei Vector übernimmt **Geräte suchen** Seriennummer und Kanal des ausgewählten Geräts. Bei USBtingo kann die USB-Seriennummer leer bleiben, um das erste Gerät zu verwenden. Die OBD-Schnittstelle verwendet einen seriellen Port. Mit **Kein CAN-Interface** läuft die Live-Aufzeichnung ohne CAN-Gerät (und ohne python-can) und nimmt nur Umgebungsvariablen auf, etwa von Shelly The Pill, BLE Monitor oder TRACE32. Die Einstellungen werden in den Programmeinstellungen gespeichert.

**Verbindung testen** zeigt das Ergebnis im Dialog. Der Punkt ist vor und während des Tests grau, bei Erfolg grün und bei einem Fehler rot.

Neue Recorder-Einstellungen verwenden wie CANcase standardmäßig Vector, Kanal 0 und CAN FD mit 500.000 / 2.000.000 Bit/s. Für Vector kann der App-Name gesetzt werden (Standard „CANoe“). Im Vector-CAN-FD-Modus sind SJW, TSEG1 und TSEG2 für Arbitrierung und Datenphase einstellbar. Die Standardwerte sind 15 / 64 / 15 und 8 / 11 / 8. **Aus Bitrate berechnen** ermittelt die Werte für die eingetragenen Raten. USBtingo verwendet die Bitraten und die optionale USB-Seriennummer. Bei einer parallelen CANoe-Verbindung müssen die Vector-Timing-Werte zur dortigen Kanalkonfiguration passen.

### OBDLink MX+ und ELM327

Unter **Einstellungen → CAN-Interface…** die Schnittstelle **OBDLink / ELM327** wählen und den seriellen Port eintragen, zum Beispiel `/dev/cu.OBDLinkMX…` unter macOS oder `COM7` unter Windows. Die serielle Baudrate (Standard 115200) ist getrennt von der CAN-Bitrate. Der Adapter muss als serieller Port verfügbar sein. Für den Betrieb aus dem Quellcode installieren die Skripte unter `Batch/01` das Paket `pyserial`.

**Verbindung testen** prüft die Kommunikation mit dem Adapter und den Start des passiven Monitors, auch auf einem stillen CAN-Bus. In der Live-Aufzeichnung werden klassische CAN-Datenframes auf einem Kanal erfasst. Der Generator unterbricht den Monitor kurz zum Senden. ELM327-Firmware ohne USER1-Unterstützung verwendet die Standardprotokolle bei 250 oder 500 kbit/s. Die empfangbare ID-Breite hängt in diesem Fall vom aktiven Protokoll ab.

Die Zeitstempel entstehen am Rechner und können durch die serielle Übertragung oder Bluetooth verzögert sein. Bei hoher Buslast und beim Senden können Frames fehlen. Der Adapter liefert weder CAN FD noch Error-Frames oder eine verlässliche Rx-/Tx-Kennung. Die Funktion wurde mit einer seriellen Schein-Gegenstelle geprüft.

### Vector I/O

**Einstellungen > Vector I/O Configuration…** verwaltet die CH5-Belegung eines VN1640 oder VN1640A. Unter **Übersicht** lässt sich ein vom XL-Treiber erkanntes Gerät auswählen oder die Seriennummer manuell eingeben. Die Zykluszeit ist von 1 bis 100 ms einstellbar. Unter **Pin-Konfiguration** lassen sich der Analogeingang, beide Digitaleingänge und der Digitalausgang einzeln aktivieren und benennen.

![Vector-I/O-Übersicht](Bilder/Vector-IO-Uebersicht.png)

**OK** legt für die aktiven Pins eine zusätzliche DBC an und lädt sie in die aktuelle Konfiguration. Die Geräte-, Pin- und Zyklusparameter werden mit der `.canconfig` gespeichert. Der Dialog erstellt die Konfiguration und DBC-Definitionen. Die zyklische Abfrage und Ausgabe an der Hardware sind ein separater Betriebsmodus, der hier noch fehlt.

### Shelly The Pill

**Einstellungen > Shelly The Pill…** bindet eine Shelly The Pill mit dem Analog-Add-on 0–30 V als Eingang der Live-Aufzeichnung ein: den Analogeingang (`voltmeter:200`, 0–30 V) und die beiden Digitaleingänge (`input:201`, `input:202`). Im Dialog stehen die IP-Adresse der Pill, **Gerät prüfen** (zeigt Firmware und aktuelle Werte), **Pill einrichten** (setzt den Modus `analog_in` mit zwei Digitaleingängen, falls die Pill anders eingestellt ist), die Meldeschwelle des Analogeingangs (0,05–5 V; kleinere Änderungen meldet die Pill nicht) und je Eingang ein Häkchen mit dem Namen der Umgebungsvariable.

![Shelly-The-Pill-Dialog](Screenshots/de/shelly.png)

Ohne CAN-Gerät unter **Einstellungen → CAN-Interface…** die Schnittstelle **Kein CAN-Interface** wählen.

**OK** legt eine DBC `Database/Shelly/Shelly-Pill-<Konfiguration>.dbc` mit den Umgebungsvariablen an (digital mit den Werten Low/High) und lädt sie in die Konfiguration; die Einstellungen werden in der `.canconfig` gespeichert. Während die Live-Aufzeichnung läuft, verbindet sich CANtrix über WebSocket (`ws://<IP>/rpc`) mit der Pill, liest die aktuellen Werte und bekommt danach jede Änderung gemeldet. Die Werte erscheinen im Trace Viewer als Umgebungsvariablen, in der Grafik, in verknüpften Panels und für die Trigger von Logic Analyzer und Oszilloskop. Der Verbindungsstatus steht in der Statusübersicht (Zeile „Shelly“); bricht die Verbindung ab, verbindet CANtrix sich alle 2 s neu.

Als Zeitstempel einer Änderung gilt die Messzeit der Pill (`ts`, Uhr per NTP), damit die WLAN-Verzögerung (gemessen 20–130 ms) wegfällt. Weicht die Uhr der Pill mehr als 2 s von der des PCs ab, gilt der Empfang im PC; ebenso für die ersten Werte nach dem Verbinden. Digitaleingänge meldet die Pill sofort (auch Prellen im Bereich von 10–30 ms), den Analogeingang höchstens einmal pro Sekunde. Eine Pill mit Passwort wird nicht unterstützt.

### TRACE32-Variablen

Im Zustand Live kann der Trace Viewer zusätzlich Variablen eines laufenden Lauterbach-TRACE32-Debuggers lesen und in der Trace-Tabelle anzeigen ("Zeilen ▾ > TRACE32 (nur Live)" in der Titelzeile des Trace-Bereichs, Einstellungen unter "Einstellungen > TRACE32…").

**Voraussetzungen**

- Python 3.7 oder neuer (das Paket `lauterbach-trace32-rcl` läuft nicht mit Python 3.6; Fehlermeldung "future feature annotations is not defined").
- Das Paket für die Remote API: `pip3 install --user lauterbach-trace32-rcl` (Windows: `py -3.11 -m pip install lauterbach-trace32-rcl`). Für Starts aus dem Quellcode installieren die Hilfsskripte unter `Batch/01` auch die TRACE32-RCL-Bibliothek. Neu gebaute Apps und EXE-Dateien enthalten sie bereits.
- Ein laufender TRACE32-Debugger mit aktiver Verbindung zum Zielsystem.

**TRACE32 konfigurieren**

TRACE32 muss die Remote Control (RCL) über TCP anbieten. In der TRACE32-Konfiguration (`config.t32`) prüfen bzw. eintragen:

```
RCL=NETTCP
PORT=20000
```

Host und Port im Dialog müssen dazu passen; für eine lokale Verbindung gilt `localhost` und Port 20000. Das Zielsystem muss für den gewünschten Zustand lesbar sein. Ob Variablen während der Programmausführung gelesen werden können, hängt vom Zielsystem und der TRACE32-Konfiguration ab; falls nötig, in TRACE32 die passende Memory-Access-Einstellung für den Controller wählen.

**Variablen eintragen und auslesen**

1. "Zeilen ▾ > TRACE32 (nur Live)" einschalten. Ohne eingetragene Variablen öffnet sich der Dialog, sonst über "Einstellungen > TRACE32…".
2. Host, Port, Variablen (eine pro Zeile oder mit Komma getrennt, z. B. `Status_st.externalTemperature_f32`) und das Abfrageintervall in Millisekunden (Standard 100) eintragen.
3. Die Aufzeichnung im Hauptfenster starten (Datenquelle "Live"). Gelesen wird nur während der Aufzeichnung.

Mit **Watch-Datei öffnen…** lassen sich `VAR.ADDWATCH`-Einträge aus einer `.cmm`-Datei in die Variablenliste übernehmen. Die eigenen Einträge bleiben in der Liste. Während der Aufzeichnung zeigt die TRACE32-Zeile den Verbindungsstatus mit einem grauen, grünen oder roten Punkt.

Mit **OK** legt der Analyzer für die importierten Symbole eine zusätzliche DBC im Ordner `Database/TRACE32` an und lädt sie in die aktuelle Konfiguration. Die Datei heißt nach der Konfiguration (`TRACE32-Watch-<Name>.dbc`, entsprechend `Database/VectorIO/Vector-IO-<Name>.dbc` für Vector I/O) und wird bei jeder Änderung überschrieben; Änderungen von Hand gehen dabei verloren. Beim Speichern unter einem anderen Namen entsteht eine eigene Datei. Die DBC definiert lesbare Umgebungsvariablen mit dem Präfix `TRACE32_`. Bei angepassten DBC-Namen steht der Originalname im Kommentar. Während der Live-Aufzeichnung erscheinen erfolgreich gelesene Werte im Trace Viewer als Umgebungsvariablen und in entsprechend verknüpften Panels. Die Messwerte werden beim ASC-Export mitgespeichert.

TRACE32 muss die Variablennamen im geladenen Symbolsatz auflösen können. Skalare werden als Werte gelesen. Kann TRACE32 ein Symbol nur als Speicherbereich lesen, zeigt der Trace Viewer die Bytes als Liste an. Ein C-Präprozessor-Makro (`#define`) ist nur lesbar, wenn es ein entsprechendes Symbol im Zielspeicher gibt.

**Anzeige**

Wenn sich ein Wert ändert, entsteht eine Zeile (grün, in der Spalte ID "T32", in der Spalte Daten der Wert). In der Übersicht hat jede Variable eine Zeile mit dem letzten Wert und der Anzahl der Änderungen. Die Zeit ist abfragebasiert und nicht zyklussynchron zum CAN-Frame.

**Fehlerhinweise**

- Verbindungsfehler in der Statuszeile: RCL-Konfiguration, Host, Port und Firewall prüfen.
- "ERR: …" als Wert: Ausdruck bzw. Symbol prüfen; bei einer Struktur ein einzelnes Feld angeben.
- Kein CAN-Empfang: Vector-Treiber, Gerät, Kanal und Bitrate prüfen (siehe Installation und "Einstellungen > CAN-Interface…").

## Werkzeuge

Das Menü "Werkzeuge" und das Werkzeugkasten-Symbol in der Kopfleiste öffnen weitere Fenster zum Senden, Messen und Aufzeichnen.

### Generator

"Werkzeuge > Generator" (oder das Symbol in der Kopfleiste) öffnet das Fenster "CAN Generator" zum Senden von CAN-Nachrichten. "Nachricht hinzufügen" öffnet eine Auswahl der Nachrichten der Datenbasis (Suchfeld, Mehrfachauswahl); der Eintrag bekommt deren ID und Länge, die Daten sind 0. "Leere Nachricht" legt einen freien Eintrag an (ohne Datenbasis direkt). Ein Rechtsklick auf eine Frame-Zeile der Trace-Tabelle ("Zum Generator hinzufügen"; auch auf eine Signalzeile darunter) übernimmt ID und Daten des Frames. Die ID steht als `0x…` im Feld, Eingaben mit oder ohne `0x` gelten als hexadezimal. Je Eintrag gibt es:

- ID und Daten (hexadezimal). Ist die ID in der Datenbasis, steht ihr Name dabei, und "Signale…" öffnet einen Dialog, in dem die physikalischen Werte der Signale (bei Wertetabellen als Auswahl) eingetragen werden; die Daten werden daraus berechnet. IDs über 0x7FF werden als Extended-Frames gesendet, mehr als 8 Bytes als CAN FD (CAN-FD-Modus unter "Einstellungen > CAN-Interface…" nötig).
- "Senden" sendet einmal. Mit einer Taste (ein Zeichen oder ein Name wie `F5`, `space`) wird bei Tastendruck im Fenster gesendet (nicht, solange der Cursor in einem Eingabefeld steht).
- "Zyklisch" sendet wiederholt im eingestellten Abstand (Periode, Einheit ms); "Zyklisches Senden beenden" stoppt alle. Bei einem Fehler endet das zyklische Senden.

Gesendet wird über die Verbindung der Aufzeichnung: Datenquelle "Live" wählen und "Start" drücken. Die Einträge (ohne den Zustand "zyklisch") werden in der Konfiguration gespeichert; nichts sendet von selbst.

### Logic Analyzer

"Werkzeuge > Logic Analyzer" öffnet ein Fenster, das wie PulseView aufgebaut ist: oben die Zeitachse, darunter je Kanal eine Zeile.

Aufgezeichnet wird wahlweise mit einem USBtingo, einem sigrok-pico oder einem Saleae Logic (Auswahlfeld "Gerät"). Die Aufzeichnung wird als Sigrok-Datei (`.sr`) abgelegt. "Verbindung testen" prüft, ob das gewählte Gerät erreichbar ist: beim USBtingo wie unter "Einstellungen > CAN-Interface…" (Gerät suchen und öffnen), beim sigrok-pico Anschluss und Kennung der Firmware (mit Zahl der Kanäle), beim Saleae Logic die Verbindung zu Logic 2 und die dort gemeldeten Geräte.

| Gerät | Kanäle | Benötigt |
|---|---|---|
| USBtingo | die CAN-RX-Leitung, mit CAN-Dekodierung | `python-can`, `python-can-usbtingo`, unter macOS libusb |
| sigrok-pico | bis 21 digitale und 3 analoge, beliebige Signale | `pyserial` (kein sigrok-cli) |
| Saleae Logic (Logic 8, Logic Pro 8, Logic Pro 16) | bis 16 Eingänge, je digital und analog, beliebige Signale | `logic2-automation` und die laufende Software Logic 2 |

- **Aufzeichnen:** roter Punkt startet, rotes Quadrat beendet die Aufzeichnung; danach wird sie angezeigt.
- **Trigger:** Das Blitz-Symbol öffnet ein Fenster, in dem ein CAN-Signal oder eine Umgebungsvariable der Datenbasis gewählt (mit Suche), eine Bedingung (`==`, `!=`, `<`, `>`) und ein Wert angegeben wird (Zahl oder Text der Wertetabelle). "Scharf schalten" wartet dann auf die Live-Daten (Datenquelle Live mit laufender Aufzeichnung im Trace Viewer, Werte von BLE Monitor und TRACE32); ist die Bedingung zum ersten Mal erfüllt, startet die Aufzeichnung des Logic Analyzers und der Trigger schaltet sich aus. Solange er scharf ist, ist das Symbol hervorgehoben; "Trigger aus" im Fenster schaltet ihn ab. Scharfe Trigger zeigen auch die Statusübersicht und "Messung > Trigger" im Hauptfenster. Die Einstellung wird gespeichert, der scharfe Zustand nicht. Signale werden nur über die CAN-ID zugeordnet, der CAN-Kanal der Datenbasis wird nicht beachtet.
- **USBtingo:** tastet den Pegel der CAN-RX-Leitung ab (wie "USBtingoGUI > Logic"). Läuft schon eine Live-Aufzeichnung mit dem USBtingo, wird deren Verbindung mitbenutzt, sonst öffnet das Fenster den USBtingo selbst.
- **CAN-Dekodierung (nur USBtingo):** unter dem Pegelverlauf stehen die einzelnen Bits (`CAN: Bits`, Stuff-Bits blau) und die CAN-Felder (`CAN: Fields`: ID, Steuerbits, Datenbytes `DB`, CRC, ACK, EOF; auch CAN FD mit Bitratenumschaltung). Die CRC wird angezeigt, aber nicht geprüft. Bitrate, CAN FD und Datenrate (Vorgabe aus "Einstellungen > CAN-Interface…") bestimmen das Dekodieren; eine Änderung dekodiert neu. Nötig sind mindestens 4 Abtastwerte je Bit.

**sigrok-pico**

Ein Raspberry Pi Pico mit der Firmware sigrok-pico (github.com/pico-coder/sigrok-pico), per USB angeschlossen. Mit ihm ist das Fenster ein allgemeiner Logic Analyzer für beliebige Signale; eine CAN-Dekodierung gibt es dabei nicht.

**Achtung:** Alle Eingänge des Pico, auch die analogen, vertragen nur 3,3 V. Liefert eine Quelle 5 V (z. B. der RXD-Ausgang vieler CAN-Transceiver), ist ein Pegelwandler oder Spannungsteiler nötig. Die Masse muss verbunden sein.

| Kanal | Anschluss am Pico |
|---|---|
| D2 bis D22 (digital) | GP2 bis GP22 |
| A0 bis A2 (analog, 0 bis 3,3 V, 7 Bit) | GP26 bis GP28 |

- **Anschluss:** "Auto" sucht den Pico selbst, sonst den seriellen Port wählen oder eintragen.
- **Kanäle…:** wählt die aufzuzeichnenden Kanäle, je Gruppe auch "Alle" oder "Keine". Voreingestellt ist D2.
- **Bezeichnungen:** Das Textfeld neben jedem Kanal (im Fenster "Kanäle…") gibt ihm einen Namen, z. B. "SCL". Er steht links neben der Zeile, lässt sich auch nach der Aufzeichnung ändern und wird mit der Konfiguration gespeichert. In der gespeicherten `.sr`-Datei heißt der Kanal dann z. B. "D2 SCL" (so auch in PulseView).
- **Analoge Kanäle:** Mit 1, 2 oder 3 analogen Kanälen sind höchstens 400, 240 oder 160 kHz Abtastrate möglich, auch für die digitalen; eine höhere Wahl wird darauf begrenzt.
- **Überlauf:** Der Pico sendet die Daten schon während der Aufzeichnung über USB. Sind es zu viele (hohe Abtastrate, viele wechselnde Kanäle, häufige Pegelwechsel), bricht er ab; die Aufzeichnung bis dahin wird mit einem Hinweis angezeigt. Am wenigsten Daten fallen mit D2 bis D5 ohne analoge Kanäle an.
- **Länge:** Sehr lange Aufzeichnungen werden gekürzt (bei 21 Kanälen nach etwa 24 Millionen Abtastwerten). Beim Beenden kann der letzte Sekundenbruchteil fehlen.

**Saleae Logic**

Ein Logic 8, Logic Pro 8 oder Logic Pro 16 von Saleae. CANtrix spricht das Gerät nicht direkt an, sondern steuert die Software Logic 2 von Saleae über deren Automation-Schnittstelle. Wie beim sigrok-pico ist das Fenster damit ein allgemeiner Logic Analyzer; eine Aufzeichnung lässt sich trotzdem als CAN dekodieren (siehe "Dateien").

- **Vorbereitung:** Logic 2 installieren und starten, unter "Preferences" die Automation einschalten (Port 10430) und `logic2-automation` installieren. Logic 2 muss während der Aufzeichnung laufen, auf demselben Rechner.
- **Kanäle…:** D0 bis D15 (digital) und A0 bis A15 (analog). Jeder Eingang lässt sich gleichzeitig digital und analog aufzeichnen (Logic 8 und Logic Pro 8: Kanäle 0 bis 7). Bezeichnungen wie beim sigrok-pico.
- **Schwelle (V):** Schaltschwelle der digitalen Eingänge (1,2, 1,8 oder 3,3 V; nur Logic Pro 8 und Logic Pro 16). "Auto" lässt sie unverändert.
- **Abtastrate:** gilt für die digitalen Kanäle; "Auto" = 50 MHz. Logic 2 nimmt nur die Raten an, die es für die gewählten Kanäle anbietet; sonst nimmt CANtrix die nächstniedrigere und meldet das. Die analogen Kanäle bekommen die höchste Rate, die Logic 2 annimmt.
- **Ablauf:** Start beginnt in Logic 2 eine Aufzeichnung ohne Zeitbegrenzung, Stop beendet sie; danach exportiert Logic 2 die Rohdaten und CANtrix zeigt sie an. Ist kein Gerät angeschlossen, nimmt CANtrix die Simulation von Logic 2 (mit Hinweis), damit sich der Ablauf ohne Hardware ausprobieren lässt.
- **Länge:** Sehr lange Aufzeichnungen werden gekürzt (höchstens 200 Millionen Abtastwerte je Kanal, insgesamt etwa 500 MB). Für CAN reicht eine Abtastrate von etwa dem Zehnfachen der Bitrate.
- Nur gegen eine nachgebildete Automation-Schnittstelle geprüft, nicht mit Logic 2 und einem echten Gerät.

**Bedienung und Dateien**

- **Abtastrate:** gilt für die nächste Aufzeichnung. "Auto" wählt beim USBtingo etwa das Zehnfache der Bitrate bzw. Datenrate, beim sigrok-pico 5 MHz (mit analogen Kanälen die höchste mögliche Rate), beim Saleae Logic 50 MHz.
- **Zoomen und Verschieben:** Mausrad zoomt, Ziehen verschiebt (auch Umschalt+Mausrad und die Bildlaufleiste), Doppelklick auf ein Bit oder Feld zoomt darauf. "Alles anzeigen" zeigt die ganze Aufzeichnung.
- **Viele Kanäle:** senkrecht rollen mit der rechten Bildlaufleiste oder dem Mausrad über den Kanalnamen.
- **Werte ablesen:** Fährt man mit der Maus über ein Bit, ein Feld oder einen analogen Kanal, stehen Bedeutung bzw. Spannung und Zeit in der Statusleiste.
- **Cursor:** Das Cursor-Symbol in der Titelzeile blendet zwei Cursor A (rot) und B (gelb) ein. Sie lassen sich mit der Maus ziehen und rasten dabei an Flanken des digitalen Kanals unter dem Zeiger ein; ein Rechtsklick setzt Cursor A oder B an die Stelle. In der Titelzeile stehen die Zeiten von A und B, der Abstand Δt und 1/Δt (z. B. Bitzeit und Bitrate). Ob die Cursor eingeblendet sind, wird mit dem Fenster gespeichert.
- **Export als Umgebungsvariablen:** Das Export-Symbol in der Titelzeile übernimmt gewählte Kanäle in den Trace. Im Dialog werden die Kanäle angehakt und ihre Variablennamen festgelegt (Vorschlag `LA_<Bezeichnung bzw. Kanal>`), dazu der Bereich (ganze Aufzeichnung, sichtbarer Ausschnitt oder zwischen den Cursorn A und B), bei analogen Kanälen die Mindeständerung in V (kleinere Schwankungen werden nicht übernommen) und der Messbeginn. Digitale Kanäle werden zu Variablen mit dem Wert 0/1 (Wertetabelle Low/High) bei jeder Flanke, analoge zu Spannungen in V. CANtrix schreibt eine ASC-Datei nur mit diesen Werten nach `Traces/LogicAnalyzer` und die Variablen in die erzeugte Datenbasis `Database/LogicAnalyzer/Logic-Analyzer-<Konfiguration>.dbc` (vorhandene Variablen bleiben darin), nimmt beide in die Konfiguration auf und schaltet im Trace Viewer "Zeilen ▾ > Umgebungsvariablen" ein. Über den Messbeginn wird der Export zeitlich mit den übrigen Traces zusammengeführt: Er ist bei eigenen Aufzeichnungen bekannt, bei geöffneten Dateien wird er aus dem Änderungsdatum geschätzt und sollte im Dialog geprüft werden. Zeiten haben im ASC eine Auflösung von 1 µs.
- **Dateien:** Das Öffnen-Symbol lädt eine Sigrok-Datei (`.sr`, auch mit mehreren digitalen und analogen Kanälen) eine mit Logic 2 gespeicherte Aufzeichnung (`.sal`, z. B. vom Logic Pro 16) oder einen Export von Saleae Logic 2 ("Export Raw Data"): als Binärdateien eine der Dateien `digital_N.bin`/`analog_N.bin` wählen (alle Dateien des Ordners werden gelesen), als CSV `digital.csv` oder `analog.csv` (die andere wird mitgelesen, falls sie im selben Ordner liegt). Dekodiert wird nur bei gewähltem Gerät USBtingo; hat die Datei mehrere digitale Kanäle, bestimmt "CAN-Kanal" den dekodierten. Enthält die Datei Kanalbezeichnungen, werden sie übernommen. Das Speichern-Symbol speichert die Aufzeichnung an einen frei gewählten Ort als Sigrok-Datei, beim sigrok-pico und Saleae Logic mit den aktuellen Bezeichnungen.
- **Logic-2-Exporte:** Digitale Kanäle stehen dort als Flankenzeiten, analoge mit eigener Abtastrate. CANtrix legt alle Kanäle auf eine gemeinsame Abtastrate: bei Binärdateien der Version 1 die aufgezeichnete Rate, sonst ein Raster, auf dem alle Flanken genau liegen (mindestens 10 MHz, damit sich CAN dekodieren lässt); analoge Werte gelten bis zum nächsten Wert. Gelesen werden die Binärformate Version 0 und 1.
- **Logic-2-Aufzeichnungen (`.sal`):** Das Format ist von Saleae nicht dokumentiert und kann sich mit neuen Versionen von Logic 2 ändern. CANtrix liest die digitalen Kanäle selbst (nachvollzogen an Logic 2 mit `meta.json` Version 15), dazu Kanalnamen, Abtastrate und Startzeit. Analoge Kanäle und Dateien, die CANtrix nicht versteht, öffnet es über die Automation von Logic 2 (Paket `logic2-automation`, Logic 2 muss laufen) und liest den Export; geht das nicht, fehlen die analogen Kanäle mit einem Hinweis.
- **Bereich wählen:** Ist eine Logic-2-Aufzeichnung oder ein Export bei voller Abtastrate zu lang für den Speicher (höchstens 500 MB, also z. B. 0,8 s bei 100 MHz und 6 Kanälen), fragt CANtrix vor dem Laden, welcher Teil geladen wird. Der Dialog zeigt die ganze Aufzeichnung als Überblick (je Kanal, wo Flanken liegen, bei analogen Kanälen, wo sich der Wert ändert) mit einem Fenster, das sich mit der Maus verschieben lässt; Start und Länge lassen sich auch eintippen, "Erste Flanke" springt kurz vor die erste Flanke. Die Startzeit der Aufzeichnung wird für den gewählten Teil mitgeführt (wichtig für den Export in den Trace). Beim Speichern nach einer Aufzeichnung mit dem Saleae Logic gibt es keinen Dialog: dort beginnt eine zu lange Aufzeichnung kurz vor der ersten Flanke.

### BLE Monitor

"Werkzeuge > BLE Monitor" zeigt die empfangenen Bluetooth-Low-Energy-Advertising-Pakete: Zeit, Adresse, Name, RSSI, TX-Power, Hersteller (Company ID) und Daten. Dazu muss `bleak` installiert sein (Kapitel „Installation“); eine CAN-Schnittstelle ist nicht nötig.

- **Scannen:** das Dreieck startet, das Quadrat beendet den Scan. Mit "Laufzeit (s)" endet er von selbst (leer = bis zum Beenden). "Passiver Scan" gibt es nicht unter macOS und nicht auf jedem System.
- **Ansicht:** "Geräte" zeigt je Adresse eine Zeile mit dem letzten Paket und der Anzahl, "Pakete" jedes Paket (höchstens 2000 Zeilen). Ein Klick auf eine Zeile zeigt unten alle Daten. Ein Rechtsklick auf eine Zeile übernimmt Adresse, Name oder Service-UUID des Pakets in den Filter.
- **Filter:** Name, Adresse und Service-UUID als Textteil, Company ID (z. B. `0x004C`) und kleinster RSSI. Beim Namen lässt sich auch ein gefundener Name aus der Liste wählen; `-` zeigt die Geräte ohne Namen. "Nur Änderungen" zeigt ein Gerät nur neu, wenn sich seine Daten ändern.
- **Erklärung:** die Spalte neben den Daten und die Anzeige unten beschreiben, was in den Daten steht, soweit das Format bekannt ist: Apple (u. a. Nearby Info, Handoff, Wo ist?, AirPods), iBeacon, Microsoft, Eddystone und bekannte Bluetooth-Dienste. Apple veröffentlicht sein Format nicht; diese Angaben beruhen auf Reverse Engineering und können unvollständig oder falsch sein. Verschlüsselte Inhalte lassen sich nicht lesen, bei unbekannten Daten bleibt die Spalte leer.
- **Speichern:** schreibt die gefilterten Pakete als CSV (Trennzeichen `;`). Es werden die letzten 20000 Pakete aufbewahrt.
- **Umgebungsvariablen:** ein Rechtsklick auf eine Zeile legt für das Gerät Umgebungsvariablen an, einzeln oder alle: `Adresse_RSSI`, `Adresse_Name`, `Adresse_TX_Power` und `Adresse_Anzahl`. In den Namen gehen nur die ersten 10 Zeichen der Adresse ein (Sonderzeichen werden `_`, vor einer Ziffer am Anfang steht ein `_`); beginnen zwei Adressen gleich, bekommt das zweite Gerät `_2` hinter dem Adressteil. Ein Häkchen zeigt, dass es die Variable gibt; erneutes Anklicken entfernt sie. CANtrix schreibt sie in `Database/BLE/BLE-Monitor-<Konfiguration>.dbc` und fügt die Datei den Datenbasen hinzu; die Konfiguration speichern, damit sie erhalten bleibt.
- **Live:** mit dem Start eines Scans wechselt CANtrix in die Datenquelle "Live". Beim Ende des Scans bleibt sie so.
- **Live-Werte:** während des Scans bekommen die Variablen die Werte der empfangenen Pakete (unabhängig von den Filtern; "Anzahl" zählt seit dem letzten Leeren der Liste). In der Datenquelle "Live" zeigen sie der Panel Viewer und der Trace Viewer (Tabelle mit "Zeilen ▾ > Umgebungsvariablen", Grafik; nur Wertänderungen). Die Signalauswahl der Grafik bietet dort alle Umgebungsvariablen der Datenbasen an, auch vor dem ersten Wert. Start ist dafür nicht nötig; ein Start leert die Aufzeichnung wie gewohnt.
- **macOS:** Statt der MAC-Adresse erscheint eine Geräte-UUID. Beim ersten Scan muss Bluetooth erlaubt werden (Systemeinstellungen > Datenschutz & Sicherheit > Bluetooth).

### Oszilloskop

"Werkzeuge > Oszilloskop" steuert ein Oszilloskop per LAN oder USB über VISA: Bildschirmbild abrufen und speichern, Erfassung starten und anhalten, Einstellungen lesen und ändern, Messwerte abfragen und einzelne SCPI-Befehle senden. Dazu muss `pyvisa` installiert sein (Kapitel „Installation“); eine CAN-Schnittstelle ist nicht nötig. Das Modell wird beim Verbinden über `*IDN?` erkannt, auch wenn das Gerät einen Zusatz an den Modellnamen hängt. Die USB-Oszilloskope Hantek 6022BE und PicoScope 2000 werden ohne VISA angesprochen (siehe unten).

**Unterstützte Modelle** (Modelle, deren Nummer auf 2 endet, z. B. DSOX4022A oder RTB2002, haben 2 Kanäle, die übrigen 4; das Fenster zeigt nur so viele Kanalkarten, wie das Gerät hat):

- **Keysight InfiniiVision 4000 X:** DSOX4022A, DSOX4024A, DSOX4032A, DSOX4034A, DSOX4052A, DSOX4054A, DSOX4104A, DSOX4154A sowie die gleichnamigen MSOX-Modelle (MSOX4022A … MSOX4154A). Zwei WaveGens (Option).
- **Keysight InfiniiVision 3000 T:** DSOX3012T, DSOX3014T, DSOX3022T, DSOX3024T, DSOX3032T, DSOX3034T, DSOX3052T, DSOX3054T, DSOX3102T, DSOX3104T sowie die gleichnamigen MSOX-Modelle. Ein WaveGen (Option).
- **Keysight InfiniiVision 6000 X:** DSOX6002A, DSOX6004A, MSOX6002A, MSOX6004A. Zwei WaveGens (Option).
- **Rohde & Schwarz RTB2000:** RTB2002, RTB2004.
- **Rohde & Schwarz RTM3000:** RTM3002, RTM3004 (zusätzlich Kopplung „DC 50 Ω“).
- **Rohde & Schwarz RTA4000:** RTA4004 (zusätzlich Kopplung „DC 50 Ω“).
- **Hantek 6022BE:** 2 Kanäle, USB (siehe „Hantek 6022BE“ unten).
- **PicoScope 2000:** 2204A, 2205A, 2206B, 2207B, 2208B; 2 Kanäle, USB (siehe „PicoScope 2000“ unten).

An echter Hardware geprüft ist nur das DSOX4024A. Die übrigen Keysight-Modelle nutzen dessen Befehle, die Modelle von Rohde & Schwarz die Befehle des RTB2004 laut Handbuch; Abweichungen einzelner Einstellungen sind möglich. Bei den MSO-Modellen werden nur die analogen Kanäle angezeigt (keine Digitalkanäle). Messungen und „Konfiguration speichern…/laden…“ gibt es nur bei Keysight. Nicht unterstützt sind u. a. Keysight InfiniiVision 1000 X und 2000 X, Keysight Infiniium, die Rohde & Schwarz-Serien HMO, RTC1000 und MXO sowie RTE/RTO.

- **Verbinden:** IP-Adresse oder vollständige VISA-Adresse (z. B. `TCPIP0::192.168.1.100::inst0::INSTR` oder `USB0::…::INSTR`) eingeben, Backend wählen und "Verbinden" klicken. `@ivi` nutzt eine installierte VISA (Keysight IO Libraries, NI-VISA; für USB empfohlen), `@py` kommt für LAN ohne Hersteller-VISA aus. "Suchen" listet die gefundenen VISA-Geräte und trägt das erste (USB bevorzugt) ein. Bei den Geräten von Rohde & Schwarz für USB am Gerät den USB-Modus **USB TMC** wählen. "Timeout (s)" gilt für jede Abfrage (1–120 s); nach einem Übertragungsfehler wird die Verbindung getrennt.
- **Demo-Modus:** "Demo starten" mit dem Modell daneben zeigt die Oberfläche ohne Gerät und ohne VISA (synthetisches Bild, simulierte Einstellungen und Messwerte). Zur Auswahl steht je Serie und Kanalzahl ein Modell.
- **Bildschirm:** "Bild aktualisieren" holt das aktuelle Gerätebild, "Auto-Bild" wiederholt das alle 1, 2, 5 oder 10 Sekunden (einzelne Bilder, kein Video). Darunter je Kanal ein Drehregler: Ziehen, Klick auf − / + oder die Pfeiltasten ändern den vorbereiteten V/div-Wert, "Übernehmen" sendet ihn. Ein Klick auf die Kanalüberschrift öffnet die Einstellungen des Kanals. Ein neues Fenster ist so groß, dass das Bild ganz hineinpasst; ein Doppelklick ins Bild passt die Fenstergröße wieder an das Bild an (z. B. nach dem Verkleinern oder bei einem Gerät mit anderer Bildgröße).
- **Gerät:** "▶ Run", "■ Stop", "Single" und "Auto Scale" wirken direkt am Gerät; sie zeigen den Erfassungszustand nicht an.
- **Trigger:** "Trigger…" öffnet dasselbe Fenster wie beim Logic Analyzer (CAN-Signal oder Umgebungsvariable der Datenbasis, Bedingung `==`, `!=`, `<`, `>`, Wert), dazu die Aktion: "Single" (Standard), "Run", "Stop" oder "Trigger erzwingen". "Scharf schalten" wartet auf die Live-Daten (Datenquelle Live mit laufender Aufzeichnung, BLE Monitor, TRACE32); ist die Bedingung zum ersten Mal erfüllt, sendet das Fenster den Befehl ans Gerät und der Trigger schaltet sich aus. Solange er scharf ist, heißt der Button "⚡ Trigger" und ist hervorgehoben. Läuft gerade ein anderer Gerätebefehl (z. B. "Auto-Bild"), wird bis zu 5 s darauf gewartet; ohne Verbindung meldet die Statuszeile nur den Treffer. Wegen der Übertragung über VISA kommt der Befehl einige Millisekunden nach der CAN-Nachricht am Gerät an.
- **Einstellungen:** Gruppe wählen (Horizontal, Trigger, Flankentrigger, Kanal 1–2 bzw. 1–4 und bei Keysight auch Pulsbreitentrigger, Erfassung, Anzeige, Cursor, Math, WaveGen, Voltmeter), "Vom Gerät lesen", Werte ändern und "Übernehmen". Gesendet werden nur geänderte Felder der gewählten Gruppe, danach werden sie zurückgelesen. Zahlen dürfen SI-Präfixe haben (`500m`, `20 us`, `1,5 MHz`). "Trigger" und "Flanke" öffnen die Gruppe und lesen sie gleich. "Konfiguration speichern…/laden…" sichert das vollständige Geräte-Setup als `.oszsetup` (nur Keysight).
- **Messungen** (nur Keysight): Frequenz, Periode, Spitze–Spitze, Minimum und Maximum des gewählten Kanals; dazu "Triggerpegel auf 50 %" und "Nachleuchten löschen".
- **SCPI:** sendet einen Befehl pro Aufruf (ohne Semikolon); Abfragen mit `?` zeigen die Antwort, binäre IEEE-Blöcke lassen sich in eine Datei speichern.
- **Speichern:** "PNG + TXT speichern" legt im Speicherort (Standard `~/Pictures/Oszilloscope`) im Unterordner `Screenshots_<Datum>` das Bildschirmbild und eine Textdatei mit Gerätekennung, Zeitbasis, Trigger, den Grundeinstellungen aller Kanäle und dem binären Setup-Block (Base64) ab.

**Hantek 6022BE.** Das 6022BE ist ein einfaches USB-Oszilloskop (2 Kanäle, 8 Bit, bis 48 MS/s) ohne eigene Anzeige und ohne SCPI. CANtrix liest die Abtastwerte und zeichnet die Kurven selbst; Trigger, Zeitbasis, Skalierung und Messungen werden aus den Abtastwerten berechnet.

- **Voraussetzungen:** `libusb1` (wird mit `python-can-usbtingo` installiert, sonst `pip3 install --user libusb1`) und libusb (macOS: `brew install libusb`; unter Windows einmal mit Zadig den Treiber **WinUSB** für das Gerät installieren). Außerdem die Firmware `fx2lafw-hantek-6022be.fw` von sigrok: Das Gerät verliert seine Firmware beim Ausstecken, CANtrix lädt sie beim Verbinden. Gesucht wird sie in einer installierten PulseView-App und in den Firmware-Ordnern von sigrok; wird sie nicht gefunden, fragt CANtrix nach der Datei und merkt sie sich. Die Firmware gibt es mit PulseView (sigrok.org) oder im Paket `sigrok-firmware-fx2lafw`.
- **Verbinden:** "Suchen" findet das Gerät und trägt `HANTEK6022BE` als Adresse ein (die Adresse lässt sich auch von Hand eintragen), dann "Verbinden". Das Laden der Firmware dauert einige Sekunden.
- **Erfassung:** "▶ Run" holt laufend Bilder, "■ Stop" hält an, "Single" wartet auf eine Triggerflanke und hält danach an, "Bild aktualisieren" holt ein einzelnes Bild. Über dem Bild stehen Zustand (Läuft/Gestoppt, Getriggert, Ungetriggert, Warte auf Trigger), Abtastrate und Uhrzeit.
- **Einstellungen:** Horizontal (Zeit / Division 100 ns–200 ms, Abtastrate „Auto“ oder 100 kS/s–48 MS/s), Trigger (Sweep Auto/Normal), Flankentrigger (Quelle, Flanke, Pegel) und je Kanal Anzeige, Tastkopf-Faktor, V/div und Offset. Die Verstärkung des Geräts (±5 V, ±2,5 V, ±1 V, ±0,5 V am Eingang) wählt CANtrix nach V/div und Offset. Der Trigger liegt in der Bildmitte. „Auto“ wählt die höchste Abtastrate bis 16 MS/s, bei der das Bild höchstens 524 288 Abtastwerte je Kanal hat; ab 24 MS/s reicht USB 2.0 nicht für beide Kanäle, dann können Abtastwerte fehlen.
- **Auto Scale, Triggerpegel auf 50 %, Trigger erzwingen** und die **Messungen** (Frequenz, Periode, Spitze–Spitze, Minimum, Maximum des letzten Bildes) gibt es auch hier. Kein SCPI, kein „Konfiguration speichern/laden“, keine Kopplung AC (das 6022BE ist immer DC-gekoppelt), keine Kalibrierung (der Nullpunkt kann um einige Stufen abweichen).
- **Speichern:** "PNG + TXT speichern" schreibt das Bild, eine Textdatei mit den Einstellungen und eine CSV-Datei mit allen Abtastwerten des Bildes in Volt.
- **Demo:** Das Modell „6022BE“ im Demo-Modus zeigt ein 1-kHz-Rechtecksignal und einen 2,5-kHz-Sinus und nutzt dabei dieselben Abläufe wie das Gerät.

Mit einem echten 6022BE ist das noch nicht ausprobiert (nur mit nachgebildetem Gerät).

**PicoScope 2000.** Die PicoScopes 2204A und 2205A (Treiber `ps2000`) sowie 2206B, 2207B und 2208B (Treiber `ps2000a`) sind USB-Oszilloskope mit 2 Kanälen und 8 Bit ohne eigene Anzeige. Wie beim Hantek zeichnet CANtrix die Kurven selbst; hier triggert aber das Gerät (Hardware-Trigger in der Bildmitte).

- **Voraussetzungen:** die Treiber von Pico Technology: das PicoSDK oder PicoScope 7 (picotech.com), das die Treiber mitbringt. Gesucht werden sie im Ordner des PicoSDK (macOS: `/Library/Frameworks/PicoSDK.framework`, Windows: `Program Files\Pico Technology\SDK\lib`, Linux: `/opt/picoscope/lib`), in einer installierten PicoScope-App und in den Bibliotheksordnern des Systems; ein anderer Ordner lässt sich über die Umgebungsvariable `PICOSDK_LIB` angeben. Python-Pakete sind nicht nötig. PicoScope 7 darf nicht gleichzeitig mit dem Gerät verbunden sein.
- **Verbinden:** "Suchen" findet ein angeschlossenes PicoScope und trägt `PICOSCOPE` als Adresse ein (auch von Hand eintragbar), dann "Verbinden". Das Modell liest CANtrix aus dem Gerät.
- **Erfassung und Einstellungen** wie beim Hantek: "▶ Run", "■ Stop", "Single", "Bild aktualisieren"; Horizontal (Zeit / Division ab 10 ns), Trigger (Sweep Auto/Normal), Flankentrigger (Quelle, Flanke, Pegel) und je Kanal Anzeige, Tastkopf-Faktor, V/div, Offset und **Kopplung DC/AC**. Den Messbereich des Geräts (±50 mV bis ±20 V) wählt CANtrix nach V/div und Offset, die Abtastrate so hoch, wie es die Bildbreite und der Speicher des Geräts erlauben (2204A/2205A haben nur wenige Tausend Abtastwerte, bei langsamer Zeitbasis entsprechend weniger Auflösung). Im Sweep „Auto“ löst der Treiber nach 100 ms ohne Flanke selbst aus.
- **Auto Scale, Triggerpegel auf 50 %, Trigger erzwingen, Messungen und Speichern** (Bild, Textdatei, CSV mit allen Abtastwerten) wie beim Hantek. Kein SCPI, kein „Konfiguration speichern/laden“, kein Signalgenerator.
- **Demo:** die Modelle „2204A“ und „2206B“ im Demo-Modus bilden die beiden Treiber nach (Zeitbasen, Speichertiefe, Trigger) und zeigen dieselben Signale wie die Hantek-Demo.

Mit einem echten PicoScope und dem echten PicoSDK ist das noch nicht ausprobiert (nur mit nachgebildetem Treiber).

## Plugins

Plugins sind Python-Skripte. Sie können im Ordner `Plugins` (auch in Unterordnern) oder in einem beliebigen anderen Ordner liegen. Skripte aus `Plugins` speichert die Konfiguration mit relativem Pfad, alle anderen mit dem vollständigen Pfad; diese werden auf einem anderen Rechner nur unter demselben Pfad gefunden.

### Einrichten

Unter "Plugins > Plugins konfigurieren…" (Registerkarte "Plugins" im Fenster "Konfiguration") wird ein Skript ausgewählt und bekommt einen Namen. Optional lassen sich Argumente angeben (z. B. `--serve`).

Der **Modus** legt fest, was das Skript bekommt:

- **Trace übergeben:** den Pfad des geladenen Traces als letztes Argument, oder an der Stelle von `{trace}` in den Argumenten.
- **Live-Modus:** die Botschaften der laufenden Aufzeichnung (Datenquelle "Live") und das Argument `--live`.
- **Ohne Trace:** nur die angegebenen Argumente.

### Plugins und Konfigurationen

Die Plugins gehören zur jeweiligen Konfiguration (`.canconfig`), jede Konfiguration hat also ihre eigenen Plugins. Änderungen gelten sofort und werden mit "Konfiguration speichern" in der Datei gesichert. Die Plugins der aktuellen Konfiguration stehen im Menü "Plugins" zur Auswahl und im Statusfenster.

### Ausführen

Das Skript läuft im eigenen Ordner, seine Ausgabe erscheint in einem eigenen Fenster.

### Live-Modus

Das Skript wird einmal gestartet und liest von der Standardeingabe je Botschaft eine ASC-Zeile (CAN-FD-Botschaften als `CANFD`-Zeile).

- Läuft schon eine Aufzeichnung, kommt zuerst das bisher Aufgezeichnete, dann jede neue Botschaft. Sonst wartet das Plugin, bis eine Aufzeichnung läuft.
- Stop (oder das Papierkorb-Symbol im Trace Viewer) beendet die Eingabe, damit das Skript abschließen kann. Für eine neue Aufzeichnung wird das Plugin neu gestartet.
- Ist ein CAN-Kanal gewählt, bekommt das Plugin nur diesen. Maßgeblich ist die Wahl beim Start des Plugins.
- Bei sehr langen Aufzeichnungen sind die ältesten Botschaften nicht mehr vorhanden; darauf weist das Ausgabefenster hin. Es behält die letzten 20.000 Zeilen.
- Ausgabezeilen dürfen mit ANSI-Codes eingefärbt werden, z. B. `ESC[31m` (rot) bis `ESC[0m`.

Das Skript muss dafür den Live-Modus unterstützen: `--live` auswerten, `sys.stdin` zeilenweise lesen und die Ausgabe sofort schreiben.

### OBD Fehlerspeicher

`Plugins/OBD_DTC.py` liest über OBD-II den Fehlerspeicher eines Fahrzeugs beliebiger Marke aus. Gebraucht werden das Paket `python-OBD` (`pip3 install --user obd`, installieren auch die Skripte unter `Batch/01`) und ein ELM327-kompatibler Adapter (z. B. OBDLink MX+, ELM327 über USB oder Bluetooth) an der OBD-Buchse bei eingeschalteter Zündung. Einrichten unter "Plugins > Plugins konfigurieren…" mit Skript `OBD_DTC.py` und Modus **Ohne Trace**. Das Plugin öffnet ein eigenes Fenster.

- **Verbinden:** Port und Baudrate stehen anfangs auf "Automatisch", das Protokoll auch. Mit **Demo** zeigt das Fenster Beispieldaten ohne Adapter.
- **Fehlercodes:** gespeicherte (Mode 03), ausstehende (Mode 07) und permanente (Mode 0A) Codes, je Steuergerät, das antwortet (Motor, Getriebe, …). Die Beschreibung generischer Codes (P0xxx, P2xxx, U0xxx, …) kommt aus python-OBD und ist englisch, dazu zeigt das Fenster den Bereich nach dem Aufbau des Codes. Herstellerspezifische Codes (P1xxx, B1xxx, C1xxx, U1xxx, …) haben keine allgemeine Beschreibung.
- **Fahrzeug und Status:** VIN mit Hersteller und Modelljahr, Kalibrierungs-IDs, Kontrollleuchte (MIL), Strecke und Zeit mit MIL bzw. seit dem Löschen, Readiness der Abgasüberwachungen und der Freeze Frame (Betriebswerte beim Speichern des Codes).
- **Fehler löschen…** (Mode 04) löscht nach einer Rückfrage gespeicherte und ausstehende Codes, den Freeze Frame und die Readiness. Permanente Codes bleiben.
- **Bericht speichern…** schreibt alles als Textdatei.

Über OBD-II erreichbar sind nur die abgasrelevanten Steuergeräte. Airbag, Komfort- oder Karosseriesteuergeräte brauchen die Diagnose des Herstellers. Das Plugin wurde mit einem ELM327-Emulator und im Demo-Modus geprüft, noch nicht an einem Fahrzeug.

## Unterstützte Datenbasis-Formate

Database Editor, Trace Viewer und Panel Viewer verwenden die Datenbasis, die im Hauptfenster geöffnet wird. Das Format wird an der Dateiendung erkannt; Dateien bis 100 MB werden gelesen.

| Format | Dateiendung | Zugriff |
| --- | --- | --- |
| Vector DBC | `.dbc` | lesen und schreiben |
| AUTOSAR ARXML | `.arxml` | lesen und exportieren |
| HTML-Message-Catalogue | `.html`, `.htm` | lesen |

### Vector DBC (`.dbc`)

- Nachrichten (`BO_`) mit ID, Länge und Sender.
- Signale (`SG_`) mit Startbit, Länge, Byte-Reihenfolge (Intel/Motorola), Vorzeichen, Faktor, Offset, Minimum, Maximum, Einheit, Empfängern und Multiplexing.
- Kommentare zu Nachrichten und Signalen (`CM_`) und Wertetabellen (`VAL_`).
- Umgebungsvariablen (`EV_` mit Zugriffsart, Knoten, Kommentar und Wertetabelle), die der Database Editor anzeigt und bearbeitet und der Panel Viewer z. B. für die I/O eines VN1600 nutzt.

### AUTOSAR ARXML (`.arxml`)

- CAN-Frames über ihre Frame-Triggerings, mit ID, Länge, Bus (Communication Cluster), sendenden und empfangenden Steuergeräten und Beschreibung.
- Signale aus den I-Signal-I-PDUs, mit Startposition, Länge, Byte-Reihenfolge, Datentyp, Grenzen, Einheit und Beschreibung.
- Lineare Umrechnung (Faktor/Offset) und Werte-Texte aus den Compu-Methods.

### HTML-Message-Catalogue (`.html`, `.htm`)

- Exportierte Message-Catalogues mit einem Abschnitt je Frame (Bus, ID, Länge, Sender, Empfänger).
- Signale mit Position, Datentyp, Wertebereich, Einheit, Skalierung und Berechnung sowie Werte-Texten.
- Auch die komprimierte Variante mit eingebetteten, gepackten Daten.

### Hinweise

- Es lassen sich mehrere Datenbasen gleichzeitig laden, auch gemischt aus DBC, ARXML und HTML (siehe "Datenbasen").
- Signale zeigen den realen Wert (Faktor und Offset der Datenbasis; beim HTML-Message-Catalogue wird der Offset aus der Berechnung, z. B. `PH = (DEC - 100.0)`, gelesen). In der Trace-Tabelle steht hinter dem Wert der Rohwert in Hex, z. B. `22 °C (0x7A)`; die Grafik zeigt den realen Wert.
- Zum Dekodieren werden die Datenbasen über die CAN-ID (Standard und Extended) mit den Frames des Traces verknüpft; eine Datenbasis mit CAN-Kanal nur mit Frames dieses Kanals. Kommt eine ID in mehreren Datenbasen für alle Kanäle vor, gilt die erste in der Liste.

## Unterstützte Trace-Formate

Der Trace Viewer und der Panel Viewer lesen folgende Formate. Erkannt wird das Format am Inhalt der Datei, nicht an der Endung (z. B. `.log` von candump oder BUSMASTER). Für keines der Formate ist python-can nötig.

| Format | Dateiendung | Zugriff |
| --- | --- | --- |
| Vector ASC | `.asc` | lesen und schreiben |
| Vector BLF | `.blf` | lesen und schreiben |
| ASAM MDF4 | `.mf4`, `.mdf` | lesen und schreiben |
| PEAK PCAN-View | `.trc` | lesen und schreiben |
| BUSMASTER | `.log` | lesen und schreiben |
| Linux candump | `.log` | lesen und schreiben |
| SLCAN/Lawicel | `.txt` | lesen und schreiben |
| PCAP/PCAPNG (SocketCAN) | `.pcap`, `.pcapng` | lesen und schreiben |
| Intrepid Vehicle Spy | `.vsb` | lesen |
| CSV (auch SavvyCAN/GVRET, python-can) | `.csv` | lesen und schreiben |
| python-can SQLite | `.db` | lesen |

### Vector

- **ASC** (`.asc`): CAN und CAN FD, auch Umgebungsvariablen (`ev NAME = Wert`) sowie Status- und Fehlerzeilen.
- **BLF** (`.blf`): Binärformat von CANalyzer/CANoe, auch komprimiert; CAN und CAN FD.

### ASAM MDF4 (`.mf4`, `.mdf`)

- CAN-Bus-Logging nach ASAM (`CAN_DataFrame`, z. B. von Vector, python-can oder asammdf).
- Oder einfache Kanäle `ID`/`CAN_ID`, `DLC` und `DataBytes`.
- Auch komprimiert. MDF 3 wird nicht unterstützt.
- Signal-Logging ohne CAN-Frames (nur dekodierte Signale mit Zeitkanal, z. B. aus CANape): jedes numerische Signal erscheint wie eine Umgebungsvariable („Zeilen ▾ > Umgebungsvariablen“ in der Trace-Tabelle, Signalauswahl „Umgebungsvariablen“ in der Grafik). Text- und Array-Kanäle entfallen, lineare Umrechnungen werden angewandt.

### Weitere Werkzeuge

- **PEAK PCAN-View** (`.trc`): Versionen 1.0 bis 2.1, CAN und CAN FD.
- **BUSMASTER** (`.log`): hexadezimal oder dezimal, mit absoluter, relativer oder Systemzeit.
- **Linux candump** (`.log`): Format von `candump -l` (`(Zeit) can0 123#11223344`, CAN FD mit `##`) und die Bildschirmausgabe von candump. Der Kanal ist der Name der Schnittstelle (z. B. `can0`).
- **SLCAN/Lawicel** (`.txt`): Zeilen wie `t1238112233445566778899AA` mit optionalem Zeitstempel in Millisekunden; ohne Zeitstempel gilt 1 ms je Zeile.
- **PCAP/PCAPNG** (`.pcap`, `.pcapng`): SocketCAN-Mitschnitte, z. B. aus Wireshark oder tcpdump.
- **Intrepid Vehicle Spy** (`.vsb`): Binärformat (`icsbin`, Version 0x104) von neoVI/ValueCAN; CAN und CAN FD, Rx/Tx, Messbeginn aus der Hardware-Zeit. Nur Lesen, kein Speichern.

### CSV (`.csv`)

- Kopfzeile mit Spalten für Zeit, ID und Daten, optional Kanal, Richtung und DLC.
- Getrennt durch Komma, Semikolon oder Tabulator.
- Auch das CSV-Format von python-can.
- Auch SavvyCAN/GVRET-CSV (`Time Stamp,ID,Extended,Dir,Bus,LEN,D1,…`): Zeit in Mikrosekunden, Bus ab 0 (wird Kanal 1…).
- **python-can SQLite** (`.db`): Mitschnitt des `SqliteWriter` von python-can (Tabelle `messages`); nur ein Kanal, keine Richtung.

### Hinweise

- Remote-Frames werden übersprungen. Erkannte Fehler-Frames erscheinen mit aktiviertem **CAN-Fehler** in der Tabelle.
- Bei Formaten mit absoluter Uhrzeit (candump, PCAP, CSV) beginnt die Zeit beim ersten Frame mit 0.
- ASC kann Umgebungsvariablen, Statuszeilen und CAN-Fehler enthalten. Numerische Signalkanäle aus MDF4 erscheinen ebenfalls als Umgebungsvariablen.
- Den Messbeginn für die absolute Zeit liefern: ASC (`date`-Zeile, auch mit am/pm oder als `2026-04-01 04:32:56 +0000`), BLF und MDF4 (Dateikopf), TRC (`$STARTTIME`), BUSMASTER (Startdatum im Kopf) sowie candump, PCAP und CSV (Unix-Zeit, in Ortszeit umgerechnet). SLCAN hat keinen.
- Negative Zeitstempel in ASC-Traces werden gelesen.

### Trace speichern

Mit **Speichern unter…** (Disketten-Symbol) im Trace Viewer lässt sich der Trace in den Formaten mit Schreibzugriff aus der Tabelle oben speichern. Bei `.log` bestimmt der gewählte Dateityp, ob BUSMASTER oder candump geschrieben wird. Standard für `.log` ist BUSMASTER.

Mit **Rechtsklick → In Zwischenablage kopieren** kopierst du denselben Export als Vector-ASC-Text. Einen Zeitbereich wählst du mit den beiden orangefarbenen Markern am Zeitschieber im Hauptfenster.

- Der Export umfasst alle CAN-Kanäle unabhängig vom Tabellenfilter. Bei mehreren Traces exportiert er den zusammengeführten Trace. Ist ein Zeitbereich ausgewählt, beginnt dieser im Export bei 0 s.
- ASC übernimmt Umgebungsvariablen und CAN-Fehler. Ein Trace mit Umgebungsvariablen ohne CAN-Frames lässt sich als ASC speichern.
- Extended-IDs werden an der Größe erkannt (über 0x7FF).
- CAN FD bleibt erhalten, auch bei Botschaften mit höchstens 8 Byte. Botschaften mit mehr als 8 Byte gelten immer als CAN FD. BUSMASTER, SavvyCAN-CSV und python-can SQLite kennzeichnen CAN FD nicht: Kurze CAN-FD-Botschaften aus diesen Quellen oder in BUSMASTER gespeichert gelten als klassisches CAN. CSV speichert das Kennzeichen in der Spalte `fd`.
- Nicht jedes Format kann alles aufnehmen: SLCAN kennt nur einen Kanal; candump, SLCAN und PCAP speichern keine Richtung (Rx/Tx); BUSMASTER speichert Zeiten auf 0,1 ms, SLCAN auf 1 ms genau.
- Formate mit Uhrzeit (z. B. ASC, BLF, candump, PCAP) bekommen den Messbeginn des geladenen Traces, ohne ihn den Zeitpunkt des Speicherns.
