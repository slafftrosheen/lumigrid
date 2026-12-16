# Rev E engineering limits

Use the full four-layer stack in [build notes](fabrication/build-notes.txt). This board has no electronic load current limiting. The 7.5 A per channel and 15 A combined targets are subject to thermal, contact, wiring and approval limits.

## Rail budget

[check_power.py](check_power.py) checks critical BOM identities and models forward centerlines and plated vias. [Results](verification/power-screen.json) use 70 µm outer and 35 µm inner copper, 20 µm via walls, warm resistivity 0.022 Ω·mm²/m, 80% efficiency per stage and 0.5 V input loss. For a conservative drop it allocates the entire buck output to each forward path in turn. It excludes ground shift, regulator transient response, connector variation and RF spikes.

| ESP32 | Other 3V3 | Total 5 V | Estimated buck | To 1 A | U1 low | U22 low |
|---:|---:|---:|---:|---:|---:|---:|
| 500 mA | 25 mA | 50 mA | 633 mA | 367 mA | 3.234 V | 4.895 V |
| 600 mA | 25 mA | 100 mA | 841 mA | 159 mA | 3.226 V | 4.895 V |
| 600 mA | 45 mA | 110 mA | 882 mA | 118 mA | 3.224 V | 4.895 V |

The last row includes a provisional 20 mA shield allowance at 3.3 V and 10 mA at 5 V. It leaves about 18 mA to the conservative 900 mA screening ceiling. Do not spend the remaining nameplate margin on additional loads. [Espressif supply guidance](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32/schematic-checklist.html) calls for at least 500 mA capability.

[U8 LMR51610X](https://www.ti.com/product/LMR51610) uses 400 kHz, [22 µH L1](https://www.lcsc.com/product-detail/C28642364.html) and 69.8 kΩ / 22.1 kΩ. Nominal is 3.327 V. With the shield, modeled L1 peaks are 0.982, 1.109 and 1.155 A at 5, 12 and 24 V, using 340 kHz and 72% of nominal inductance. Compare against 1.25 A minimum peak limit. Verify hot bias and saturation behavior. Nominal 5 V input is the dropout corner, about 93% estimated duty and 0.84 A input for the logic alone. Check sag through F1, Q9 and the supply lead.

[U9 TPS61023](https://www.ti.com/product/TPS61023) uses 1 µH, 75 kΩ / 10 kΩ, nominal 5.0575 V in PWM and approximately 5.1085 V in PFM. The static PWM divider estimate is 4.896–5.221 V. Check startup, mode transitions and MLCC bias loss. The [supervisor](https://www.lcsc.com/product-detail/C52146025.html) high threshold of 4.75 V leaves about 145 mV modeled steady margin. Resolve the [driver](https://www.lcsc.com/product-detail/C5341118.html) datasheet's inconsistent UVLO limits with the supplier and verify the buffer's 3.3 V input thresholds. Confirm the supervisor, R70/R85, R12 and Q10 keep drivers inactive during brownouts and partial power.

## Load paths

The [onsemi MOSFET](https://www.onsemi.com/pdf/datasheet/ntmfs5c670nl-d.pdf) maximum 8.8 mΩ at 4.5 V gate drive and 25 °C implies 0.495 W per active channel at 7.5 A, or 0.99 W if resistance doubles hot. Switching losses are additional. Confirm 22 Ω gate resistor pulse capability, gate amplitude, drain spikes and hot ambient operation. Five 9 nC gates at 1 kHz would take about 45 µA average for charge alone, plus about 2.5 mA through five 10 kΩ gate pulldowns when high.

The [plotted copper model](verification/pwm-copper.json) tested all ten pairs at 7.5 A each. The 0.17 mm grid estimates 0.291 W worst combined copper loss on P1 and P3 and 20.05 mV maximum path drop on P2 and P3. At 0.25 mm the highest loss was 0.282 W. These DC estimates exclude devices, solder, leads, contacts, logic current and thermal feedback.

[J1](https://www.lcsc.com/product-detail/C8269.html) is rated 20 A under IEC conditions but only 10 A under UL conditions. The negative contact could carry about 15.84 A with logic. **Do not use the 15 A target under a 10 A contact limit.** Reduce total current to leave room for logic and derating or change the input arrangement. Check wire gauge, torque and adjacent-pole temperature for the [three-pole](https://www.lcsc.com/product-detail/C466971.html) and [two-pole](https://www.lcsc.com/product-detail/C466970.html) 10 A output terminals. Use external protection and respect the lowest applicable limit.

## Pilot sequence

1. Inspect bare copper, lead fit, polarity, Q1–Q5 stencil and solder voids, coax routing, socket clearance and both guide edges. Check for shorts. Keep lighting loads disconnected.
2. With current limiting, verify rails and disabled gates at 5, 12 and 24 V. Check fast and slow ramps, reset, interrupted boost, bootloader, watchdog and recovery. Reject any unintended output pulse. Measure both ends of each rail, inrush, ripple and 5 V input dropout.
3. Attach an appropriate antenna before radio operation. Run the [simultaneous output test](FIRMWARE.md) with a logic analyzer and dummy loads. Repeat with the shield allowance and check I²C. Confirm Wi-Fi transmit does not cause resets, flicker or data errors.
4. Increase external fused loads only within verified wiring ratings. Check every channel and pair, including P1/P3 and adjacent poles, in the intended closed box at highest ambient. Log terminal, PCB, FET, regulator and inductor temperatures to equilibrium. Derate if needed. Validate EMC, ESD and transients before production.

## Recheck

Run `python check_order.py` and `python check_power.py` with standard Python. Use `kicad-cli pcb drc --refill-zones --severity-all --all-track-errors --exit-code-violations --format json -o drc-local.json main.kicad_pcb`. For `check_cam.py` use KiCad Python with Gerbonara, Shapely 2, NumPy and SciPy. It regenerates verification outputs. Check SHA256SUMS before regenerating files.

