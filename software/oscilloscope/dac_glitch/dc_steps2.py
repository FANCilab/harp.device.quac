"""AO0 alternates between two DC levels (AOPortState); scope records short windows; count glitches per case."""
import sys, threading, time, hashlib
import numpy as np
sys.path.insert(0, r"D:\Github\Rossi\2P_Circuits\harp.device.quac\software\python")
sys.path.insert(0, r"D:\Github\Rossi\2P_Circuits\harp.device.quac\software\oscilloscope")
from harp import serial
import device as q
import server

CASES = [("cross_0x7FFF_0x8000", 0.0, 0.0003), ("below_0x7FFE_0x7FFF", -0.0003, 0.0),
         ("above_0x8000_0x8001", 0.0003, 0.0006), ("cross_big_-30_+30mV", -0.03, 0.03),
         ("above_big_+5_+65mV", 0.005, 0.065)]
REPS = 6
P = lambda v: q.AOPortState.payload_class(ao_channel0=v, ao_channel1=0.0, ao_channel2=0.0, ao_channel3=0.0)

def writer(d, va, vb, stop):
    k = 0
    while not stop.is_set():
        d.write(q.AOPortState, P(va if k % 2 == 0 else vb)); k += 1

server.scope_acquisition("stop")
server.scope_configure_channel(1, scale_volts=0.05, position_div=0)
server.scope_configure_acquisition(mode="SAMPLE", record_length=20000, seconds_per_div=0.0002)  # 2 ms, 100 ns
server.scope_configure_trigger(2, 2.0, "RISE", "NORMAL")
seen = set()
with serial.open_device(q, port="COM14") as d:
    d.write(q.DacAbort, 0x0F); time.sleep(0.05)
    for label, va, vb in CASES:
        stop = threading.Event(); th = threading.Thread(target=writer, args=(d, va, vb, stop)); th.start()
        time.sleep(0.1)
        peaks, steps, ns = [], 0, 0
        for k in range(REPS):
            server.scope_acquisition("single"); time.sleep(0.3); server.scope_wait_for_stop(10)
            r = server.scope_capture_channels([1], label=f"dc2_{label}_{k}", plot=(k == 0))
            t, a = np.loadtxt(r["csv_path"], delimiter=",", skiprows=1).T
            h = hashlib.md5(a.tobytes()).hexdigest()
            if h in seen: print("  DUPLICATE record", label, k); continue
            seen.add(h); ns += 1
            dt = t[1] - t[0]; n = int(2e-6 / dt) | 1
            from numpy.lib.stride_tricks import sliding_window_view as sw
            med = np.median(sw(np.pad(a, n // 2, mode="edge"), n), axis=1)
            ex = a - med; big = np.abs(ex) > 0.012
            for s in np.where(big[1:] & ~big[:-1])[0]:
                e = s + 1
                while e < len(big) and big[e]: e += 1
                seg = ex[s + 1:e]; peaks.append(seg[np.argmax(np.abs(seg))] * 1e3)
            if abs(vb - va) > 0.02:
                sm = np.convolve(a, np.ones(31) / 31, "same"); mid = (va + vb) / 2
                steps += int(np.sum(np.diff(np.sign(sm[50:-50] - mid)) != 0))
        stop.set(); th.join()
        pk = np.abs(peaks)
        print(f"{label:22s} records={ns} glitches={len(peaks):3d} |peak| median={np.median(pk) if len(pk) else 0:5.1f} max={pk.max() if len(pk) else 0:5.1f} mV"
              + (f" | DC steps seen={steps}" if steps else ""), flush=True)
    d.write(q.AOPortState, P(0.0))
server.scope_acquisition("stop"); server.scope_configure_acquisition(record_length=20000, seconds_per_div=0.0001); server.scope_configure_trigger(2, 2.0, "RISE", "AUTO"); server.scope_acquisition("run")
