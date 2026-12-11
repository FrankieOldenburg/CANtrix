# CANtrix

The CANtrix is a tool for analysing CAN and CAN FD messages. It runs on Windows and macOS. Running from source requires Python 3 with Tkinter. Live recording and TRACE32 use additional packages depending on the interface. All data stays on your own computer.

- **Database Editor:** shows CAN databases (DBC, ARXML, HTML message catalogue) with messages, signals, bit layout and bus structure.
- **Trace Viewer:** opens CAN traces (ASC, BLF, MF4, TRC, candump, BUSMASTER, SLCAN, CSV, PCAP; see "Supported trace formats"), decodes the signals with the database and shows their values as a graph with zoom and cursor.
- **Panel Viewer:** shows Vector panels (`.xvp` from the CANalyzer/CANoe Panel Designer) with values from the trace: gauge, numeric fields, selection boxes, LEDs and bars, linked to signals or environment variables.
- **Logic Analyzer:** records digital and analog signals with a sigrok-pico or a Saleae Logic (through Logic 2), or the CAN RX line with a USBtingo (with CAN decoding), and opens Sigrok files (`.sr`) as well as captures (`.sal`) and exports of Saleae Logic 2.
- **Plugins:** runs your own Python scripts, optionally with the loaded trace.
- **Configurations:** database, trace, panel, window layout and plugins can be saved as `.canconfig` and loaded again.


© 2026 Frank Hoheisel


## Getting started

1. Start CANtrix (chapter "Start"). As long as nothing is loaded, the main window shows the **First steps** below the status summary.
2. Add a database (DBC, ARXML or HTML) and one or more CAN traces, or open the supplied example configuration with "Load demo configuration".
3. Open the windows through the icons in the header or the menu "View": Database Editor (messages and signals), Trace Viewer (trace table), Graph Viewer (signal curves) and Panel Viewer (Vector panels).
4. For a live recording, choose the interface under "Settings > CAN interface…", switch to **Live** with the toggle and press **Start** (chapter "Live recording").
5. "File > Save configuration" keeps files, windows and views for the next time.

Cmd/Ctrl+K ("Find command") finds every menu command from a few letters of its name.

This help is organised as follows:

- **Installation:** Python packages, start, building the app.
- **Main window and configuration:** menus, header, status summary, databases, CAN traces, configurations, appearance and language.
- **Database Editor:** viewing databases and editing DBC files.
- **Analysing traces:** Trace Viewer and Graph Viewer, Comment Rules, Panel Viewer.
- **Live recording:** CAN interface and further sources (OBDLink, Vector I/O, Shelly The Pill, TRACE32).
- **Tools:** Generator, Logic Analyzer, BLE Monitor, Oscilloscope.
- **Plugins:** your own Python scripts.
- **Supported database formats** and **Supported trace formats** for reference.

## Installation

Recording in the Trace Viewer (data source "Live") needs python-can. It can be installed in a terminal window with the following command.

```bash
pip3 install --user python-can
```

Depending on the CAN device (chosen under "Settings > CAN interface… > Interface") you also need:

- **Vector devices (VN, VX, VH, … – any model the Vector driver supports):** the Vector driver (Vector XL Driver Library, vxlapi64.dll), Windows only.
- **USBtingo:** the plugin `python-can-usbtingo` and, on macOS, the libusb library (Windows includes it); no separate driver is needed.
- **OBDLink MX+ / ELM327:** `pyserial` and a serial port for the adapter.
- **sigrok-pico (Logic Analyzer):** `pyserial` and a Raspberry Pi Pico with the firmware sigrok-pico, see chapter "Logic Analyzer".
- **Saleae Logic (Logic Analyzer):** the package `logic2-automation` (`pip3 install --user logic2-automation`, needs Python 3.7 or newer) and the Saleae software Logic 2 with automation enabled, see chapter "Logic Analyzer". Opening Logic 2 exports and the digital channels of `.sal` files needs nothing; CANtrix reads analog channels of a `.sal` file through the running Logic 2.
- **TRACE32 (variables in the Trace Viewer):** the package `lauterbach-trace32-rcl` (`pip3 install --user lauterbach-trace32-rcl`), see chapter "TRACE32 variables".
- **Oscilloscope:** the packages `pyvisa` and `pyvisa-py` (`pip3 install --user pyvisa pyvisa-py`), for USB also a VISA installation (e.g. Keysight IO Libraries or NI-VISA); `Pillow` scales the device image smoothly (optional). For the Hantek 6022BE instead `libusb1` (comes with `python-can-usbtingo`), libusb (macOS: `brew install libusb`) and the firmware from sigrok, for a PicoScope 2000 the drivers from Pico Technology (PicoSDK or PicoScope 7). See chapter "Oscilloscope".

```bash
pip3 install --user python-can-usbtingo
brew install libusb   # macOS only
```

If `brew` is not in the PATH (Apple Silicon), `/opt/homebrew/bin/brew install libusb` works. Without libusb, "Test connection" reports "cannot find a suitable libusb-1.0".

The setup scripts install `python-can` and the optional packages `python-can-usbtingo`, `pyserial`, `lauterbach-trace32-rcl`, `bleak` (BLE Monitor), `pyvisa`, `pyvisa-py` and `Pillow` (Oscilloscope) as well as `logic2-automation` (Saleae Logic).

Alternatively by double-click:

- Windows: Batch/01 - install_python-can_Windows.bat
- macOS: Batch/01 - install_python-can_MacOS.command (on the first start, right-click > Open if macOS blocks the file)

A script creates the folder structure for your own files (`Database`, `Nodes`, `Panel`, `Plugins`, `Traces`); existing folders are left unchanged:

- Windows: Batch/00 - create_folders_Windows.bat
- macOS: Batch/00 - create_folders_MacOS.command

### Start

```bash
python3 Sourcen/CANtrix.py
```

Or by double-click:

- Windows: Batch/02 - start_CANtrix_Windows.bat
- macOS: Batch/02 - start_CANtrix_MacOS.command (on the first start, right-click > Open if macOS blocks the file)

Optionally a configuration can be passed, e.g. `"Batch\02 - start_CANtrix_Windows.bat" my.canconfig`

### Work folder

Your own files (databases, traces, panels, CAPL programs, plugins and configurations) are in the work folder with the subfolders `Database`, `Traces`, `Panel`, `Nodes` and `Plugins`. CANtrix also puts the files it creates there, e.g. the databases for Shelly, BLE or TRACE32.

- **Started from the sources**, the work folder is the project folder.
- **As app or executable** it is the folder `Documents/CANtrix`. On the first start CANtrix creates it and copies the examples into it (demo databases, traces and panels, the plugin “OBD trouble codes” (`Plugins/OBD_DTC.py`) and `Demo_config.canconfig`). Existing files are never overwritten, and deleted examples do not come back by themselves. New examples of a later version are added.
- If there is already a folder `Database` next to the app or executable (e.g. after unpacking `CANtrix.zip`), CANtrix works in that folder.

"File > Show work folder in Finder" (Windows: "… in Explorer") shows the folder, "File > Restore examples" copies missing examples again. "Settings > Choose work folder…" selects another folder; it applies from the next start and also when started from the sources.

### Building the app and executable

The scripts under `Batch/03` build the app or executable for the current operating system. The scripts under `Batch/05` also create `CANtrix.zip`. The macOS script builds the app locally and fetches the Windows executable from GitHub Actions. It requires an authenticated `gh` session. GitHub builds the pushed state of the branch. The `05` scripts clean up their temporary files on exit. The examples are bundled into the app or executable (only files tracked in Git), see “Work folder”.

## Main window and configuration

The main window loads all files and provides them to the other windows; a configuration saves what is loaded and open.

### Main window

Databases, CAN traces and panel are opened only in the main window, through the menu "File" or the icons in the header. Database Editor, Trace Viewer and Panel Viewer are opened through the menu "View" and all use the same databases and the same trace.

The menus:

- **File:** new, load and save configuration, the recently used configurations, "Edit configuration…" (window "Configuration"), and databases, CAN traces and panel.
- **View:** main window, Database Editor (Cmd/Ctrl+1), Trace Viewer (Cmd/Ctrl+2), Graph Viewer (Cmd/Ctrl+3), Panel Viewer (Cmd/Ctrl+4), plus "Docked view" and "Move to menu bar" or "Move to system tray".
- **Tools:** Generator (Cmd/Ctrl+5), Logic Analyzer (Cmd/Ctrl+6), BLE Monitor (Cmd/Ctrl+7) and Oscilloscope (Cmd/Ctrl+8).
- **Measurement:** Start and Stop (like the toggle in the header), the data source Trace or Live, "Select CAN channel…" and the submenu "Trigger": for the Logic Analyzer and the oscilloscope whether its trigger is armed (with the condition), off, or the window is closed; a click opens the window with its trigger dialog, "Switch all triggers off" switches both off.
- **Settings:** first the sources of the live recording (CAN interface, Vector I/O, Shelly The Pill, TRACE32), then the appearance (Dark Mode, Language, Always fit panel size, Show Trixie).
- **Plugins** and **Info** ("Find command…", "Ask Trixie…", help, update, about CANtrix).

**Find command (Cmd/Ctrl+K):** in every window Cmd/Ctrl+K opens a search window with all menu commands, including the windows, tools, plugins, settings and recently used configurations. Typing keeps only the matching commands (e.g. "channel", "dark", "logic"); next to each command are the menu it belongs to and its shortcut; settings that are switched on carry a check mark. Arrow keys select, Enter runs, Esc closes. Commands that cannot be run at the moment (e.g. Stop without a recording) are grey.

