# Handoff: QUAC AO0 output glitches and the out-of-spec DAC SPI clock

Written for Codex by Claude after a bench session on 2026-11-30. Everything here was measured on the bench unless marked **unverified**.

## Bench setup

- **QUAC:** firmware 3.0 (`device.yml`), on **COM14** (WhoAmI 1411). Python env: `D:\Programs\anaconda\envs\Harp\python.exe`, using the client `software/python/device.py`.
- **Scope:** Tektronix TBS2074 over USB VISA (`@ivi`). Drive it by importing `software/oscilloscope/server.py` and calling the `scope_*` functions directly. No MCP server is registered.
- **Wiring:** direct 1x BNC. **CH1 = AO0**. **CH2 = the blanking signal, which goes into DI0**: an external pulse train of about 2.85 kHz, about 68 µs high, 0.5 to 3.5 V, about 19% duty. DI1 is not driven.
- **QUAC state left behind:** AO0 idle at 0 V. `PinModeDI0 = BLANKING`, `AOChannelsAssignedToDI0 = 0b0001`, `DIPortInvert = 0b0001` (inverted: AO0 blanked while DI0 is LOW). DI1 mode NONE, nothing assigned to it.

## Already confirmed (no further work needed)

- **Inverted blanking works.** With a sine on AO0 and `DIPortInvert` bit 0 set, AO0 follows the sine only while DI0 is HIGH and sits at 0 V while DI0 is LOW.
  - Blank (AO0 to 0 V): about 2.0 µs after the DI0 edge.
  - Unblank: 3 to 11 µs, that is ~2 µs plus up to one DAC update period (10 µs at 100 kHz).
- **Sine amplitude and offset are correct in fw 3.0.** For 20 Hz, 2 V amplitude, 2 V offset, a fit gives 19.999 Hz, 2.006 V, 2.011 V. The "vertical_shift doubled" comment in `software/python/blanked_sine.py` dates from fw 1.0 and no longer applies.
- **Noise at the blanked 0 V** (scope at 10 mV/div): mean 1.3 mV, 1.2 mV RMS, 10.5 mV peak-to-peak. This includes the scope's own noise.
- **The "low-pass tail" after each blank edge is a scope artifact, not the QUAC.** At 10 to 50 mV/div the large pulses overdrive the scope front end, which then needs ~15 to 20 µs to recover. Two checks rule out the QUAC:
  - At 200 mV/div (almost no overdrive) AO0 is under 6 mV just 4 µs after the edge.
  - With a ±30 mV sine (no overdrive at 10 mV/div) AO0 is flat at the 1.5 mV baseline from 4 µs on.
- **`software/python/blanked_sine.py` has a new `INVERT_BLANK` setting.** It does a read-modify-write of only DI0's bit in `DIPortInvert`. The file is **untracked** in git.

## Open problem: short glitches on AO0

The glitches last 80 to 400 ns, sometimes with ringing. Their size is often 50 to 110 mV; at 10 mV/div they clipped at about ±65 mV, so the true size is not known there.

Data (scripts in this folder; AO0 driven through `AOPortState` while the AO channels are idle; scope at 50 mV/div, 100 ns/sample, 6 records of 2 ms each):

| Test | Glitches |
|---|---|
| Static output, no writes, at 0 V (0x7FFF), ±0.3 mV, ±30 mV | **0** |
| Alternate 0x7FFE ↔ 0x7FFF | **0** |
| Rewrite the same 0x7FFF or 0x7FFE ~1.2 k times/s | **0** |
| Alternate 0x7FFF ↔ 0x8000 | 22, up to 108 mV |
| Alternate 0x8000 ↔ 0x8001 (1 LSB, no midscale crossing) | 51, up to 110 mV |
| **Rewrite the same 0x8000 ~1.2 k times/s** | **44, up to 113 mV** |
| Alternate −30 ↔ +30 mV, and +5 ↔ +65 mV | 29 and 38, up to 100 and 118 mV |
| Normal sine playback, ±30 mV, 100 kHz DMA updates, **no blanking** | ~0 (7 events at threshold in ~17.8 k updates, both halves) |

The ±1 V rows of `dc_same.py` and `dc_static.py` are **invalid**: at 50 mV/div the scope cannot offset to ±1 V, so the trace is off-screen.

What the data shows:

- **Glitches need a DAC write with a code ≥ 0x8000 (MSB set).** Writes with codes below 0x8000 were clean, even at the same write rate. The value does not have to change: rewriting 0x8000 is enough.
- **It is not the midscale major-carry glitch.** 0x8000 ↔ 0x8001 glitches too.
- **Normal DMA-paced playback is clean** at the same codes. Glitches appear on CPU-path writes and at blank edges:
  - `AOPortState` and mute both call `PIO_LTC264x::write_value` → `pio_sm_put_blocking(value << 16)`.
  - Blanking writes `OUTPUT_MIDSCALE = 65535/2 = 0x7FFF` (`firmware/inc/multi_transfer_manager.h:110`).
  - Unblanking only re-points the DMA write address (`firmware/inc/dma_double_buffer.h:333`).
  - Glitches still appeared at unblank edges, so "CPU path versus DMA path" does not explain everything.
