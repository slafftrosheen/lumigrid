# Rev C power and qualification

**Prototype targets** are 7.5 A per low-side channel, 15 A combined, nominal 5, 12 or 24 V DC input and simultaneous Wi-Fi, data and PWM. Use external load fusing and power distribution. F1 protects the logic branch. Neither F1 nor the firmware limits PWM return current. The PCB has no per-channel current sensing. J3 carries only data. Connect the controller and pixel power returns to a common PSU negative. See the [wiring limits](README.md#field-wiring).

## Controller rails

[check_power.py](check_power.py) checks the fitted regulator, magnetics and divider MPNs against the board, BOM and netlist. It then traces the supply copper, models warm 70 µm copper at 0.022 Ω·mm²/m, and applies the full buck current to the ESP32 path as a conservative forward drop. Ground movement, load transients, RF peaks and thermal derating require hardware measurements. See [calculated results](verification/power-screen.json).

| Steady load case | ESP32 | Other 3V3 | Total 5V | U8 output | U8 reserve | U1 low | U22 low |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Active Wi-Fi | 500 mA | 25 mA | 50 mA | 633 mA | 367 mA | 3.167 V | 4.986 V |
| Higher load | 600 mA | 25 mA | 100 mA | 841 mA | 159 mA | 3.136 V | 4.984 V |

These are load allowances. The [ESP32 hardware guidelines](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32/schematic-checklist.html) recommend at least 500 mA supply capability. The bare J5 programming pads and LED strings receive no external-load budget. U6 is the [TI SN74AHCT245PWR](https://www.ti.com/product/SN74AHCT245) TTL-input buffer. The 100 mA case covers four gate drivers, supervisor, buffer and data loads as an assumption. For example, 8 × 60 nC × 1.6 kHz is 0.768 mA average gate charging. Add about 4.1 mA for eight high gates through the 10 kΩ pulldowns. Confirm quiescent and switching currents at the actual PWM frequency, transition rate and cable capacitance.

- The [LMR51610Y](https://www.ti.com/lit/ds/symlink/lmr51610.pdf) uses R81/R82 at 69.8 kΩ and 22.1 kΩ. The 0.8 V reference gives 3.327 V nominal. At 0.788–0.812 V reference and 0.2 nA bias allowance the divider range is 3.259–3.395 V. The 166 mm modeled path to U1 is 146.32 mΩ. The downstream sense point can raise L1 to about 3.466 V.
- The [TPS61099](https://www.ti.com/lit/ds/symlink/tps61099.pdf) uses **R83 41.2 kΩ and R84 10.0 kΩ**, both 0.1%, 25 ppm/K, giving 5.12 V nominal. Keep R84 separate from ordinary 10 kΩ parts. With 0.98–1.03 V reference and 50 nA leakage allowance the divider range is 4.987–5.305 V. Both divider calculations include opposing 0.35% resistor errors for initial tolerance and 100 K drift.
- At 80% assumed boost efficiency, 5.35 V out and 3.10 V in, 100 mA out requires 216 mA in. Adding 175 mA ripple allowance gives 391 mA peak against the 0.8 A minimum boost switch limit under the modeled conditions. [L2](https://www.lcsc.com/product-detail/C964122.html) is 2.2 µH. Check saturation, startup and PFM pulses independently.
- At 935 kHz and [L1](https://www.lcsc.com/product-detail/C843302.html) at 8.2 µH × 0.8 × 0.9, estimated U8 peaks are 0.937, 1.064 and 1.109 A at 5, 12 and 24 V. Check against the minimum 1.25 A peak and 0.9 A valley limits under applicable temperature conditions. Estimated logic input reaches 0.81 A at nominal 5 V with 0.5 V input loss and 80% buck efficiency. Allow for inrush, input sag, fuse temperature and about 0.73 W modeled buck-stage losses.

## Output safety and changes

[U22](https://datasheet.lcsc.com/datasheet/pdf/0a06eaae08624d629ab17a686bbad681.pdf?productCode=C52146025) is the 46 variant. Its reset threshold spans 4.50–4.75 V over the specified temperature range and its reset timeout is 140–560 ms. The high-load model leaves 234 mV above 4.75 V. At the low end, reset assertion can coincide with the driver's minimum operating voltage, so test brownouts and abrupt power loss. U22 pin 1 is GND, 2 is open-drain reset and 3 is the boosted supply.

R70 now pulls DRIVE_ENABLE up to the driver rail to avoid driving EN from 3V3 while the boost is off. R85 remains 47 kΩ to ground, Q10 holds the drivers disabled when OE is high, and U22 can pull the same line low. R42, R45, R48, R51, R54, R57, R60 and R63 were removed. The [MX27524ES](https://datasheet.lcsc.com/datasheet/pdf/c30719dbe4e2759289c55fe8837c6138.pdf?productCode=C5341118) includes nominal 400 kΩ input pulldowns. The weaker pull matters during high impedance. Keep the 22 Ω gate resistors and 10 kΩ gate pulldowns. The driver sheet lists inconsistent UVLO rising and falling values. Resolve those specifications with the supplier and verify the interlock through both power ramps. Its IN/EN absolute limit is VCC + 0.3 V. Verify PWM inputs remain low or high impedance while VCC is absent, including a failed boost, reset and serial programming. Do not approve the circuit if any input backfeeds an unpowered device. Restore external bias or add isolation if measurements require it.

The [60 V MOSFET](https://datasheet.lcsc.com/datasheet/pdf/d34d0afbc6cbe53915f7ff31b0f3195c.pdf?productCode=C2827231) specifies 3.8 mΩ maximum at 4.5 V gate drive at 25 °C. At 7.5 A, conduction loss is approximately 0.214 W per active channel, or 0.428 W if resistance doubles hot. These estimates omit switching, ringing and faults. Confirm gate voltage, junction margin and drain overshoot on realistic loads. The input TVS does not clamp individual drains.

The [J1 drawing](https://www.lcsc.com/datasheet/C8269.pdf) lists 20 A IEC and 10 A UL. The combined 15 A PWM target assumes the IEC condition with suitable wiring and the logic return also accounted for. It exceeds the UL rating. For a 10 A application limit the entire return including logic accordingly or redesign J1. The [four-way screw blocks](https://jlcpcb.com/partdetail/DIBO-DB125_3_5_4P_GNS/C2757925) are 10 A class. Confirm adjacent-pole derating and wire capacity. Contact heating can dominate the copper loss.

## Routed copper estimate

[check_cam.py](check_cam.py) reconstructs copper islands from Gerbers and joins them at plated holes. The [DC calculation](verification/pwm-copper.json) samples the actual four-layer artwork on 0.25 and 0.17 mm square grids. Each copper square has sheet resistance based on warm copper and layer weight. Barrels use a 20 µm wall assumption and 1.5 mm total conductive height. The model uses solid land approximations at holes, point contacts on the top surface, equal current at the three source pins, and a return at J1 pin 2. It solves a linear resistor network for each drain and the coupled return. It omits contact, solder, MOSFET, wiring, logic currents and temperature feedback.

For all 28 two-channel combinations at 7.5 A each, P1 + P2 gave the largest modeled copper loss. The fine grid gives 15.79 mV maximum return rise, 29.08 mV maximum single-channel copper drop including its drain, and 0.4225 W total copper dissipation. The coarser estimate was 0.4148 W. This estimates average electrical losses and cannot establish local temperatures or safe ampacity.

## Release tests

1. Confirm board fit and lead trim in the enclosure, inspect package orientation, exposed-pad solder, plated joints and rail isolation. Fit the external antenna. Start unloaded with current-limited power. Check polarity, inrush and repeated startup at 5, 12 and 24 V.
2. Scope C1, C84–C88, U22, each driver rail, OE, enable, inputs and gates during cold start, reboot, bootloader, Wi-Fi reconnect, flash writes and rapid power cycling. Include supply interruptions. Check U1 stays within 3.0–3.6 V during operation, the 5 V domain stays within 4.5–5.5 V when enabled, and reset release completes before load drive. Verify no spurious output pulse or injection. Check effective capacitance with DC bias and temperature.
3. Exercise all eight data lines and PWM together. Use the actual common-ground installation with maximum cable length. Measure DIN relative to the first pixel ground on each lane, including overshoot and undershoot. Compare high and low levels and timing against that pixel’s datasheet during worst-case PWM switching, Wi-Fi traffic and pixel current changes. Reject the installation if any margin is inadequate. Verify ESD performance on a test sample. Verify I²C, pixel integrity, data level compatibility, switching edges and external protection. Increase currents in controlled stages. Measure connector drop and temperature on P1 + P2 first, then the remaining banks, all-channel distributed loads, common return and supplies. Stay within both current targets including coincident peaks.
4. Repeat in a closed box at maximum intended ambient until temperatures stabilize. Log current, voltage, ambient, serial number, firmware, wire gauge, terminal torque, temperature and waveforms. Require acceptable component, insulation and junction margins, stable rails, no resets and no unintended drive. Complete fault, EMC and applicable compliance review before production.

## Recheck

Run from this directory. The power script uses standard Python. The CAM script was run in KiCad 10.0.8 Python with Gerbonara 1.5.0, Shapely 2.2.0, NumPy 2.4.6 and SciPy 1.17.1. It rewrites its two JSON reports. Verify hashes before regenerating files.

```sh
sha256sum -c verification/SHA256SUMS
python check_power.py
kicad-cli pcb drc --refill-zones --severity-all --all-track-errors --exit-code-violations --format json -o drc-local.json main.kicad_pcb
python check_cam.py
```