**Ask Trixie:** "Info > Ask Trixie…" or a click on Trixie's speech bubble (with "Settings > Show Trixie") opens a window for questions in your own words, e.g. "How do I load a database?" or "trace formats". Trixie searches this help and the menu commands; the results are listed with their chapter or menu, below them an excerpt with the words found. Enter or double-click opens the section in the help (the words are highlighted there) or runs the menu command. Trixie names the best result in her speech bubble.

The icons below "CANtrix" in the header:

- The first three create a new configuration, load a configuration and save it (without a loaded configuration you are asked for a file name).
- The next three open the window "Configuration" at the databases or the CAN traces, and a panel.
- The icons to their right open Database Editor, Trace Viewer (table), Graph Viewer (graph) and Panel Viewer. The toolbox icon drops down a menu with the tools Generator, Logic Analyzer, BLE Monitor and Oscilloscope.
- Next comes the Start/Stop toggle: at rest the green triangle with Trace (play the trace), the red dot with Live (start recording); while playing or recording the highlighted square to stop. Then comes the data source toggle: it shows the active source, Trace (page) or Live (radio waves, highlighted); next to it "Trace" or "Live" is shown; a click switches to the other one. An icon that cannot be used stays grey.
- The selector next to it chooses the CAN channel shown by Trace Viewer and Panel Viewer ("All channels" or a channel of the trace; the same as "Measurement > Select CAN channel…").
- On the right are the time slider, time, speed and the checkbox "Follow the Trace Viewer cursor". They only apply to the state Trace and are hidden in Live.

![Main window with status & summary](Screenshots/en/main.png)

The status overview can be clicked: when the mouse is over a row it is highlighted and the right side says what a click opens. Configuration → window "Configuration", plugins → page "Plugins", database → "Databases…", trace → "CAN traces…", panel → page "Panels", CAN channel → "Select CAN channel…", connection → "CAN interface…", Shelly → "Shelly The Pill…", active sources → page "Sources", trigger → menu of the triggers.

The row **Active sources** names what is delivering data into the live recording right now: CAN with its interface (e.g. "CAN (Vector)") and Vector I/O while recording, Shelly, a running BLE scan and TRACE32; otherwise it says "None". While a trigger is armed, a row **Trigger** per trigger with window and condition follows.

As long as neither a configuration nor databases, traces or panels are loaded, the **First steps** follow below the overview: "Add database" and "Open trace" open the window "Configuration" right with the file selection, "Load demo configuration" loads `Demo_config.canconfig` from the program folder (only if it exists).

If an icon button is grey, its tooltip names the reason in a second line, e.g. "No trace loaded to play" for the start icon or "Only in the state Live" for the waste bin of the Trace Viewer.

### Databases

A configuration can contain several databases. "File > Databases…" (Cmd/Ctrl+D) or the icon in the header opens the tab "Databases" of the window "Configuration": the list with file, CAN channel, contents (number of messages and signals) and path at the top, the form below.

- "Choose…" adds one or more files as new databases; they get the CAN channel chosen in the form.
- To change one, click its row, change file or CAN channel and choose "Apply"; "Remove" takes it out of the list, "New" clears the form.
- CAN channel "All channels": the database applies to all frames. With a channel it applies only to the frames of this channel and takes precedence there. This way, for example, two buses with the same IDs but different messages can be analysed.
- Every change applies to all windows right away; the list is saved with the configuration. Unchanged files are not read again.
- The main window lists every database with its channel and contents; a file that could not be read is marked red. The Database Editor groups the messages by database.

### CAN traces

A configuration can contain several CAN traces, which are treated as one single trace after loading. "File > CAN traces…" (Cmd/Ctrl+O) or the icon in the header opens the tab "CAN traces" of the window "Configuration", built like the databases: the list with file, contents (frames, start time, beginning in the combined trace) and path at the top, the form with file, "Choose…" (also several files), New, Add/Apply, Remove below.

- Traces with a start time (e.g. the `date` line in ASC) are aligned by the absolute time: the earliest one begins at 0 s, the others accordingly later. This fits consecutive recordings as well as simultaneous ones from different buses; the order in the list does not matter then.
- A trace without a start time (e.g. SLCAN) follows the end of the previous one in the list.
- Frames and values of environment variables of all traces are merged by time; Trace Viewer, Panel Viewer and status show one trace. The main window lists every file with frames, start time and beginning in the combined trace.
- Every change applies right away; the list is saved with the configuration. Unchanged files are not read again.
- With multiple traces or a selected time range, the plugin mode **Pass the trace** creates a temporary ASC file with the corresponding data.

### Configurations

The menu "File" saves database, trace, panel, plugins and window settings as a configuration (`.canconfig`) and loads them again. "New configuration" starts empty. The last 5 configurations are listed directly in the menu "File".

"File > Edit configuration…" opens the window "Configuration" with the tabs:

- **Databases** and **CAN traces** (see above).
- **Panels:** all panels of the configuration, also those without an open window (column "Window": Open/Closed). "Add…" loads more panels, "Open window" (or a double click) shows a panel, "Remove" takes it out of the configuration. A closed panel window stays in the configuration and is not opened when loading.
- **Plugins** (see chapter “Plugins”).
- **Sources:** the inputs of the live recording (CAN interface, Vector I/O, Shelly The Pill, TRACE32) with their current setting; "Configure…" opens the respective dialog. The CAN interface applies to all configurations, the others belong to the configuration.

All changes apply right away; they go into the file only with "Save configuration" (also a button in the window). While there are unsaved changes, the window title shows a `*`; before "New configuration", loading another configuration and quitting, CANtrix asks whether to save them. Window sizes and positions do not count as changes.

### Appearance and language

- "View > Move to menu bar" (macOS) or "View > Move to system tray" (Windows) hides all windows and shows the CANtrix icon in the menu bar or system tray. Its menu opens the main window, Database Editor, Trace Viewer, Graph Viewer, Panel Viewer, Generator, Logic Analyzer and the plugins of the configuration. Below them are Start, Stop, Trace and Live and the submenu "Settings" (with "Select CAN channel…"). Each window opens on its own, without the main window. A docked view is suspended meanwhile and restored when leaving; open windows are reopened then (an existing live recording is lost after a confirmation). On macOS the Dock icon disappears while no window is open. Closing the main window then only hides it; "Quit" ends the program. "Leave menu bar" or "Leave system tray" brings the windows back. CANtrix always starts normally.
- "View > Docked view" shows the status summary, Database Editor, Trace Viewer and Panel Viewer not as separate windows but as windows inside the main window. They can be moved by the title bar, resized at the edges and corners, maximised with the square (also by double-clicking the title bar) and closed with the cross; a click brings a window to the front. The status summary comes back through "View > Main window". Position and size of the windows, including the status summary, are stored per configuration. Switching reopens open windows in the other form (a running recording or playing ends). Auxiliary windows such as the signal selection stay separate windows.
- "Settings > Dark Mode" switches all windows between a light and a dark design. Dark mode is the default.
- "Settings > Language" switches the user interface between German and English. As long as nothing has been chosen there, the language follows the operating system: German if the system language is German, otherwise English (also if the system language cannot be determined).
- Both settings are kept for the next start.

"Info > Help" shows this description in the program.

## Database Editor

The Database Editor shows the messages of the database with their signals (start bit, length, factor, offset, value texts, description …) and the bit layout of each message. After the messages follows the entry "Environment variables" with the environment variables of a DBC (type, minimum, maximum, unit, initial value, description, value texts, access and nodes).

**Editing (DBC files only):** The Database Editor only displays ARXML and HTML databases (read-only).

With exactly two databases loaded, **Show differences only** displays messages and signals that differ. Messages are matched by CAN ID and signals by name. **Green** marks additions, **red** removals, and **blue** changes. The file with the later modification time is treated as the newer version. With equal or unavailable timestamps, entries present in just one file have no colour. Hover over the checkbox for the legend.

**Save as DBC…** exports the database of the selected message, signal or environment variable. With no selection, it exports the first loaded database. For DBC sources, it copies the complete text, including unsaved edits. For HTML and ARXML sources, it converts the parsed messages, signals, value tables and available node information.

Conversion loses information outside the parsed model, such as additional nodes, vendor-specific attributes and bus or PDU hierarchy. Names are converted to unique DBC identifiers of up to 32 characters where needed. Missing signal properties default to little endian, unsigned, factor 1, offset 0 and bounds of 0. Value tables retain integer values. When the frame format is unspecified, payload lengths above eight bytes imply CAN FD and IDs above 0x7FF imply extended addressing. Duplicate CAN IDs with the same addressing format or invalid signal positions produce an error.

**Save as ARXML…** exports messages and signals from the same selection as AUTOSAR R22-11. It generates CAN clusters, physical channels, frames, I-PDUs and signal mappings. It carries over bit positions, lengths, byte order, signedness and available linear scaling, limits and units. Messages without a bus name go into the “CAN” cluster.

ARXML export omits value tables, comments, environment variables, ECU assignments and multiplexing rules. Signal bit positions are preserved. Missing byte order defaults to little endian. When the frame format is unspecified, payloads above eight bytes imply CAN FD and the identifier determines extended addressing. Duplicate IDs within the same cluster and addressing format produce an error.

