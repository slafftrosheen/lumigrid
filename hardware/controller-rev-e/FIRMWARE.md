# Rev E firmware contract and test gate

Use the dedicated LumigridLedNode `rev-e` environment and the [installation and bench guide](../../LumigridLedNode/REV_E.md). Do not use factory, test or rollback images built for earlier boards. The host test passed with simulated peripherals. Concurrent operation on hardware still needs measurement.

| Peripheral | Channel order | GPIO |
|---|---|---|
| RMT TX | A1 through A5 | 16, 4, 17, 18, 19 |
| LEDC high speed | P1 through P5, R G B WW CW | 23, 26, 27, 32, 33 |
| Inhibit | HIGH disables all PWM drivers | 25 |
| Shield bus | SDA, SCL | 21, 22 |
| Shield GPIO | bidirectional | 13, 14 |
| Shield ADC1 | input only | 34, 35, 36, 39 |
| Service | TX0, RX0, BOOT | 1, 3, 0 |

## Timing

Use one [hardware LEDC timer](https://docs.espressif.com/projects/esp-idf/en/v5.2.1/esp32/api-reference/peripherals/ledc.html) for five channels at 1 kHz, 12-bit resolution and APB clock on the original ESP32. Use duties 0–4095. For hard off the firmware asserts inhibit before clearing duties. The peripheral repeats the waveform without continuous CPU service. It can run independently of five [RMT TX](https://docs.espressif.com/projects/esp-idf/en/v5.2.1/esp32/api-reference/peripherals/rmt.html) channels. This removes the need for the PCA's independent oscillator during normal operation. It does not preserve independent PWM across processor resets. The intended state during reset is off.

Keep the APB frequency stable and block light sleep during output. Retain the parallel driver's 64 symbols per lane and no DMA. Long frames still need interrupt refills. With 800 kbit/s pixels, half of 64 symbols lasts about 40 µs. Check worst-case ISR latency. Keep the encoder and callback code in IRAM with data in internal DRAM, avoid logging or allocation in callbacks and prevent cache-disabled operations during a frame unless the full path is verified cache-safe.

## Firmware implementation and acceptance checks

- The `rev-e` profile exposes A1–A5 and P1–P5. Slots 5–7 and 13–15 remain reserved. Enabling one is rejected. OTA preflight checks the `lumigrid_rev_e` project name. Start on blank flash to avoid incompatible rollback slots.
- Five LEDC outputs replace the PCA9685. GPIO21 and GPIO22 remain available for shield I²C. GPIO25 is reserved for hardware inhibit.
- Preload the GPIO25 latch HIGH before configuring it as output. R12 biases inhibit HIGH and Q10 clamps DRIVE_ENABLE. Set all RMT idle levels and PWM duties low, initialize all channels and verify successful calls. Only release GPIO25 LOW after explicit arming with a valid safe frame and stable supplies. U22 can override the enable line. Verify the full reset timeout with a scope.
- Assert inhibit HIGH before teardown, watchdog recovery, disarm, update or fault. Clear all PWM duties. Send black pixel frames when possible. The hardware inhibit controls the MOSFETs only. Pixels may retain their last state and have no power cut-off.
- U12 input B and enable B are grounded. Unused U6 inputs are grounded. Do not allocate a sixth output. The 5 V data buffer remains enabled with input pulldowns.

## Required simultaneous test

Capture P1–P5, A1–A5, inhibit and supply rails across repeated runs. Test maximum supported pixel counts and frame rate on all lanes, distinct sequence numbers per lane, five independent fades, fixed near-zero and near-full duties, sustained Wi-Fi traffic, reconnects and shield transfers. Use logic-level probes or current-limited loads initially. For power testing constrain instantaneous combined load to its qualified limit.

Compare decoded frames to transmitted buffers. Reject dropped or repeated symbols, wrong lanes, latching mid-frame, watchdog resets, brownouts, unintended pulses, frequency drift or duty changes outside the commanded updates. Exercise boot, disarm, flash writes and fault recovery. Log firmware version, sample count, ambient, loads and traces. If the tests fail, retain Rev D until the failure is isolated. An external PWM clock alone cannot repair a missed RMT refill.

