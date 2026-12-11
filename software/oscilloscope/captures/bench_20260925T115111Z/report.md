# QUAC — bench tests

TEKTRONIX,TBS2074,C020079,CF:91.1CT FV:v1.26.0; FPGA:v1.21;

AO0 → CH1; AO1 → CH2; DO0 → CH3.

**Input scaling confirmed: CH1 1×, CH2 1×, CH3 1×**

8-bit oscilloscope; measurement chain not calibrated for these tests. DC error bars show sample spread, not absolute uncertainty.

These measurements describe the combined DAC, cabling, probes, and oscilloscope. They do not constitute a calibration or verification of the standalone DAC accuracy specifications.

![Summary](summary.png)

## Findings

- Sine-wave offset setpoint → measured: AO0 0.25 → 0.5125 V; AO1 0.5 → 1.018 V. Approximately 2× on both channels.

## DC levels

| Channel | Points | Maximum deviation from setpoint | Fit slope | Fit intercept |
|---|---:|---:|---:|---:|
| AO0 | 5 | 17.8 mV | 1.00289 | 0.008811 V |
| AO1 | 5 | 28.08 mV | 1.00651 | 0.01135 V |

DC error bars represent the standard deviation of the samples. Fit residuals are not a calibrated measurement of DAC INL/DNL.

## Acquisitions

### dc_-2

![dc_-2](01_dc_-2.png)

Nominal settings: `{"ao0_v": -2, "ao1_v": 2}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean -1.9934 V; min/max -2.05/-1.95 V; Vpp 0.1 V.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean 2.0281 V; min/max 1.95/2.1 V; Vpp 0.15 V.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.01963 V; min/max -0.1/0.1 V; Vpp 0.2 V.

### dc_-1

![dc_-1](02_dc_-1.png)

Nominal settings: `{"ao0_v": -1, "ao1_v": 1}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean -0.99764 V; min/max -1.05/-0.95 V; Vpp 0.1 V.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean 1.0123 V; min/max 0.95/1.05 V; Vpp 0.1 V.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.0177 V; min/max -0.1/0.1 V; Vpp 0.2 V.

### dc_+0

![dc_+0](03_dc__0.png)

Nominal settings: `{"ao0_v": 0, "ao1_v": 0}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean 0.0083775 V; min/max -0.05/0.05 V; Vpp 0.1 V.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean 0.014207 V; min/max -0.05/0.05 V; Vpp 0.1 V.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.02249 V; min/max -0.1/0.1 V; Vpp 0.2 V.

### dc_+1

![dc_+1](04_dc__1.png)

Nominal settings: `{"ao0_v": 1, "ao1_v": -1}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean 1.0089 V; min/max 0.95/1.05 V; Vpp 0.1 V.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean -0.9991 V; min/max -1.05/-0.95 V; Vpp 0.1 V.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.017935 V; min/max -0.1/0.1 V; Vpp 0.2 V.

### dc_+2

![dc_+2](05_dc__2.png)

Nominal settings: `{"ao0_v": 2, "ao1_v": -2}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean 2.0178 V; min/max 1.95/2.05 V; Vpp 0.1 V.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean -1.9988 V; min/max -2.05/-1.95 V; Vpp 0.1 V.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.0216 V; min/max -0.1/0.1 V; Vpp 0.2 V.

### sine_100Hz

![sine_100Hz](06_sine_100Hz.png)

Nominal settings: `{"frequency_hz": 100, "ao0_amplitude_v": 1, "ao1_amplitude_v": 1, "ao0_offset_v": 0, "ao1_offset_v": 0, "ao1_phase_deg": 90}`.

- **AO0 · CH1**: 20000 samples, Δt = 1.6e-06 s; mean 0.010795 V; min/max -1.025/1.05 V; Vpp 2.075 V.
  Sine-wave fit: f = 99.99819 Hz, A = 1.0016 Vpk, offset = 0.0080281 V, RMS residual = 12.12 mV (1.21 % of peak amplitude).
- **AO1 · CH2**: 20000 samples, Δt = 1.6e-06 s; mean -0.050697 V; min/max -1.025/1.05 V; Vpp 2.075 V.
  Sine-wave fit: f = 99.99616 Hz, A = 1.0065 Vpk, offset = 0.0080525 V, RMS residual = 12.01 mV (1.19 % of peak amplitude).
- **DO0 · CH3**: 20000 samples, Δt = 1.6e-06 s; mean -0.017575 V; min/max -0.1/0.1 V; Vpp 0.2 V.

AO1 − AO0 phase: **89.883 °**, fitted at a common frequency, modulo ±180°. Relative probe delay is not subtracted.

### sine_300Hz

![sine_300Hz](07_sine_300Hz.png)

Nominal settings: `{"frequency_hz": 300, "ao0_amplitude_v": 1, "ao1_amplitude_v": 1, "ao0_offset_v": 0, "ao1_offset_v": 0, "ao1_phase_deg": 90}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean 0.0087188 V; min/max -1.025/1.05 V; Vpp 2.075 V.
  Sine-wave fit: f = 300.0118 Hz, A = 1.0016 Vpk, offset = 0.010538 V, RMS residual = 12.55 mV (1.25 % of peak amplitude).
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean 0.04939 V; min/max -1.025/1.05 V; Vpp 2.075 V.
  Sine-wave fit: f = 300.0039 Hz, A = 1.0066 Vpk, offset = 0.01021 V, RMS residual = 12.49 mV (1.24 % of peak amplitude).
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.022825 V; min/max -0.1/0.1 V; Vpp 0.2 V.

