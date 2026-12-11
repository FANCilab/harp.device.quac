"""Local stdio MCP server for a Tektronix TBS2000 oscilloscope.

Reconstructed from server.cpython-312.pyc after the source file was lost and
extended ("fork") for the QUAC DI blanking test: multi-channel capture from one
frozen record, acquisition/record-length setup, probe gain, waiting for a single
sequence, horizontal position, PNG plots of captures and scope screen images.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from instrument import ScopeClient

ROOT = Path(__file__).resolve().parent
scope = ScopeClient()
mcp = FastMCP(
    "tektronix-tbs2000",
    instructions=(
        "Controls a local Tektronix TBS2000 through VISA. Start with scope_identify and scope_get_state. "
        "Tools never control the DAC. Configure the scope only as needed for the requested measurement. "
        "Waveform capture briefly stops acquisition and restores its prior state. "
        "For simultaneous channels use scope_capture_channels (one frozen record for all channels). "
        "For a timed record: scope_configure_acquisition, scope_acquisition('single'), drive the device, "
        "scope_wait_for_stop, then scope_capture_channels. "
        "CSV files contain full samples; inline previews are decimated. A missing USB driver must be fixed on the host."
    ),
)

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


def _capture_dir() -> Path:
    destination = Path(os.environ.get("TEK_CAPTURE_DIR", str(ROOT / "captures"))).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")


def _safe_label(label: str | None) -> str:
    if not label:
        return ""
    cleaned = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)[:60]
    return f"_{cleaned}" if cleaned else ""


def _preview_indices(length: int, size: int = 256) -> list[int]:
    size = min(size, length)
    return [round(i * (length - 1) / max(1, size - 1)) for i in range(size)]


@mcp.tool(annotations=READ)
def scope_discover() -> dict:
    """List Tektronix USB VISA resources. Does not change acquisition settings."""
    return scope.discover()


@mcp.tool(annotations=READ)
def scope_identify() -> dict:
    """Read the connected scope's model, serial number and firmware with *IDN?."""
    return scope.identify()


@mcp.tool(annotations=READ)
def scope_get_state() -> dict:
    """Read acquisition, trigger, timebase, record length and channel settings (incl. probe gain)."""
    return scope.get_state()


@mcp.tool(annotations=WRITE)
def scope_measure(
    channel: int,
    measurement: Literal["MEAN", "RMS", "PK2PK", "MINIMUM", "MAXIMUM", "FREQUENCY", "PERIOD", "RISE", "FALL"],
) -> dict:
    """Measure a displayed channel (1-4), restoring the immediate measurement setup.

    An invalid measurement returns valid=false rather than a usable number.
    """
    return scope.measure(channel, measurement)


@mcp.tool(annotations=WRITE)
def scope_capture_waveform(channel: int, points: int = 2000, start: int = 1) -> dict:
    """Capture consecutive samples with time in seconds and amplitude in volts.

    Temporarily freezes acquisition and restores it. Saves every returned sample
    in a new local CSV. Inline preview has at most 256 points and is NOT suitable
    for numerical frequency/noise analysis; use the CSV for that. start is 1-based.
    """
    result = scope.read_waveform(channel=channel, start=start, points=points)
    times = result.pop("time_s")
    volts = result.pop("voltage_v")
    if len(times) != len(volts) or not times:
        raise RuntimeError("Scope returned empty or mismatched waveform arrays.")
    path = _capture_dir() / f"ch{channel}_{_stamp()}_{uuid4().hex[:8]}.csv"
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time_s", "voltage_v"])
        writer.writerows(zip(times, volts))
    indices = _preview_indices(len(times))
    result.update(
        csv_path=str(path),
        sample_count=len(times),
        preview_decimated=len(times) > len(indices),
        preview_time_s=[times[i] for i in indices],
        preview_voltage_v=[volts[i] for i in indices],
    )
    metadata_path = path.with_suffix(".json")
    metadata_path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    result["metadata_path"] = str(metadata_path)
    return result


def _plot(path: Path, times: list[float], series: dict[int, list[float]], title: str) -> str | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    fig, axes = plt.subplots(len(series), 1, sharex=True, figsize=(11, 2.4 * len(series)), squeeze=False)
    for axis, (channel, volts) in zip(axes[:, 0], series.items()):
        axis.plot(times, volts, linewidth=0.7)
        axis.set_ylabel(f"CH{channel} [V]")
        axis.grid(True, alpha=0.3)
    axes[-1, 0].set_xlabel("time from trigger [s]")
    axes[0, 0].set_title(title)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return str(path)


