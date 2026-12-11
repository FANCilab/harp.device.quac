#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp",
# ]
# ///
"""Record data from two Harp boards at once: a QUAC and a Harp Behavior.

Both boards are found by WhoAmI, so COM port numbers don't matter. Every
event from both boards goes into one queue, and the main thread writes it to
a single CSV with the board name and the board timestamp of each event.

Timestamps from the two boards are only comparable if the boards share a
clock: connect the clock-sync cable from the master's CLK OUT to the other
board's CLK IN. Without it, each board counts from its own power-up.

The Behavior registers are built at runtime from the Behavior's device.yml
(https://github.com/harp-tech/device.behavior). Put that file next to this
script as behavior_device.yml, or change BEHAVIOR_SCHEMA. If no Behavior is
connected, the script records the QUAC alone.
"""

import csv
import queue
from contextlib import ExitStack
from pathlib import Path
from time import sleep

from harp import serial
from harp.device import core
from harp.device.schema import create_device_module
from harp.protocol import HarpMessage
from serial.tools import list_ports

import device as quac

# ----CUSTOM SETTINGS------------------------------------------------
BEHAVIOR_SCHEMA = Path(__file__).with_name("behavior_device.yml")
CSV_PATH = "acquisition.csv"
RECORD_S = 5.0
# ----END OF CUSTOM SETTINGS-----------------------------------------


def find_harp_ports() -> dict[int, str]:
    """Return {WhoAmI: port} for every Harp board on a USB serial port."""
    found = {}
    for port in list_ports.comports():
        if port.vid is None:  # skip built-in, non-USB ports
            continue
        try:
            # No device module: open without the identity check, just to ask.
            with serial.open_device(port=port.device) as board:
                found[int(board.read(core.WhoAmI).payload)] = port.device
        except Exception:
            pass  # not a Harp board, or busy
    return found


ports = find_harp_ports()
print("Harp boards found:", {who: port for who, port in ports.items()})

behavior = None
if BEHAVIOR_SCHEMA.exists():
    behavior = create_device_module(BEHAVIOR_SCHEMA.read_bytes())
else:
    print(f"No {BEHAVIOR_SCHEMA.name}: recording the QUAC only.")

# (board name, register class, message). Handlers only enqueue; see below.
events: queue.Queue[tuple[str, type, HarpMessage]] = queue.Queue()


def enqueue(board_name: str, register: type):
    """Make a handler that tags each event with its board and register."""
    return lambda msg: events.put((board_name, register, msg))


with ExitStack() as stack:
    # --- QUAC: events for waveform start/finish ---
    q = stack.enter_context(serial.open_device(quac, port=ports[quac.WHO_AM_I]))
    for register in (quac.DacStart, quac.DacFinished):
        stack.enter_context(q.subscribe(register, enqueue("QUAC", register)))

    # --- Behavior: digital inputs and the 1 kHz analog stream ---
    if behavior is not None and behavior.WHO_AM_I in ports:
        b = stack.enter_context(
            serial.open_device(behavior, port=ports[behavior.WHO_AM_I]))
        for register in (behavior.DigitalInputState, behavior.AnalogData):
            stack.enter_context(b.subscribe(register, enqueue("Behavior", register)))
        # A board only sends events in ACTIVE mode, and only those enabled.
        b.write(core.OperationControl, core.OperationControlPayload(
            operation_mode=core.OperationMode.ACTIVE,
            heartbeat=core.EnableFlag.ENABLED,
            visual_indicators=core.EnableFlag.ENABLED,
            operation_led=core.EnableFlag.ENABLED))
        b.write(behavior.EventEnable,
                behavior.Events.PORT_DI | behavior.Events.ANALOG_DATA)
    elif behavior is not None:
        print("Behavior not connected: recording the QUAC only.")

    # Give the QUAC something to report: a 0.5 s sine on AO1.
    q.write(quac.DacAbort, 0b0011)
    q.write(quac.ActivePlayer1, quac.PlayerType.SINE)
    q.write(quac.SineSettings1, quac.SineSettings1.payload_class(
        cycles=1, duration=500_000, update_frequency=100_000, frequency=20,
        amplitude=1.0, vertical_shift=0.0, normalized_phase_shift=0.0))
    q.write(quac.DacStart, 0b0010)

    # Main thread: drain the queue into the CSV while the boards stream.
    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["board", "board_time_s", "register", "value"])
        rows = 0
        for _ in range(int(RECORD_S / 0.1)):
            sleep(0.1)
            while not events.empty():
                board_name, register, msg = events.get()
                writer.writerow([board_name, f"{msg.timestamp:.6f}",
                                 register.__name__, msg.payload])
                rows += 1
                if register.__name__ != "AnalogData":  # 1000/s: too many to print
                    print(f"{board_name:8} t={msg.timestamp:.6f} s  "
                          f"{register.__name__}: {msg.payload!r}")

print(f"{rows} events saved to {CSV_PATH}")