- Below the header: "New" (creates a new, empty DBC file and adds it to the databases), "Save" (writes all changed files), "Undo"/"Redo" (also Cmd/Ctrl+Z and Cmd/Ctrl+Y).
- On the left "New message" and "New variable". Above the signal table "Edit…", "New signal", "Duplicate" and "Delete" for the selection (message, signal or environment variable). A double click on a tree entry or table row opens "Edit…". With several databases a command applies to the file of the selection; "New message" and "New variable" without a selection use the first DBC file.
- In the bit layout a click on a bit selects its signal. The selected signal can be moved with the mouse (drag) or changed in length (Shift+drag); Intel and Motorola signals are handled correctly. The new position is applied when the mouse button is released, and only if the signal fits into the message.
- IDs above 0x7FF are extended IDs and get the extended flag (bit 31), as usual in DBC files.
- Only the affected lines of the file are changed. Everything else (attributes, node list, signal groups, comments, order) stays as it is. When a message ID or signal name changes, the comments, value texts and attributes that refer to it change along. New senders, receivers and access nodes are added to `BU_`. References in signal groups (`SIG_GROUP_`) and relational attributes (`BA_REL_`) are neither copied nor renamed. A file with mixed line endings is written with the prevailing one throughout.
- Nothing is written before "Save". Before the first save of a file the editor creates `<file>.bak`. Afterwards the analyser reads the databases again, so Trace Viewer, Panel Viewer and status show the change. When the window is closed, another configuration is loaded or the analyser quits, it asks about unsaved changes.

![Database Editor with signal table and bit layout](Screenshots/en/database_viewer.png)

## Analysing traces

Trace Viewer, Graph Viewer and Panel Viewer show the same trace, whether loaded from files or recorded live; Comment Rules add automatic remarks to the trace table.

### Trace Viewer

Trace table and graph are two separate windows, opened through "View > Trace Viewer" and "View > Graph Viewer" (or the icons in the header). Both work with the same data, the same signal selection and the same cursors; you can also open just one of them. Each window is closed on its own.

Layout of the title row of the trace area: on the left the number of frames and the "View" selector with the pencil for renaming, on the right the menu buttons "Rows ▾" (environment variables, CAN errors, TRACE32) and "Columns ▾" (time of day, description, remarks) and the switch "Fixed-Position". Below are "Filter" and the text field, the page buttons and on the right the icons for Comment Rules (speech bubble), Save as… (floppy disk) and Clear recording (waste bin, live only). In the Graph Viewer the icons Fit X, Fit Y, Fit all, Zoom X, Zoom Y (magnifier with the axis), 2nd cursor and error values are above the graph; those switched on are highlighted. Every icon shows a tooltip when the mouse is over it.

Besides the CAN frames, the trace table can show the values of the environment variables in the trace ("Rows ▾ > Environment variables", off at first) and CAN errors ("Rows ▾ > CAN errors", off at first). First the environment variables: e.g. the digital and analog inputs and outputs of a VN1600 (`ev IO_VN1600_1_DIN0 = 1`, `ev IO_VN1600_1_AIN = 12.44`). They appear in time order between the frames, with "EV" in the column ID and the value in the column Data, with unit or value text from the database (e.g. `12.44 V`, `Active (1)`). In the overview each variable has one row with its last value and the number of values. The filter finds them by their name; selecting a CAN channel does not hide them, as they belong to no channel. The signal selection of the graph offers them regardless of this setting.

CAN errors (error frames) appear in red in time order between the frames: "ERR" in the column ID, the description in the column Data (e.g. `Error Frame ECC: 10100010` or, with SocketCAN, `Error Frame: Bus off`). They belong to a channel and therefore follow the CAN channel selection; the overview has one row per channel with the count. They are read from Vector ASC (`ErrorFrame`), BLF, candump and PCAP/PCAPNG; when saving only ASC keeps them. The frame count counts neither environment variables nor errors.

![Trace Viewer and Graph Viewer: trace table with environment variables, an expanded message and remarks from rules, graph with two cursors](Screenshots/en/trace_viewer.png)

"Signal selection" in the title row of the Graph Viewer opens a window of its own with all signals, grouped by message (name and ID, collapsed at first). Then follow the group "Digital and analog signals" (environment variables of the inputs and outputs, e.g. `IO_VN1600_1_DIN0`, `IO_VN1600_1_AIN`) and, if there are any, the group "Environment variables" with all others. A click on a signal adds it to the graph or removes it; the search shows only matching signals and expands their groups. "Reset" removes all signals from the graph. With the "View" selector in the title row of the graph you can create up to 5 graph views; only one is shown at a time. Each has its own signals, zoom and cursors, all saved in the configuration. Likewise the trace area has a "View" selector with up to 5 trace views (each with its own display, filter, page, rows, columns and expanded messages). The pencil next to the selector gives the shown view a name, e.g. "Engine" or "Chassis"; the selector then shows number and name. An empty name leaves just the number. The names are saved with the configuration. Environment variables can also be switched on and off in the trace table via the column "Graph". A single signal can also be removed directly in the graph: right-click in its lane, then "Remove "name" from the graph".

![Signal selection grouped by message](Screenshots/en/signal_selection.png)

In the graph a click sets the cursor; its time is shown below the graph. The magnifier icons "Zoom X" (default) and "Zoom Y" above the graph select which axis the mouse wheel and dragging zoom: with "Zoom X" the time axis, with "Zoom Y" the value axis of the curve under the mouse. Shift+mouse wheel zooms the other axis. "Fit X", "Fit Y" and "Fit all" adjust the axes again. The choice is saved with the configuration.

The icon "2nd cursor" (two lines with flags) adds a second cursor (yellow). Next to the value of each signal it shows the difference to the first cursor (e.g. `9422 rpm (Δ +5817 rpm)`); below the graph the times of both cursors and their difference Δt are shown. While it is active, a click moves the nearer cursor; a right click (on macOS also Ctrl+click) opens a menu whose entry "Set 2nd cursor here" always sets the second cursor and switches it on if needed. Both cursors are saved with the configuration.

The icon for error values (curve over a red band) above the graph marks in red where a signal has an error value: all bits set (`0xFF`, `0xFFFF`, in general the largest raw value) for unsigned signals of at least 8 bits. The area reaches from that message to the next one with a valid value. The setting is saved with the configuration.

"Copy graph to clipboard" in the same menu puts the drawing area on the clipboard as an image (macOS and Windows), as it is shown (zoom, cursors, light or dark). If further signals would have to be scrolled to, the lanes are compressed for the image so that all of them are on it. The line with the cursor times below the graph is not part of it.

With "Columns ▾ > Time of day" the table additionally shows date and time of each frame on the far left (`dd.mm.yyyy hh:mm:ss.xxx`), with the time in seconds next to it. It is off by default; the setting is saved with the configuration. The absolute time is the start of measurement in the trace (for ASC the line `date`, e.g. `date Tue Aug 11 01:32:42.560 pm 2026`) plus the time of the frame; negative timestamps are taken into account as well. If the trace contains no start of measurement (e.g. SLCAN), "—" is shown.

With "Columns ▾ > Description" the table shows an additional column "Description" on the far right with the comments from the database: the description of the message for messages, of the signal for signals and of the variable for environment variables. The column is off by default; the setting is saved with the configuration (per trace view).

Your own remarks on CAN frames and values of environment variables are in the column "Remark" right after "Data". A double-click in this column (or right-click > "Edit remark…") opens an entry field; Enter keeps the text, Escape drops it, an empty text or "Delete remark" removes the remark. The text field above the table also finds remarks. "Columns ▾ > Remarks" hides the column (on by default, saved per trace view). The remarks are saved with "Save as…" (floppy disk icon) in a file of their own next to the trace: `<name of the trace>_remarks.json` (e.g. `drive.asc` → `drive_remarks.json`; with a selected range only its remarks). When a trace is loaded, this file is read as well and every remark is assigned to the right row again by time stamp, ID and channel or name of the environment variable, also when the trace was saved in another format. For a loaded trace every change is written to its remarks file at once (with several traces to the file of the trace the row comes from); remarks on a live recording are saved with "Save as…". Remarks created automatically from rules are described in the chapter “Comment Rules”.

The selector in the header of the main window or "Measurement > Select CAN channel…" selects the CAN channel shown by the Trace Viewer (or "All channels"). The choice is saved in the configuration. If a loaded trace contains only one channel, it is selected automatically.

### Comment Rules

Rules create remarks automatically, e.g. "Sport mode" for every frame in which the signal `DriveMode` has the value `Sport`. The icon "Comment Rules" (speech bubble) in the toolbar of the trace area opens the window "CAN Trace Viewer – Comment Rules"; clicking it again brings the window to the front.

![Comment Rules: selection, form and overview of the rules](Screenshots/en/comment_rules.png)

Layout of the window:

- Left "Message, signal or environment variable": all messages of the database with their signals, messages of the trace without a database (under their ID) and the environment variables, with a search field. A click chooses the target of the rule.
- Right "Rule": target, condition, value, "Additionally" (further conditions, see below) and text. "Add" creates a new rule, "Apply" changes the selected one, "Remove" deletes it, "New" clears the form.
- Bottom "Rules": the overview with kind, target, condition and text; in its title row "From CAPL (*.can)…", "Load…" and "Save as…". A click on a row shows the rule in the form, a click on the check mark in the column "Active" switches it off and on (switched-off rules are grey, rules with an unusable value red).

Kinds of rules:

- Message: the text is shown for every reception of the message.
- Signal: the text appears when the value of the signal meets the condition: "any value", `==`, `!=`, `<`, `<=`, `>` or `>=`. The value is a number (compared with the physical value; decimal comma and `0x..` allowed) or a text of the value table (compared with the raw value; the field offers the texts).
- Environment variable: like a signal; values that are no number only with `==` and `!=`.

The field "Additionally" (messages and signals only) takes further conditions on the frame, joined with `&&`; all of them must hold:

- `byte(0) == 0xCC`: data byte (from 0) with `==`, `!=`, `<`, `<=`, `>`, `>=`
- `byte(1) & 0x01`: at least one bit of the mask set; `(byte(2) & 0x0F) == 3`: masked value
- `PackCurrent < -100`: signal of the message, physical value; `DriveMode.raw == 4`: raw value