@mcp.tool(annotations=WRITE)
def scope_capture_channels(
    channels: list[int],
    points: int | None = None,
    start: int = 1,
    label: str | None = None,
    keep_stopped: bool = False,
    plot: bool = True,
) -> dict:
    """Capture several channels from ONE frozen acquisition record and save them together.

    All channels share the same trigger and time axis, so edges can be compared
    sample-by-sample. points=None reads the whole record from start (max 200000
    per channel). Writes one CSV (time_s, ch<N>_v ...), a JSON with every
    preamble/scale/record setting, and a PNG plot when matplotlib is available.
    keep_stopped=True leaves acquisition stopped (e.g. after a single sequence).
    The inline result contains only per-channel statistics and a 256-point preview.
    """
    result = scope.read_waveforms(channels=channels, start=start, points=points, keep_stopped=keep_stopped)
    data = result.pop("data")
    first = data[channels[0]]
    times = first["time_s"]
    shared_time = all(
        data[c]["preamble"]["x_increment"] == first["preamble"]["x_increment"]
        and data[c]["preamble"]["x_zero"] == first["preamble"]["x_zero"]
        for c in channels
    )
    base = f"capture_{'-'.join(f'ch{c}' for c in channels)}_{_stamp()}_{uuid4().hex[:6]}{_safe_label(label)}"
    destination = _capture_dir()
    csv_path = destination / f"{base}.csv"
    with csv_path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if shared_time:
            writer.writerow(["time_s", *[f"ch{c}_v" for c in channels]])
            writer.writerows(zip(times, *[data[c]["voltage_v"] for c in channels]))
        else:
            writer.writerow([h for c in channels for h in (f"ch{c}_time_s", f"ch{c}_v")])
            writer.writerows(
                [v for c in channels for v in (data[c]["time_s"][i], data[c]["voltage_v"][i])]
                for i in range(len(times))
            )
    indices = _preview_indices(len(times))
    stats = {}
    for c in channels:
        volts = data[c]["voltage_v"]
        stats[f"ch{c}"] = dict(
            min_v=min(volts), max_v=max(volts), mean_v=sum(volts) / len(volts),
            raw_min=data[c]["raw_min"], raw_max=data[c]["raw_max"],
            lsb_v=data[c]["preamble"]["y_multiplier"],
            clipped=data[c]["raw_min"] <= -127 or data[c]["raw_max"] >= 127,
        )
    metadata = dict(
        result,
        label=label,
        csv_path=str(csv_path),
        shared_time_axis=shared_time,
        sample_interval_s=first["preamble"]["x_increment"],
        first_time_s=times[0],
        last_time_s=times[-1],
        statistics=stats,
        preambles={f"ch{c}": data[c]["preamble"] for c in channels},
        captured_utc=datetime.now(timezone.utc).isoformat(),
    )
    metadata_path = csv_path.with_suffix(".json")
    metadata_path.write_text(json.dumps(metadata, indent=2, allow_nan=False), encoding="utf-8")
    plot_path = None
    if plot:
        plot_path = _plot(csv_path.with_suffix(".png"), times, {c: data[c]["voltage_v"] for c in channels},
                          f"{base} ({result['sample_rate_hz']:.6g} S/s, {result['points']} pts)")
    metadata.pop("preambles")
    metadata.update(
        metadata_path=str(metadata_path),
        plot_path=plot_path,
        preview_decimated=len(times) > len(indices),
        preview_time_s=[times[i] for i in indices],
        preview_voltage_v={f"ch{c}": [data[c]["voltage_v"][i] for i in indices] for c in channels},
    )
    return metadata


@mcp.tool(annotations=WRITE)
def scope_configure_channel(
    channel: int,
    scale_volts: float | None = None,
    position_div: float | None = None,
    coupling: Literal["AC", "DC", "GND"] | None = None,
    enabled: bool | None = None,
    probe_gain: float | None = None,
) -> dict:
    """Set channel display, volts/division, vertical position, coupling or probe gain.

    Unspecified settings remain as configured. probe_gain is the scope's
    attenuation setting: 1.0 for a 1x probe / direct BNC, 0.1 for a 10x probe.
    Make sure the physical probe and instrument attenuation agree.
    """
    return scope.configure_channel(channel, scale_volts, position_div, coupling, enabled, probe_gain)


