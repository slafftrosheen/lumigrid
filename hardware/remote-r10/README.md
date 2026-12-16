# LumiGrid R10 · Rev A

**Routed prototype, 16 December 2026.** Open [R10.kicad_pro](R10.kicad_pro) in KiCad 10 with this folder intact. [PCB](R10.kicad_pcb) · [Schematic](R10.kicad_sch) · [Schematic PDF](R10-schematic.pdf) · [BOM](R10-BOM.csv) · [Front](review/R10-front.png) · [Back](review/R10-back.png) · [Face alignment](review/R10-fit.svg)

The board uses the same ESP32-WROOM-32UE-N8 as the Compact Rev E. The original BOM prices an adhesive antenna. For the [enclosure prototype](../enclosures/README.md), substitute the panel-mount pigtail and external antenna and request fresh pricing. This substitution is outside the €9.94 target estimate. The white silkscreen uses the Reclame Fabriek reverse artwork and typography from the controller design, the LumiGrid grid mark, model and revision, dial legends, five numbered rainbow symbols and five PWM labels. The embossed front graphic carries the full-color legends. The rear includes battery orientation and a lot field.

## What the €9.94 target means

The [BOM](R10-BOM.csv) records the reference MPN, public price and target price separately. It includes 78 PCB parts, plus the plug-in LCD, antenna assembly, PET overlay, protected pack and two knob caps. It excludes the PCB itself, case, lens, plungers, mounting, tooling, assembly, test, freight, spares and taxes. The 12 test contacts and six mounting holes need no component purchase. The [placement audit](review/R10-placement.csv) uses KiCad footprint origins and board coordinates. It is unsuitable as a machine placement file without assembly review.

At 1,000 pieces and 1.0733 USD/EUR the modeled total is **$10.66689 or €9.9384** each. The model includes two additional 10 kΩ pull-ups, R39 and R40, which add $2.20 per batch relative to the concept estimate. Purchase 19,000 of C25804 for this revision before attrition. Thirteen shared LCSC codes cover 49 of 78 PCB components. The external antenna brings the total to 14 shared codes and 50 matching pieces per remote.

The five required negotiating targets are $2.85 per ESP32, $1.80 per screen, $0.28 per switched encoder, $1.80 per wired pack and $0.12 per cap. **There is no confirmed €9.94 offer.** The listed parts at the 16 December snapshot and the panel calculator already reach €10.60 before battery and caps. C470754 defines the encoder geometry at its catalog price. An alternate must match the pin pattern, mounting slots, shaft, push action and rotation or require a revision. The pack and caps have no confirmed LCSC order codes.

## Board and enclosure

The board is 78 × 138 × 1.6 mm with R5 corners. The four-layer study uses front signals and power, In1 ground, In2 VDD and rear signals with ground fill. Nominal 35 µm copper, black mask, white legend and ENIG. Confirm the actual stack and paste process with the fabricator. The front carries all surface-mount parts. J3 mounts on the **back**. Both encoders mount on the front. J2 needs its shell tabs soldered.

Front view, millimetres, origin at the upper-left of the rectangular PCB bounds. Add 3 to each board coordinate for the 84 × 144 shell, or 1 for the 80 × 140 print. Support the PCB at all six locations against key pressure. User.1 shows the face controls, LCD and antenna. User.2 shows shell and film bounds. User.3 suggests a battery area. These are review graphics.

| Feature | PCB coordinates or constraint |
|---|---|
| Mounts | Ø2.8 NPTH for M2.5 at X 5 and 73, each at Y 5, 79 and 133 |
| Antenna | Upper recess X 22–56, depth 11. Mount the 25.4 × 8.9 mm antenna on plastic above the display. Secure the 120 mm coax and test in hand. |
| Screen | Active center (39,30), landscape 40.8 × 30.6. Align active pixels, allowing for asymmetric glass margins. Fold the flex under the screen toward J1 at (52,30). Pin 1 faces the bottom of the board. |
| Dial axes | (19,67) and (59,67), 40 mm apart. Leave clearance for 22 mm knobs, full 1.5 mm press and shaft tolerances. ENC2 is rotated 180°. |
| A1–A5 | X 9, 24, 39, 54, 69 at Y 100 |
| P1–P5 | Same X at Y 117 for red, green, blue, warm white and cool white |
| USB-C | Center X 39, bottom edge. Recess or flare the shell around the mating face. Trial fit a molded plug. |
| Pack | Rear study area 56 × 44 mm, centered at (39,101). Select pack dimensions before enclosure tooling. Allow for insulation, swelling and harness routing. |

Use an insulated carrier under the LCD with clearance over U1 and its coax connector. The 1.7 mm switches need guided plungers or a shaped spacer between the switch tops and overlay. Set heights from measured encoder, display, lens and adhesive samples. Confirm release without preload across all keys. Check knob bores and screen tail insertion on samples before cutting the panel. Local VRML models are approximate envelopes. The 3D views omit the off-board assemblies, spacers, lens and enclosure. They cannot establish fit.

