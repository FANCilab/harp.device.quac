#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp-python",
#     "matplotlib",
# ]
# ///
"""Read a recorded QUAC + Behavior session with harp-python and line them up.

This follows https://harp-tech.org/articles/python.html: Bonsai records
each board to a <Device>.harp folder (one .bin per register + device.yml),
and harp.create_reader() turns each register into a pandas DataFrame indexed
by board time in seconds.

Lining up two boards by time only makes sense if they were clock-synced
(clock-sync cable) during the recording.

Usage:
    uv run read_session.py [session_folder]     (default: example_session)
Make a test session with make_example_session.py.
"""

import sys
from pathlib import Path

import harp
import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

SESSION = Path(sys.argv[1] if len(sys.argv) > 1 else "example_session")
WINDOW_S = (-0.5, 1.5)  # analysis window around each stimulus start

# 1. One reader per board: it reads device.yml and knows every register.
behavior = harp.create_reader(SESSION / "Behavior.harp")
quac = harp.create_reader(SESSION / "Quac.harp")

# 2. One DataFrame per register. Index = board time (s); one column per
#    payload field (AnalogData) or per bit (DigitalInputState, DacStart).
analog = behavior.AnalogData.read()          # AnalogInput0, Encoder, AnalogInput1
inputs = behavior.DigitalInputState.read()   # DIPort0, DIPort1, DIPort2, DI3
starts = quac.DacStart.read()                # AO0..AO3: which channels started
ends = quac.DacFinished.read()

print(f"AnalogData: {len(analog)} samples, "
      f"{analog.index[0]:.3f}-{analog.index[-1]:.3f} s "
      f"(~{(len(analog) - 1) / (analog.index[-1] - analog.index[0]):.0f} Hz)")
print(f"DigitalInputState: {len(inputs)} events")
print(f"QUAC: {len(starts)} DacStart, {len(ends)} DacFinished events\n")

# 3. Turn events into the times you care about.
stim_on = starts.index[starts["AO1"]]                     # AO1 started
stim_off = ends.index[ends["AO1"]]
port0 = inputs["DIPort0"]
lick_times = port0.index[port0 & ~port0.shift(fill_value=False)]  # rising edges

# 4. Per trial: the analog signal during vs before the stimulus, and licks.
rows = []
for on, off in zip(stim_on, stim_off):
    baseline = analog.loc[on - 0.2:on, "AnalogInput0"].mean()
    during = analog.loc[on:off, "AnalogInput0"].mean()
    licks = lick_times[(lick_times > off) & (lick_times < off + 1.5)]
    rows.append({"stim_on_s": on, "stim_s": off - on, "baseline": baseline,
                 "during": during, "licks": len(licks),
                 "first_lick_latency_s": licks[0] - off if len(licks) else None})
trials = pd.DataFrame(rows)
print(trials.round(3).to_string(index=False))

# 5. Plot everything aligned to stimulus onset.
fig, (ax_a, ax_l) = plt.subplots(2, 1, sharex=True, figsize=(8, 6))
for i, on in enumerate(stim_on):
    win = analog.loc[on + WINDOW_S[0]:on + WINDOW_S[1], "AnalogInput0"]
    ax_a.plot(win.index - on, win.values, lw=0.6)
    trial_licks = lick_times[(lick_times > on + WINDOW_S[0]) & (lick_times < on + WINDOW_S[1])]
    ax_l.vlines(trial_licks - on, i + 0.6, i + 1.4)
for ax in (ax_a, ax_l):
    ax.axvspan(0, trials["stim_s"].mean(), color="orange", alpha=0.2)
ax_a.set_ylabel("AnalogInput0 [ADC counts]")
ax_l.set_ylabel("trial")
ax_l.set_xlabel("time from QUAC DacStart [s]")
ax_a.set_title(f"{SESSION.name}: Behavior data aligned to QUAC stimulus")
fig.tight_layout()
fig.savefig(SESSION / "session_summary.png", dpi=120)
print(f"\nPlot saved to {SESSION / 'session_summary.png'}")
