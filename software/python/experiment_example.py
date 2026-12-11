#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp",
# ]
# ///
"""A basic two-board experiment in Python: QUAC stimulus, Behavior licks.

Each trial:
    ITI (wait) -> STIMULUS (QUAC plays a 0.5 s sine on AO0)
               -> RESPONSE (up to 3 s): lick on Behavior port 0?
                    yes -> open the port 0 valve for 50 ms (reward)
                    no  -> miss

Everything both boards send is recorded as it arrives, in the same format
Bonsai uses (session/<Device>.harp/<Device>_<address>.bin + device.yml), so
it can be read later with harp.data.open_dataset (see the end of this file).
A per-trial summary goes to session/trials.csv.

The PC only makes the slow, trial-level decisions (ITI, 3 s window,
reward). Anything that must be fast and precise belongs in hardware: wires
between the boards, plus DI blanking/trigger on the QUAC.

Wiring assumed: AO0 -> LED driver (DC2200 external modulation, 0-5 V),
lick sensor on Behavior port 0, valve on Behavior port 0 supply.
Put the Behavior device.yml (github.com/harp-tech/device.behavior) next to
this script as behavior_device.yml. Without a Behavior connected, the script
still runs on the QUAC alone (no licks, every trial is a miss): useful to
test the stimulus side on the bench.
"""

import csv
import queue
import shutil
import time
from contextlib import ExitStack
from pathlib import Path

from harp import serial
from harp.device import core
from harp.device.schema import create_device_module
from harp.protocol import HarpMessage, MessageType
from serial.tools import list_ports

import device as quac

# ----CUSTOM SETTINGS------------------------------------------------
SESSION = Path("session")
BEHAVIOR_SCHEMA = Path(__file__).with_name("behavior_device.yml")
QUAC_SCHEMA = Path(__file__).parents[2] / "device.yml"

N_TRIALS = 5
ITI_S = 2.0
RESPONSE_WINDOW_S = 3.0
REWARD_MS = 50

# 0.5 s, 20 Hz sine meant to stay between 0.5 and 4.5 V (DC2200 input: 0-5 V max).
# WARNING: on firmware 1.0 a bench test once measured this as 3-7 V, and some
# restarts produced no output at all. Check AO0 on a scope before connecting
# the LED driver.
STIMULUS = dict(cycles=1, duration=500_000, update_frequency=100_000, frequency=20,
                amplitude=2.0, vertical_shift=2.5, normalized_phase_shift=0.0)
# ----END OF CUSTOM SETTINGS-----------------------------------------


def find_harp_ports() -> dict[int, str]:
    """{WhoAmI: port} for every Harp board on a USB serial port."""
    found = {}
    for port in list_ports.comports():
        if port.vid is None:
            continue
        try:
            with serial.open_device(port=port.device) as board:  # no identity check
                found[int(board.read(core.WhoAmI).payload)] = port.device
        except Exception:
            pass  # not a Harp board, or already open in another program
    return found


class Recorder:
    """Write every message from one board to <name>.harp/<name>_<address>.bin.

    This is what Bonsai does: one file per register, raw Harp messages as
    received, plus the device.yml so the folder can be read on its own.
    """

    def __init__(self, folder: Path, name: str, schema: Path):
        self.folder, self.name = folder / f"{name}.harp", name
        self.folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(schema, self.folder / "device.yml")
        self.files = {}

    def __call__(self, msg: HarpMessage) -> None:
        f = self.files.get(msg.address)
        if f is None:
            f = self.files[msg.address] = open(self.folder / f"{self.name}_{msg.address}.bin", "ab")
        f.write(msg.bytes)

    def close(self) -> None:
        for f in self.files.values():
            f.close()


# ---------------------------------------------------------------------------
# 1. Find and open the boards
# ---------------------------------------------------------------------------
ports = find_harp_ports()
print("Harp boards:", ports)
behavior = create_device_module(BEHAVIOR_SCHEMA.read_bytes()) if BEHAVIOR_SCHEMA.exists() else None
has_behavior = behavior is not None and behavior.WHO_AM_I in ports
if not has_behavior:
    print("No Behavior (or no behavior_device.yml): QUAC only, every trial will be a miss.")

ALL_MESSAGES = (MessageType.Event, MessageType.Read, MessageType.Write)
events: queue.Queue[tuple[str, HarpMessage]] = queue.Queue()  # for the state machine
SESSION.mkdir(exist_ok=True)