- **In the blanking captures, large glitches occurred only when the sine value was positive**, i.e. on a 0x7FFF ↔ 0x80xx transition. Negative values gave ≤ 7 mV.

## Main suspect: the DAC SPI clock is 50% over spec

- The firmware targets `pico2` / `rp2350-arm-s` and never changes the system clock, so it runs at the SDK default of **150 MHz** (no `set_sys_clock`/`clock_configure` found in `src`, `inc` or `lib/core.pico`).
- `firmware/lib/rp2040.pio-ltc264x/src/pio_ltc264x.pio:77` sets `sm_config_set_clkdiv(&c, 1.0f)`. The program makes one SCK period every 2 PIO cycles, so **SCK = 75 MHz**. No other code changes that divider.
- The LTC2642 product page (analog.com) lists a **"50MHz SPI" compatible interface.**
- The comment next to the divider ("125/2 -> 31.25MHz") is wrong arithmetic: 125/2 = 62.5 MHz. The library was over 50 MHz on the RP2040 too.
- The full datasheet PDF (`https://www.analog.com/media/en/technical-documentation/data-sheets/26412fd.pdf`) could not be downloaded from this machine: curl timed out. Setup/hold times, minimum CS-high time and the digital-feedthrough spec were **not read**.
- **Unverified:** that the over-clock causes the glitches. It does not obviously explain why DMA playback is clean.

## Next steps

1. **Slow the clock.** Change `sm_config_set_clkdiv(&c, 1.0f)` to `2.0f` (SCK 37.5 MHz) in `firmware/lib/rp2040.pio-ltc264x/src/pio_ltc264x.pio`, which is a **git submodule**, and fix the comment. A 16-bit frame grows from ~0.25 µs to ~0.5 µs, still far below the 2 µs period at 500 kHz.
2. **Build and flash.** This PC has no `cmake`, `arm-none-eabi-gcc`, `ninja` or Pico SDK (`PICO_SDK_PATH` unset, no `~/.pico-sdk`). Flashing needs the board in BOOTSEL mode. Ask the user before installing toolchains or flashing.
3. **Re-run** `dc_steps2.py`, `dc_same.py` and `sine_noblank.py`, and compare against the table above.
4. **If the glitches remain:** probe the AO0 DAC's DIN/SCK/CS (production board: DIN GPIO 4, SCK GPIO 5, CS GPIO 6) with a 10x probe on CH3. Look for back-to-back frames or a short CS-high time around CPU writes and blank edges. The scope is 70 MHz, so a 75 MHz SCK will be heavily attenuated, but CS and DIN are readable.
5. **Separately**, read the datasheet's digital-feedthrough and glitch-impulse specs. The measured glitches are roughly 5 to 10 nV·s at the output, versus 0.5 nV·s glitch impulse for the bare DAC; the output stage has gain.

## Scripts in this folder

All of them hardcode COM14 and the repo paths, and run with the Harp env python above.

| Script | What it does |
|---|---|
| `quac_small.py <amp> <shift>` | Starts a 20 Hz sine on AO0 with inverted DI0 blanking. |
| `dc_steps2.py` | Alternates AO0 between two DC codes through `AOPortState` and counts glitches. |
| `dc_same.py` | Rewrites the same code repeatedly. |
| `dc_static.py` | One write per level, then silence. |
| `sine_noblank.py [amp]` | Normal playback with no blanking; counts glitches per half-cycle. |

Captures (CSV + JSON + PNG) are in `software/oscilloscope/captures/` with prefixes `dc2_`, `same_`, `static_`, `noblank_`, `small_`, `tail_`, `run_` and `invblank_`.

## Bench quirks (they cost time)

- **Stop before configuring.** `scope_configure_acquisition` (it sends `*OPC?`) often times out while the scope is running. Call `scope_acquisition("stop")` first. After a VISA timeout, `pyvisa` `resource.clear()` recovers the scope.
- **Single sequences need a real trigger edge.** With AUTO trigger and a static CH1 they never complete and the same record is read back again. Trigger on **CH2, 2 V, RISE, NORMAL** (the DI0 pulses).
- **Record length:** `scope_capture_channels` reads at most 200 000 points per channel. Set `record_length` together with long timebases.
- **Screenshots time out:** `scope_save_screenshot` timed out over USB. Use the PNGs that `scope_capture_channels` generates.
- **DI pin settings are refused while an assigned AO is playing.** Send `DacAbort` first. After a `DacAbort`, rewrite the player settings before `DacStart`, or the channel stays at 0 V.
- **`AOPortState` only works when all AO channels are idle.**
- **Only one process can hold COM14.** If the user is running `blanked_sine.py`, the port is busy.
