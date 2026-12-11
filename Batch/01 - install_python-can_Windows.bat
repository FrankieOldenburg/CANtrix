@echo off
rem Installs the Python packages used by CANtrix (Windows).
rem Start: double-click this file.
rem
rem Installed for the current user with pip:
rem   python-can              CAN interface library: live recording and sending (Trace Recorder, Generator)
rem   python-can-usbtingo     python-can plugin for the USBtingo adapter (recording, Logic Analyzer);
rem                           brings libusb1 (module usb1), also used for the Hantek 6022BE (Oszilloskop)
rem   lauterbach-trace32-rcl  remote API of Lauterbach TRACE32 (reading variables in the Trace Viewer)
rem   pyserial                serial port access: sigrok-pico (Logic Analyzer), OBDLink / ELM327 adapters
rem   obd                     python-OBD: reading OBD-II trouble codes (plugin OBD_DTC.py)
rem   bleak                   Bluetooth Low Energy library (BLE Monitor)
rem   pyvisa, pyvisa-py       VISA access to oscilloscopes over LAN/USB (Oszilloskop window)
rem   Pillow                  smooth scaling of the oscilloscope screen image (optional)
rem   logic2-automation       remote control of Saleae Logic 2 (Logic Analyzer, device "Saleae Logic")
rem Only python-can is required; without one of the other packages only its function is missing.

setlocal

rem Find Python: first the Python launcher "py", otherwise "python".
set "PYTHON="
where py >nul 2>nul && set "PYTHON=py -3"
if not defined PYTHON (
    where python >nul 2>nul && set "PYTHON=python"
)
if not defined PYTHON (
    echo Python was not found.
    echo Please install Python 3 from https://www.python.org/downloads/
    echo and check "Add python.exe to PATH".
    goto :end
)

echo Python used:
%PYTHON% --version
echo.

rem pip: the Python package installer; an up-to-date version avoids installation problems.
echo Updating pip ...
%PYTHON% -m pip install --user --upgrade pip
echo.

rem python-can: access to CAN hardware, e.g. Vector devices. Required, so a failure stops the script.
echo Installing python-can ^(CAN interfaces^) ...
%PYTHON% -m pip install --user --upgrade python-can
if errorlevel 1 (
    echo.
    echo The installation failed.
    goto :end
)
echo.

rem python-can-usbtingo: driver plugin for the USBtingo USB-CAN adapter.
echo Installing python-can-usbtingo ^(USBtingo adapter^) ...
%PYTHON% -m pip install --user --upgrade python-can-usbtingo
if errorlevel 1 (
    echo Note: python-can-usbtingo could not be installed. Only needed for the USBtingo.
)
echo.

rem lauterbach-trace32-rcl: connection to a running Lauterbach TRACE32 debugger.
echo Installing lauterbach-trace32-rcl ^(TRACE32 debugger^) ...
%PYTHON% -m pip install --user --upgrade lauterbach-trace32-rcl
if errorlevel 1 (
    echo Note: lauterbach-trace32-rcl could not be installed. Only needed for TRACE32.
)
echo.

rem pyserial: serial communication with OBDLink / ELM327 adapters.
echo Installing pyserial ^(OBDLink / ELM327 adapters^) ...
%PYTHON% -m pip install --user --upgrade pyserial
if errorlevel 1 (
    echo Note: pyserial could not be installed. Only needed for OBDLink / ELM327.
)
echo.

rem obd (python-OBD): OBD-II trouble codes over ELM327 adapters (plugin OBD_DTC.py).
echo Installing obd ^(python-OBD, plugin OBD_DTC.py^) ...
%PYTHON% -m pip install --user --upgrade obd
if errorlevel 1 (
    echo Note: obd could not be installed. Only needed for the plugin OBD_DTC.py.
)
echo.

rem bleak: receiving Bluetooth Low Energy advertising packets.
echo Installing bleak ^(BLE Monitor^) ...
%PYTHON% -m pip install --user --upgrade bleak
if errorlevel 1 (
    echo Note: bleak could not be installed. Only needed for the BLE Monitor.
)
echo.

rem pyvisa, pyvisa-py and Pillow: access to oscilloscopes (Oszilloskop window).
echo Installing pyvisa, pyvisa-py and Pillow ^(Oszilloskop^) ...
%PYTHON% -m pip install --user --upgrade pyvisa pyvisa-py Pillow
if errorlevel 1 (
    echo Note: pyvisa could not be installed. Only needed for the Oszilloskop window.
)
echo.

rem logic2-automation: recording with a Saleae Logic through the Logic 2 software (Logic Analyzer).
echo Installing logic2-automation ^(Saleae Logic^) ...
%PYTHON% -m pip install --user --upgrade logic2-automation
if errorlevel 1 (
    echo Note: logic2-automation could not be installed. Only needed for recording with a Saleae Logic.
)
echo.

rem Check that python-can can be imported.
echo Check:
%PYTHON% -c "import can; print('python-can', can.__version__, 'is installed.')"
echo.
echo Note: the Vector VN1640A also needs the Vector driver
echo (Vector XL Driver Library). The USBtingo needs no driver of its own.

:end
echo.
pause
endlocal
