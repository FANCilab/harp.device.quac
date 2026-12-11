#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp",
# ]
# ///
"""Way 1 to get data from a Harp board: ask for it (polling with read)."""

import os
from time import sleep

from harp import serial
from harp.device import core

import device as quac

# ----CUSTOM SETTINGS------------------------------------------------
COM_PORT = "/dev/ttyACM0" if os.name == "posix" else "COM14"
SAMPLES = 10
INTERVAL_S = 0.1
# ----END OF CUSTOM SETTINGS-----------------------------------------


with serial.open_device(quac, port=COM_PORT) as device:
    # Core registers exist on every Harp board (QUAC, Behavior, ...).
    print(f"WhoAmI: {device.read(core.WhoAmI).payload}")
    print(f"Firmware: {device.read(core.FirmwareVersionHigh).payload}."
          f"{device.read(core.FirmwareVersionLow).payload}")

    # Device registers come from device.py (generated from device.yml).
    print(f"PinModeDI0: {device.read(quac.PinModeDI0).payload.name}")
    print(f"DacReady: {device.read(quac.DacReady).payload!r}")

    # Every reply carries the board's own timestamp (seconds since its clock
    # started, or since the clock master's if boards are clock-synced).
    print(f"\nPolling DIPortState {SAMPLES} times:")
    for _ in range(SAMPLES):
        reply = device.read(quac.DIPortState)
        print(f"  t={reply.timestamp:.6f} s  DI={int(reply.payload):04b}")
        sleep(INTERVAL_S)

# Polling is simple, but you only see the moments you ask: anything that
# happens between two reads is missed. For that, use events
# (see log_events_to_csv.py).
