"""Offline tests with a fake VISA resource; no hardware is needed."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import instrument  # noqa: E402
from instrument import ScopeClient, ScopeError  # noqa: E402

PREAMBLE_18 = ('1;8;BIN;RI;MSB;"Ch1, DC coupling, 1.0E0 V/div, 2.0E-1 s/div, 20000 points, Sample mode";'
               '{n};Y;"s";1.0E-4;-1.0E0;0;"V";4.0E-2;0.0E0;0.0E0;20000;2.0E7')


class FakeResource:
    def __init__(self):
        self.state = {
            "HEADER": "1", "ACQUIRE:STATE": "1", "ACQUIRE:MODE": "SAMPLE", "ACQUIRE:STOPAFTER": "RUNSTOP",
            "ACQUIRE:NUMAVG": "16", "HORIZONTAL:RECORDLENGTH": "20000", "HORIZONTAL:SCALE": "0.2",
            "HORIZONTAL:SAMPLERATE": "10000", "HORIZONTAL:POSITION": "10",
            "DATA:SOURCE": "CH1", "DATA:ENCDG": "RPBINARY", "DATA:WIDTH": "2", "DATA:START": "1", "DATA:STOP": "2500",
            "TRIGGER:STATE": "AUTO", "TRIGGER:A:EDGE:SOURCE": "CH1", "TRIGGER:A:EDGE:SLOPE": "RISE",
            "TRIGGER:A:MODE": "AUTO", "TRIGGER:A:LEVEL": "0", "MEASUREMENT:GATING": "SCREEN",
            "MEASUREMENT:IMMED:SOURCE1": "CH1", "MEASUREMENT:IMMED:TYPE": "FREQUENCY",
            "MEASUREMENT:IMMED:VALUE": "5.0", "MEASUREMENT:IMMED:UNITS": '"Hz"',
        }
        for ch in range(1, 5):
            self.state.update({f"SELECT:CH{ch}": "1" if ch <= 3 else "0", f"CH{ch}:SCALE": "0.5",
                               f"CH{ch}:POSITION": "0", f"CH{ch}:COUPLING": "DC", f"CH{ch}:PROBE:GAIN": "0.1"})
        self.writes = []
        self.timeout = self.read_termination = self.write_termination = None
        self.fail_curve = False

    def query(self, command):
        if command == "*IDN?":
            return "TEKTRONIX,TBS2074,C012345,CF:91.1CT FV:v1.26"
        if command == "*OPC?":
            return "1"
        if command == "WFMOUTPRE?":
            start, stop = int(self.state["DATA:START"]), int(self.state["DATA:STOP"])
            return PREAMBLE_18.format(n=stop - start + 1)
        key = command.rstrip("?")
        return self.state[key]

    def write(self, command):
        self.writes.append(command)
        key, _, value = command.partition(" ")
        if key in ("SELECT:CH1", "SELECT:CH2", "SELECT:CH3", "SELECT:CH4") or key in self.state:
            self.state[key] = value
        elif key in ("HEADER",):
            self.state[key] = value

    def query_binary_values(self, command, **kwargs):
        if self.fail_curve:
            raise TimeoutError("VI_ERROR_TMO")
        start, stop = int(self.state["DATA:START"]), int(self.state["DATA:STOP"])
        channel = int(self.state["DATA:SOURCE"][-1])
        return [((i * channel) % 200) - 100 for i in range(start, stop + 1)]

    def close(self):
        pass


class FakeManager:
    def __init__(self, scope, resources=("USB0::0x0699::0x03C7::C012345::INSTR",)):
        self.scope, self.resources = scope, list(resources)

    def list_resources(self, pattern):
        return self.resources

    def open_resource(self, resource):
        return self.scope

    def close(self):
        pass


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeResource()
        self.client = ScopeClient(backend="@ivi", timeout_ms=1000)
        ScopeClient._manager = staticmethod(lambda backend: FakeManager(self.fake))

    def test_identify(self):
        self.assertEqual(self.client.identify()["model"], "TBS2074")
        self.assertEqual(self.fake.state["HEADER"], "1")  # HEADER restored

    def test_single_waveform_scaling_and_restore(self):
        result = self.client.read_waveform(1, start=11, points=5)
        self.assertEqual(result["voltage_v"][0], ((11 % 200) - 100) * 0.04)
        self.assertAlmostEqual(result["time_s"][0], -1.0 + 10 * 1e-4)
        self.assertEqual(self.fake.state["DATA:ENCDG"], "RPBINARY")
        self.assertEqual(self.fake.state["ACQUIRE:STATE"], "1")

    def test_multi_channel_same_record(self):
        result = self.client.read_waveforms([1, 2, 3], points=None)
        self.assertEqual(result["points"], 20000)
        self.assertEqual(set(result["data"]), {1, 2, 3})
        self.assertEqual(self.fake.writes.count("ACQUIRE:STATE STOP"), 1)
        self.assertEqual(self.fake.state["ACQUIRE:STATE"], "1")
        self.assertEqual(self.fake.state["DATA:SOURCE"], "CH1")

    def test_keep_stopped(self):
        self.client.read_waveforms([1, 3], points=100, keep_stopped=True)
        self.assertEqual(self.fake.state["ACQUIRE:STATE"], "STOP")

    def test_timeout_restores(self):
        self.fake.fail_curve = True
        with self.assertRaises(ScopeError):
            self.client.read_waveforms([1, 2], points=10)
        self.assertEqual(self.fake.state["ACQUIRE:STATE"], "1")
        self.assertEqual(self.fake.state["DATA:WIDTH"], "2")

    def test_disabled_channel_rejected(self):
        with self.assertRaises(ScopeError):
            self.client.read_waveforms([1, 4])
        self.assertNotIn("ACQUIRE:STATE STOP", self.fake.writes)

    def test_invalid_inputs(self):
        for call in (lambda: self.client.read_waveforms([]), lambda: self.client.read_waveforms([1, 1]),
                     lambda: self.client.read_waveforms([5]), lambda: self.client.configure_acquisition(mode="X"),
                     lambda: self.client.configure_channel(1, probe_gain=0)):
            with self.assertRaises(ValueError):
                call()

    def test_probe_gain_and_acquisition(self):
        self.assertEqual(self.client.configure_channel(1, probe_gain=1.0)["probe_gain"], 1.0)
        state = self.client.configure_acquisition(mode="SAMPLE", record_length=20000, seconds_per_div=0.2)
        self.assertEqual(state["record_duration_s"], 2.0)

    def test_measure(self):
        self.assertEqual(self.client.measure(1, "FREQ")["value"], 5.0)
        self.assertEqual(self.fake.state["MEASUREMENT:IMMED:TYPE"], "FREQUENCY")

    def test_state(self):
        self.assertEqual(len(self.client.get_state()["channels"]), 4)

    def test_wait_for_stop(self):
        self.fake.state["ACQUIRE:STATE"] = "0"
        self.assertTrue(self.client.wait_for_stop(1)["completed"])


if __name__ == "__main__":
    unittest.main()
