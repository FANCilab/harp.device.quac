"""Measure and visualize DI0-to-AO0 timing from simultaneous scope records."""
import csv
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

folder = Path(sys.argv[1])
metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
metrics = []
overlays = {"Blanking": [], "Reopening": []}
zoom_us = np.arange(-3., 15.001, .08)
gate_threshold = 1.95
overlay_rate = max(record["update_rate"] for record in metadata["captures"])
if overlay_rate == 500000:
    zoom_us = np.arange(-.75, 6.001, .002)


def crossings(time, values, level, upward):
    high = values >= level
    index = np.flatnonzero((~high[:-1] & high[1:]) if upward else (high[:-1] & ~high[1:]))
    return time[index] + (level - values[index]) / (values[index + 1] - values[index]) * (time[index + 1] - time[index])


def plateau(time, values, start, end):
    samples = values[(time >= start) & (time <= end)]
    return float(np.median(samples)) if len(samples) else np.nan


def ao_crossing(time, volts, gate_time, level, upward, search_end):
    window = (time >= gate_time - 2e-6) & (time <= search_end)
    candidates = crossings(time[window], volts[window], level, upward)
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1 and np.ptp(candidates) <= 50e-9:
        return float(np.median(candidates))
    return np.nan


def transition_duration(time, volts, center, baseline, step, upward):
    # Measure the crossings closest to the already identified 50% transition.
    # This rejects threshold chatter in the plateau far away from the edge.
    before = (time >= center - .75e-6) & (time <= center)
    after = (time >= center) & (time <= center + .75e-6)
    first, last = (.1, .9) if upward else (.9, .1)
    a = crossings(time[before], volts[before], baseline+first*step, upward)
    b = crossings(time[after], volts[after], baseline+last*step, upward)
    return (b[0]-a[-1])*1e6 if len(a) and len(b) else np.nan


for record in metadata["captures"]:
    rate = record["update_rate"]
    if rate == 0:
        continue
    path = folder / record["path"]
    if path.suffix == ".npz":
        with np.load(path) as data:
            t, v, gate = (data[k] for k in ("time_s", "ao0_v", "gate_v"))
    else:
        t, v, gate = np.loadtxt(path, delimiter=",", skiprows=1, unpack=True)
    if np.any(np.diff(t) <= 0):
        raise RuntimeError(f"Nonmonotonic time base in {path}")
    positions = sorted([(edge, True) for edge in crossings(t, gate, gate_threshold, True)] +
                       [(edge, False) for edge in crossings(t, gate, gate_threshold, False)])
    gate_lo = np.median(gate[gate < gate_threshold])
    gate_hi = np.median(gate[gate >= gate_threshold])
    for (rise, rising), (fall, falling) in zip(positions, positions[1:]):
        if not rising or falling or fall - rise < 45e-6:
            continue
        if rise - t[0] < 40e-6 or t[-1] - fall < 20e-6:
            continue
        on = plateau(t, v, fall - 20e-6, fall - 5e-6)
        off_rise = plateau(t, v, rise - 40e-6, rise - 20e-6)
        off_fall = plateau(t, v, fall + 10e-6, fall + 20e-6)
        pulse = dict(rate_sps=rate, capture=record["path"], rise_time_s=rise, fall_time_s=fall,
                     gate_high_us=(fall-rise)*1e6, high_v=on, low_before_v=off_rise,
                     low_after_v=off_fall, blank_us=np.nan, reopen_us=np.nan,
                     ao_fall_90_10_us=np.nan, ao_rise_10_90_us=np.nan, ao_high_us=np.nan)
        metrics.append(pulse)
        for kind, tg, baseline, direction, end, key, transition in (
            ("Reopening", rise, off_rise, True, fall - 1e-6, "reopen_us", "ao_rise_10_90_us"),
            ("Blanking", fall, off_fall, False, fall + 20e-6, "blank_us", "ao_fall_90_10_us")
        ):
            step = on - baseline
            if step < .75:
                continue
            center = ao_crossing(t, v, tg, baseline + .5*step, direction, end)
            pulse[key] = (center-tg)*1e6
            if np.isfinite(center):
                pulse[transition] = transition_duration(t, v, center, baseline, step, direction)
                if rate == overlay_rate:
                    times = tg + zoom_us * 1e-6
                    overlays[kind].append(((np.interp(times, t, v)-baseline)/step,
                                            (np.interp(times, t, gate)-gate_lo)/(gate_hi-gate_lo)))
        pulse["ao_high_us"] = pulse["gate_high_us"] + pulse["blank_us"] - pulse["reopen_us"]

with (folder / "pulse_timing.csv").open("w", encoding="utf-8", newline="") as file:
    writer = csv.DictWriter(file, fieldnames=list(metrics[0]))
    writer.writeheader()
    writer.writerows(metrics)


