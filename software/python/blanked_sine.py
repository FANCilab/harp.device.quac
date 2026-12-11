#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp",
# ]
# ///
"""20 Hz sine on AO0, blanked by DI0, started and stopped with Enter.

    INVERT_BLANK = False:
        DI0 HIGH -> AO0 forced to 0 V (blanked)
        DI0 LOW  -> AO0 follows the sine
    INVERT_BLANK = True:
        DI0 LOW  -> AO0 forced to 0 V (blanked)
        DI0 HIGH -> AO0 follows the sine

Press Enter to start the sine, Enter again to stop it, q + Enter to quit.

Hardware: the blanking signal (e.g. a square wave, 0-3.3 V) on DI0,
AO0 to the scope or the LED driver.
"""

import os

from harp import serial
from harp.protocol import HarpMessage

import device as quac

# ----CUSTOM SETTINGS------------------------------------------------
COM_PORT = "/dev/ttyACM0" if os.name == "posix" else "COM14"

FREQUENCY_HZ = 20
AMPLITUDE_VOLTS = 2.0         # peak, from the centre of the sine
# Firmware 1.0 applies vertical_shift DOUBLED (2.5 gives +5 V). Leave it at 0,
# or check the real output on a scope before connecting anything.
VERTICAL_SHIFT_VOLTS = 2.0
UPDATE_FREQUENCY_HZ = 100_000  # DAC samples per second
DURATION_US = 0                # 0 = play until Enter is pressed again
INVERT_BLANK = True            # True = blank while DI0 is LOW instead of HIGH
# ----END OF CUSTOM SETTINGS-----------------------------------------

AO0 = quac.AnalogOutputs.AO0
SETTINGS = quac.SineSettings0.payload_class(
    cycles=0 if DURATION_US == 0 else 1,
    duration=DURATION_US,
    update_frequency=UPDATE_FREQUENCY_HZ,
    frequency=FREQUENCY_HZ,
    amplitude=AMPLITUDE_VOLTS,
    vertical_shift=VERTICAL_SHIFT_VOLTS,
    normalized_phase_shift=0.0,
)


with serial.open_device(quac, port=COM_PORT) as device:
    # 1. Stop AO0 first: DI0 settings are refused while AO0 is playing.
    device.write(quac.DacAbort, AO0)

    # 2. DI0 = blanking input for AO0 only.
    device.write(quac.PinModeDI0, quac.DIPinMode.BLANKING)
    device.write(quac.AOChannelsAssignedToDI0, 0b0001)  # bit 0 = AO0
    # DIPortInvert holds one bit per DI pin and stays set on the board until
    # rewritten, so always write DI0's bit and keep the other pins' bits.
    invert = int(device.read(quac.DIPortInvert).payload)
    invert = (invert | 0b0001) if INVERT_BLANK else (invert & ~0b0001)
    device.write(quac.DIPortInvert, invert)
    print(f"PinModeDI0: {device.read(quac.PinModeDI0).payload.name}, "
          f"assigned: AO0, blank when DI0 is {'LOW' if INVERT_BLANK else 'HIGH'}, "
          f"DI0 now: {'HIGH' if device.read(quac.DIPortState).payload & 1 else 'LOW'}")

    # 3. AO0 uses the sine player.
    device.write(quac.ActivePlayer0, quac.PlayerType.SINE)

    playing = False

    def on_finished(msg: HarpMessage) -> None:
        global playing
        playing = False
        print(f"\n  sine finished at t={msg.timestamp:.6f} s. Enter to start again.")

    with device.subscribe(quac.DacFinished, on_finished):
        print("\nEnter = start/stop, q + Enter = quit.")
        while True:
            key = input("> ").strip().lower()
            if key == "q":
                break
            if not playing:
                # Write the settings before every start: after a DacAbort the
                # player is not re-armed, and a start without this stays silent.
                device.write(quac.SineSettings0, SETTINGS)
                reply = device.write(quac.DacStart, AO0)
                playing = True
                print(f"  started at t={reply.timestamp:.6f} s")
            else:
                reply = device.write(quac.DacAbort, AO0)
                playing = False
                print(f"  stopped at t={reply.timestamp:.6f} s")

    # 4. Leave AO0 stopped.
    device.write(quac.DacAbort, AO0)
    print("Done.")
