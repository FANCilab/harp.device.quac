# Python Example Suite

## Pre-requisites
You must have [uv](https://docs.astral.sh/uv/) installed.

## Running Examples
These examples are self-contained scripts.
To run them simply invoke them with uv like so:

```bash
uv run wait_for_events.py
```

## Inverted blanking example (`blanked_sine.py`)

[blanked_sine.py](blanked_sine.py) plays a 20 Hz sine on **AO0** and uses **DI0** as the blanking input.
With `INVERT_BLANK = True` (the script's default) the blanking is **inverted**:

| DI0  | AO0                     |
|------|-------------------------|
| HIGH | follows the sine        |
| LOW  | forced to 0 V (blanked) |

With `INVERT_BLANK = False` the behaviour is the normal one: AO0 is blanked while DI0 is HIGH.

### What you need to do, in short

1. Flash the QUAC with firmware 3.0 or later.
2. Install uv (or Python 3.12+ with a venv, see below).
3. Wire the blanking signal to DI0 and AO0 to the scope or LED driver.
4. Set `COM_PORT` in `blanked_sine.py` to the QUAC's serial port.
5. From this folder (`software/python`), run `uv run blanked_sine.py`, then press Enter to start and stop the sine.

### Requirements

- A QUAC running firmware **3.0** or later. Earlier firmware has no `DIPortInvert` register (address 36) and must be updated first: see [firmware/README.md](../../firmware/README.md).
- A Windows, Linux or macOS PC with the QUAC connected over USB.
- A blanking signal on DI0, for example a 0–3.3 V square wave, with its ground connected to the QUAC's ground.
- AO0 connected to a scope or to the LED driver.

```
blanking source ──► DI0       (0–3.3 V, common GND)
QUAC AO0 ────────► scope / LED driver
```

### Setting up the environment

Use one of the two options below.

#### Option A: uv (recommended)

The script declares its own dependencies in its `# /// script` header.
uv reads that header and builds an isolated environment with Python 3.12 and the `harp` package, so you never need to create or activate one yourself.

1. Install [uv](https://docs.astral.sh/uv/) once.

   On Windows (PowerShell):

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   On Linux/macOS:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Open a new terminal and check the install with `uv --version`.

2. Run the script from `software/python`. It imports `device.py`, which lives in that folder:

   ```bash
   cd software/python
   uv run blanked_sine.py
   ```

   The first run downloads Python 3.12 and the dependencies, so it takes a few seconds longer.

#### Option B: venv + pip

This option needs Python **3.12 or later** already installed (`python --version`).

On Windows (PowerShell):

```powershell
cd software\python
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install harp
python blanked_sine.py
```

On Linux/macOS:

```bash
cd software/python
python3 -m venv .venv
source .venv/bin/activate
pip install harp
python blanked_sine.py
```

`harp` also installs `numpy`, `pyserial` and `pandas`, so nothing else is needed.
If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

### Settings

Edit the `CUSTOM SETTINGS` block at the top of [blanked_sine.py](blanked_sine.py):

| Setting                | Default                  | Meaning |
|------------------------|--------------------------|---------|
| `COM_PORT`             | `COM14` / `/dev/ttyACM0` | Serial port of the QUAC |
| `FREQUENCY_HZ`         | `20`                     | Sine frequency |
| `AMPLITUDE_VOLTS`      | `2.0`                    | Peak amplitude, measured from the centre of the sine |
| `VERTICAL_SHIFT_VOLTS` | `2.0`                    | DC offset (see the warning below) |
| `UPDATE_FREQUENCY_HZ`  | `100_000`                | DAC samples per second |
| `DURATION_US`          | `0`                      | `0` plays until Enter is pressed again |
| `INVERT_BLANK`         | `True`                   | `True` blanks while DI0 is LOW (inverted) |

To find the serial port:

- **Windows**: open Device Manager → *Ports (COM & LPT)*, or run this in PowerShell:

  ```powershell
  Get-CimInstance Win32_SerialPort | Select-Object DeviceID, Description
  ```

- **Linux**: run `ls /dev/ttyACM*`. If opening the port fails with "permission denied", add your user to the `dialout` group with `sudo usermod -aG dialout $USER`, then log out and back in.

> **Offset warning:** a comment in the script says that firmware 1.0 applied `vertical_shift` **doubled** (2.5 gave +5 V).
> Check the real output on a scope before connecting the LED driver.
> If in doubt, start from `VERTICAL_SHIFT_VOLTS = 0`.

### Running

```bash
uv run blanked_sine.py
```

On start the script does the following:

1. Stops AO0 with `DacAbort`. The QUAC refuses DI0 settings while AO0 is playing.
2. Sets DI0 to `BLANKING` mode and assigns the blanking to AO0 only (`AOChannelsAssignedToDI0 = 0b0001`).
3. Sets DI0's bit in `DIPortInvert` to `1` for inverted blanking, keeping the other pins' bits as they are.
4. Prints the state, for example `PinModeDI0: BLANKING, assigned: AO0, blank when DI0 is LOW, DI0 now: HIGH`.

Keys:

- **Enter** starts the sine. Press it again to stop it.
- **q + Enter** quits and leaves AO0 stopped.

#### Notes

- `DIPortInvert` **stays set on the board** until it is written again, so other programs (Bonsai included) will also see DI0 inverted. To go back to normal blanking, run the script with `INVERT_BLANK = False`, or clear bit 0 of `DIPortInvert` yourself.
- The script writes `SineSettings0` before every start. After a `DacAbort` the player is not re-armed, and a start without new settings produces no output.
- With inverted blanking, a LOW or floating DI0 means 0 V on AO0. Keep the blanking source connected, and HIGH whenever you want to see the sine.

### Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| `could not open port 'COM14'` | Wrong port, or the port is already open in another program (Bonsai, another script) |
| `ModuleNotFoundError: No module named 'device'` | The script was not run from `software/python` |
| `ModuleNotFoundError: No module named 'harp'` | Option B: the venv is not active. Option A: the script was started with `python` instead of `uv run` |
| Error when writing `DIPortInvert` | Firmware older than 3.0: update it |
| AO0 always at 0 V | DI0 is LOW or floating: with `INVERT_BLANK = True` this blanks the output |