with ExitStack() as stack:
    q = stack.enter_context(serial.open_device(quac, port=ports[quac.WHO_AM_I]))
    quac_rec = Recorder(SESSION, "Quac", QUAC_SCHEMA)
    stack.callback(quac_rec.close)
    stack.enter_context(q.subscribe_all(quac_rec, message_types=ALL_MESSAGES))
    stack.enter_context(q.subscribe(quac.DacFinished, lambda m: events.put(("stim_done", m))))

    if has_behavior:
        b = stack.enter_context(serial.open_device(behavior, port=ports[behavior.WHO_AM_I]))
        behavior_rec = Recorder(SESSION, "Behavior", BEHAVIOR_SCHEMA)
        stack.callback(behavior_rec.close)
        stack.enter_context(b.subscribe_all(behavior_rec, message_types=ALL_MESSAGES))
        stack.enter_context(b.subscribe(behavior.DigitalInputState, lambda m: events.put(("lick", m))))

    # -----------------------------------------------------------------------
    # 2. Configure (once, before the session)
    # -----------------------------------------------------------------------
    q.write(quac.DacAbort, quac.AnalogOutputs.AO0 | quac.AnalogOutputs.AO1)
    q.write(quac.PinModeDI0, quac.DIPinMode.NONE)  # no hardware trigger/blanking here
    q.write(quac.ActivePlayer0, quac.PlayerType.SINE)
    q.write(quac.AOChannel0, 0.0)                  # LED off between trials
    if has_behavior:
        # Events are sent only in ACTIVE mode, and only for enabled sources.
        b.write(core.OperationControl, core.OperationControlPayload(
            operation_mode=core.OperationMode.ACTIVE, heartbeat=core.EnableFlag.ENABLED,
            visual_indicators=core.EnableFlag.ENABLED, operation_led=core.EnableFlag.ENABLED))
        b.write(behavior.EventEnable, behavior.Events.PORT_DI)
        b.write(behavior.OutputClear, behavior.DigitalOutputs.SUPPLY_PORT0)  # valve closed

    # -----------------------------------------------------------------------
    # 3. Trial loop: a small state machine fed by the events queue
    # -----------------------------------------------------------------------
    trials_file = open(SESSION / "trials.csv", "w", newline="")
    stack.callback(trials_file.close)
    trials = csv.writer(trials_file)
    trials.writerow(["trial", "stim_on_s", "stim_off_s", "outcome", "lick_s"])

    state, t_state, trial = "ITI", time.monotonic(), 0
    stim_on = stim_off = None
    while trial < N_TRIALS:
        try:
            kind, msg = events.get(timeout=0.005)
        except queue.Empty:
            kind, msg = None, None
        elapsed = time.monotonic() - t_state

        if state == "ITI" and elapsed >= ITI_S:
            # Re-write the settings before every start: after an abort the
            # QUAC accepts DacStart but stays silent unless they are re-written.
            q.write(quac.SineSettings0, quac.SineSettings0.payload_class(**STIMULUS))
            reply = q.write(quac.DacStart, quac.AnalogOutputs.AO0)
            stim_on = reply.timestamp            # board time of the start, not PC time
            print(f"trial {trial}: stimulus at {stim_on:.4f} s")
            state, t_state = "STIMULUS", time.monotonic()

        elif state == "STIMULUS" and kind == "stim_done":
            stim_off = msg.timestamp
            state, t_state = "RESPONSE", time.monotonic()

        elif state == "RESPONSE" and kind == "lick" and msg.payload & behavior.DigitalInputs.DI_PORT0:
            b.write(behavior.OutputSet, behavior.DigitalOutputs.SUPPLY_PORT0)
            time.sleep(REWARD_MS / 1000)        # 50 ms valve: PC timing is fine here
            b.write(behavior.OutputClear, behavior.DigitalOutputs.SUPPLY_PORT0)
            print(f"  lick at {msg.timestamp:.4f} s -> reward")
            trials.writerow([trial, f"{stim_on:.6f}", f"{stim_off:.6f}", "hit", f"{msg.timestamp:.6f}"])
            trial, state, t_state = trial + 1, "ITI", time.monotonic()

        elif state == "RESPONSE" and elapsed >= RESPONSE_WINDOW_S:
            print("  no lick -> miss")
            trials.writerow([trial, f"{stim_on:.6f}", f"{stim_off:.6f}", "miss", ""])
            trial, state, t_state = trial + 1, "ITI", time.monotonic()

    # -----------------------------------------------------------------------
    # 4. Leave the boards safe
    # -----------------------------------------------------------------------
    q.write(quac.DacAbort, quac.AnalogOutputs.AO0)
    q.write(quac.AOChannel0, 0.0)
    if has_behavior:
        b.write(behavior.OutputClear, behavior.DigitalOutputs.SUPPLY_PORT0)
        b.write(behavior.EventEnable, 0)

print(f"\nSession saved in {SESSION.resolve()}")

# ---------------------------------------------------------------------------
# 5. Reading it back (normally in a separate analysis script)
# ---------------------------------------------------------------------------
from harp.data import open_dataset  # noqa: E402

recorded = open_dataset(SESSION / "Quac.harp")   # uses the device.yml in the folder
print("Recorded QUAC registers:", dict(recorded.contents))
print(recorded.read("DacFinished"))
