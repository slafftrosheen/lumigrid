# Controller power review · PCB A / assembly A.1

**Both converters have steady-state headroom under the modeled Wi-Fi and output loads.** The higher-load case uses 841 mA of the 1 A buck rating. The narrowest modeled voltage margins are 123 mV at the driver supervisor and 135 mV above the ESP32 supply minimum. Verify both with a scope on a populated board before releasing a production run.

J1 supplies the electronics through F1 and Q9. U8 steps this down to `VCC_3V3`. U9 draws from that rail to generate `VCC_5V` for the data buffer, PWM drivers and their supervisor. External LEDs need their own power distribution and overcurrent protection. The PWM returns share PCB ground. Their current and heating are separate from converter capacity. No external load or second supply is budgeted on J5.

## What changed

The [TPS3808G50](https://www.ti.com/lit/ds/symlink/tps3808.pdf) rising threshold can reach approximately 4.862 V using 4.65 × 1.02 × 1.025 for threshold tolerance and hysteresis. With the earlier 402 kΩ / 100 kΩ 1% pair, a low reference and opposing resistor errors give 0.98 × (1 + 4.02 × 0.99 / 1.01) = 4.842 V even before trace drop. U22 could keep the PWM drivers disabled after startup.

Fit [R83, 41.2 kΩ](https://yageogroup.com/component-documentation/download/specsheet/RT0603BRD0741K2L) and [R84, 10.0 kΩ](https://yageogroup.com/component-documentation/download/specsheet/RT0603BRD0710KL), both 0.1%, 25 ppm/K. The adjustable [TPS61099](https://www.ti.com/lit/ds/symlink/tps61099.pdf) now targets 1.00 × (1 + 41.2 / 10) = **5.12 V**. Keep R84 separate from the 1% 10 kΩ parts. PCB geometry is unchanged.

| Stage | Nominal | Calculated divider range | Assumptions |
| --- | ---: | ---: | --- |
| U8 [LMR51610Y](https://www.ti.com/lit/ds/symlink/lmr51610.pdf), R81/R82 | 3.327 V | 3.259–3.395 V | 69.8 kΩ / 22.1 kΩ, 0.788–0.812 V reference, 0.2 nA bias allowance |
| U9 TPS61099, R83/R84 | 5.120 V | 4.987–5.305 V | 0.98 V PWM low to 1.03 V PFM high, 50 nA leakage allowance |

Both calculations apply opposing ±0.35% resistor errors, comprising 0.1% initial tolerance and 100 K × 25 ppm/K drift. These are DC estimates. Ripple, load steps, control-loop response, ground movement and startup overshoot require measurement. At U6 and the data outputs check against the 5.5 V operating limits of the [buffer](https://assets.nexperia.com/documents/data-sheet/74AHCT245A.pdf) and [ESD devices](https://www.ti.com/lit/ds/symlink/tpd4e1u06.pdf). Check the first pixel's input limits separately.

## Simultaneous loads

| Current allocation | Wi-Fi + 8 data + 8 PWM | Higher-load test |
| --- | ---: | ---: |
| U1 ESP32 | 500 mA | 600 mA |
| Other direct 3.3 V loads | 25 mA | 25 mA |
| U9 output | 50 mA | 100 mA |
| U9 input, included below | 108 mA | 216 mA |
| **U8 total output** | **633 mA** | **841 mA** |
| Remaining to U8 nominal rating | 367 mA | 159 mA |
| Estimated low at U1 | 3.166 V | 3.135 V |
| Estimated low at U22 | 4.986 V | 4.985 V |

U9 input current = output current × 5.35 V / (3.10 V × 0.80). Both stages assume 80% efficiency for budgeting. The higher-load case is a sensitivity test. Neither column represents measured consumption.

- **Radio.** [Espressif's module data sheet](https://documentation.espressif.com/esp32-wroom-32e_esp32-wroom-32ue_datasheet_en.pdf) specifies 3.0–3.6 V and at least 500 mA supply capability. Its 379 mA Wi-Fi transmit peak is for a specified test mode. The budget reserves the full 500 mA for U1 alone.
- **Other 3.3 V loads.** Allow 10 mA for [U5](https://www.nxp.com/docs/en/data-sheet/PCA9685.pdf), about 2.8 mA for eight 10 kΩ pulls, 1.5 mA for both I²C pulls and 0.6 mA for eight 47 kΩ PWM pulls. The balance covers bias and control signals.
- **PWM drive.** Allocate 4 mA static for four [UCC27524A](https://www.ti.com/lit/ds/symlink/ucc27524a.pdf) drivers, 4.28 mA for eight 10 kΩ gate pulls at 5.35 V and about 0.22 mA for enable pulls. Charging eight [CSD18540Q5B](https://www.ti.com/lit/ds/symlink/csd18540q5b.pdf) gates at 1,017 Hz takes about 0.43 mA on average using 53 nC per gate as a 10 V proxy. The [firmware prescale](../../LumigridLedNode/components/output/Pca9685Driver.cpp) is 5. Peak gate pulses draw on local capacitors. Two simultaneous 53 nC charges would drop an ideal 1.1 µF by 96 mV.
- **Data and supervision.** Allocate 20 mA for U6 internal current. The data sheet's extra supply current of 1.5 mA per input at 3.4 V is a comparison point, with actual 3.3 V drive to be measured. Eight 200 pF loads at 5.35 V and 800 kHz add about 6.85 mA by C×V×f. Allow 1 mA for U22 and feedback. These allocations total about 37 mA including PWM, leaving about 13 mA within the 50 mA case. Recheck with the intended cable lengths and pixel inputs.

## Converter and distribution checks

| J1 nominal | Assumed U8 input | Electronics input, higher load | Estimated L1 peak |
| ---: | ---: | ---: | ---: |
| 5 V | 4.5 V | 809 mA | 0.937 A |
| 12 V | 11.5 V | 317 mA | 1.064 A |
| 24 V | 23.5 V | 155 mA | 1.109 A |

The input estimate reserves 0.5 V for wiring and protection. Check the actual drop across F1 (1.5 A) and [Q9](https://assets.nexperia.com/documents/data-sheet/PMV100EPA.pdf), especially at 5 V with hot copper. Q9 alone could drop about 0.146 V at 809 mA using 0.18 Ω at −4.5 V gate drive and 25 °C. Confirm startup and regulation at the lowest delivered voltage.

- **U8.** Continuous-conduction ripple uses nominal J1 voltage, 935 kHz and [L1](https://www.we-online.com/components/products/datasheet/74437324082.pdf) at 8.2 µH × 0.8 × 0.9 for tolerance and a bias allowance. The highest estimated peak is below the 1.25 A minimum peak limit. Average current is already below the 0.9 A minimum valley limit specified through 105 °C junction. L1 has a 2.3 A thermal rating and 1.8 A typical saturation current at 10% loss. At 80% efficiency the stress case implies about 0.73 W loss across the buck stage. Verify heat dissipation in the enclosure.
- **U9.** At 216 mA input, adding half the typical 350 mA peak-to-peak ripple gives about 391 mA in continuous conduction. Compare with the 0.8 A minimum switch limit in boost operation above 2.5 V output. This limit applies to inductor current. The estimate does not bound PFM or startup pulses. [L2](https://www.we-online.com/components/products/datasheet/74404024022.pdf) is 2.2 µH, 1.65 A thermal and 1.9 A typical at 30% inductance loss.
- **Distribution.** The script follows the 70 µm front copper using warm resistivity of 0.022 Ω·mm²/m. L1 to U1 runs 168.07 mm and models as 148 mΩ. Charging the full buck current against that path gives 124 mV drop in the stress case. R81 senses downstream, so the script separately allows up to 3.466 V at L1. U9 to U22 models as 27.72 mΩ. This calculation omits the return path and any parallel pours.

## First-article acceptance

1. Inspect polarity, solder joints, regulator variants, R83/R84 and continuity before applying power. Fit the external antenna. Start with current-limited DC and unloaded outputs. Verify startup, shutdown, brownout recovery and repeated rapid cycling at 5, 12 and 24 V nominal. Record input current and inrush.
2. Probe locally at U8 input, C84/C85 (44 µF), U1/C1 (22 µF), U9/C86 (10 µF), C87/C88 (44 µF), U22 and each driver. Values are nominal. Check effective capacitance with DC bias, temperature and tolerance. Capture minima and maxima with short ground connections, including cold starts and load release.
3. Keep U1 within 3.0–3.6 V during operation. Verify U22 sees more than 4.862 V through release, no supervisor chatter, no unintended gate pulses and correct disable on reset or OE. Keep the regulated auxiliary rail below 5.5 V including overshoot. Check gate amplitude and switching loss under load.
4. Run sustained Wi-Fi traffic, reconnects and flash writes with eight active data lanes and eight PWM outputs. Include phase-aligned transitions. Log resets, I²C errors, pixel corruption and scope captures. Repeat at enclosure temperature with realistic wiring. Investigate any droop, ringing or oscillation before scaling up.
5. Qualify external load protection, supply surges, shared ground rise, connector and MOSFET temperatures, EMC and fault behavior separately. The 10 A channel and 20 A aggregate return targets remain unqualified. Record board serial number, firmware commit, ambient, loads and test results for sign-off.

## Repeat the checks

Run from this directory with Python 3.8+, KiCad 10 and a SHA-256 checker. Compare the script output with [the saved results](verification/power-screen.json). It checks part numbers against the BOM, board and netlist, then calculates the two cases from the routed traces. Revisit the hard-coded tap coordinates and assumptions on any layout or BOM change.

```sh
python check_power.py
kicad-cli pcb drc --refill-zones --severity-all --all-track-errors --exit-code-violations --format json -o drc-local.json main.kicad_pcb
sha256sum -c verification/SHA256SUMS
```