def summarize(values):
    values = np.asarray(values)
    values = values[np.isfinite(values)]
    if not len(values):
        return {"count": 0}
    low, p5, med, p95, high = np.percentile(values, [0, 5, 50, 95, 100])
    return dict(count=len(values), min=low, p05=p5, median=med, p95=p95, max=high)


rates = sorted({row["rate_sps"] for row in metrics})
columns = ("gate_high_us", "ao_high_us", "blank_us", "reopen_us",
           "ao_fall_90_10_us", "ao_rise_10_90_us")
summary = {}
for rate in rates:
    data = [row for row in metrics if row["rate_sps"] == rate]
    summary[rate] = {key: summarize([row[key] for row in data]) for key in columns}
    summary[rate]["pulses_analyzed"] = len(data)
    summary[rate]["eligible_steps"] = sum(min(row["high_v"]-row["low_before_v"],
                                             row["high_v"]-row["low_after_v"]) >= .75 for row in data)
    summary[rate]["pulse_loss_us"] = summarize([row["reopen_us"]-row["blank_us"] for row in data])
    summary[rate]["scope_sample_rate_hz"] = sorted({c["sample_rate_hz"] for c in metadata["captures"] if c["update_rate"]==rate})
(folder / "timing_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps(summary, indent=2))

blue, gold, ink = "#21659b", "#b37418", "#142e41"
plt.rcParams.update({"font.size": 10, "text.color": ink, "axes.labelcolor": ink,
                     "axes.titlesize": 12, "axes.titleweight": "bold"})
fig = plt.figure(figsize=(9.3, 6.8), layout="constrained")
gs = fig.add_gridspec(2, 2, height_ratios=[1, 1.05])
fig.suptitle("QUAC | Inverted blanking response", fontsize=18, fontweight="bold")
for i, kind in enumerate(("Blanking", "Reopening")):
    ax = fig.add_subplot(gs[0, i])
    samples, gate_samples = np.asarray(overlays[kind]).transpose(1, 0, 2)
    for trace in samples:
        ax.plot(zoom_us, trace, color=blue, lw=.7, alpha=.21)
    ax.plot(zoom_us, np.median(samples, axis=0), color=blue, lw=1.65, label="AO0 median")
    ax.plot(zoom_us, np.median(gate_samples, axis=0), color=gold, lw=1.4, ls="--",
            label="DI0 feed median")
    ax.axvline(0, color=".5", lw=.8, ls=":")
    ax.axhline(.5, color=".65", lw=.7, ls=":")
    direction = "DI0 falling" if kind == "Blanking" else "DI0 rising"
    ax.set(title=f"{kind} · {direction}", xlabel="Time from gate edge (µs)",
           ylabel="Normalized level" if i == 0 else "", xlim=(max(zoom_us[0], -2), min(zoom_us[-1], 14)),
           ylim=(-.08, 1.12), yticks=[0, .5, 1])
    fs = summary[overlay_rate]["scope_sample_rate_hz"][0]
    fs_label = f"{fs/1e9:g} GS/s" if fs>=1e9 else f"{fs/1e6:g} MS/s"
    ax.set_xlabel(f"Time from gate edge (µs)\nDAC {overlay_rate//1000} kS/s · Scope {fs_label} · {len(samples)} edges")
    if i == 0:
        ax.legend(frameon=False, loc="upper right", fontsize=8)
    ax.spines[["top","right"]].set_visible(False)

ax = fig.add_subplot(gs[1, :])
rng = np.random.default_rng(12)
for i, rate in enumerate(rates):
    for key, color, shift, label in (("blank_us", gold, -.15, "Blanking"),
                                    ("reopen_us", blue, .15, "Reopening")):
        vals = np.array([r[key] for r in metrics if r["rate_sps"]==rate and np.isfinite(r[key])])
        ax.scatter(vals, i+shift+rng.uniform(-.10,.10,len(vals)), s=15, color=color,
                   alpha=.65, edgecolors="none", label=label if i==0 else None)
        ax.plot([np.median(vals)]*2,[i+shift-.115,i+shift+.115],color=ink,lw=2)
ax.scatter([], [], marker="|", s=80, linewidths=2, color=ink, label="Median")
ax.set(title="Gate-to-AO0 delay across DAC update rates", xlabel="Delay at 50% of the AO0 step (µs)",
       yticks=range(len(rates)), yticklabels=[f"{r//1000} kS/s  ·  {1e6/r:g} µs/update" for r in rates],
       ylim=(-.5,len(rates)-.48), xlim=(0,max(x["reopen_us"]["max"] for x in summary.values())+2))
ax.invert_yaxis()
ax.grid(axis="x",color="#e2e9ee")
ax.legend(frameon=False, loc="lower right",ncol=3,fontsize=9)
ax.spines[["top","right"]].set_visible(False)
fig.savefig(folder / "blanking_response_timing.png", dpi=190)