AO1 − AO0 phase: **90.005 °**, fitted at a common frequency, modulo ±180°. Relative probe delay is not subtracted.

### sine_1000Hz

![sine_1000Hz](08_sine_1000Hz.png)

Nominal settings: `{"frequency_hz": 1000, "ao0_amplitude_v": 1, "ao1_amplitude_v": 1, "ao0_offset_v": 0, "ao1_offset_v": 0, "ao1_phase_deg": 90}`.

- **AO0 · CH1**: 20000 samples, Δt = 1.6e-07 s; mean 0.014466 V; min/max -1.025/1.05 V; Vpp 2.075 V.
  Sine-wave fit: f = 999.9914 Hz, A = 1.0018 Vpk, offset = 0.01178 V, RMS residual = 17.64 mV (1.76 % of peak amplitude).
- **AO1 · CH2**: 20000 samples, Δt = 1.6e-07 s; mean -0.047449 V; min/max -1.025/1.05 V; Vpp 2.075 V.
  Sine-wave fit: f = 1000.033 Hz, A = 1.0068 Vpk, offset = 0.011416 V, RMS residual = 17.05 mV (1.69 % of peak amplitude).
- **DO0 · CH3**: 20000 samples, Δt = 1.6e-07 s; mean -0.01923 V; min/max -0.1/0.1 V; Vpp 0.2 V.

AO1 − AO0 phase: **90.942 °**, fitted at a common frequency, modulo ±180°. Relative probe delay is not subtracted.

### sine_offset

![sine_offset](09_sine_offset.png)

Nominal settings: `{"frequency_hz": 300, "ao0_amplitude_v": 0.5, "ao1_amplitude_v": 0.5, "ao0_offset_v": 0.25, "ao1_offset_v": 0.5, "ao1_phase_deg": 0}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean 0.51097 V; min/max -0.025/1.05 V; Vpp 1.075 V.
  Sine-wave fit: f = 300.0027 Hz, A = 0.50084 Vpk, offset = 0.51248 V, RMS residual = 12.34 mV (2.46 % of peak amplitude).
  **Offset setpoint 0.25 V → measured 0.51248 V**; ratio 2.05×. This comparison describes the measurement without automatically attributing its cause to firmware.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean 1.0169 V; min/max 0.5/1.55 V; Vpp 1.05 V.
  Sine-wave fit: f = 299.9958 Hz, A = 0.50286 Vpk, offset = 1.0183 V, RMS residual = 12 mV (2.39 % of peak amplitude).
  **Offset setpoint 0.5 V → measured 1.0183 V**; ratio 2.037×. This comparison describes the measurement without automatically attributing its cause to firmware.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.020245 V; min/max -0.1/0.1 V; Vpp 0.2 V.

AO1 − AO0 phase: **0.31119 °**, fitted at a common frequency, modulo ±180°. Relative probe delay is not subtracted.

### trapezoid_100Hz

![trapezoid_100Hz](10_trapezoid_100Hz.png)

Nominal settings: `{"frequency_hz": 100, "ao0_amplitude_v": 1, "ao1_amplitude_v": 0.5, "ao0_offset_v": 0, "ao1_offset_v": 0, "ramp_us": 200, "pulse_width_us": 2000}`.

- **AO0 · CH1**: 20000 samples, Δt = 1.6e-06 s; mean -0.65603 V; min/max -1.025/1.05 V; Vpp 2.075 V.
  Low/high level = -1/1 V; threshold = 0.0125 V; rising/falling edges = 3/3; f = 99.9975 Hz; median high pulse width = 0.0017984 s; duty = 17.98 %.
- **AO1 · CH2**: 20000 samples, Δt = 1.6e-06 s; mean -0.32866 V; min/max -0.525/0.525 V; Vpp 1.05 V.
  Low/high level = -0.5/0.5 V; threshold = 0 V; rising/falling edges = 3/3; f = 100 Hz; median high pulse width = 0.001808 s; duty = 18.08 %.
- **DO0 · CH3**: 20000 samples, Δt = 1.6e-06 s; mean -0.018435 V; min/max -0.1/0.1 V; Vpp 0.2 V.

### do0_low

![do0_low](11_do0_low.png)

Nominal settings: `{"digital_command": 0, "digital_expected_v": 0}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean 0.007255 V; min/max -0.025/0.05 V; Vpp 0.075 V.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean 0.0056762 V; min/max -0.025/0.05 V; Vpp 0.075 V.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean -0.01786 V; min/max -0.1/0.1 V; Vpp 0.2 V.

