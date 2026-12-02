"""Diagnose: send CAN frames with the USBtingo and show what its M_CAN controller reports.

Usage: python3 Sourcen/usbtingo_send_test.py [bitrate] [data_bitrate] [--id 0x190] [--loopback] [--tdco N] [--no-send]
Sends 1. classic CAN 8 bytes, 2. CAN FD 64 bytes without BRS, 3. CAN FD 64 bytes with BRS.
"""
import os
import sys
import time

import can

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from CAN_TraceRecorder import _register_usbtingo  # noqa: E402

LEC = {0: "kein Fehler", 1: "Stuff-Fehler", 2: "Form-Fehler", 3: "ACK-Fehler (niemand quittiert)",
       4: "Bit1-Fehler", 5: "Bit0-Fehler", 6: "CRC-Fehler", 7: "unveraendert"}
# Bosch M_CAN register offsets
REGISTERS = {'DBTP': 0x0C, 'CCCR': 0x18, 'NBTP': 0x1C, 'ECR': 0x40, 'PSR': 0x44, 'TDCR': 0x48}


def show_registers(bus):
    values = {}
    for name, address in REGISTERS.items():
        try:
            values[name] = bus.mcan_register_read(address)
        except Exception as error:  # noqa: BLE001
            print("  %s: nicht lesbar (%s)" % (name, error))
    for name, value in values.items():
        print("  %-4s = 0x%08X" % (name, value))
    if 'NBTP' in values:
        v = values['NBTP']
        sjw, brp, tseg1, tseg2 = (v >> 25) + 1, ((v >> 16) & 0x1FF) + 1, ((v >> 8) & 0xFF) + 1, (v & 0x7F) + 1
        total = 1 + tseg1 + tseg2
        print("  Nominal: BRP=%d TSEG1=%d TSEG2=%d SJW=%d -> %d tq, Abtastpunkt %.1f %%"
              % (brp, tseg1, tseg2, sjw, total, 100.0 * (1 + tseg1) / total))
    if 'DBTP' in values:
        v = values['DBTP']
        tdc, brp, tseg1, tseg2, sjw = (v >> 23) & 1, ((v >> 16) & 0x1F) + 1, ((v >> 8) & 0x1F) + 1, \
            ((v >> 4) & 0xF) + 1, (v & 0xF) + 1
        total = 1 + tseg1 + tseg2
        print("  Daten:   BRP=%d TSEG1=%d TSEG2=%d SJW=%d -> %d tq, Abtastpunkt %.1f %%, TDC %s"
              % (brp, tseg1, tseg2, sjw, total, 100.0 * (1 + tseg1) / total, "an" if tdc else "AUS"))
    if 'TDCR' in values:
        print("  TDCR: TDCO=%d TDCF=%d" % ((values['TDCR'] >> 8) & 0x7F, values['TDCR'] & 0x7F))
    if 'CCCR' in values:
        v = values['CCCR']
        print("  CCCR: FDOE=%d BRSE=%d NISO=%d" % ((v >> 8) & 1, (v >> 9) & 1, (v >> 15) & 1))
    if 'PSR' in values:
        show_psr(values['PSR'], values.get('ECR', 0))


def show_psr(psr, ecr):
    print("  PSR: LEC=%s DLEC=%s ErrorPassive=%d Warnung=%d BusOff=%d | TEC=%d REC=%d"
          % (LEC[psr & 7], LEC[(psr >> 8) & 7], (psr >> 5) & 1, (psr >> 6) & 1, (psr >> 7) & 1,
             ecr & 0xFF, (ecr >> 8) & 0x7F))


def enable_loopback(bus):
    """Internal loopback of the M_CAN (TEST.LBCK with CCCR.MON): the controller acknowledges its own frames
    and does not drive the bus. Tests send path and confirmation without a second node."""
    cccr = bus.mcan_register_read(REGISTERS['CCCR'])
    bus.mcan_register_write(REGISTERS['CCCR'], cccr | 0x01)  # INIT
    for _ in range(100):
        if bus.mcan_register_read(REGISTERS['CCCR']) & 0x01:
            break
        time.sleep(0.01)
    cccr = bus.mcan_register_read(REGISTERS['CCCR'])
    bus.mcan_register_write(REGISTERS['CCCR'], cccr | 0x02 | 0x20 | 0x80)  # CCE, MON, TEST
    bus.mcan_register_write(0x10, bus.mcan_register_read(0x10) | 0x10)  # TEST.LBCK
    cccr = bus.mcan_register_read(REGISTERS['CCCR'])
    bus.mcan_register_write(REGISTERS['CCCR'], cccr & ~0x03)  # leave INIT, CCE
    print("Interner Loopback: CCCR=0x%08X TEST=0x%08X" % (bus.mcan_register_read(REGISTERS['CCCR']),
                                                         bus.mcan_register_read(0x10)))


