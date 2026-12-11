"""Real PyVISA access to Tektronix TBS2000 oscilloscopes; no simulated fallback.

Reconstructed from the compiled module (instrument.cpython-312.pyc) after the
source file was lost, then extended for multi-channel capture, acquisition
setup, probe gain, waiting for a single sequence and screen images.
"""

from __future__ import annotations

from contextlib import contextmanager
import csv
import importlib
import math
import os
import re
import sys
import threading
import time


class ScopeError(RuntimeError):
    """An actionable connection, instrument, or restoration error."""


_LOCK = threading.RLock()

_MEASUREMENTS = {
    "MEAN": "MEAN", "RMS": "RMS", "PK2PK": "PK2PK", "VPP": "PK2PK",
    "FREQUENCY": "FREQUENCY", "FREQ": "FREQUENCY", "MINIMUM": "MINIMUM",
    "MIN": "MINIMUM", "MAXIMUM": "MAXIMUM", "MAX": "MAXIMUM",
    "RISE": "RISE", "FALL": "FALL", "PERIOD": "PERIOD",
}

_ACQUIRE_MODES = {"SAMPLE": "SAMPLE", "SAMP": "SAMPLE", "AVERAGE": "AVERAGE",
                  "AVE": "AVERAGE", "PEAKDETECT": "PEAKDETECT", "PEAK": "PEAKDETECT"}

MAX_POINTS_PER_CHANNEL = 200_000


def _tek_resources(resources):
    return [name for name in resources
            if re.match(r"USB\d*::(?:0x0?699|1689)::", name, re.I)
            and name.upper().endswith("::INSTR")]


def _value(response):
    text = str(response).strip()
    # Tolerate HEADER ON responses such as ":ACQ:STATE 1".
    if " " in text and re.fullmatch(r":?[A-Za-z][A-Za-z0-9_:]*", text.split()[0]):
        text = text.split(None, 1)[1]
    return text.strip().strip('"')


