"""Sine on AO0 WITHOUT blanking; count glitches per DAC update in the positive vs negative half."""
import sys, time
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as sw
sys.path.insert(0, r"D:\Github\Rossi\2P_Circuits\harp.device.quac\software\python")
sys.path.insert(0, r"D:\Github\Rossi\2P_Circuits\harp.device.quac\software\oscilloscope")
from harp import serial
import device as q
import server

AMP = float(sys.argv[1]) if len(sys.argv) > 1 else 0.03
AO0 = q.AnalogOutputs.AO0
s = q.SineSettings0.payload_class(cycles=0, duration=0, update_frequency=100000, frequency=20,
                                  amplitude=AMP, vertical_shift=0.0, normalized_phase_shift=0.0)
server.scope_acquisition("stop")
server.scope_configure_channel(1, scale_volts=max(0.01, AMP / 3), position_div=0)
server.scope_configure_acquisition(mode="SAMPLE", record_length=200000, seconds_per_div=0.004)  # 40 ms, 200 ns
server.scope_configure_trigger(2, 2.0, "RISE", "NORMAL")
with serial.open_device(q, port="COM14") as d:
    d.write(q.DacAbort, AO0)
    d.write(q.PinModeDI0, q.DIPinMode.NONE)
    d.write(q.ActivePlayer0, q.PlayerType.SINE); d.write(q.SineSettings0, s); d.write(q.DacStart, AO0)
    time.sleep(0.3)
    stats = {"pos": [0, 0.0, []], "neg": [0, 0.0, []]}
    for k in range(3):
        server.scope_acquisition("single"); time.sleep(0.3); server.scope_wait_for_stop(10)
        r = server.scope_capture_channels([1], label=f"noblank_amp{int(AMP*1000)}mV_{k}", plot=(k == 0))
        t, a = np.loadtxt(r["csv_path"], delimiter=",", skiprows=1).T
        dt = t[1] - t[0]; n = int(3e-6 / dt) | 1
        base = np.median(sw(np.pad(a, n // 2, mode="edge"), n), axis=1)
        smooth = np.convolve(a, np.ones(201) / 201, "same")
        ex = a - base; thr = max(0.012, 6 * np.median(np.abs(ex)) / 0.6745)
        big = np.abs(ex) > thr
        for half, m in (("pos", smooth > AMP * 0.1), ("neg", smooth < -AMP * 0.1)):
            stats[half][1] += m.sum() * dt
        for st in np.where(big[1:] & ~big[:-1])[0]:
            e = st + 1
            while e < len(big) and big[e]: e += 1
            seg = ex[st + 1:e]; pk = seg[np.argmax(np.abs(seg))] * 1e3
            half = "pos" if smooth[st] > AMP * 0.1 else ("neg" if smooth[st] < -AMP * 0.1 else None)
            if half: stats[half][0] += 1; stats[half][2].append(abs(pk))
        print("record", k, r["plot_path"], "thr mV %.1f" % (thr * 1e3), flush=True)
    for half, (cnt, dur, pks) in stats.items():
        upd = dur * 100000
        print(f"{half}: time {dur*1e3:.1f} ms = {upd:.0f} DAC updates, glitches {cnt} ({cnt/upd*100 if upd else 0:.2f}% of updates)"
              + (f", |peak| median {np.median(pks):.1f} max {max(pks):.1f} mV" if pks else ""))
    d.write(q.DacAbort, AO0)
server.scope_acquisition("stop")
server.scope_configure_acquisition(record_length=20000, seconds_per_div=0.0001)
server.scope_configure_trigger(2, 2.0, "RISE", "AUTO"); server.scope_acquisition("run")