def set_tdco(bus, offset):
    """Try to set the transmitter delay compensation offset (TDCR.TDCO, in CAN clock periods): needs
    CCCR.INIT and CCCR.CCE. Switches the firmware off (mode 0) first, then back to active (mode 1)."""
    bus.command_write(bus.CMD_SET_MODE, 0)
    cccr = bus.mcan_register_read(REGISTERS['CCCR'])
    print("Nach Modus 0: CCCR=0x%08X (INIT=%d)" % (cccr, cccr & 1))
    if not cccr & 1:
        bus.mcan_register_write(REGISTERS['CCCR'], cccr | 0x01)
        cccr = bus.mcan_register_read(REGISTERS['CCCR'])
        print("INIT gesetzt: CCCR=0x%08X" % cccr)
    bus.mcan_register_write(REGISTERS['CCCR'], cccr | 0x03)  # INIT + CCE
    print("CCE gesetzt: CCCR=0x%08X" % bus.mcan_register_read(REGISTERS['CCCR']))
    bus.mcan_register_write(REGISTERS['TDCR'], (offset & 0x7F) << 8)
    print("TDCR geschrieben (TDCO=%d), gelesen: 0x%08X" % (offset, bus.mcan_register_read(REGISTERS['TDCR'])))
    bus.command_write(bus.CMD_SET_MODE, bus.MODE_ACTIVE)
    time.sleep(0.1)
    print("Nach Modus 1: TDCR=0x%08X" % bus.mcan_register_read(REGISTERS['TDCR']))
    # The firmware resets TDCR when it switches on: stop the running controller directly instead.
    cccr = bus.mcan_register_read(REGISTERS['CCCR'])
    bus.mcan_register_write(REGISTERS['CCCR'], cccr | 0x01)  # INIT
    for _ in range(100):
        if bus.mcan_register_read(REGISTERS['CCCR']) & 0x01:
            break
        time.sleep(0.01)
    cccr = bus.mcan_register_read(REGISTERS['CCCR'])
    print("Im Betrieb INIT gesetzt: CCCR=0x%08X" % cccr)
    bus.mcan_register_write(REGISTERS['CCCR'], cccr | 0x03)  # INIT + CCE
    bus.mcan_register_write(REGISTERS['TDCR'], (offset & 0x7F) << 8)
    print("TDCR geschrieben, gelesen: 0x%08X" % bus.mcan_register_read(REGISTERS['TDCR']))
    cccr = bus.mcan_register_read(REGISTERS['CCCR'])
    bus.mcan_register_write(REGISTERS['CCCR'], cccr & ~0x03)  # leave INIT and CCE: controller runs again
    for _ in range(100):
        if not bus.mcan_register_read(REGISTERS['CCCR']) & 0x01:
            break
        time.sleep(0.01)
    time.sleep(1.0)
    print("Eine Sekunde spaeter:")
    show_registers(bus)


def main():
    args = sys.argv[1:]
    numbers = [int(a) for a in args if a.isdigit()]
    bitrate = numbers[0] if numbers else 500000
    data_bitrate = numbers[1] if len(numbers) > 1 else 2000000
    ident = int(args[args.index('--id') + 1], 0) if '--id' in args else 0x190
    _register_usbtingo()
    bus = can.Bus(interface="usbtingo", bitrate=bitrate, fd=True, data_bitrate=data_bitrate,
                  receive_own_messages=True)
    print("Firmware %d.%d, Hardware %d, Geraet %s, %d / %d Bit/s"
          % (bus.firmware_version_major, bus.firmware_version_minor, bus.hardware_model_id, bus.deviceid,
             bitrate, data_bitrate))
    time.sleep(0.5)
    received = 0
    while bus.recv(0) is not None:
        received += 1
    print("Empfangen in 0,5 s: %d Frames" % received)
    print("Register nach dem Oeffnen:")
    show_registers(bus)
    if '--loopback' in args:
        enable_loopback(bus)
    if '--tdco' in args:
        set_tdco(bus, int(args[args.index('--tdco') + 1]))
    if '--no-send' in args:
        bus.shutdown()
        return
    tests = [("Klassisch, 8 Byte", dict(data=bytes(range(8)))),
             ("CAN FD, 64 Byte, ohne BRS", dict(data=bytes(range(64)), is_fd=True)),
             ("CAN FD, 64 Byte, mit BRS", dict(data=bytes(range(64)), is_fd=True, bitrate_switch=True))]
    for title, options in tests:
        message = can.Message(arbitration_id=ident, is_extended_id=False, **options)
        try:
            bus.send(message, timeout=1.0)
            result = "bestaetigt"
        except can.CanTimeoutError:
            result = "KEINE Bestaetigung"
        time.sleep(0.3)
        print("%s: %s" % (title, result))
        try:
            show_psr(bus.mcan_register_read(REGISTERS['PSR']), bus.mcan_register_read(REGISTERS['ECR']))
        except Exception as error:  # noqa: BLE001
            print("  PSR nicht lesbar (%s)" % error)
    bus.shutdown()


if __name__ == '__main__':
    main()
