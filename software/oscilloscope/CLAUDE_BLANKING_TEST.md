# Claude instructions: test QUAC DI blanking with the Tektronix MCP server

Use this as the test request. Do not flash firmware or change firmware source.

## Check access first

1. Inspect the MCP tools available in this Claude session. Use the Tektronix scope MCP for connecting, configuring channels, acquiring waveforms, and retrieving raw samples/screenshots. Read its actual tool schemas before calling anything; do not guess tool names or argument formats.
2. This machine's Codex configuration has a server named `tektronix`, launched with `D:\Programs\anaconda\envs\Harp\python.exe` and `D:\Github\Rossi\2P_Circuits\harp.device.quac\software\oscilloscope\server.py`. At the time these instructions were prepared, that `server.py` file was missing from the workspace, and Claude's MCP configuration had no `mcpServers` entry. If the Tektronix tools are not visible to you, stop and report that Claude is not connected to this server. Do not claim a test was run. The server must first be restored and configured in Claude.
3. Use the Harp Python package to control QUAC registers. Start from `software/python/test_blanking.py` and `device.yml`; do not run the script unmodified because its COM port defaults to COM3. Re-enumerate serial ports and identify QUAC by WhoAmI 1411; the previously used port was COM14, but confirm it before opening. Record the reported firmware version and scope identity.

## Wiring and scope

- Keep the existing direct 1x BNC wiring: AO0 → CH1, AO1 → CH2, DO0 → CH3.
- Add a jumper from DO0 to DI0 so the digital output controls the digital input. The example test in `software/python/test_blanking.py` documents this loopback.
- Use the scope's common ground and 1x channel attenuation. Leave CH1 on AO0, CH2 on AO1 as an unaffected reference, and CH3 on the DO0/DI0 control level. Use SAMPLE acquisition, not waveform averaging.
- Test with the DAC outputs connected only to the oscilloscope. Do not connect a laser, actuator, or other load.

## Test procedure

1. Read and save the original DI0 mode, DI0-to-AO assignment, DO port state, and any player settings you will change so they can be restored. Set DO0 LOW (`DOPortState = 0x00`) first and confirm DI0 reads LOW.
2. Configure `PinModeDI0 = BLANKING` (enum value 2) and `AOChannelsAssignedToDI0 = 0x01` (bit 0 selects AO0 only). Read back both values. DI0 HIGH should blank AO0 to 0 V; DI0 LOW should let AO0's waveform pass. AO1 must remain unblanked.
3. Select the SINE player on AO0 and AO1. Apply identical settings to both: `cycles=0`, `duration=0`, `update_frequency=10000`, `frequency=5`, `amplitude=1.0`, `vertical_shift=0.0`, `normalized_phase_shift=0.0`. In this firmware, zero cycles and zero duration mean continuous playback. Read the settings back. If the device rejects them, stop and report the returned error; do not silently substitute different parameters.
4. Configure a scope record long enough to show several 5 Hz cycles and at least two DO0 transitions. Prefer about 2 seconds of record at 10 kS/s or higher, if supported. Capture CH1, CH2 and CH3 simultaneously and export raw waveform data. Start both players together with one `DacStart = 0x03` command.
5. While playback is running, toggle only DO0 HIGH (`DOPortState = 0x01`) for about 0.5 seconds, then LOW (`DOPortState = 0x00`) for about 0.5 seconds. Repeat three times while the scope records. Capture another record with DO0 held HIGH before starting both players; then lower DO0. This checks that blanking is already active from the first sample when playback starts in the HIGH state.
6. Compare the traces: CH1 should follow the sine with DI0 LOW and settle to 0 V while DI0 is HIGH; CH2 should continue its sine throughout; CH3 and the DI0 readback should match the commanded LOW/HIGH states. Confirm the AO0 blanking level is consistent with 0 V within the scope's 8-bit resolution and visible noise. Report any transition delay only as an approximate measured value from the saved samples; do not infer an exact firmware timing guarantee from a single capture.
7. Save raw CSVs, scope setup, register write/readbacks, event/error output, and screenshots. Include the firmware version, scope sample rate/record length, and the exact wiring. Distinguish failures to connect/configure from failures of blanking behavior.

## Safe cleanup

Stop the scope. Set DO0 LOW, abort AO0/AO1 with `DacAbort = 0x03`, and set AO0/AO1 to 0 V after confirming the players are idle. Restore the original DI0 mode and AO assignment recorded in step 1. Read back the final digital and blanking registers and confirm the outputs are at 0 V.

Relevant behavior in the current source: `device.yml` defines `BLANKING` as enum value 2 and says HIGH mutes the assigned analog channel to 0 V. `firmware/src/quac_app.cpp` applies blanking on DI transitions and before a DAC start; `firmware/inc/multi_transfer_manager.h` diverts muted DMA data and writes DAC midscale (0 V). The existing Python example is a useful API reference, while the active firmware version must be established from the connected device.