def _number(value, name, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(f"{name} must be {'positive and ' if positive else ''}finite")
    return float(value)


def _channel(channel):
    if isinstance(channel, bool) or not isinstance(channel, int) or channel not in range(1, 5):
        raise ValueError("channel must be an integer from 1 to 4")
    return f"CH{channel}"


def _on(response):
    return _value(response).upper() in {"1", "ON", "RUN"}


@contextmanager
def _preserve(resource, commands, restore_prefix=()):
    """Save before any mutation; attempt every restoration even after an error."""
    saved = [(command, _value(resource.query(command + "?"))) for command in commands]
    try:
        yield dict(saved)
    finally:
        original_error = sys.exc_info()[1]
        errors = []
        restoration = list(restore_prefix) + [f"{command} {value}" for command, value in reversed(saved)]
        for command in restoration:
            try:
                resource.write(command)
            except Exception as exc:  # keep restoring the rest
                errors.append(f"{command}: {exc}")
        if errors:
            message = "Could not restore oscilloscope settings: " + "; ".join(errors)
            if original_error is not None:
                if hasattr(original_error, "add_note"):
                    original_error.add_note(message)
            else:
                raise ScopeError(message)


def _parse_preamble(text):
    fields = next(csv.reader([text.strip()], delimiter=";", skipinitialspace=True))
    if len(fields) not in (16, 18):
        raise ScopeError(f"Unexpected TBS2000 waveform preamble: expected 16 or 18 fields, got {len(fields)}")
    keys = ("byte_count", "bit_count", "encoding", "binary_format", "byte_order", "waveform_id",
            "point_count", "point_format", "x_unit", "x_increment", "x_zero", "point_offset",
            "y_unit", "y_multiplier", "y_offset", "y_zero")
    preamble = dict(zip(keys, fields))
    if len(fields) == 18:
        preamble["reported_record_length"] = int(fields[16])
        preamble["filter_frequency_hz"] = float(fields[17])
    if preamble["x_unit"].lower() != "s" or preamble["y_unit"].lower() != "v":
        raise ScopeError(f"Expected waveform units s/V, received {preamble['x_unit']}/{preamble['y_unit']}; "
                         "current probes or other units cannot be returned as voltage_v")
    for key in ("byte_count", "bit_count", "point_count"):
        preamble[key] = int(preamble[key])
    for key in ("x_increment", "x_zero", "point_offset", "y_multiplier", "y_offset", "y_zero"):
        preamble[key] = float(preamble[key])
        if not math.isfinite(preamble[key]):
            raise ScopeError(f"Invalid waveform scaling: {key}")
    if preamble["byte_count"] != 1 or preamble["binary_format"].upper() != "RI":
        raise ScopeError("The scope did not select signed 8-bit waveform encoding")
    if preamble["point_format"].upper() != "Y":
        raise ScopeError("Envelope waveform records are not supported; select Sample or Average acquisition")
    return preamble


class ScopeClient:
    def __init__(self, resource=None, backend=None, timeout_ms=None):
        if timeout_ms is None:
            timeout_ms = int(os.environ.get("TEK_TIMEOUT_MS", "10000"))
        if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or not 1 <= timeout_ms <= 120000:
            raise ValueError("timeout_ms must be an integer from 1 to 120000")
        self.resource = resource or os.environ.get("TEK_RESOURCE") or None
        self.backend = backend if backend is not None else os.environ.get("TEK_VISA_BACKEND")
        self.timeout_ms = timeout_ms

    # ------------------------------------------------------------------ VISA
    def _backends(self):
        if self.backend and self.backend.lower() != "auto":
            return ["@ivi"] if self.backend.lower() == "ivi" else [self.backend]
        return ["@ivi", "@py"]

    @staticmethod
    def _manager(backend):
        try:
            pyvisa = importlib.import_module("pyvisa")
        except ImportError as exc:
            raise ScopeError("PyVISA is missing. Install this server's requirements in the selected Python environment.") from exc
        if backend == "@py":
            try:
                package = importlib.import_module("libusb_package")
                usb_backend = importlib.import_module("usb.backend.libusb1")
                # Make the libusb DLL shipped by libusb-package visible to PyUSB.
                usb_backend.get_backend(find_library=package.find_library)
            except ImportError:
                pass
        return pyvisa.ResourceManager(backend)

    @staticmethod
    def _driver_error(errors):
        return ScopeError(
            "Cannot access a Tektronix USB instrument. Install a Windows VISA runtime (TekVISA or NI-VISA) "
            "with USBTMC support, reconnect the USB cable, and close other applications using the scope. "
            "The @py backend additionally needs PyUSB/libusb and a compatible USB driver. Details: "
            + "; ".join(errors))

    def discover(self):
        """Enumerate VISA resources without sending commands to any instrument."""
        diagnostics = []
        with _LOCK:
            for backend in self._backends():
                manager = None
                try:
                    manager = self._manager(backend)
                    resources = _tek_resources(manager.list_resources("USB?*::INSTR"))
                    if resources:
                        return {"resources": resources, "backend": backend or "ivi", "diagnostics": diagnostics}
                    diagnostics.append(f"{backend or 'ivi'}: no VISA resources")
                except Exception as exc:
                    diagnostics.append(f"{backend or 'ivi'}: {exc}")
                finally:
                    if manager is not None:
                        manager.close()
        return {"resources": [], "backend": None, "diagnostics": diagnostics,
                "guidance": str(self._driver_error(diagnostics))}

    @contextmanager
    def _session(self):
        with _LOCK:
            manager = resource = None
            diagnostics = []
            identity = None
            for backend in self._backends():
                try:
                    manager = self._manager(backend)
                    target = self.resource
                    if not target:
                        candidates = _tek_resources(manager.list_resources("USB?*::INSTR"))
                        if len(candidates) != 1:
                            raise ScopeError("Set TEK_RESOURCE explicitly; found " + str(candidates))
                        target = candidates[0]
                    resource = manager.open_resource(target)
                    resource.timeout = self.timeout_ms
                    resource.read_termination = "\n"
                    resource.write_termination = "\n"
                    idn = str(resource.query("*IDN?")).strip()
                    fields = [part.strip() for part in idn.split(",")]
                    if len(fields) < 4 or fields[0].upper() != "TEKTRONIX" or not re.fullmatch(r"TBS2\d{3}[A-Z]*", fields[1], re.I):
                        raise ScopeError(f"Expected a Tektronix TBS2000-series oscilloscope; received {idn!r}")
                    identity = dict(idn=idn, manufacturer=fields[0], model=fields[1], serial=fields[2],
                                    firmware=",".join(fields[3:]), resource=target, backend=backend or "ivi")
                    break
                except Exception as exc:
                    diagnostics.append(f"{backend or 'ivi'}: {exc}")
                    if resource is not None:
                        resource.close()
                        resource = None
                    if manager is not None:
                        manager.close()
                        manager = None
            if identity is None:
                raise self._driver_error(diagnostics)
            try:
                try:
                    with _preserve(resource, ["HEADER"]):
                        resource.write("HEADER OFF")
                        yield resource, identity
                except Exception as exc:
                    if isinstance(exc, (ScopeError, ValueError)):
                        raise
                    notes = " ".join(getattr(exc, "__notes__", []))
                    raise ScopeError(f"Communication with {identity['resource']} failed: {exc}. {notes}".strip()) from exc
            finally:
                try:
                    resource.close()
                finally:
                    manager.close()

    @staticmethod
    def _check_channel(channel, identity):
        match = re.match(r"TBS2\d{2}(\d)", identity["model"], re.I)
        if match and channel > int(match.group(1)):
            raise ValueError(f"{identity['model']} has only {match.group(1)} channels")

    @staticmethod
    def _channel_count(identity):
        match = re.match(r"TBS2\d{2}(\d)", identity["model"], re.I)
        return int(match.group(1)) if match else 4

    # ------------------------------------------------------------- read-only
    def identify(self):
        with self._session() as (_scope, identity):
            return identity

    def get_state(self):
        with self._session() as (scope, identity):
            channels = []
            for number in range(1, self._channel_count(identity) + 1):
                source = f"CH{number}"
                channels.append(dict(
                    channel=number,
                    enabled=_on(scope.query(f"SELECT:{source}?")),
                    scale_volts=float(_value(scope.query(f"{source}:SCALE?"))),
                    position_div=float(_value(scope.query(f"{source}:POSITION?"))),
                    coupling=_value(scope.query(f"{source}:COUPLING?")),
                    probe_gain=float(_value(scope.query(f"{source}:PROBE:GAIN?"))),
                ))
            return dict(
                channels=channels,
                running=_on(scope.query("ACQUIRE:STATE?")),
                acquisition_mode=_value(scope.query("ACQUIRE:MODE?")),
                num_averages=int(float(_value(scope.query("ACQUIRE:NUMAVG?")))),
                stop_after=_value(scope.query("ACQUIRE:STOPAFTER?")),
                seconds_per_div=float(_value(scope.query("HORIZONTAL:SCALE?"))),
                sample_rate_hz=float(_value(scope.query("HORIZONTAL:SAMPLERATE?"))),
                record_length=int(float(_value(scope.query("HORIZONTAL:RECORDLENGTH?")))),
                trigger=dict(
                    state=_value(scope.query("TRIGGER:STATE?")),
                    source=_value(scope.query("TRIGGER:A:EDGE:SOURCE?")),
                    slope=_value(scope.query("TRIGGER:A:EDGE:SLOPE?")),
                    mode=_value(scope.query("TRIGGER:A:MODE?")),
                    level_volts=float(_value(scope.query("TRIGGER:A:LEVEL?"))),
                ),
            )

    def measure(self, channel, measurement):
        source = _channel(channel)
        if not isinstance(measurement, str) or measurement.upper() not in _MEASUREMENTS:
            raise ValueError("measurement must be MEAN, RMS, PK2PK, FREQUENCY, PERIOD, MINIMUM, MAXIMUM, RISE, or FALL")
        kind = _MEASUREMENTS[measurement.upper()]
        with self._session() as (scope, identity):
            self._check_channel(channel, identity)
            if not _on(scope.query(f"SELECT:{source}?")):
                raise ScopeError(f"{source} is disabled; enable it before measuring")
            with _preserve(scope, ["ACQUIRE:STATE"]) as acquisition:
                was_running = _on(acquisition["ACQUIRE:STATE"])
                if was_running:
                    scope.write("ACQUIRE:STATE STOP")
                    scope.query("*OPC?")
                gating = _value(scope.query("MEASUREMENT:GATING?"))
                with _preserve(scope, ["MEASUREMENT:IMMED:SOURCE1", "MEASUREMENT:IMMED:TYPE"]):
                    scope.write(f"MEASUREMENT:IMMED:SOURCE1 {source}")
                    scope.write(f"MEASUREMENT:IMMED:TYPE {kind}")
                    value = float(_value(scope.query("MEASUREMENT:IMMED:VALUE?")))
                    units = _value(scope.query("MEASUREMENT:IMMED:UNITS?"))
                    valid = math.isfinite(value) and abs(value) < 9e36
                    return dict(channel=channel, measurement=kind, value=value if valid else None,
                                units=units, valid=valid, gating=gating,
                                snapshot=dict(was_running=was_running, temporarily_stopped=was_running,
                                              acquisition_restored_on_exit=True))

    # -------------------------------------------------------------- waveforms
    @staticmethod
    def _check_window(start, points, limit):
        if isinstance(start, bool) or not isinstance(start, int) or start < 1:
            raise ValueError("start must be a positive, one-based integer")
        if points is not None and (isinstance(points, bool) or not isinstance(points, int) or not 1 <= points <= limit):
            raise ValueError(f"points must be an integer from 1 to {limit}; use windows for larger records")

    @staticmethod
    def _transfer(scope, source, start, points, record_length):
        """Read one channel window from a stopped record. Caller preserves DATA settings."""
        stop = start + points - 1
        scope.write(f"DATA:SOURCE {source}")
        scope.write("DATA:ENCDG RIBINARY")
        scope.write("DATA:WIDTH 1")
        # The time reference is read with the full record selected.
        scope.write("DATA:START 1")
        scope.write(f"DATA:STOP {record_length}")
        preamble = _parse_preamble(scope.query("WFMOUTPRE?"))
        scope.write(f"DATA:STOP {stop}")
        scope.write(f"DATA:START {start}")
        raw = scope.query_binary_values("CURVE?", datatype="b", is_big_endian=True,
                                        container=list, expect_termination=True)
        if len(raw) != points:
            raise ScopeError(f"Requested {points} waveform samples, received {len(raw)}")
        times = [preamble["x_zero"] + (start - 1 + i - preamble["point_offset"]) * preamble["x_increment"]
                 for i in range(points)]
        volts = [(sample - preamble["y_offset"]) * preamble["y_multiplier"] + preamble["y_zero"] for sample in raw]
        return preamble, stop, times, volts, raw

    def read_waveform(self, channel, start=1, points=2000):
        """Read one stable window; preserve acquisition, HEADER and DATA settings.

        The standard preamble has 16 fields; TBS2074 firmware 1.26 adds
        RECORDLENGTH and FILTERFREQ. Read its time reference at
        DATA:START 1, then transfer only the requested window. The returned
        times are relative to the scope trigger, not to the window start.
        """
        source = _channel(channel)
        self._check_window(start, points, 100000)
        with self._session() as (scope, identity):
            self._check_channel(channel, identity)
            if not _on(scope.query(f"SELECT:{source}?")):
                raise ScopeError(f"{source} is disabled; enable it before reading a waveform")
            with _preserve(scope, ["ACQUIRE:STATE"]) as acquisition:
                was_running = _on(acquisition["ACQUIRE:STATE"])
                if was_running:
                    scope.write("ACQUIRE:STATE STOP")
                    scope.query("*OPC?")
                record_length = int(_value(scope.query("HORIZONTAL:RECORDLENGTH?")))
                stop = start + points - 1
                if stop > record_length:
                    raise ValueError(f"Window {start}..{stop} exceeds the {record_length}-point record")
                with _preserve(scope, ["DATA:SOURCE", "DATA:ENCDG", "DATA:WIDTH", "DATA:START", "DATA:STOP"],
                               restore_prefix=("DATA:START 1",)):
                    preamble, stop, times, volts, _raw = self._transfer(scope, source, start, points, record_length)
                    return dict(channel=channel, resource=identity["resource"], time_s=times, voltage_v=volts,
                                metadata={**preamble, **dict(start=start, stop=stop, points=points,
                                                             record_length=record_length, transfer_bits=8)},
                                snapshot=dict(was_running=was_running, temporarily_stopped=was_running,
                                              acquisition_restored_on_exit=True,
                                              note="Reads the currently available record; does not force a new trigger."))

    def read_waveforms(self, channels, start=1, points=None, keep_stopped=False):
        """Read several channels from the SAME frozen record (one stop for all channels).

        points=None reads from start to the end of the record. keep_stopped=True
        leaves acquisition stopped afterwards (useful after a single sequence).
        """
        if not isinstance(channels, (list, tuple)) or not channels:
            raise ValueError("channels must be a non-empty list of integers from 1 to 4")
        if len(set(channels)) != len(channels):
            raise ValueError("channels must not repeat")
        sources = [_channel(channel) for channel in channels]
        self._check_window(start, points, MAX_POINTS_PER_CHANNEL)
        with self._session() as (scope, identity):
            for channel, source in zip(channels, sources):
                self._check_channel(channel, identity)
                if not _on(scope.query(f"SELECT:{source}?")):
                    raise ScopeError(f"{source} is disabled; enable it before reading a waveform")
            restore = [] if keep_stopped else ["ACQUIRE:STATE"]
            with _preserve(scope, restore) as _acq:
                was_running = _on(scope.query("ACQUIRE:STATE?"))
                if was_running:
                    scope.write("ACQUIRE:STATE STOP")
                    scope.query("*OPC?")
                record_length = int(float(_value(scope.query("HORIZONTAL:RECORDLENGTH?"))))
                count = points if points is not None else record_length - start + 1
                if count < 1 or start + count - 1 > record_length:
                    raise ValueError(f"Window {start}..{start + count - 1} exceeds the {record_length}-point record")
                if count > MAX_POINTS_PER_CHANNEL:
                    raise ValueError(f"{count} points exceed {MAX_POINTS_PER_CHANNEL} per channel; use start/points windows")
                sample_rate = float(_value(scope.query("HORIZONTAL:SAMPLERATE?")))
                acquisition_mode = _value(scope.query("ACQUIRE:MODE?"))
                result = {}
                with _preserve(scope, ["DATA:SOURCE", "DATA:ENCDG", "DATA:WIDTH", "DATA:START", "DATA:STOP"],
                               restore_prefix=("DATA:START 1",)):
                    for channel, source in zip(channels, sources):
                        preamble, stop, times, volts, raw = self._transfer(scope, source, start, count, record_length)
                        result[channel] = dict(preamble=preamble, time_s=times, voltage_v=volts,
                                               raw_min=min(raw), raw_max=max(raw))
                return dict(channels=list(channels), resource=identity["resource"], identity=identity,
                            start=start, stop=start + count - 1, points=count, record_length=record_length,
                            sample_rate_hz=sample_rate, acquisition_mode=acquisition_mode, data=result,
                            snapshot=dict(was_running=was_running, temporarily_stopped=was_running,
                                          left_stopped=keep_stopped or not was_running,
                                          note="All channels come from one frozen acquisition record."))

    # --------------------------------------------------------------- settings
    def configure_channel(self, channel, scale_volts=None, position_div=None, coupling=None,
                          enabled=None, probe_gain=None):
        source = _channel(channel)
        commands = []
        if scale_volts is not None:
            commands.append(f"{source}:SCALE {_number(scale_volts, 'scale_volts', positive=True):.12g}")
        if position_div is not None:
            commands.append(f"{source}:POSITION {_number(position_div, 'position_div'):.12g}")
        if coupling is not None:
            if not isinstance(coupling, str) or coupling.upper() not in {"AC", "DC", "GND"}:
                raise ValueError("coupling must be AC, DC, or GND")
            commands.append(f"{source}:COUPLING {coupling.upper()}")
        if probe_gain is not None:
            # 1x probe -> gain 1.0; 10x probe -> gain 0.1.
            commands.append(f"{source}:PROBE:GAIN {_number(probe_gain, 'probe_gain', positive=True):.12g}")
        if enabled is not None:
            if not isinstance(enabled, bool):
                raise ValueError("enabled must be a boolean")
            commands.append(f"SELECT:{source} {int(enabled)}")
        with self._session() as (scope, identity):
            self._check_channel(channel, identity)
            for command in commands:
                scope.write(command)
            return dict(channel=channel,
                        scale_volts=float(_value(scope.query(f"{source}:SCALE?"))),
                        position_div=float(_value(scope.query(f"{source}:POSITION?"))),
                        coupling=_value(scope.query(f"{source}:COUPLING?")),
                        probe_gain=float(_value(scope.query(f"{source}:PROBE:GAIN?"))),
                        enabled=_on(scope.query(f"SELECT:{source}?")))

    def configure_timebase(self, seconds_per_div):
        value = _number(seconds_per_div, "seconds_per_div", positive=True)
        with self._session() as (scope, _identity):
            scope.write(f"HORIZONTAL:SCALE {value:.12g}")
            return dict(seconds_per_div=float(_value(scope.query("HORIZONTAL:SCALE?"))),
                        sample_rate_hz=float(_value(scope.query("HORIZONTAL:SAMPLERATE?"))),
                        record_length=int(float(_value(scope.query("HORIZONTAL:RECORDLENGTH?")))))

    def configure_acquisition(self, mode=None, num_averages=None, stop_after=None, record_length=None,
                              seconds_per_div=None):
        commands = []
        if mode is not None:
            if not isinstance(mode, str) or mode.upper() not in _ACQUIRE_MODES:
                raise ValueError("mode must be SAMPLE, AVERAGE, or PEAKDETECT")
            commands.append(f"ACQUIRE:MODE {_ACQUIRE_MODES[mode.upper()]}")
        if num_averages is not None:
            if isinstance(num_averages, bool) or num_averages not in (2, 4, 8, 16, 32, 64, 128, 256, 512):
                raise ValueError("num_averages must be a power of two from 2 to 512")
            commands.append(f"ACQUIRE:NUMAVG {num_averages}")
        if stop_after is not None:
            if not isinstance(stop_after, str) or stop_after.upper() not in {"RUNSTOP", "SEQUENCE"}:
                raise ValueError("stop_after must be RUNSTOP or SEQUENCE")
            commands.append(f"ACQUIRE:STOPAFTER {stop_after.upper()}")
        if record_length is not None:
            if isinstance(record_length, bool) or not isinstance(record_length, int) or record_length < 1:
                raise ValueError("record_length must be a positive integer supported by the scope")
            commands.append(f"HORIZONTAL:RECORDLENGTH {record_length}")
        if seconds_per_div is not None:
            commands.append(f"HORIZONTAL:SCALE {_number(seconds_per_div, 'seconds_per_div', positive=True):.12g}")
        with self._session() as (scope, _identity):
            for command in commands:
                scope.write(command)
            scope.query("*OPC?")
            state = dict(acquisition_mode=_value(scope.query("ACQUIRE:MODE?")),
                         num_averages=int(float(_value(scope.query("ACQUIRE:NUMAVG?")))),
                         stop_after=_value(scope.query("ACQUIRE:STOPAFTER?")),
                         record_length=int(float(_value(scope.query("HORIZONTAL:RECORDLENGTH?")))),
                         seconds_per_div=float(_value(scope.query("HORIZONTAL:SCALE?"))),
                         sample_rate_hz=float(_value(scope.query("HORIZONTAL:SAMPLERATE?"))))
            state["record_duration_s"] = state["record_length"] / state["sample_rate_hz"] if state["sample_rate_hz"] else None
            if record_length is not None and state["record_length"] != record_length:
                state["warning"] = f"Requested record_length {record_length}, scope selected {state['record_length']}"
            return state

    def configure_trigger(self, channel, level_volts, slope="RISE", mode="AUTO"):
        source = _channel(channel)
        level = _number(level_volts, "level_volts")
        if not isinstance(slope, str) or slope.upper() not in {"RISE", "FALL"}:
            raise ValueError("slope must be RISE or FALL")
        if not isinstance(mode, str) or mode.upper() not in {"AUTO", "NORMAL"}:
            raise ValueError("mode must be AUTO or NORMAL")
        with self._session() as (scope, identity):
            self._check_channel(channel, identity)
            scope.write("TRIGGER:A:TYPE EDGE")
            scope.write(f"TRIGGER:A:EDGE:SOURCE {source}")
            scope.write(f"TRIGGER:A:EDGE:SLOPE {slope.upper()}")
            scope.write(f"TRIGGER:A:MODE {mode.upper()}")
            scope.write(f"TRIGGER:A:LEVEL {level:.12g}")
            return dict(channel=channel, level_volts=float(_value(scope.query("TRIGGER:A:LEVEL?"))),
                        slope=_value(scope.query("TRIGGER:A:EDGE:SLOPE?")),
                        mode=_value(scope.query("TRIGGER:A:MODE?")))

    def configure_horizontal_position(self, percent):
        value = _number(percent, "percent")
        if not 0 <= value <= 100:
            raise ValueError("percent must be from 0 to 100")
        with self._session() as (scope, _identity):
            scope.write(f"HORIZONTAL:POSITION {value:.12g}")
            return dict(position_percent=float(_value(scope.query("HORIZONTAL:POSITION?"))))

    def acquisition(self, action="run"):
        if action not in {"run", "stop", "single"}:
            raise ValueError("action must be run, stop, or single")
        with self._session() as (scope, _identity):
            if action == "stop":
                scope.write("ACQUIRE:STATE STOP")
            else:
                scope.write("ACQUIRE:STOPAFTER " + ("SEQUENCE" if action == "single" else "RUNSTOP"))
                scope.write("ACQUIRE:STATE RUN")
            return dict(action=action, running=_on(scope.query("ACQUIRE:STATE?")),
                        stop_after=_value(scope.query("ACQUIRE:STOPAFTER?")),
                        trigger_state=_value(scope.query("TRIGGER:STATE?")))

    def wait_for_stop(self, timeout_s=10.0, poll_s=0.1):
        """Poll ACQUIRE:STATE until a single sequence has completed."""
        timeout = _number(timeout_s, "timeout_s", positive=True)
        poll = _number(poll_s, "poll_s", positive=True)
        if timeout > 600:
            raise ValueError("timeout_s must be at most 600")
        with self._session() as (scope, _identity):
            started = time.monotonic()
            while True:
                running = _on(scope.query("ACQUIRE:STATE?"))
                elapsed = time.monotonic() - started
                if not running:
                    return dict(completed=True, elapsed_s=elapsed,
                                trigger_state=_value(scope.query("TRIGGER:STATE?")))
                if elapsed >= timeout:
                    return dict(completed=False, elapsed_s=elapsed,
                                trigger_state=_value(scope.query("TRIGGER:STATE?")),
                                note="Acquisition still running; it was not stopped.")
                time.sleep(poll)

    def screen_image(self, drive=None):
        """Save the screen as PNG on the scope drive, transfer it and delete it.

        Uses SAVE:IMAGE + FILESYSTEM:READFILE. Requires a writable scope drive
        (TEK_SCREENSHOT_DRIVE, default "E:" = front-panel USB stick).
        """
        drive = (drive or os.environ.get("TEK_SCREENSHOT_DRIVE") or "E:").rstrip("/\\")
        if not re.fullmatch(r"[A-Za-z]:", drive):
            raise ValueError('drive must look like "E:"')
        name = f"{drive}/MCPSHOT{int(time.time()) % 100000:05d}.PNG"
        with self._session() as (scope, _identity):
            scope.write(f'SAVE:IMAGE:FILEFORMAT PNG')
            scope.write(f'SAVE:IMAGE "{name}"')
            scope.query("*OPC?")
            previous = scope.read_termination
            try:
                scope.read_termination = None
                scope.write(f'FILESYSTEM:READFILE "{name}"')
                data = scope.read_raw()
            finally:
                scope.read_termination = previous
                try:
                    scope.write(f'FILESYSTEM:DELETE "{name}"')
                except Exception:
                    pass
            if not data.startswith(b"\x89PNG"):
                raise ScopeError(f"Scope did not return a PNG image (got {len(data)} bytes). "
                                 "Insert a USB drive in the scope or set TEK_SCREENSHOT_DRIVE.")
            return data