### do0_high

![do0_high](12_do0_high.png)

Nominal settings: `{"digital_command": 1, "digital_expected_v": 5}`.

- **AO0 · CH1**: 20000 samples, Δt = 8e-07 s; mean 0.010004 V; min/max -0.025/0.05 V; Vpp 0.075 V.
- **AO1 · CH2**: 20000 samples, Δt = 8e-07 s; mean 0.011048 V; min/max -0.025/0.05 V; Vpp 0.075 V.
- **DO0 · CH3**: 20000 samples, Δt = 8e-07 s; mean 4.9519 V; min/max 4.8/5.1 V; Vpp 0.3 V.

### digital_DO0_forced

![digital_DO0_forced](13_digital_DO0_forced.png)

Nominal settings: `{"digital_nominal_hz": 10, "digital_timing": "software commands, forced scope trigger; host timestamps approximate"}`.

Pulses are generated by software/USB commands: the observed frequency includes PC and transport latency. Host command timestamps, preserved in analysis.json, are approximate relative to the forced trigger and cannot measure hardware latency.

- **AO0 · CH1**: 20000 samples, Δt = 3.2e-05 s; mean 0.009845 V; min/max -0.025/0.05 V; Vpp 0.075 V.
- **AO1 · CH2**: 20000 samples, Δt = 3.2e-05 s; mean 0.010804 V; min/max -0.025/0.05 V; Vpp 0.075 V.
- **DO0 · CH3**: 20000 samples, Δt = 3.2e-05 s; mean 2.395 V; min/max -0.1/5.1 V; Vpp 5.2 V.
  Low/high level = 0/5 V; threshold = 2.5 V; rising/falling edges = 6/6; f = 9.65695 Hz; median high pulse width = 0.051888 s; duty = 50.11 %.

## DO0 — command, register, and voltage

| DO0 command | Register readback | CH3 mean | CH3 standard deviation |
|---:|---:|---:|---:|
| 0 | 0 | -0.01786 V | 0.040903 V |
| 1 | 1 | 4.95188 V | 0.050472 V |

Register readback confirms the written logic state; voltage is measured separately at CH3. An updated register alone does not prove switching at the physical connector.

## Analysis limitations

- Sine-wave amplitude is a peak value (Vpk); raw Vpp may include noise and overshoot.
- The fit is searched around the nominal frequency (±20%) and accepted only with sufficient amplitude, RMS residual <20% of amplitude, and at least 1.5 nominal cycles in the record. This evaluates fit quality and does not certify the DAC.
- Phase is computed from channels in the same acquisition; cabling delays are not compensated.
- Pulse transitions must cross the complete 30–70% hysteresis band; edge time is interpolated at 50%. Repeated crossings on the same noisy ramp are therefore not counted as separate pulses.
- Pulse frequency is reported only for resolved periods (more than ten sample intervals) that are mutually consistent; the nominal value does not constrain the measured result.
- Software-driven sequences include PC and transport latency; they do not measure the hardware DAC update limit.

## Acquisition notes

- After restoring the oscilloscope settings, CH2 was permanently corrected from 10x to 1x for the direct cable confirmed by the user; its 1 V/div scale was retained.
- Sine-wave offset: requested +0.25 V / +0.5 V; fitted approximately +0.512 V / +1.018 V. This is consistent with a factor-of-two scaling issue in vertical_shift_16bit in firmware/inc/waveform_settings.h:89. The installed firmware was not modified.
- The user corrected the wiring to DO0 on CH3. Earlier digital tests were superseded; their original files were retained for audit.
