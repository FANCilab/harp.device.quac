import sys
sys.path.insert(0, r"D:\Github\Rossi\2P_Circuits\harp.device.quac\software\python")
from harp import serial
import device as q
amp, shift = float(sys.argv[1]), float(sys.argv[2])
AO0 = q.AnalogOutputs.AO0
s = q.SineSettings0.payload_class(cycles=0, duration=0, update_frequency=100000, frequency=20,
                                  amplitude=amp, vertical_shift=shift, normalized_phase_shift=0.0)
with serial.open_device(q, port="COM14") as d:
    d.write(q.DacAbort, AO0)
    d.write(q.PinModeDI0, q.DIPinMode.BLANKING); d.write(q.AOChannelsAssignedToDI0, 1)
    d.write(q.DIPortInvert, int(d.read(q.DIPortInvert).payload) | 1)
    d.write(q.ActivePlayer0, q.PlayerType.SINE); d.write(q.SineSettings0, s); d.write(q.DacStart, AO0)
    print("DI0", d.read(q.PinModeDI0).payload, "assign", d.read(q.AOChannelsAssignedToDI0).payload,
          "invert", d.read(q.DIPortInvert).payload, "amp", amp, "shift", shift)
