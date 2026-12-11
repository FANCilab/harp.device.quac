"""Plot the 20 Hz overview and a measured pulse at 500 kS/s DAC update rate."""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import minimize_scalar

out = Path(__file__).resolve().parents[1] / "output/blanking_timing_20261130_165456"
overview = json.loads((out / "overview_500ksps_metadata.json").read_text(encoding="utf-8"))
with np.load(out / "overview_500ksps_raw.npz") as raw:
    ao_codes, gate_codes = raw["ch1_codes"], raw["ch3_codes"]
a, b = [overview["preambles"][k] for k in ("1", "3")]
dt = a["x_increment"]
assert dt == b["x_increment"] and a["x_zero"] == b["x_zero"] and a["point_offset"] == b["point_offset"]


def volts(codes, preamble):
    return (codes - preamble["y_offset"]) * preamble["y_multiplier"] + preamble["y_zero"]


gate = gate_codes >= (1.95 - b["y_zero"])/b["y_multiplier"] + b["y_offset"]
rises = np.flatnonzero(gate[1:] & ~gate[:-1]) + 1
falls = np.flatnonzero(~gate[1:] & gate[:-1]) + 1
fall_indices = np.searchsorted(falls, rises, side="right")
valid = fall_indices < len(falls)
rises, falls = rises[valid], falls[fall_indices[valid]]
mid = (rises+falls)//2
time_fit = mid*dt
ao_fit = np.array([np.median(volts(ao_codes[i-60:i+61],a)) for i in mid])


def basis(t, frequency):
    p = 2*np.pi*frequency*t
    return np.column_stack([np.ones(len(t)),np.cos(p),np.sin(p)])


def fit(frequency):
    k = basis(time_fit,frequency)
    coeff = np.linalg.lstsq(k,ao_fit,rcond=None)[0]
    return np.mean((k@coeff-ao_fit)**2), coeff


f = minimize_scalar(lambda frequency: fit(frequency)[0],bounds=(18,22),method="bounded").x
_, coeff = fit(f)
vpp = 2*np.hypot(coeff[1],coeff[2])
assert 19.8 < f < 20.2 and 4.8 < vpp < 5.2, (f,vpp)

with (out/"pulse_timing.csv").open(encoding="utf-8",newline="") as file:
    pulses = [{k: float(v) if k != "capture" else v for k,v in row.items()}
              for row in csv.DictReader(file) if row["rate_sps"] == "500000"]
paired = [p for p in pulses if np.isfinite(p["reopen_us"]) and np.isfinite(p["blank_us"])]
med_open = np.median([p["reopen_us"] for p in paired])
med_blank = np.median([p["blank_us"] for p in paired])
pulse = min((p for p in paired if p["high_v"] > 3.65),
            key=lambda p: abs(p["reopen_us"]-med_open)+abs(p["blank_us"]-med_blank))
assert pulse["capture"].startswith("500000_")
with np.load(out/pulse["capture"]) as record:
    t, ao, di = [record[k] for k in ("time_s","ao0_v","gate_v")]
