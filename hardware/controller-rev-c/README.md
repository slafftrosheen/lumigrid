# LumiGrid Compact Rev C

**Engineering sample for a shared-ground installation.** Rev C has one eight-way data terminal, eight low-side PWM outputs and nominal 5, 12 or 24 V DC input. The outline stays 50 × 93 mm. The design targets 7.5 A per PWM channel and 15 A combined, including coincident peaks. No hardware current limiter enforces those targets. See the [power analysis and release tests](POWER.md) before applying power.

**Rewire the data harness.** Rev B connected every even terminal on J3 to ground. Rev C actively drives those terminals. Connecting the previous harness can short four outputs. J4 has been removed.

![Rev C component and solder sides from plotted Gerbers](assembly/silkscreen-proof.png)

## Field wiring

View the [component side](assembly/top-map.png) with the ESP32 at the top and the DC input at the bottom. The [pin list](assembly/connector-pinout.csv) covers all 22 contacts, including the four bare programming holes.

| Port | Connections |
| --- | --- |
| J1, bottom | 1 VIN+, 2 common 0 V. Run a low-resistance return directly to the PSU negative distribution point. Size this path for PWM plus controller current. |
| J3, left | Bottom square pad is pin 1. From bottom to top the pins are A1, A2, A3, A4, A5, A6, A7 and A8. Connect to pixel DIN only. No power or ground pins. |
| J2, right upper | P1 through P4 from top to bottom. Low-side switched returns only. |
| J6, right lower | P5 through P8 from top to bottom. Low-side switched returns only. |
| J5, bare pads | 1 GND, 2 TX, 3 RX, 4 3V3. Use a 3.3 V UART fixture with crossed TX/RX. Leave pin 4 open when powered at J1. SW1 selects boot and SW2 resets U1. |

Connect the controller return and pixel supply returns to the **same local PSU negative** with power off. Power the pixels directly at their rated voltage using separately fused distribution. Route each data lead beside its associated ground return, keeping the path to the first pixel short and away from switched load wiring. Do not send pixel current through J5 or use P1–P8 as logic ground. Use a separate fused supply path for PWM load positives.

