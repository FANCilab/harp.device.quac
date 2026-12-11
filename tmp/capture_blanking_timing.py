"""Capture a DAC update-rate sweep using the existing QUAC and scope clients."""
from contextlib import ExitStack
from datetime import datetime
import argparse
import json
from pathlib import Path
import sys
from time import monotonic, sleep

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "software/python"), str(ROOT / "software/oscilloscope")]

import device as quac
from harp import serial
from harp.device import core
from instrument import ScopeClient

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--maximum", action="store_true")
parser.add_argument("--gate-channel", type=int, choices=(2, 3), default=2)
args = parser.parse_args()
gate_channel = args.gate_channel
scope = ScopeClient(resource="USB::0x0699::0x03C6::C020079::INSTR",
                    backend="@ivi", timeout_ms=3500)
output = ROOT / "output" / ("blanking_timing_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
output.mkdir(parents=True)
print("OUTPUT", output, flush=True)

ao0 = quac.AnalogOutputs.AO0
registers = (quac.PinModeDI0, quac.AOChannelsAssignedToDI0, quac.DIPortInvert,
             quac.ActivePlayer0, quac.SineSettings0)
original_scope = scope.get_state()
with scope._session() as (resource, _):
    original_position = float(resource.query("HORIZONTAL:POSITION?"))
metadata = {"scope": scope.identify(), "method": f"CH1 AO0 and CH{gate_channel} generator feed, direct 1x",
            "captures": [], "events": [], "settings": {}}


def save_capture(rate, index):
    scope.acquisition("single")
    if not scope.wait_for_stop(timeout_s=3, poll_s=0.05)["completed"]:
        raise RuntimeError(f"No gate trigger on CH{gate_channel}")
    snap = scope.read_waveforms([1, gate_channel], keep_stopped=True)
    a, b = snap.pop("data").values()
    assert np.allclose(a["time_s"], b["time_s"], rtol=0, atol=1e-12)
    if args.maximum:
        planned = 1e9 if gate_channel == 3 else 500e6
        assert snap["sample_rate_hz"] == planned and np.isclose(a["preamble"]["x_increment"], 1/planned, rtol=1e-6, atol=0)
        path = f"{rate}_{index:02}.npz"
        np.savez_compressed(output / path, time_s=a["time_s"], ao0_v=a["voltage_v"], gate_v=b["voltage_v"])
    else:
        path = f"{rate}_{index:02}.csv"
        np.savetxt(output / path, np.column_stack((a["time_s"], a["voltage_v"], b["voltage_v"])),
                   delimiter=",", header="time_s,ao0_v,gate_v", comments="", fmt="%.10g")
    snap["channels_metadata"] = [{k: v for k, v in c.items() if k not in ("time_s", "voltage_v")}
                                 for c in (a, b)]
    metadata["captures"].append(dict(path=path, update_rate=rate, **snap))
    return min(b["voltage_v"]), max(b["voltage_v"])


try:
    scope.configure_channel(1, scale_volts=1, position_div=-2, coupling="DC", enabled=True)
    for other in set((2, 3, 4)) - {gate_channel}:
        scope.configure_channel(other, enabled=False)
    scope.configure_channel(gate_channel, scale_volts=.5, position_div=-3, coupling="DC", enabled=True, probe_gain=1)
    scope.configure_trigger(gate_channel, 1.95, slope="RISE", mode="NORMAL")
    if args.maximum:
        scope.configure_horizontal_position(30)
        config = scope.configure_acquisition(mode="SAMPLE", seconds_per_div=2e-9, record_length=200000)
        print("Scope setup", config, flush=True)
    else:
        scope.configure_acquisition(mode="SAMPLE", seconds_per_div=.0001, record_length=20000)
    low, high = save_capture(0, 0)
    if not low < 1.0 or not 2.5 < high < 4.2:
        raise RuntimeError(f"Unexpected gate levels on CH{gate_channel}: {low}, {high}")
    with serial.open_device(quac, port="COM14") as device:
        firmware = tuple(int(device.read(r).payload) for r in
                         (core.FirmwareVersionHigh, core.FirmwareVersionLow))
        metadata["firmware"] = firmware
        if firmware != (3, 0) or not int(device.read(quac.DacReady).payload) & 1:
            raise RuntimeError(f"Expected firmware 3.0 with AO0 ready and idle, got {firmware}")
        previous = {reg: device.read(reg).payload for reg in registers}
        try:
            device.write(quac.PinModeDI0, quac.DIPinMode.BLANKING)
            device.write(quac.AOChannelsAssignedToDI0, 1)
            device.write(quac.DIPortInvert, int(previous[quac.DIPortInvert]) | 1)
            for reg in registers[:3]:
                metadata["settings"][reg.__name__] = int(device.read(reg).payload)
            assert metadata["settings"]["PinModeDI0"] == 2
            assert metadata["settings"]["AOChannelsAssignedToDI0"] == 1
            assert metadata["settings"]["DIPortInvert"] & 1
            device.write(quac.ActivePlayer0, quac.PlayerType.SINE)
            with ExitStack() as subscriptions:
                for reg in (quac.DacSchedulerError, quac.DacFinished):
                    subscriptions.enter_context(device.subscribe(reg, lambda msg, reg=reg:
                        metadata["events"].append(dict(register=reg.__name__,
                            value=int(msg.payload), timestamp=msg.timestamp))))
                sweep = ((500000, 36), (100000, 12), (200000, 12)) if args.maximum else ((100000, 10), (50000, 10), (200000, 10))
                for rate, count in sweep:
                    settings = quac.SineSettings0.payload_class(
                        cycles=0, duration=0, update_frequency=rate, frequency=20,
                        amplitude=2.5, vertical_shift=2.5, normalized_phase_shift=0.0)
                    device.write(quac.SineSettings0, settings)
                    readback = device.read(quac.SineSettings0).payload
                    assert int(readback.update_frequency) == rate
                    metadata["settings"][str(rate)] = str(readback)
                    deadline = monotonic() + 2
                    while not int(device.read(quac.DacReady).payload) & 1:
                        if monotonic() >= deadline:
                            raise RuntimeError("AO0 failed to arm")
                        sleep(.025)
                    device.write(quac.DacStart, ao0)
                    sleep(.08)
                    try:
                        for index in range(1, count+1):
                            save_capture(rate, index)
                    finally:
                        device.write(quac.DacAbort, ao0)
                        device.write(quac.AOChannel0, 0.0)
                    print(f"{rate} updates/s: {count} records saved", flush=True)
        finally:
            device.write(quac.DacAbort, ao0)
            device.write(quac.AOChannel0, 0.0)
            for reg in (quac.ActivePlayer0, quac.SineSettings0,
                        quac.AOChannelsAssignedToDI0, quac.PinModeDI0, quac.DIPortInvert):
                device.write(reg, previous[reg])
            metadata["cleanup_ao0_v"] = float(device.read(quac.AOChannel0).payload)
            metadata["cleanup_dac_ready"] = int(device.read(quac.DacReady).payload)
finally:
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    for ch in original_scope["channels"]:
        scope.configure_channel(ch["channel"], scale_volts=ch["scale_volts"],
                                coupling=ch["coupling"], position_div=ch["position_div"],
                                enabled=ch["enabled"], probe_gain=ch["probe_gain"])
    scope.configure_horizontal_position(original_position)
    scope.configure_acquisition(mode=original_scope["acquisition_mode"],
                                seconds_per_div=original_scope["seconds_per_div"],
                                record_length=original_scope["record_length"])
    trigger = original_scope["trigger"]
    scope.configure_trigger(int(trigger["source"][2:]), trigger["level_volts"],
                            slope=trigger["slope"], mode=trigger["mode"])
    scope.acquisition("run" if original_scope["running"] else "stop")
