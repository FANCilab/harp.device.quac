"""Acquire a multi-period overview at the documented maximum DAC rate."""
import json
from pathlib import Path
import sys
from time import monotonic, sleep

import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "software/python"), str(root / "software/oscilloscope")]
import device as q
from harp import serial
from harp.device import core
from instrument import ScopeClient, _parse_preamble, _preserve

out = root / "output/blanking_timing_20261130_165456"
scope = ScopeClient(resource="USB::0x0699::0x03C6::C020079::INSTR", backend="@ivi", timeout_ms=18000)
initial_scope = scope.get_state()
meta = {"channels": {"1": "AO0", "3": "DI0 generator feed"}, "dac_update_sps": 500000}
ao0 = q.AnalogOutputs.AO0

try:
    scope.configure_channel(2, enabled=False)
    scope.configure_channel(4, enabled=False)
    scope.configure_channel(1, scale_volts=1, position_div=-2, coupling="DC", enabled=True)
    scope.configure_channel(3, scale_volts=.5, position_div=-3, coupling="DC", enabled=True, probe_gain=1)
    scope.configure_trigger(3, 1.95, slope="RISE", mode="NORMAL")
    meta["scope_setup"] = scope.configure_acquisition(
        mode="SAMPLE", record_length=20_000_000, seconds_per_div=.01)
    print("Overview scope setup:", meta["scope_setup"], flush=True)
    length = meta["scope_setup"]["record_length"]
    assert meta["scope_setup"]["record_duration_s"] >= .125
    with serial.open_device(q, port="COM14") as d:
        version = [int(d.read(x).payload) for x in (core.FirmwareVersionHigh,core.FirmwareVersionLow)]
        assert version == [3,0] and int(d.read(q.DacReady).payload)&1
        meta["firmware"] = version
        regs = (q.PinModeDI0,q.AOChannelsAssignedToDI0,q.DIPortInvert,q.ActivePlayer0,q.SineSettings0)
        original = {reg: d.read(reg).payload for reg in regs}
        try:
            d.write(q.PinModeDI0, q.DIPinMode.BLANKING)
            d.write(q.AOChannelsAssignedToDI0, 1)
            d.write(q.DIPortInvert, int(original[q.DIPortInvert]) | 1)
            assert int(d.read(q.PinModeDI0).payload) == 2
            assert int(d.read(q.AOChannelsAssignedToDI0).payload) == 1
            assert int(d.read(q.DIPortInvert).payload)&1
            d.write(q.ActivePlayer0, q.PlayerType.SINE)
            settings = q.SineSettings0.payload_class(cycles=1, duration=3_000_000,
                update_frequency=500000, frequency=20, amplitude=2.5, vertical_shift=2.5,
                normalized_phase_shift=0.)
            d.write(q.SineSettings0,settings)
            readback = d.read(q.SineSettings0).payload
            meta["readback"] = str(readback)
            fields = ("cycles", "duration", "update_frequency", "frequency",
                      "amplitude", "vertical_shift", "normalized_phase_shift")
            if any(getattr(readback, key) != getattr(settings, key) for key in fields):
                raise RuntimeError(f"Readback settings differ from requested settings: {readback}")
            deadline = monotonic() + 2
            while not int(d.read(q.DacReady).payload)&1:
                if monotonic() >= deadline:
                    raise RuntimeError("AO0 failed to arm")
                sleep(.03)
            d.write(q.DacStart,ao0)
            sleep(.36)
            scope.acquisition("single")
            if not scope.wait_for_stop(timeout_s=2)["completed"]:
                raise RuntimeError("No trigger on CH3")
            print("Frozen long record captured", flush=True)
        finally:
            d.write(q.DacAbort, ao0)
            d.write(q.AOChannel0, 0.)
            for reg in (q.ActivePlayer0,q.SineSettings0,q.AOChannelsAssignedToDI0,q.PinModeDI0,q.DIPortInvert):
                d.write(reg,original[reg])
            meta["cleanup_ao0_v"] = float(d.read(q.AOChannel0).payload)
    raw = {}
    meta["preambles"] = {}
    with scope._session() as (r,_):
        commands = ["DATA:SOURCE", "DATA:ENCDG", "DATA:WIDTH", "DATA:START", "DATA:STOP"]
        with _preserve(r, commands, restore_prefix=("DATA:START 1",)):
            r.write("DATA:ENCDG RIBINARY")
            r.write("DATA:WIDTH 1")
            for ch in (1,3):
                r.write(f"DATA:SOURCE CH{ch}")
                r.write("DATA:START 1")
                r.write(f"DATA:STOP {length}")
                preamble = _parse_preamble(r.query("WFMOUTPRE?"))
                meta["preambles"][str(ch)] = preamble
                samples = np.empty(length, dtype=np.int8)
                for start in range(0,length,2_000_000):
                    end = min(start+2_000_000,length)
                    r.write(f"DATA:STOP {end}")
                    r.write(f"DATA:START {start+1}")
                    chunk = r.query_binary_values("CURVE?", datatype="b", container=np.array,
                                                  chunk_size=262144, expect_termination=True)
                    if len(chunk) != end-start:
                        raise ValueError(f"CH{ch} returned {len(chunk)} samples, expected {end-start}")
                    samples[start:end] = chunk
                raw[f"ch{ch}_codes"] = samples
                print(f"CH{ch}: read {len(samples):,} samples at {1/preamble['x_increment']:g} S/s",flush=True)
    np.savez_compressed(out/"overview_500ksps_raw.npz",**raw)
finally:
    (out/"overview_500ksps_metadata.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    for ch in initial_scope["channels"]:
        scope.configure_channel(ch["channel"],scale_volts=ch["scale_volts"],position_div=ch["position_div"],
                                coupling=ch["coupling"],enabled=ch["enabled"],probe_gain=ch["probe_gain"])
    scope.configure_acquisition(mode=initial_scope["acquisition_mode"],record_length=initial_scope["record_length"],
                                seconds_per_div=initial_scope["seconds_per_div"])
    tr = initial_scope["trigger"]
    scope.configure_trigger(int(tr["source"][2:]),tr["level_volts"],mode=tr["mode"],slope=tr["slope"])
    scope.acquisition("run" if initial_scope["running"] else "stop")
