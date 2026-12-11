@echo off
rem Erstellt offline aus dem CANtrix ein eigenstaendiges Programm (CANtrix.exe) fuer Windows.
rem Start: Doppelklick auf diese Datei.
rem Ergebnis: dist\CANtrix.exe, eine Kopie liegt im Projektordner (neben Database, Traces, Plugins ...).
rem Die exe liest Datenbasen, Traces, Panels, Plugins und Konfigurationen aus dem Ordner, in dem sie liegt.
rem Voraussetzung: Python und PyInstaller muessen bereits lokal installiert sein.

setlocal
cd /d "%~dp0.."
set "PROJECT=%CD%"

rem Lokales Python suchen; dieses Skript installiert oder aktualisiert keine Pakete.
set "PYTHON="
where py >nul 2>nul && set "PYTHON=py -3"
if not defined PYTHON (
    where python >nul 2>nul && set "PYTHON=python"
)
if not defined PYTHON (
    echo Python wurde nicht gefunden.
    echo Fuer den Offline-Build muss Python bereits installiert sein.
    goto :fail
)

echo Verwendetes Python:
%PYTHON% --version
echo.

rem PyInstaller muss bereits in genau dieser Python-Installation verfuegbar sein.
%PYTHON% -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo.
    echo PyInstaller wurde fuer dieses Python nicht gefunden.
    echo Es wurde nichts heruntergeladen oder installiert.
    goto :fail
)
echo.

rem Zusatzpakete nur einbinden, wenn sie lokal installiert sind.
set "EXTRA="
%PYTHON% -c "import can" >nul 2>nul
if errorlevel 1 (
    echo python-can ist nicht installiert: Der Trace Recorder funktioniert in der exe nicht
) else (
    echo python-can ist installiert und wird mit eingebunden.
    call set "EXTRA=%%EXTRA%% --collect-all can"
)

%PYTHON% -c "import bleak" >nul 2>nul
if errorlevel 1 (
    echo bleak ist nicht installiert: Der BLE Monitor funktioniert in der exe nicht.
) else (
    call set "EXTRA=%%EXTRA%% --collect-all bleak --collect-all winrt"
)

%PYTHON% -c "import pyvisa, pyvisa_py" >nul 2>nul
if errorlevel 1 (
    echo pyvisa ist nicht installiert: Das Oszilloskop funktioniert in der exe nur im Demo-Modus.
) else (
    call set "EXTRA=%%EXTRA%% --collect-all pyvisa --collect-all pyvisa_py"
)
rem python-libusb1 (Hantek 6022BE im Oszilloskop, erst beim Verbinden importiert; bringt libusb mit).
%PYTHON% -c "import usb1" >nul 2>nul
if errorlevel 1 (
    echo python-libusb1 ist nicht installiert: Das Hantek 6022BE funktioniert in der exe nicht.
) else (
    call set "EXTRA=%%EXTRA%% --collect-all usb1"
)

%PYTHON% -c "import saleae.automation" >nul 2>nul
if errorlevel 1 (
    echo logic2-automation ist nicht installiert: Aufzeichnen mit Saleae Logic geht in der exe nicht.
) else (
    call set "EXTRA=%%EXTRA%% --collect-all saleae --collect-all grpc"
)

%PYTHON% -c "import lauterbach.trace32.rcl" >nul 2>nul
if errorlevel 1 (
    echo TRACE32-RCL ist nicht installiert: TRACE32-Funktionen fehlen in der exe.
) else (
    echo TRACE32-RCL ist installiert und wird mit eingebunden.
    call set "EXTRA=%%EXTRA%% --collect-all lauterbach.trace32.rcl"
)
echo.

rem Beispiele (Demo-Dateien, OBD-Plugin, Demo-Konfiguration), nur versionierte Dateien;
rem die exe kopiert sie beim ersten Start in ihren Arbeitsordner (CAN_Workspace.py).
%PYTHON% "%PROJECT%\Sourcen\CAN_Workspace.py" --stage "%PROJECT%\build\Beispiele"
if errorlevel 1 (
    echo Die Beispiele konnten nicht zusammengestellt werden.
    goto :fail
)

echo Die exe wird erstellt ^(das dauert einige Minuten^) ...
if exist "%PROJECT%\build\pyinstaller" rmdir /s /q "%PROJECT%\build\pyinstaller"
%PYTHON% -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name CANtrix ^
    --icon "%PROJECT%\Bilder\CANtrix.ico" ^
    --paths "%PROJECT%\Sourcen" ^
    --add-data "%PROJECT%\README.md;." ^
    --add-data "%PROJECT%\README_en.md;." ^
    --add-data "%PROJECT%\Screenshots;Screenshots" ^
    --add-data "%PROJECT%\Bilder\CANtrix Automotive Analyse Splashscreen.png;Bilder" ^
    --add-data "%PROJECT%\Bilder\CANtrix-Icon.png;Bilder" ^
    --add-data "%PROJECT%\Bilder\CANtrix.ico;Bilder" ^
    --add-data "%PROJECT%\Bilder\CANtrix-Hintergrund.png;Bilder" ^
    --add-data "%PROJECT%\Bilder\Trixie-CANtrix.png;Bilder" ^
    --add-data "%PROJECT%\Bilder\Trixie.png;Bilder" ^
    --add-data "%PROJECT%\Bilder\Vector-IO-Uebersicht.png;Bilder" ^
    --add-data "%PROJECT%\build\Beispiele;Beispiele" ^
    --distpath "%PROJECT%\dist" ^
    --workpath "%PROJECT%\build\pyinstaller" ^
    --specpath "%PROJECT%\build" ^
    %EXTRA% ^
    "%PROJECT%\Sourcen\CANtrix.py"
if errorlevel 1 (
    echo.
    echo Das Erstellen ist fehlgeschlagen.
    goto :fail
)

copy /y "%PROJECT%\dist\CANtrix.exe" "%PROJECT%\CANtrix.exe" >nul
if errorlevel 1 (
    echo.
    echo Die exe konnte nicht in den Projektordner kopiert werden.
    goto :fail
)
echo.
echo Fertig: %PROJECT%\CANtrix.exe
goto :end

:fail
echo.
pause
endlocal
exit /b 1

:end
echo.
pause
endlocal
exit /b 0