@mcp.tool(annotations=WRITE)
def scope_configure_timebase(seconds_per_div: float) -> dict:
    """Set the horizontal scale in seconds per division and read back scale, sample rate and record length."""
    return scope.configure_timebase(seconds_per_div)


@mcp.tool(annotations=WRITE)
def scope_configure_acquisition(
    mode: Literal["SAMPLE", "AVERAGE", "PEAKDETECT"] | None = None,
    num_averages: int | None = None,
    stop_after: Literal["RUNSTOP", "SEQUENCE"] | None = None,
    record_length: int | None = None,
    seconds_per_div: float | None = None,
) -> dict:
    """Set acquisition mode, averages, stop condition, record length and horizontal scale.

    Reads back the settings the scope actually selected, including the resulting
    sample rate and record duration. A warning is returned if the scope chose a
    different record length than requested.
    """
    return scope.configure_acquisition(mode, num_averages, stop_after, record_length, seconds_per_div)


@mcp.tool(annotations=WRITE)
def scope_configure_horizontal_position(percent: float) -> dict:
    """Set the trigger point position as a percentage of the record (0-100)."""
    return scope.configure_horizontal_position(percent)


@mcp.tool(annotations=WRITE)
def scope_configure_trigger(
    channel: int,
    level_volts: float,
    slope: Literal["RISE", "FALL"] = "RISE",
    mode: Literal["AUTO", "NORMAL"] = "AUTO",
) -> dict:
    """Configure the edge trigger source, voltage threshold, slope and mode."""
    return scope.configure_trigger(channel, level_volts, slope, mode)


@mcp.tool(annotations=WRITE)
def scope_acquisition(action: Literal["run", "stop", "single"]) -> dict:
    """Run continuously, stop, or arm a single sequence. Single does not wait for trigger."""
    return scope.acquisition(action)


@mcp.tool(annotations=READ)
def scope_wait_for_stop(timeout_s: float = 10.0) -> dict:
    """Wait until a single sequence has finished (ACQUIRE:STATE 0). Never stops acquisition itself."""
    return scope.wait_for_stop(timeout_s)


@mcp.tool(annotations=WRITE)
def scope_save_screenshot(label: str | None = None, drive: str | None = None) -> dict:
    """Save the scope screen as PNG (via a scope drive, default E: USB stick) and copy it locally.

    Experimental on TBS2000: needs a writable drive in the scope. Fails with a
    clear error otherwise; use the PNG plots from scope_capture_channels instead.
    """
    data = scope.screen_image(drive)
    path = _capture_dir() / f"screen_{_stamp()}{_safe_label(label)}.png"
    path.write_bytes(data)
    return dict(path=str(path), bytes=len(data))


def diagnose() -> dict:
    """Host USB and actual SCPI diagnostics, without a simulated success path."""
    import importlib.metadata
    import sys

    def version(name):
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            return None

    result = {
        "python": sys.executable,
        "versions": {name: version(name) for name in ("mcp", "pyvisa", "pyvisa-py", "matplotlib")},
        "resource_override": os.environ.get("TEK_RESOURCE"),
        "backend_override": os.environ.get("TEK_VISA_BACKEND"),
    }
    if os.name == "nt":
        script = (
            "@(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_0699' } | "
            "ForEach-Object { $code=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName "
            "DEVPKEY_Device_ProblemCode -ErrorAction SilentlyContinue).Data; [pscustomobject]@{"
            "name=$_.FriendlyName;instance_id=$_.InstanceId;status=$_.Status;problem_code=$code} }) | "
            "ConvertTo-Json -Compress"
        )
        try:
            process = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                     capture_output=True, text=True, timeout=20, check=True)
            result["windows_usb"] = json.loads(process.stdout) if process.stdout.strip() else []
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            result["windows_usb_error"] = str(exc)
    for operation in ("discover", "identify"):
        try:
            result[operation] = getattr(scope, operation)()
        except Exception as exc:
            result[f"{operation}_error"] = f"{type(exc).__name__}: {exc}"
    result["scpi_verified"] = "identify" in result
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnose", action="store_true", help="Print USB/VISA/*IDN? diagnostic JSON and exit")
    args = parser.parse_args()
    if args.diagnose:
        report = diagnose()
        print(json.dumps(report, indent=2, allow_nan=False))
        raise SystemExit(0 if report["scpi_verified"] else 2)
    mcp.run(transport="stdio")
