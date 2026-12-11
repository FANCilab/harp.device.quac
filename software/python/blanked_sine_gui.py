#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp",
# ]
# ///
"""Software trigger with a button: 20 Hz sine on AO0, blanked by DI0.

A small window with one button: click to start the sine, click again to
stop it.

    DI0 HIGH -> AO0 forced to 0 V (blanked)
    DI0 LOW  -> AO0 follows the sine

With REFERENCE_ON_AO1 the same sine also plays on AO1, NOT blanked, so on a
scope you can compare the two.
"""

import os
import queue
import tkinter as tk

from harp import serial
from harp.device.client import DeviceError
from harp.protocol import HarpMessage

import device as quac

# ----CUSTOM SETTINGS------------------------------------------------
COM_PORT = "/dev/ttyACM0" if os.name == "posix" else "COM14"

FREQUENCY_HZ = 20
AMPLITUDE_VOLTS = 1.0          # peak, from the centre of the sine
# Firmware 1.0 applies vertical_shift DOUBLED (2.5 gives +5 V). Leave it at 0,
# or check the real output on a scope before connecting anything.
VERTICAL_SHIFT_VOLTS = 0.0
UPDATE_FREQUENCY_HZ = 100_000   # DAC samples per second
DURATION_US = 0                 # 0 = play until the button is clicked again
REFERENCE_ON_AO1 = True         # also play the sine, unblanked, on AO1
# ----END OF CUSTOM SETTINGS-----------------------------------------

AO0, AO1 = quac.AnalogOutputs.AO0, quac.AnalogOutputs.AO1
CHANNELS = AO0 | AO1 if REFERENCE_ON_AO1 else AO0
SINE = dict(cycles=0 if DURATION_US == 0 else 1, duration=DURATION_US,
            update_frequency=UPDATE_FREQUENCY_HZ, frequency=FREQUENCY_HZ,
            amplitude=AMPLITUDE_VOLTS, vertical_shift=VERTICAL_SHIFT_VOLTS,
            normalized_phase_shift=0.0)


class BlankedSineApp:
    """The window, plus the QUAC commands behind its button."""

    def __init__(self, root: tk.Tk, device):
        self.root, self.device = root, device
        self.playing = False
        # Harp events arrive on another thread; Tkinter may only be touched
        # from this one, so events go through a queue polled with after().
        self.events: queue.Queue[HarpMessage] = queue.Queue()

        root.title("QUAC blanked sine")
        tk.Label(root, text=f"AO0: {FREQUENCY_HZ} Hz sine, ±{AMPLITUDE_VOLTS} V, "
                            f"blanked by DI0", font=("Segoe UI", 11)).pack(padx=20, pady=(15, 5))
        self.button = tk.Button(root, text="Start", width=14, height=2,
                                font=("Segoe UI", 14, "bold"), bg="#3a7", fg="white",
                                command=self.toggle)
        self.button.pack(padx=20, pady=10)
        self.status = tk.Label(root, text="Stopped", font=("Segoe UI", 10))
        self.status.pack(padx=20, pady=(0, 15))
        root.after(50, self.poll_events)

    def ao0_is_playing(self) -> bool:
        """Ask the QUAC: reading AOChannel0 is refused while AO0 is playing."""
        try:
            self.device.read(quac.AOChannel0)
            return False
        except DeviceError:
            return True

    def toggle(self) -> None:
        # Decide from the device's real state, not from what we remember.
        if self.ao0_is_playing():
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        # Write the settings before every start: after a DacAbort the player
        # is not re-armed, and a start without this stays silent.
        self.device.write(quac.SineSettings0, quac.SineSettings0.payload_class(**SINE))
        if REFERENCE_ON_AO1:
            self.device.write(quac.SineSettings1, quac.SineSettings1.payload_class(**SINE))
        reply = self.device.write(quac.DacStart, CHANNELS)  # one command: in step
        self.playing = True
        self.button.config(text="Stop", bg="#c44")
        self.status.config(text=f"Playing, started at t={reply.timestamp:.4f} s")

    def stop(self) -> None:
        reply = self.device.write(quac.DacAbort, CHANNELS)
        self.set_stopped(f"Stopped at t={reply.timestamp:.4f} s")

    def set_stopped(self, text: str) -> None:
        self.playing = False
        self.button.config(text="Start", bg="#3a7")
        self.status.config(text=text)

    def poll_events(self) -> None:
        while not self.events.empty():
            msg = self.events.get()  # DacFinished: only when DURATION_US > 0
            self.set_stopped(f"Finished at t={msg.timestamp:.4f} s")
        self.root.after(50, self.poll_events)


def setup(device) -> None:
    """Configure DI0 blanking and the sine players (once, at startup)."""
    device.write(quac.DacAbort, AO0 | AO1)  # DI0 settings need AO0 stopped
    device.write(quac.PinModeDI0, quac.DIPinMode.BLANKING)
    device.write(quac.AOChannelsAssignedToDI0, 0b0001)  # bit 0 = AO0 only
    device.write(quac.ActivePlayer0, quac.PlayerType.SINE)
    if REFERENCE_ON_AO1:
        device.write(quac.ActivePlayer1, quac.PlayerType.SINE)


if __name__ == "__main__":
    with serial.open_device(quac, port=COM_PORT) as device:
        setup(device)
        root = tk.Tk()
        app = BlankedSineApp(root, device)
        with device.subscribe(quac.DacFinished, app.events.put):
            root.mainloop()
        device.write(quac.DacAbort, AO0 | AO1)  # window closed: stop outputs
