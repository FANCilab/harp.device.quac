#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp",
# ]
# ///
"""Way 2 to get data from a Harp board: let it send events, and save them.

Plays a short sine on AO1 so the QUAC has something to report, and writes
every event it sends to a CSV file: board time, register name, value.
"""

import csv
import os
import queue
from time import sleep

from harp import serial
from harp.protocol import HarpMessage

import device as quac

# ----CUSTOM SETTINGS------------------------------------------------
COM_PORT = "/dev/ttyACM0" if os.name == "posix" else "COM14"
CSV_PATH = "quac_events.csv"
RECORD_S = 2.0
# ----END OF CUSTOM SETTINGS-----------------------------------------


# The event handler runs on the harp client's event thread. Keep it quick:
# just put the message in a queue and let the main thread do the work.
events: queue.Queue[HarpMessage] = queue.Queue()

with serial.open_device(quac, port=COM_PORT) as device:
    # subscribe_all = every event from every register, undecoded.
    with device.subscribe_all(events.put):
        device.write(quac.DacAbort, 0b0011)
        device.write(quac.ActivePlayer1, quac.PlayerType.SINE)
        device.write(quac.SineSettings1, quac.SineSettings1.payload_class(
            cycles=1, duration=500_000, update_frequency=100_000, frequency=20,
            amplitude=1.0, vertical_shift=0.0, normalized_phase_shift=0.0))
        device.write(quac.DacStart, 0b0010)  # DacFinished arrives ~0.5 s later.
        sleep(RECORD_S)

with open(CSV_PATH, "w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["board_time_s", "address", "register", "value"])
    while not events.empty():
        msg = events.get()
        register = quac.REGISTER_MAP.get(msg.address)
        if register is None:  # e.g. the core heartbeat (address 18)
            name, value = "unknown", bytes(msg.payload_bytes).hex()
        else:  # decode() turns the raw bytes into the register's payload type
            name, value = register.__name__, msg.decode(register).payload
        writer.writerow([f"{msg.timestamp:.6f}", msg.address, name, value])
        print(f"t={msg.timestamp:.6f} s  {name}: {value!r}")

print(f"Saved to {CSV_PATH}")