Example: message `BatteryStatus`, additionally `PackCurrent < -100 && StateOfCharge > 50`.

Placeholders in the text (with printf options such as `%04X` or `%.2f`):

- `%d` value as integer (rounded), `%f`/`%e`/`%g` physical value
- `%x`/`%X`/`%o` raw value in hex or octal (negative values in two's complement), `%r` raw value in decimal
- `%s` text of the value table or value, `%v` value with unit or value text, `%u` unit
- `%n` name of signal, variable or message, `%m` message, `%i` ID (e.g. `0x100`), `%t` time in seconds, `%b` data bytes
- `%%` percent sign
- Values of the frame with names in curly braces, the printf option in front: `%.1f{PackCurrent}` (signal of the message, physical), `%X{DriveMode.raw}` (raw value), `%02X{byte(2)}` (data byte), `%g{t}` (time in s), `%.0f{t*1000}` (time in ms), `%{id}`, `%{dlc}`, for environment variables `%.2f{value}`. Without a letter (`%{DriveMode}`) the text of the value table or the value is shown; anything unknown gives `?`.

Examples with the demo trace: `Sport mode %s (raw %r)` → `Sport mode Sport (raw 4)`; `High speed: %d rpm` with `MotorRPM > 8000` → `High speed: 9422 rpm`; `Control %i: %b` for the message `DashboardControl` → `Control 0x300: 00 00 00 00`; `Regeneration %.1f{PackCurrent} A at %.0f{StateOfCharge} %%` for `BatteryStatus` with the additional condition above → `Regeneration -100.2 A at 82 %`.

Rules from a CAPL program: "From CAPL (*.can)…" reads a CAPL program (e.g. from the folder `Nodes`) and proposes rules from its text outputs (`writeLineEx`, `writeEx`, on request also `write`). The window "Rules from CAPL" lists event, condition, text, note and line in the file for each output; a click on the box selects or deselects it, "Apply" adds the selected ones to the rules (equal rules already present are not doubled).

![Rules from CAPL: preview with conditions and notes](Screenshots/en/capl_import.png)

What is transferred:

- Event: `on message <message>` becomes a message rule (prefixes such as `CAN::` or `CAN1.` are dropped, `on message 0x51E` applies to the ID), `on envVar <variable>` a rule of the environment variable. Outputs in other events (`on timer`, `on start`, `on key`, functions) have no relation to the trace and are only counted.
- Conditions of the surrounding `if`/`else`/`switch`, as far as they depend on the frame only: `this.byte(n) == v`, `this.byte(n) & m`, `this.Signal == v` (raw value as in CAPL, hence `Signal.raw`), `this.Signal.phys < v`, `getValue(this) == v` – also through local variables (`rpm = this.MotorRPM.phys; if (rpm > 8000)`). `&&` is taken over, `||` gives several rules, an `else` the inverse of a single condition, `case 4:` the comparison with 4.
- Text: the format string, the arguments as placeholders: `timeNow()/100000.0` → `%g{t}`, `this.PackCurrent.phys` → `%.1f{PackCurrent}`, `this.byte(2)` → `%x{byte(2)}`, `getValue(this)` → `%d{value}`.

What cannot be done and is shown as a note: conditions on CAPL variables (counters, states, timers, e.g. "only when the drive mode changes") – the rule then applies without this condition and is not preselected; values from CAPL variables in the text appear as `‹expression›`. Output switches of the form `variable & CONSTANT` (e.g. `if (write_selected & W_CPD)`) are left out without a note. Preselected are the rules whose conditions were transferred completely ("Without condition note" restores that, "All"/"None" select everything or nothing).

The texts of the rules are shown in the column "Remark" of the trace table, after a remark of your own (separated by `|`); if several rules match, all are shown. The text field above the table finds them. They are computed when shown and not written to the remarks file; editing in the column only changes your own remark. The rules also apply to the live recording. A right-click on a row of the trace table (message, signal or environment variable) offers "Create remark rule…" and opens the window with this target. If the row has a remark of your own, "Take over as new rule with remark…" also puts its text into the form; only the condition is missing (condition and value for signals and environment variables, the field "Additionally" for messages), then "Add".

The rules are saved on every change next to the trace in `<name of the trace>_rules.json` (e.g. `drive.asc` → `drive_rules.json`; with several traces next to each; without rules the file is removed). When a trace is loaded, the file is read as well; if a trace has no such file, the current rules stay active. "Load…" and "Save as…" in the window take any rules file, e.g. to use the same rules for other traces. "Save as…" of the trace writes the rules next to the new trace. Without a loaded trace (live recording only) the rules are only saved with "Save as…" in the window.

### Panel Viewer

"File > Open panel…" loads a Vector panel (`.xvp`) and shows it in the Panel Viewer. Its elements show the values of the linked signals and environment variables (e.g. `ev IO_VN1600_1_AIN = 12.44` in the trace) at one point in time. The point in time is chosen (playing, the time slider and cursor following also work without a loaded panel; then the Panel Viewer stays closed, the main window keeps the time and the Trace Viewer follows it):

Clicking a panel button (e.g. "config") opens the panels it refers to, each in its own Panel Viewer window. The files are looked up in the folder of the panel with the button. A panel that is already open is brought to the front.

Several panels can be open at the same time (multiple selection in the file dialog, or "Open panel…" several times): each gets its own Panel Viewer window and is saved in the configuration. All panels show the same time; the time slider, Start/Stop and cursor following belong to the first open panel. Closing a panel window keeps its panel in the configuration; it is taken out in the window "Configuration" (tab "Panels"). On the command line `-p` can be given several times.

- with the time slider in the main window (the time is next to it),
- with "Start" and "Stop" in the main window (state "Trace"; the speed (0.5× to 1000× or ∞ = infinite, jumps straight to the end; default 100×) is next to it in the main window, the space bar also starts and stops; playing always begins at the start of the trace),
- or, with the check box "Follow the Trace Viewer cursor" ticked (also in the main window), at the cursor of the graph in the Trace Viewer.

Trace and graph in the Trace Viewer follow the time: while playing, the table shows only the frames up to the current time (and scrolls along), the graph only the curves up to it (the time axis stays the same). After "Stop" everything is shown again. When the time slider is moved nothing is hidden: in the graph only the cursor moves, the table jumps to that time and shows the row in the middle. A new trace, switching the data source or closing the Panel Viewer ends it. The view "Fixed-Position" (one row per message) always shows all frames.

With "Live" chosen in the main window the Panel Viewer shows the messages the Trace Viewer is recording instead (the last received value of each); the time slider and playing are locked then. Environment variables generated from a TRACE32 watch file are also available live.

Moving the mouse over an element shows in the status bar what it is linked to and its value.

![Panel Viewer with values from the demo trace](Screenshots/en/panel_viewer.png)

## Live recording

In the main window, **Trace/Live** switches the Trace Viewer and Panel Viewer between the loaded trace and live recording. **Start** opens the Trace Viewer if needed and starts recording via Vector, USBtingo, or OBDLink / ELM327. The table and graph follow the recording until you page back or zoom. **Fit X** resumes following. The recorder keeps up to 100,000 CAN frames. Switching to **Trace** stops recording. The recording remains available under **Live** until the next start. The waste bin icon in the Trace Viewer discards the live recording even while it is running and resets its time base.

### CAN interface

In **Settings → CAN interface…**, choose the interface and bit rates. For Vector, **Find devices** fills in the selected adapter’s serial number and channel. For USBtingo, leave the USB serial number blank to use the first device. The OBD interface uses a serial port. With **No CAN interface** the live recording runs without a CAN device (and without python-can) and records only environment variables, for example from Shelly The Pill, the BLE Monitor or TRACE32. These options are saved in the application settings.

**Test connection** shows the result in the dialog. The indicator is grey before and during the test, green on success, and red on failure.

New recorder settings use CANcase defaults: Vector, channel 0 and CAN FD at 500,000 / 2,000,000 bit/s. The Vector application name is configurable and defaults to “CANoe”. Vector CAN FD exposes SJW, TSEG1 and TSEG2 for both arbitration and data. The defaults are 15 / 64 / 15 and 8 / 11 / 8. **Calculate from bit rates** fills in the timing for the entered rates. USBtingo uses the bit rates and the optional USB serial number. When CANoe is connected concurrently, the Vector timing must match its channel configuration.

### OBDLink MX+ and ELM327

In **Settings → CAN interface…**, select **OBDLink / ELM327** and enter the serial port, for example `/dev/cu.OBDLinkMX…` on macOS or `COM7` on Windows. The serial baud rate (default 115200) is separate from the CAN bit rate. The adapter must be available as a serial port. For source runs, the scripts under `Batch/01` install `pyserial`.

**Test connection** checks adapter communication and starts the passive monitor, including on an idle CAN bus. Live recording captures Classical CAN data frames on one channel. Generator sends briefly interrupt monitoring. ELM327 firmware without USER1 support uses standard protocols at 250 or 500 kbit/s. In that case, the active protocol determines which identifier width can be received.

The computer timestamps incoming frames. Serial and Bluetooth delays affect timing, and frames may be lost under high bus load or while sending. The adapter provides no CAN FD, error frames, or reliable Rx/Tx direction. This feature was tested with a simulated serial adapter.

### Vector I/O

**Settings > Vector I/O Configuration…** configures the CH5 pins of a VN1640 or VN1640A. In **Overview**, select an adapter discovered by the Vector XL Driver or enter its serial number manually. The cycle time is configurable from 1 to 100 ms. In **Pin configuration**, you can enable and name the analog input, both digital inputs, and the digital output individually.

**OK** generates a separate DBC for the enabled pins and loads it into the current configuration. The device, pin, and cycle settings are saved in the `.canconfig`. This dialog provides configuration and DBC definitions. Cyclic hardware sampling and output are outside its current scope.

### Shelly The Pill

**Settings > Shelly The Pill…** adds a Shelly The Pill with the Analog 0–30 V add-on as an input of the live recording: the analog input (`voltmeter:200`, 0–30 V) and both digital inputs (`input:201`, `input:202`). The dialog has the IP address of the Pill, **Check device** (shows firmware and current values), **Set up Pill** (sets the mode `analog_in` with two digital inputs if the Pill is configured differently), the report threshold of the analog input (0.05–5 V; the Pill does not report smaller changes), and a check box with the environment variable name for each input.

![Shelly The Pill dialog](Screenshots/en/shelly.png)

Without a CAN device, choose the interface **No CAN interface** under **Settings → CAN interface…**.

**OK** creates a DBC `Database/Shelly/Shelly-Pill-<configuration>.dbc` with the environment variables (digital ones with the values Low/High) and loads it into the configuration; the settings are saved in the `.canconfig`. While the live recording runs, CANtrix connects to the Pill over WebSocket (`ws://<IP>/rpc`), reads the current values and then receives every change. The values appear in the Trace Viewer as environment variables, in the graph, in linked panels, and for the triggers of the Logic Analyzer and the oscilloscope. The connection status is shown in the status overview (row "Shelly"); if the connection drops, CANtrix reconnects every 2 s.

The time stamp of a change is the measurement time of the Pill (`ts`, clock via NTP), so the Wi-Fi delay (measured 20–130 ms) does not count. If the Pill's clock differs from the PC's by more than 2 s, the reception on the PC counts instead; the same applies to the first values after connecting. The Pill reports digital inputs immediately (even bouncing within 10–30 ms), the analog input at most once per second. A Pill with a password is not supported.

### TRACE32 variables

In the live state the Trace Viewer can also read variables of a running Lauterbach TRACE32 debugger and show them in the trace table ("Rows ▾ > TRACE32 (live only)" in the title row of the trace area, settings under "Settings > TRACE32…").

**Requirements**

- Python 3.7 or newer (the package `lauterbach-trace32-rcl` does not run with Python 3.6; error "future feature annotations is not defined").
- The package for the remote API: `pip3 install --user lauterbach-trace32-rcl` (Windows: `py -3.11 -m pip install lauterbach-trace32-rcl`). For source runs, the `Batch/01` setup scripts also install the TRACE32 RCL library. Newly built apps and executables bundle it.
- A running TRACE32 debugger with an active connection to the target.

**Configuring TRACE32**

TRACE32 must offer the remote control (RCL) over TCP. In the TRACE32 configuration (`config.t32`) check or add:

```
RCL=NETTCP
PORT=20000
```

Host and port in the dialog must match; for a local connection use `localhost` and port 20000. The target must be readable in the desired state. Whether variables can be read while the program is running depends on the target and the TRACE32 configuration; if necessary, choose the matching memory access setting for the controller in TRACE32.

**Entering and reading variables**

1. Switch on "Rows ▾ > TRACE32 (live only)". Without variables the dialog opens, otherwise use "Settings > TRACE32…".
2. Enter host, port, variables (one per line or comma separated, e.g. `Status_st.externalTemperature_f32`) and the polling interval in milliseconds (default 100).
3. Start the recording in the main window (data source "Live"). Values are read only while recording.

Use **Open watch file…** to add `VAR.ADDWATCH` entries from a `.cmm` file to the existing variable list. During recording, the TRACE32 row shows connection status with a gray, green, or red indicator.

**OK** creates an additional DBC in the folder `Database/TRACE32` for the imported symbols and loads it into the current configuration. The file is named after the configuration (`TRACE32-Watch-<name>.dbc`, likewise `Database/VectorIO/Vector-IO-<name>.dbc` for Vector I/O) and is replaced on every change; manual edits are lost then. Saving under another name creates a file of its own. The DBC defines readable environment variables with the `TRACE32_` prefix. If a DBC name is adjusted, its comment contains the original symbol name. During live recording, successful reads update the environment variables in the Trace Viewer and any panels bound to them. ASC export includes the recorded values.

TRACE32 must resolve variable names in the loaded symbol set. The Trace Viewer reads scalar values directly and shows symbols that can only be read as memory as a list of bytes. A C preprocessor macro (`#define`) is readable only if there is a corresponding symbol in target memory.

**Display**

When a value changes, a row is created (green, "T32" in the column ID, the value in the column Data). In the overview each variable has one row with its last value and the number of changes. The time is based on polling and not synchronous to the CAN frame.

**Troubleshooting**

- Connection error in the status line: check the RCL configuration, host, port and firewall.
- "ERR: …" as value: check the expression or symbol; for a structure enter a single field.
- No CAN reception: check the Vector driver, device, channel and bit rate (see Installation and "Settings > CAN interface…").

## Tools

The menu "Tools" and the toolbox icon in the header open further windows for sending, measuring and recording.

### Generator

"Tools > Generator" (or the icon in the header) opens the window "CAN Generator" for sending CAN messages. "Add message" opens a selection of the messages of the database (search field, multiple selection); the entry gets their ID and length, the data is 0. "Empty message" creates a free entry (directly without a database). A right click on a frame row of the trace table ("Add to generator"; also on a signal row below it) takes over ID and data of the frame. The ID is shown as `0x…`; input with or without `0x` is read as hexadecimal. Each entry has:

- ID and data (hexadecimal). If the ID is in the database its name is shown, and "Signals…" opens a dialog in which the physical values of the signals are entered (a selection for value tables); the data is calculated from them. IDs above 0x7FF are sent as extended frames, more than 8 bytes as CAN FD (needs the CAN FD mode under "Settings > CAN interface…").
- "Send" sends once. With a key (a character or a name such as `F5`, `space`) the message is sent when the key is pressed in the window (not while the cursor is in an input field).
- "Cyclic" sends repeatedly at the set interval (period, unit ms); "Stop cyclic sending" stops all of them. An error ends cyclic sending.

Messages are sent over the connection of the recording: choose the data source "Live" and press "Start". The entries (without the state "cyclic") are saved in the configuration; nothing sends on its own.

### Logic Analyzer

"Tools > Logic Analyzer" opens a window laid out like PulseView: the time axis on top, below it one row per channel.

Recording uses a USBtingo, a sigrok-pico or a Saleae Logic (field "Device"). The recording is stored as a Sigrok file (`.sr`). "Test connection" checks whether the chosen device can be reached: for the USBtingo as under "Settings > CAN interface…" (find and open the device), for the sigrok-pico the port and the identification of the firmware (with the number of channels), for the Saleae Logic the connection to Logic 2 and the devices it reports.

| Device | Channels | Needs |
|---|---|---|
| USBtingo | the CAN RX line, with CAN decoding | `python-can`, `python-can-usbtingo`, on macOS libusb |
| sigrok-pico | up to 21 digital and 3 analog, any signals | `pyserial` (no sigrok-cli) |
| Saleae Logic (Logic 8, Logic Pro 8, Logic Pro 16) | up to 16 inputs, each digital and analog, any signals | `logic2-automation` and the running Logic 2 software |

- **Recording:** the red dot starts and the red square stops the recording; it is then shown.
- **Trigger:** The flash icon opens a window to choose a CAN signal or an environment variable of the database (with search), a condition (`==`, `!=`, `<`, `>`) and a value (number or text of the value table). "Arm" then waits for the live data (data source Live with a running recording in the Trace Viewer, values of BLE Monitor and TRACE32); when the condition is met for the first time, the Logic Analyzer starts recording and the trigger switches off. While it is armed the icon is highlighted; "Trigger off" in the window switches it off. Armed triggers are also shown in the status overview and in "Measurement > Trigger" of the main window. The setting is saved, the armed state is not. Signals are matched by CAN ID only, the CAN channel of the database is not taken into account.
- **USBtingo:** samples the level of the CAN RX line (like "USBtingoGUI > Logic"). If a live recording with the USBtingo is already running, its connection is shared, otherwise the window opens the USBtingo itself.
- **CAN decoding (USBtingo only):** below the level are the individual bits (`CAN: Bits`, stuff bits blue) and the CAN fields (`CAN: Fields`: ID, control bits, data bytes `DB`, CRC, ACK, EOF; also CAN FD with bit rate switching). The CRC is shown but not checked. Bit rate, CAN FD and data rate (default from "Settings > CAN interface…") control the decoding; a change decodes again. At least 4 samples per bit are needed.

**sigrok-pico**

A Raspberry Pi Pico with the firmware sigrok-pico (github.com/pico-coder/sigrok-pico), connected by USB. With it the window is a general logic analyzer for any signals; there is no CAN decoding.

**Caution:** all inputs of the Pico, the analog ones too, tolerate 3.3 V only. If a source delivers 5 V (e.g. the RXD output of many CAN transceivers), a level shifter or voltage divider is required. Ground must be connected.

| Channel | Pin of the Pico |
|---|---|
| D2 to D22 (digital) | GP2 to GP22 |
| A0 to A2 (analog, 0 to 3.3 V, 7 bit) | GP26 to GP28 |

- **Port:** "Auto" finds the Pico itself, otherwise select or enter the serial port.
- **Channels…:** selects the channels to record, per group also "All" or "None". D2 is preset.
- **Labels:** the text field next to each channel (in the "Channels…" window) gives it a name, e.g. "SCL". It is shown on the left of its row, can also be changed after recording and is saved with the configuration. In the saved `.sr` file the channel is then called e.g. "D2 SCL" (in PulseView too).
- **Analog channels:** with 1, 2 or 3 analog channels the sample rate is at most 400, 240 or 160 kHz, for the digital channels too; a higher choice is limited to this.
- **Overflow:** the Pico sends the data over USB while it is recording. If there is too much (high sample rate, many changing channels, frequent level changes) it aborts; the recording up to that point is shown with a note. D2 to D5 without analog channels produce the least data.
- **Length:** very long recordings are truncated (with 21 channels after about 24 million samples). When stopping, the last fraction of a second may be missing.

**Saleae Logic**

A Logic 8, Logic Pro 8 or Logic Pro 16 from Saleae. CANtrix does not talk to the device directly but controls the Saleae software Logic 2 through its automation interface. As with the sigrok-pico, the window is then a general logic analyzer; a recording can still be decoded as CAN (see "Files").

- **Preparation:** install and start Logic 2, enable automation under "Preferences" (port 10430) and install `logic2-automation`. Logic 2 must be running during the recording, on the same computer.
- **Channels…:** D0 to D15 (digital) and A0 to A15 (analog). Every input can be recorded digital and analog at the same time (Logic 8 and Logic Pro 8: channels 0 to 7). Labels as with the sigrok-pico.
- **Threshold (V):** switching threshold of the digital inputs (1.2, 1.8 or 3.3 V; Logic Pro 8 and Logic Pro 16 only). "Auto" leaves it unchanged.
- **Sample rate:** applies to the digital channels; "Auto" = 50 MHz. Logic 2 accepts only the rates it offers for the chosen channels; otherwise CANtrix takes the next lower one and says so. The analog channels get the highest rate Logic 2 accepts.
- **Procedure:** Start begins a recording without time limit in Logic 2, Stop ends it; then Logic 2 exports the raw data and CANtrix shows it. Without a connected device CANtrix uses the simulation of Logic 2 (with a note), so the procedure can be tried without hardware.
- **Length:** very long recordings are truncated (at most 200 million samples per channel, about 500 MB in total). For CAN a sample rate of about ten times the bit rate is enough.
- Only tested against a simulated automation interface, not with Logic 2 and a real device.

**Operation and files**

- **Sample rate:** applies to the next recording. "Auto" chooses about ten times the bit rate or data rate for the USBtingo, 5 MHz for the sigrok-pico (with analog channels the highest possible rate) and 50 MHz for the Saleae Logic.
- **Zooming and panning:** the mouse wheel zooms, dragging pans (also Shift+wheel and the scroll bar), a double click on a bit or field zooms to it. "Show all" shows the whole recording.
- **Many channels:** scroll vertically with the scroll bar on the right or the mouse wheel over the channel names.
- **Reading values:** hovering over a bit, a field or an analog channel shows its meaning or voltage and the time in the status bar.
- **Cursors:** the cursor icon in the title row shows two cursors A (red) and B (yellow). Drag them with the mouse; they snap to edges of the digital channel under the pointer. A right click moves cursor A or B to that place. The title row shows the times of A and B, their distance Δt and 1/Δt (e.g. bit time and bit rate). Whether the cursors are shown is saved with the window.
- **Export as environment variables:** the export icon in the title row adds chosen channels to the trace. In the dialog tick the channels and set their variable names (suggested `LA_<label or channel>`), the range (whole recording, visible part or between cursors A and B), for analog channels the minimum change in V (smaller fluctuations are left out) and the start of the measurement. Digital channels become variables with the value 0/1 (value table Low/High) at every edge, analog channels voltages in V. CANtrix writes an ASC file containing only these values to `Traces/LogicAnalyzer` and the variables to the generated database `Database/LogicAnalyzer/Logic-Analyzer-<configuration>.dbc` (variables already in it are kept), adds both to the configuration and switches on "Rows ▾ > Environment variables" in the Trace Viewer. The start of the measurement aligns the export in time with the other traces: it is known for own recordings; for opened files it is estimated from the modification date and should be checked in the dialog. Times in ASC have a resolution of 1 µs.
- **Files:** the open icon loads a Sigrok file (`.sr`, also with several digital and analog channels) a capture saved with Logic 2 (`.sal`, e.g. from a Logic Pro 16) or an export of Saleae Logic 2 ("Export Raw Data"): for binary files choose one of the files `digital_N.bin`/`analog_N.bin` (all files of the folder are read), for CSV `digital.csv` or `analog.csv` (the other one is read too if it is in the same folder). Decoding takes place only while the device USBtingo is selected; if the file has several digital channels, "CAN channel" sets the decoded one. If the file contains channel labels, they are taken over. The save icon saves the recording to a place of your choice as a Sigrok file, for the sigrok-pico and Saleae Logic with the current labels.
- **Logic 2 exports:** digital channels are stored there as edge times, analog ones with their own sample rate. CANtrix puts all channels on one common sample rate: for binary files of version 1 the recorded rate, otherwise a grid on which all edges lie exactly (at least 10 MHz, so that CAN can be decoded); analog values hold until the next value. The binary formats version 0 and 1 are read.
- **Logic 2 captures (`.sal`):** Saleae does not document this format, and it may change with new versions of Logic 2. CANtrix reads the digital channels itself (worked out from Logic 2 with `meta.json` version 15), together with channel names, sample rate and start time. Analog channels and files CANtrix does not understand are opened through the Logic 2 automation (package `logic2-automation`, Logic 2 must be running) and read from its export; if that fails, the analog channels are missing and a note says so.
- **Choose range:** if a Logic 2 capture or export is too long for the memory at full sample rate (at most 500 MB, e.g. 0.8 s at 100 MHz with 6 channels), CANtrix asks before loading which part is loaded. The dialog shows the whole recording as an overview (per channel where edges are, for analog channels where the value changes) with a window you can move with the mouse; start and length can also be typed in, "First edge" jumps to just before the first edge. The start time of the recording is carried along for the chosen part (important for the export into the trace). When a recording with the Saleae Logic is saved after recording there is no dialog: a recording that is too long then starts shortly before the first edge.

### BLE Monitor

"Tools > BLE Monitor" shows the received Bluetooth Low Energy advertising packets: time, address, name, RSSI, TX power, manufacturer (company ID) and data. This needs `bleak` (`pip3 install --user bleak`); no CAN interface is required.

- **Scanning:** the triangle starts and the square stops the scan. With "Duration (s)" it ends on its own (empty = until stopped). "Passive scan" is not available on macOS and not on every system.
- **View:** "Devices" shows one row per address with the latest packet and the count, "Packets" every packet (at most 2000 rows). Clicking a row shows all of its data below. A right click on a row takes the packet's address, name or service UUID into the filter.
- **Filters:** name, address and service UUID as part of the text, company ID (e.g. `0x004C`) and minimum RSSI. For the name you can also pick one of the names found from the list; `-` shows the devices without a name. "Changes only" shows a device again only when its data changes.
- **Explanation:** the column next to the data and the area below describe what the data contain, as far as the format is known: Apple (e.g. Nearby Info, Handoff, Find My, AirPods), iBeacon, Microsoft, Eddystone, and well-known Bluetooth services. Apple does not publish its format; these statements are based on reverse engineering and can be incomplete or wrong. Encrypted content cannot be read; for unknown data the column stays empty.
- **Saving:** writes the filtered packets as CSV (separator `;`). The latest 20000 packets are kept.
- **Environment variables:** a right click on a row creates environment variables for the device, one by one or all: `Address_RSSI`, `Address_Name`, `Address_TX_Power` and `Address_Anzahl` (count). Only the first 10 characters of the address go into the name (special characters become `_`, a leading digit gets a `_` in front); if two addresses start alike, the second device gets `_2` behind the address part. A check mark shows that the variable exists; clicking it again removes it. CANtrix writes them to `Database/BLE/BLE-Monitor-<configuration>.dbc` and adds the file to the databases; save the configuration to keep it.
- **Live:** starting a scan switches CANtrix to the data source "Live". It stays there when the scan ends.
- **Live values:** while scanning, the variables receive the values of the packets (independent of the filters; the count starts when the list is cleared). With the data source "Live" they are shown by the Panel Viewer and the Trace Viewer (table with "Rows ▾ > Environment variables", graph; value changes only). The signal selection of the graph offers all environment variables of the databases there, also before their first value. Start is not needed; it clears the recording as usual.
- **macOS:** a device UUID is shown instead of the MAC address. On the first scan Bluetooth has to be allowed (System Settings > Privacy & Security > Bluetooth).

### Oscilloscope

"Tools > Oscilloscope" controls an oscilloscope over LAN or USB via VISA: fetch and save the screen image, start and stop the acquisition, read and change settings, query measurements and send single SCPI commands. This needs `pyvisa` (chapter "Installation"); no CAN interface is required. The model is recognized from `*IDN?` when connecting, even if the device adds a suffix to the model name. The USB oscilloscopes Hantek 6022BE and PicoScope 2000 are accessed without VISA (see below).

**Supported models** (models whose number ends in 2, e.g. DSOX4022A or RTB2002, have 2 channels, the others 4; the window shows only as many channel cards as the device has):

- **Keysight InfiniiVision 4000 X:** DSOX4022A, DSOX4024A, DSOX4032A, DSOX4034A, DSOX4052A, DSOX4054A, DSOX4104A, DSOX4154A and the MSOX models of the same names (MSOX4022A … MSOX4154A). Two WaveGens (option).
- **Keysight InfiniiVision 3000 T:** DSOX3012T, DSOX3014T, DSOX3022T, DSOX3024T, DSOX3032T, DSOX3034T, DSOX3052T, DSOX3054T, DSOX3102T, DSOX3104T and the MSOX models of the same names. One WaveGen (option).
- **Keysight InfiniiVision 6000 X:** DSOX6002A, DSOX6004A, MSOX6002A, MSOX6004A. Two WaveGens (option).
- **Rohde & Schwarz RTB2000:** RTB2002, RTB2004.
- **Rohde & Schwarz RTM3000:** RTM3002, RTM3004 (additionally the coupling "DC 50 Ω").
- **Rohde & Schwarz RTA4000:** RTA4004 (additionally the coupling "DC 50 Ω").
- **Hantek 6022BE:** 2 channels, USB (see "Hantek 6022BE" below).
- **PicoScope 2000:** 2204A, 2205A, 2206B, 2207B, 2208B; 2 channels, USB (see "PicoScope 2000" below).

Only the DSOX4024A has been tested with real hardware. The other Keysight models use its commands, the Rohde & Schwarz models the commands of the RTB2004 from its manual; single settings may differ. On the MSO models only the analog channels are shown (no digital channels). Measurements and "Save configuration…/Load configuration…" are available on Keysight devices only. Not supported are, among others, Keysight InfiniiVision 1000 X and 2000 X, Keysight Infiniium, the Rohde & Schwarz series HMO, RTC1000 and MXO as well as RTE/RTO.

- **Connect:** enter an IP address or a complete VISA address (e.g. `TCPIP0::192.168.1.100::inst0::INSTR` or `USB0::…::INSTR`), choose the backend and click "Connect". `@ivi` uses an installed VISA (Keysight IO Libraries, NI-VISA; recommended for USB), `@py` works for LAN without a vendor VISA. "Search devices" lists the VISA devices found and enters the first one (USB preferred). For USB on the Rohde & Schwarz devices set the USB mode **USB TMC** on the device. "Timeout (s)" applies to every query (1–120 s); after a transfer error the connection is closed.
- **Demo mode:** "Start demo" with the model next to it shows the window without a device and without VISA (synthetic image, simulated settings and measurements). There is one model per series and number of channels to choose from.
- **Screen:** "Refresh image" fetches the current device image, "Auto image" repeats this every 1, 2, 5 or 10 seconds (single images, no video). Below it one knob per channel: dragging, a click on − / + or the arrow keys change the prepared V/div value, "Apply" sends it. A click on the channel title opens the settings of the channel. A new window is large enough for the whole image; a double-click on the image fits the window size to the image again (e.g. after making it smaller or with a device with another image size).
- **Device:** "▶ Run", "■ Stop", "Single" and "Auto Scale" act directly on the device; they do not show the acquisition state.
- **Trigger:** "Trigger…" opens the same window as in the Logic Analyzer (CAN signal or environment variable of the database, condition `==`, `!=`, `<`, `>`, value), plus the action: "Single" (default), "Run", "Stop" or "Force trigger". "Arm" waits for the live data (data source Live with a running recording, BLE Monitor, TRACE32); when the condition is met for the first time, the window sends the command to the device and the trigger switches off. While it is armed the button reads "⚡ Trigger" and is highlighted. If another device command is running (e.g. "Auto image"), it waits up to 5 s for it; without a connection the status line only reports the hit. Because of the transfer through VISA the command reaches the device a few milliseconds after the CAN message.
- **Settings:** choose a group (Horizontal, Trigger, Edge trigger, Channel 1–2 or 1–4 and on Keysight devices also Pulse width trigger, Acquisition, Display, Cursor, Math, WaveGen, Voltmeter), "Read from device", change values and "Apply". Only changed fields of the chosen group are sent, then read back. Numbers may have SI prefixes (`500m`, `20 us`, `1.5 MHz`). "Trigger" and "Edge" open the group and read it right away. "Save configuration…/Load configuration…" keeps the complete device setup as `.oszsetup` (Keysight only).
- **Measurements** (Keysight only): frequency, period, peak–peak, minimum and maximum of the chosen channel; also "Trigger level to 50 %" and "Clear persistence".
- **SCPI:** sends one command per call (no semicolon); queries with `?` show the answer, binary IEEE blocks can be saved to a file.
- **Save:** "Save PNG + TXT" writes the screen image and a text file with the device identity, time base, trigger, the basic settings of all channels and the binary setup block (Base64) to the storage location (default `~/Pictures/Oszilloscope`) in the subfolder `Screenshots_<date>`.

**Hantek 6022BE.** The 6022BE is a simple USB oscilloscope (2 channels, 8 bit, up to 48 MS/s) without its own display and without SCPI. CANtrix reads the samples and draws the curves itself; trigger, time base, scaling and measurements are computed from the samples.

- **Requirements:** `libusb1` (installed with `python-can-usbtingo`, otherwise `pip3 install --user libusb1`) and libusb (macOS: `brew install libusb`; on Windows install the driver **WinUSB** for the device once with Zadig). Also the firmware `fx2lafw-hantek-6022be.fw` from sigrok: the device loses its firmware when unplugged, CANtrix loads it when connecting. It is looked for in an installed PulseView app and in the firmware folders of sigrok; if it is not found, CANtrix asks for the file and remembers it. The firmware comes with PulseView (sigrok.org) or in the package `sigrok-firmware-fx2lafw`.
- **Connect:** "Search devices" finds the device and enters `HANTEK6022BE` as the address (it can also be typed in), then "Connect". Loading the firmware takes a few seconds.
- **Acquisition:** "▶ Run" fetches pictures continuously, "■ Stop" stops, "Single" waits for a trigger edge and stops afterwards, "Refresh image" fetches a single picture. Above the picture are the state (Running/Stopped, Triggered, Untriggered, Waiting for trigger), the sample rate and the time.
- **Settings:** Horizontal (time / division 100 ns–200 ms, sample rate "Auto" or 100 kS/s–48 MS/s), Trigger (sweep Auto/Normal), Edge trigger (source, slope, level) and per channel display, probe factor, V/div and offset. CANtrix chooses the gain of the device (±5 V, ±2.5 V, ±1 V, ±0.5 V at the input) from V/div and offset. The trigger is in the middle of the picture. "Auto" chooses the highest sample rate up to 16 MS/s at which the picture has at most 524,288 samples per channel; from 24 MS/s on USB 2.0 is not fast enough for both channels, samples may then be missing.
- **Auto Scale, Trigger level to 50 %, Force trigger** and the **measurements** (frequency, period, peak–peak, minimum, maximum of the last picture) are available here too. No SCPI, no "Save/Load configuration", no AC coupling (the 6022BE is always DC coupled), no calibration (the zero point may be off by a few steps).
- **Save:** "Save PNG + TXT" writes the picture, a text file with the settings and a CSV file with all samples of the picture in volts.
- **Demo:** the model "6022BE" in the demo mode shows a 1 kHz square wave and a 2.5 kHz sine and uses the same code paths as the device.

Not yet tried with a real 6022BE (only with an emulated device).

**PicoScope 2000.** The PicoScopes 2204A and 2205A (driver `ps2000`) as well as 2206B, 2207B and 2208B (driver `ps2000a`) are USB oscilloscopes with 2 channels and 8 bit without their own display. As with the Hantek, CANtrix draws the curves itself; here, however, the device triggers (hardware trigger in the middle of the picture).

- **Requirements:** the drivers from Pico Technology: the PicoSDK or PicoScope 7 (picotech.com), which includes the drivers. They are looked for in the folder of the PicoSDK (macOS: `/Library/Frameworks/PicoSDK.framework`, Windows: `Program Files\Pico Technology\SDK\lib`, Linux: `/opt/picoscope/lib`), in an installed PicoScope app and in the library folders of the system; another folder can be given with the environment variable `PICOSDK_LIB`. No Python packages are needed. PicoScope 7 must not be connected to the device at the same time.
- **Connect:** "Search devices" finds a connected PicoScope and enters `PICOSCOPE` as the address (it can also be typed in), then "Connect". CANtrix reads the model from the device.
- **Acquisition and settings** as with the Hantek: "▶ Run", "■ Stop", "Single", "Refresh image"; Horizontal (time / division from 10 ns), Trigger (sweep Auto/Normal), Edge trigger (source, slope, level) and per channel display, probe factor, V/div, offset and **coupling DC/AC**. CANtrix chooses the input range of the device (±50 mV to ±20 V) from V/div and offset, and the sample rate as high as the picture width and the memory of the device allow (2204A/2205A have only a few thousand samples, so less resolution at slow time bases). In the sweep "Auto" the driver triggers by itself after 100 ms without an edge.
- **Auto Scale, Trigger level to 50 %, Force trigger, measurements and saving** (picture, text file, CSV with all samples) as with the Hantek. No SCPI, no "Save/Load configuration", no signal generator.
- **Demo:** the models "2204A" and "2206B" in the demo mode emulate the two drivers (time bases, memory depth, trigger) and show the same signals as the Hantek demo.

Not yet tried with a real PicoScope and the real PicoSDK (only with an emulated driver).

## Plugins

Plugins are Python scripts. They can be in the folder `Plugins` (also in subfolders) or in any other folder. The configuration saves scripts from `Plugins` with a relative path and all others with the full path; on another computer these are only found under the same path.

### Setup

In "Plugins > Configure plugins…" (tab "Plugins" of the window "Configuration") you choose a script and give it a name. Optionally arguments can be given (e.g. `--serve`).

The **mode** determines what the script gets:

- **Pass the trace:** the path of the loaded trace as its last argument, or in place of `{trace}` in the arguments.
- **Live mode:** the messages of the running recording (data source "Live") and the argument `--live`.
- **Without trace:** only the given arguments.

### Plugins and configurations

Plugins belong to their configuration (`.canconfig`), so every configuration has its own plugins. Changes apply right away and are stored in the file with "Save configuration". The plugins of the current configuration are listed in the menu "Plugins" and in the status window.

### Running

The script runs in its own folder, and its output appears in a window of its own.

### Live mode

The script is started once and reads one ASC line per message from standard input (CAN FD messages as `CANFD` lines).

- If a recording is already running, the messages recorded so far come first, then every new one. Otherwise the plugin waits until a recording runs.
- Stop (or the waste bin icon in the Trace Viewer) ends the input so that the script can finish. A new recording needs a new start of the plugin.
- If a CAN channel is selected, the plugin only gets that one. The selection at the start of the plugin counts.
- Very long recordings no longer hold their oldest messages; the output window says so. It keeps the last 20,000 lines.
- Output lines may be coloured with ANSI codes, e.g. `ESC[31m` (red) up to `ESC[0m`.

The script has to support live mode: evaluate `--live`, read `sys.stdin` line by line and write its output right away.

### OBD trouble codes

`Plugins/OBD_DTC.py` reads the fault memory of a vehicle of any make over OBD-II. It needs the package `python-OBD` (`pip3 install --user obd`, also installed by the scripts under `Batch/01`) and an ELM327-compatible adapter (e.g. OBDLink MX+, ELM327 over USB or Bluetooth) on the OBD socket with the ignition on. Set it up under "Plugins > Configure plugins…" with script `OBD_DTC.py` and mode **Without trace**. The plugin opens its own window.

- **Connect:** port and baud rate start as "Automatisch" (automatic), so does the protocol. **Demo** shows sample data without an adapter.
- **Trouble codes:** stored (mode 03), pending (mode 07) and permanent (mode 0A) codes, for each control unit that answers (engine, transmission, …). The description of generic codes (P0xxx, P2xxx, U0xxx, …) comes from python-OBD; the window also shows the area according to the structure of the code. Manufacturer-specific codes (P1xxx, B1xxx, C1xxx, U1xxx, …) have no general description.
- **Vehicle and status:** VIN with make and model year, calibration IDs, malfunction indicator lamp (MIL), distance and time with MIL or since clearing, readiness of the emission monitors and the freeze frame (operating values when the code was stored).
- **Fehler löschen…** (clear codes, mode 04) clears stored and pending codes, the freeze frame and the readiness after a confirmation. Permanent codes stay.
- **Bericht speichern…** (save report) writes everything to a text file.

Only the emission-related control units can be reached over OBD-II. Airbag, comfort or body control units need the manufacturer's diagnostics. The plugin window is in German. It was tested with an ELM327 emulator and in demo mode, not yet on a vehicle.

## Supported database formats

Database Editor, Trace Viewer and Panel Viewer use the database opened in the main window. The format is detected from the file extension; files up to 100 MB are read.

| Format | File extension | Access |
| --- | --- | --- |
| Vector DBC | `.dbc` | read and write |
| AUTOSAR ARXML | `.arxml` | read and export |
| HTML message catalogue | `.html`, `.htm` | read |

### Vector DBC (`.dbc`)

- Messages (`BO_`) with ID, length and sender.
- Signals (`SG_`) with start bit, length, byte order (Intel/Motorola), signedness, factor, offset, minimum, maximum, unit, receivers and multiplexing.
- Comments on messages and signals (`CM_`) and value tables (`VAL_`).
- Environment variables (`EV_` with access type, nodes, comment and value table), which the Database Editor shows and edits and the Panel Viewer uses e.g. for the I/O of a VN1600.

### AUTOSAR ARXML (`.arxml`)

- CAN frames via their frame triggerings, with ID, length, bus (communication cluster), sending and receiving ECUs and description.
- Signals from the I-signal I-PDUs, with start position, length, byte order, data type, limits, unit and description.
- Linear conversion (factor/offset) and value texts from the compu methods.

### HTML message catalogue (`.html`, `.htm`)

- Exported message catalogues with one section per frame (bus, ID, length, senders, receivers).
- Signals with position, data type, range, unit, scaling and computation as well as value texts.
- Also the compressed variant with embedded packed data.

### Notes

- Several databases can be loaded at the same time, also mixed from DBC, ARXML and HTML (see "Databases").
- Signals show the real value (factor and offset of the database; with an HTML message catalogue the offset is read from the computation, e.g. `PH = (DEC - 100.0)`). In the trace table the raw value in hex follows the value, e.g. `22 °C (0x7A)`; the graph shows the real value.
- For decoding, the databases are linked to the frames of the trace via the CAN ID (standard and extended); a database with a CAN channel only to frames of this channel. If an ID is in several databases for all channels, the first one in the list wins.

## Supported trace formats

The Trace Viewer and the Panel Viewer read the following formats. The format is detected from the content of the file, not from its extension (e.g. `.log` from candump or BUSMASTER). None of the formats needs python-can.

| Format | File extension | Access |
| --- | --- | --- |
| Vector ASC | `.asc` | read and write |
| Vector BLF | `.blf` | read and write |
| ASAM MDF4 | `.mf4`, `.mdf` | read and write |
| PEAK PCAN-View | `.trc` | read and write |
| BUSMASTER | `.log` | read and write |
| Linux candump | `.log` | read and write |
| SLCAN/Lawicel | `.txt` | read and write |
| PCAP/PCAPNG (SocketCAN) | `.pcap`, `.pcapng` | read and write |
| Intrepid Vehicle Spy | `.vsb` | read |
| CSV (also SavvyCAN/GVRET, python-can) | `.csv` | read and write |
| python-can SQLite | `.db` | read |

### Vector

- **ASC** (`.asc`): CAN and CAN FD, also environment variables (`ev NAME = value`) as well as status and error lines.
- **BLF** (`.blf`): binary format of CANalyzer/CANoe, also compressed; CAN and CAN FD.

### ASAM MDF4 (`.mf4`, `.mdf`)

- CAN bus logging according to ASAM (`CAN_DataFrame`, e.g. from Vector, python-can or asammdf).
- Or simple channels `ID`/`CAN_ID`, `DLC` and `DataBytes`.
- Also compressed. MDF 3 is not supported.
- Signal logging without CAN frames (only decoded signals with a time channel, e.g. from CANape): each numeric signal appears like an environment variable ("Rows ▾ > Environment variables" in the trace table, signal selection "Environment variables" in the graph). Text and array channels are skipped, linear conversions are applied.

### Other tools

- **PEAK PCAN-View** (`.trc`): versions 1.0 to 2.1, CAN and CAN FD.
- **BUSMASTER** (`.log`): hexadecimal or decimal, with absolute, relative or system time.
- **Linux candump** (`.log`): format of `candump -l` (`(time) can0 123#11223344`, CAN FD with `##`) and the screen output of candump. The channel is the name of the interface (e.g. `can0`).
- **SLCAN/Lawicel** (`.txt`): lines like `t1238112233445566778899AA` with an optional timestamp in milliseconds; without timestamps each line counts as 1 ms.
- **PCAP/PCAPNG** (`.pcap`, `.pcapng`): SocketCAN captures, e.g. from Wireshark or tcpdump.
- **Intrepid Vehicle Spy** (`.vsb`): binary format (`icsbin`, version 0x104) of neoVI/ValueCAN; CAN and CAN FD, Rx/Tx, start of measurement from the hardware time. Read only, no saving.

### CSV (`.csv`)

- Header line with columns for time, ID and data, optionally channel, direction and DLC.
- Separated by comma, semicolon or tab.
- Also the CSV format of python-can.
- Also SavvyCAN/GVRET CSV (`Time Stamp,ID,Extended,Dir,Bus,LEN,D1,…`): time in microseconds, bus counts from 0 (becomes channel 1…).
- **python-can SQLite** (`.db`): capture of python-can's `SqliteWriter` (table `messages`); one channel only, no direction.

### Notes

- Remote frames are skipped. Turn on **CAN errors** to see recognised error frames in the trace table.
- For formats with absolute clock time (candump, PCAP, CSV) the time starts at 0 with the first frame.
- ASC can contain environment variables, status lines, and CAN errors. Numeric MDF4 signal channels also appear as environment variables.
- The start of measurement for the absolute time comes from: ASC (`date` line, also with am/pm or as `2026-04-01 04:32:56 +0000`), BLF and MDF4 (file header), TRC (`$STARTTIME`), BUSMASTER (start date in the header) as well as candump, PCAP and CSV (Unix time, converted to local time). SLCAN has none.
- Negative timestamps in ASC traces are read.

### Saving a trace

Use **Save as…** (floppy disk icon) in the Trace Viewer to export to a writable format from the table above. For `.log`, the selected file type determines whether to write BUSMASTER or candump. BUSMASTER is the default for `.log`.

Use **right-click → Copy to clipboard** to copy the same export as Vector ASC text. Select a time range using the two orange markers on the main window’s time slider.

- Export includes all CAN channels regardless of the table filter. With multiple traces, it exports the combined trace. If a time range is selected, the exported range starts at 0 s.
- ASC keeps environment variables and CAN errors. A trace with environment variables and no CAN frames can be saved as ASC.
- Extended IDs are detected by their size (above 0x7FF).
- CAN FD is kept, also for messages with up to 8 bytes. Messages with more than 8 bytes always count as CAN FD. BUSMASTER, SavvyCAN CSV and python-can SQLite do not mark CAN FD: short CAN FD messages from these sources or saved as BUSMASTER count as classic CAN. CSV stores the mark in the column `fd`.
- Not every format can hold everything: SLCAN knows only one channel; candump, SLCAN and PCAP store no direction (Rx/Tx); BUSMASTER stores times to 0.1 ms, SLCAN to 1 ms.
- Formats with a clock time (e.g. ASC, BLF, candump, PCAP) get the start of measurement of the loaded trace, without one the time of saving.