## Firmware interface

| Function | ESP32 GPIO or assignment |
|---|---|
| LCD | SCK 18, MOSI 23, D/C 19, CS 21, reset 22, active-high PWM backlight 26 |
| Dial A/B | Left 36/39, right 34/33. GPIO25 high biases all four external pull-ups while awake. Set low before sleep. |
| Key expander | GPIO16 SDA, GPIO17 SCL, GPIO32 active-low interrupt for wake. UMW TCA9535 at 7-bit 0x20. |
| Battery | GPIO35 ADC1. 1 MΩ over 1 MΩ with 100 nF. Allow settling and calibrate the reading. |
| UART0 | GPIO1 TX and GPIO3 RX. EN and GPIO0 are on the jig. Charge-only USB has no data interface. |

Configure both expander ports as inputs, normal polarity. Contacts close to ground. Read both ports on wake and on change. Debounce in firmware and wait for release before sleeping. Keep controller target selection separate from channel selection.

| Bit | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|
| Port 0 | Left press | A2 | A1 | P1 | P2 | P3 | STAT2 | STAT1 |
| Port 1 | P4 | P5 | A5 | A4 | A3 | Right press | Spare pull-up | Spare pull-up |

Controller Rev E stores A1–A5 at 0–4 and P1–P5 at 8–12. This project contains the handheld hardware. Radio pairing, remote firmware, state synchronization and controller-side changes are separate work.

## Programming and first articles

TP1–TP6 run left to right on the front and expose GND, VDD, TX0, RX0, EN and BOOT. TP7–TP12 expose SYS, VBUS, BAT, KEY_INT, SDA and SCL. Use a level-compatible UART jig with the remote powered from its own supply. Use TP2 as the voltage reference. Keep 5 V away from logic. Pull BOOT low during reset for the ROM loader. Program before installing the face.

1. Inspect the USB slots, charger exposed pad, converter, encoder anchors and J1 contact orientation. Check for shorts. Confirm the exact LCD variant and its backlight wiring against a sample. The [HS documentation](https://www.lcsc.com/product-detail/C5329582.html) differs between drawing and text on driver suffix and LED count. Confirm the flex bend radius and ZIF retention. R27 and R28 limit current from SYS. Brightness will depend on SYS and may fall at low battery.
2. Verify J3 with the pack disconnected. **Pin 1 BAT+, 2 thermistor, 3 GND.** Require a protected 3.7 V nominal, 4.20 V full, 2,000 mAh single-cell pack with 10 kΩ NTC B3435 at the cell and approved PHR-3 wiring. The plug shape alone cannot confirm polarity.
3. Use current-limited supplies and a battery simulator before connecting the pack. Check USB input allowance, charge termination, NTC faults, timer behavior, heating and switchover under load. The [BQ25185](https://www.ti.com/lit/ds/symlink/bq25185.pdf) settings target 500 mA input and 300 mA charge. Confirm operation with the actual USB supply.
4. Scope the [TPS63802](https://www.ti.com/lit/ds/symlink/tps63802.pdf) rail at U1 and J1 through startup, a low battery, USB insertion, load release and Wi-Fi transmission. Nominal VDD is 3.16 V to allow room below the LCD's stated 3.3 V maximum. Check against confirmed LCD limits and the [ESP32 specifications](https://documentation.espressif.com/esp32-wroom-32e_esp32-wroom-32ue_datasheet_en.pdf). Verify 1 A transient performance and deep-sleep current on hardware.
5. Test all ten switches, two encoders, press travel, wake, RF performance and screen readability with the finished case and the controller operating all ten channels. Verify the proposed cost-down encoder using the same fixture.

## Verification

KiCad 10.0.8 reported [zero ERC violations](verification/erc.json) and [zero DRC violations, open connections or schematic mismatches](verification/drc.json). The board contains 538 routed segments and 139 through vias. The [geometry audit](verification/geometry.txt) compared 293 distinct reference and pin assignments with the schematic export. Minimum track width and clearance are 0.16 mm and the minimum drill is 0.30 mm. See [board statistics](verification/board-stats.json).

Run the following from the project directory after editing.

```powershell
kicad-cli sch erc --severity-all --exit-code-violations R10.kicad_sch
kicad-cli pcb drc --refill-zones --schematic-parity --all-track-errors --severity-all --exit-code-violations R10.kicad_pcb
```

These are desktop checks. No assembly, charging, battery-safety, thermal, emissions, antenna or enclosure results have been measured. Obtain a first-article review against the selected [fabrication process](https://jlcpcb.com/capabilities/pcb-capabilities) before release.