Single-ended data still needs a return path. A distant shared PSU, ground voltage drop or a large cable loop can corrupt data even when a continuity check passes. Verify levels at each first pixel against its local ground during simultaneous switching. Use [Rev B](../controller-rev-b/) for a dedicated ground next to each output or use differential links for remote runs. See the [NeoPixel wiring guidance](https://learn.adafruit.com/adafruit-neopixel-uberguide/best-practices).

## What changed and what it saves

Prices use the same [KiCad JLCPCB Tools](https://github.com/Bouni/kicad-jlcpcb-tools) catalog snapshot as [Rev B](../controller-rev-b/sourcing.csv), accessed 15 December 2026. Amounts are USD per board at five-board quantities. They exclude PCB fabrication, assembly, feeders, attrition, external antenna, freight and tax. Confirm exact manufacturer, stock and price in a live quote.

| Change | Rev B | Rev C | Saving |
| --- | ---: | ---: | ---: |
| J3 only, one [DB125 eight-way screw block](https://www.lcsc.com/product-detail/C5184954.html) instead of two | 1.216 | 0.734 | 0.482 |
| J5 bare service holes with no fitted header | 0.247 | 0 | 0.247 |
| U1 [ESP32-WROOM-32UE-N8](https://www.lcsc.com/product-detail/C701345.html), 8 MB instead of 16 MB | 4.823 | 4.611 | 0.212 |
| U20 and U21 [TECH PUBLIC TPD4E1U06DCKR](https://www.lcsc.com/product-detail/C2987062.html), two four-channel protectors | 0.674 | 0.146 | 0.528 |
| All other fitted parts | 15.392 | 15.392 | 0 |
| **Total per PCB** | **22.352** | **20.883** | **1.469** |

Five boards require **505 fitted parts across 37 order codes**. The parts estimate falls from $111.760 to $104.415, a 6.57% reduction. The connector price includes losing the ten-piece tier. See the [five-board BOM](five-board-bom.csv), [line prices](sourcing.csv) and [quantity breaks](volume-costs.csv). The latter estimates unit cost at 5, 10, 25, 50 and 100 boards, with no inventory reservation. The historic A.1 columns in sourcing.csv compare earlier lines where available.

The [ESP32 module table](https://documentation.espressif.com/esp32-wroom-32e_esp32-wroom-32ue_datasheet_en.pdf) lists N8 with 8 MB flash. The existing [firmware configuration](../../LumigridLedNode/platformio.ini) and [partition layout](../../LumigridLedNode/partitions.factory.csv) use all 8 MB. Check flash identification, both OTA slots and filesystem on the sample. Fit an external compatible 2.4 GHz antenna. The [GPIO mapping](../../LumigridLedNode/components/board/include/lg_board_pins.hpp) is unchanged.

Both ESD arrays have moved next to J3. The [TECH PUBLIC drawing](https://datasheet.lcsc.com/datasheet/pdf/d9c046803020f783b550e91d5c30f7ae.pdf?productCode=C2987062) shows four protected I/O positions, GND on 2 and NC on 5. Confirm the repeated D2− label on the vendor diagram, pin 1, clamping and the SOT-363 solder pattern before production. The legacy TI footprint name identifies the land pattern only. Require C2987062 for this costed build.

Keep the PCA9685 and gate drivers for the existing firmware and enable interlock. Keep the 5.12 V boost, precision R83/R84, U22, bypass capacitors, gate resistors, gate pulldowns, data series resistors and input protection. The cheaper parts removed from the assembly are the second data terminal and the programming header. Further savings on the power chain require new electrical and thermal qualification.

## Order one assembly option

Use the [Rev C fabrication ZIP](LumiGrid-RevC-fabrication.zip) and [fabrication instructions](fabrication/build-notes.txt) with either option. Do not mix BOMs or placement files.

1. **Complete assembly** — [Assembly ZIP](LumiGrid-RevC-assembly.zip), [BOM XLSX](assembly/LumiGrid-RevC-JLCPCB-BOM.xlsx) and [CPL CSV](assembly/CPL.csv). The 101 placements include 97 SMT parts and four screw blocks. J5 is intentionally empty. [Alternate BOM CSV](assembly/JLCPCB-BOM.csv) and [alternate CPL XLSX](assembly/LumiGrid-RevC-JLCPCB-CPL.xlsx) contain the same references. Upload the original files without reformatting coordinates. Confirm part matches, polarity, rotations, paste, exposed pads and terminal orientation in the assembler preview.
2. **SMT-only quote** — [SMT ZIP](LumiGrid-RevC-SMT-only.zip) with [BOM](smt-only/JLCPCB-BOM-SMT.csv) and [CPL](smt-only/CPL-SMT.csv). Order the [four terminals per board](smt-only/buy-terminals-separately.csv) separately and solder locally. For five boards this moves 90 through-hole joints and $8.42 of terminal parts out of the factory quote. Compare all-in costs including local labor and freight. [JLCPCB assembly fees](https://jlcpcb.com/help/article/pcb-assembly-faqs) depend on process and library classification.

## Verification and release

- Open [main.kicad_pro](main.kicad_pro) in KiCad 10. The local footprints are included. [default.net](default.net) is a connectivity reference derived from Rev B with passive pin types. The earlier [Embedr project](https://studio.embedr.app/projects/tcbcc42dj978/qfs5jpdvjj2k) predates these changes. There is no editable KiCad schematic or schematic ERC.
- [DRC](verification/kicad-drc.json) reports no violations or opens. The [independent comparison](verification/netlist-parity.json) accounts for 393 logical terminals. The [CAM audit](verification/cam-audit.json) matches 303 plated holes, 105 nets and 97 SMT paste references with no split or merged nets.
- Four rule areas exclude pads from the 2 mm slide strip. [Nominal clearances](verification/edge-clearance.csv) are at least 2.27 mm left, 2.195 mm top, 2.325 mm right and 2.18 mm bottom using pad and fabrication outlines plus connector allowances. The strip contains ink, tented vias and masked copper. Use insulated rails. Check installed tolerances, lead trim, solder, antenna cable and screwdriver access in a sample enclosure.
- Verify [checksums](verification/SHA256SUMS), copper capabilities, exact parts and assembly preview. Complete the [closed-box tests](POWER.md) before batch release. J1 is subject to different IEC and UL limits. A 15 A PWM load plus logic return exceeds the listed 10 A UL rating.