scope_rate = 1/np.median(np.diff(t))
assert np.isclose(scope_rate,1e9)
report = {
    "overview_source": "overview_500ksps_raw.npz", "overview_scope_sps": 1/dt,
    "overview_duration_s": len(ao_codes)*dt, "fit_frequency_hz": f,
    "fit_vpp": vpp, "fit_center_v": coeff[0], "gate_pulses_in_overview_fit": len(mid),
    "detail_scope_sps": 1e9, "detail_example": pulse,
    "daq_rate_sps": 500000, "median_reopen_us": med_open, "median_blank_us": med_blank,
}
(out/"maximum_rate_plot_measurements.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report,indent=2))

ao_color, gate_color, fit_color, ink = "#166b9a","#aa620f","#683d8c","#142e41"
plt.rcParams.update({"font.size":9,"axes.titleweight":"bold","text.color":ink,
                     "axes.labelcolor":ink,"axes.spines.top":False,"axes.spines.right":False})
fig = plt.figure(figsize=(8.7,7.0),layout="constrained")
gs = fig.add_gridspec(3,2,height_ratios=[1.55,1.2,1])
fig.suptitle("QUAC | 20 Hz sine with inverted blanking",fontweight="bold",fontsize=17)
ax = fig.add_subplot(gs[0,:])
plot_stride = 64
tp = np.arange(0,len(ao_codes),plot_stride)*dt
ax.plot(tp*1000,volts(ao_codes[::plot_stride],a),color=ao_color,lw=.42,alpha=.68,label="AO0 · measured")
fit_time = np.linspace(0,len(ao_codes)*dt,1600)
ax.plot(fit_time*1000,basis(fit_time,f)@coeff,color=fit_color,lw=1.35,ls="--",label="Fit to values while DI0 is HIGH")
ax.set(title=f"A  Full waveform  ·  DAC 500 kS/s  ·  Scope {1/dt/1e6:g} MS/s",
       xlabel="Time (ms)",ylabel="AO0 (V)",xlim=(0,tp[-1]*1000),ylim=(-.3,5.8))
ax.legend(loc="upper right",frameon=False,ncol=2,fontsize=8)

rise,fall = pulse["rise_time_s"],pulse["fall_time_s"]
top = fig.add_subplot(gs[1,:])
whole = (t>=rise-10e-6)&(t<=fall+10e-6)
top.axvspan(0,pulse["gate_high_us"],color=gate_color,alpha=.07,lw=0)
top.plot((t[whole]-rise)*1e6,ao[whole],color=ao_color,lw=1,label="AO0")
top.plot((t[whole]-rise)*1e6,di[whole],color=gate_color,lw=1,label="DI0 feed")
for x in (0,pulse["gate_high_us"]):
    top.axvline(x,color="#a0a9b5",ls=":",lw=.85)
top.set(title="B  One complete gate pulse  ·  Scope 1 GS/s",
        xlabel="Time from DI0 rising edge (µs)",ylabel="Voltage (V)",ylim=(-.25,5.85))
top.legend(loc="upper right",frameon=False,ncol=2,fontsize=8)

for i,(tg,delay,baseline,title) in enumerate(
        [(rise,pulse["reopen_us"],pulse["low_before_v"],"C  Reopening"),
         (fall,pulse["blank_us"],pulse["low_after_v"],"D  Blanking")]):
    ax = fig.add_subplot(gs[2,i])
    valid = (t>=tg-.7e-6)&(t<=tg+5e-6)
    dv = di[valid]
    di_lo = np.median(dv[dv<1.95])
    di_hi = np.median(dv[dv>=1.95])
    ax.plot((t[valid]-tg)*1e6,(dv-di_lo)/(di_hi-di_lo),color=gate_color,lw=1.1,ls="--")
    ax.plot((t[valid]-tg)*1e6,(ao[valid]-baseline)/(pulse["high_v"]-baseline),color=ao_color,lw=1.15)
    ax.axvline(0,color="#8c98a0",lw=.75,ls=":")
    ax.axvline(delay,color=ao_color,lw=.75,ls=":")
    ax.annotate("",xy=(delay,.49),xytext=(0,.49),arrowprops=dict(arrowstyle="<->",color=ink,lw=.75))
    ax.text(delay/2,.57,f"{delay:.2f} µs",ha="center",va="bottom",fontsize=9)
    ax.set(title=title,xlabel="Time from DI0 edge (µs)",ylabel="Normalized level" if i==0 else "",
           xlim=(-.7,5),ylim=(-.12,1.12),yticks=[0,.5,1])
for ax in fig.axes:
    title = ax.get_title()
    ax.set_title("",loc="center")
    ax.set_title(title,loc="left")
    ax.grid(True,color="#e5ebf0",lw=.55)
    ax.set_axisbelow(True)
fig.savefig(out/"blanked_sine_500ksps_overview_and_edges.png",dpi=180)
