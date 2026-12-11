"""Rewrite the SAME AO0 value over and over (AOPortState); count glitches. Separates 'a write happens' from 'the value changes'."""
import sys, threading, time, hashlib
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as sw
sys.path.insert(0, r"D:\Github\Rossi\2P_Circuits\harp.device.quac\software\python")
sys.path.insert(0, r"D:\Github\Rossi\2P_Circuits\harp.device.quac\software\oscilloscope")
from harp import serial
import device as q
import server

CASES = [("same_0x7FFF_0V", 0.0), ("same_0x7FFE_-0.3mV", -0.0003), ("same_0x8000_+0.3mV", 0.0003),
         ("same_+1V", 1.0), ("same_-1V", -1.0)]
REPS = 6
P = lambda v: q.AOPortState.payload_class(ao_channel0=v, ao_channel1=0.0, ao_channel2=0.0, ao_channel3=0.0)


def writer(d, v, stop, counter):
    while not stop.is_set():
        d.write(q.AOPortState, P(v)); counter[0] += 1


server.scope_acquisition("stop")
server.scope_configure_acquisition(mode="SAMPLE", record_length=20000, seconds_per_div=0.0002)
server.scope_configure_trigger(2, 2.0, "RISE", "NORMAL")
seen = set()
with serial.open_device(q, port="COM14") as d:
    d.write(q.DacAbort, 0x0F); time.sleep(0.05)
    for label, v in CASES:
        d.write(q.AOPortState, P(v)); time.sleep(0.1)
        server.scope_configure_channel(1, scale_volts=0.05, position_div=-v / 0.05)
        stop, counter = threading.Event(), [0]
        th = threading.Thread(target=writer, args=(d, v, stop, counter)); th.start()
        t0 = time.monotonic(); time.sleep(0.1)
        peaks, ns = [], 0
        for k in range(REPS):
            server.scope_acquisition("single"); time.sleep(0.2); server.scope_wait_for_stop(10)
            r = server.scope_capture_channels([1], label=f"same_{label}_{k}", plot=(k == 0))
            t, a = np.loadtxt(r["csv_path"], delimiter=",", skiprows=1).T
            h = hashlib.md5(a.tobytes()).hexdigest()
            if h in seen: continue
            seen.add(h); ns += 1
            dt = t[1] - t[0]; n = int(2e-6 / dt) | 1
            ex = a - np.median(sw(np.pad(a, n // 2, mode="edge"), n), axis=1); big = np.abs(ex) > 0.012
            for s in np.where(big[1:] & ~big[:-1])[0]:
                e = s + 1
                while e < len(big) and big[e]: e += 1
                seg = ex[s + 1:e]; peaks.append(seg[np.argmax(np.abs(seg))] * 1e3)
        stop.set(); th.join()
        rate = counter[0] / (time.monotonic() - t0)
        pk = np.abs(peaks)
        print(f"{label:20s} writes/s={rate:6.0f} records={ns} glitches={len(pk):3d} "
              f"|peak| median={np.median(pk) if len(pk) else 0:5.1f} max={pk.max() if len(pk) else 0:5.1f} mV", flush=True)
    d.write(q.AOPortState, P(0.0))
server.scope_acquisition("stop"); server.scope_configure_channel(1, scale_volts=0.05, position_div=0)
server.scope_configure_acquisition(record_length=20000, seconds_per_div=0.0001)
server.scope_configure_trigger(2, 2.0, "RISE", "AUTO"); server.scope_acquisition("run")
