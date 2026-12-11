#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp-python",
# ]
# ///
"""Write a SYNTHETIC QUAC + Behavior session in the format Bonsai records.

Use it to try read_session.py without the boards. Real sessions come from
Bonsai, which logs each device to a folder like:

    session/
      Quac.harp/      Quac_42.bin, Quac_45.bin, ..., device.yml
      Behavior.harp/  Behavior_32.bin, Behavior_44.bin, ..., device.yml

One .bin file per register (<device name>_<register address>.bin), each a
plain stream of Harp messages, with the device's device.yml beside them.

The fake trial: every 2 s the QUAC plays a 0.5 s waveform; the Behavior's
analog input 0 rises while it plays (e.g. a photodiode watching the
stimulus) and port 0 sees a few "licks" afterwards. Both boards share one
clock, as they would with a clock-sync cable.

Usage:
    uv run make_example_session.py path/to/behavior/device.yml
(the Behavior device.yml is at https://github.com/harp-tech/device.behavior)
"""

import shutil
import sys
from pathlib import Path

import harp
import numpy as np
import pandas as pd

QUAC_SCHEMA = Path(__file__).parents[2] / "device.yml"  # repo root
OUT = Path("example_session")
T0, DURATION_S, ANALOG_RATE_HZ = 100.0, 10.0, 1000
TRIAL_STARTS = np.arange(T0 + 1.0, T0 + DURATION_S - 1.0, 2.0)
STIM_S = 0.5

if len(sys.argv) != 2:
    sys.exit(__doc__)
behavior_schema = Path(sys.argv[1])
rng = np.random.default_rng(0)


def event_frame(times, columns: dict) -> pd.DataFrame:
    """Payload columns indexed by board time in seconds."""
    return pd.DataFrame(columns, index=pd.Index(times, name="Time"))


def write_events(df: pd.DataFrame, file: Path, address: int, **kwargs) -> None:
    harp.to_file(df, file, address=address, message_type=harp.MessageType.EVENT, **kwargs)


# --- QUAC: DacStart (42) and DacFinished (45), mask 0b0010 = AO1 ---
quac_dir = OUT / "Quac.harp"
quac_dir.mkdir(parents=True, exist_ok=True)
shutil.copy(QUAC_SCHEMA, quac_dir / "device.yml")
write_events(event_frame(TRIAL_STARTS, {"DacStart": 0b0010}),
             quac_dir / "Quac_42.bin", address=42, dtype=np.uint8)
write_events(event_frame(TRIAL_STARTS + STIM_S, {"DacFinished": 0b0010}),
             quac_dir / "Quac_45.bin", address=45, dtype=np.uint8)

# --- Behavior: AnalogData (44, 1 kHz) and DigitalInputState (32) ---
behavior_dir = OUT / "Behavior.harp"
behavior_dir.mkdir(parents=True, exist_ok=True)
shutil.copy(behavior_schema, behavior_dir / "device.yml")

t = T0 + np.arange(int(DURATION_S * ANALOG_RATE_HZ)) / ANALOG_RATE_HZ
stim_on = np.zeros_like(t, bool)
for start in TRIAL_STARTS:
    stim_on |= (t >= start) & (t < start + STIM_S)
analog0 = 200 + 1500 * stim_on + rng.normal(0, 30, t.size)    # ADC counts
encoder = np.cumsum(rng.integers(0, 3, t.size)) % 32768       # wheel ticks
analog1 = 100 + rng.normal(0, 10, t.size)
write_events(event_frame(t, {"AnalogInput0": analog0, "Encoder": encoder,
                             "AnalogInput1": analog1}),
             behavior_dir / "Behavior_44.bin", address=44, dtype=np.int16, length=3)

# Licks on port 0: a HIGH then LOW event per lick, a few after each stimulus.
lick_on = np.sort(np.concatenate(
    [start + STIM_S + 0.1 + rng.uniform(0, 1.0, rng.integers(2, 6)) for start in TRIAL_STARTS]))
times = np.sort(np.concatenate([lick_on, lick_on + 0.03]))
state = np.isin(times, lick_on).astype(np.uint8)  # bit 0 = DIPort0
write_events(event_frame(times, {"DigitalInputState": state}),
             behavior_dir / "Behavior_32.bin", address=32, dtype=np.uint8)

print(f"Wrote {sorted(str(p) for p in OUT.rglob('*.bin'))}")
