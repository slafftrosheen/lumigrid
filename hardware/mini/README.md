# LumiGrid Mini · A0 engineering review

Reclame Fabriek · 17 December 2026

**Hold for engineering review. No production release or continuous-current rating.** The designs are routed CAD prototypes. Firmware builds and enclosure studies are available. No assembled units, physical fit results, electrical measurements or safety qualification are included.

## Mini files

[PCB fabrication and assembly index](../README.md) · [Case drawings and print instructions](cases/README.md) · [M1 firmware](../../LumigridLedNode/MINI_M1.md) · [R2 firmware](../../R2Remote/README.md)

![R2 and M1 studies](review.png)

[Offline R2 build](R2/LumiGrid-R2-firmware.zip) and [M1 build](M1/LumiGrid-M1-firmware.zip) are for bench evaluation. P40 is a power board with a gate driver and has no separate firmware. The M1 housing measures 70 × 65 × 41 mm to allow for screws and mounting clearance.

Open [the one-page overview](review.pdf) or the individual KiCad 10 projects. Local footprints and 3D models are included. The models are indicative. Use supplier drawings to verify mechanical clearances.

| Board | PCB | Proposed copper, front to back | Fitted | Schematic |
|---|---|---|---:|---|
| R2 handset | 62 × 92 × 1.6 mm | 35/35/35/35 µm | 51 | [R2](R2/R2.pdf) |
| M1 controller logic | 46 × 55 × 1.6 mm | 70/35/35/70 µm | 43 | [M1](M1/M1.pdf) |
| P40 controller switch | 50 × 48 × 1.6 mm | 70/70/70/70 µm | 18 | [P40](P40/P40.pdf) |

R2 saves 47% of PCB area against the 78 × 138 mm R10. A two-deck M1/P40 arrangement targets a 50 × 55 mm bare-board projection, 23% smaller than the 50 × 71 mm Rev E. This trades height and total PCB area for a smaller footprint. The terminal hardware, cooling and cable bends may require a larger enclosure. Verify a physical stack with fully accessible lugs and insulated clearances before fixing dimensions. Neither board on its own is a complete M1 controller.

[BOM.csv](BOM.csv) groups one remote and one controller by part number. RFQ lines describe additional assemblies to specify. Supplier codes are candidates with no stock or price guarantee. Board parts.csv files include non-purchase land patterns and use local PCB coordinates in mm. They are design inventories only. Exclude R2 test pads, M1 J5 (DNP), both J7 wire pads and P40 lug lands from component orders.

## R2 remote

Shared ESP32-WROOM-32UE-N8 radio and R10 display, encoder and power architecture. The proposed UI uses A1 for pixels, P1 for dimming, the dial for level and a press for A1 color selection or P1 mute. The two keys are physical tactile switches under an overlay. See [face artwork](R2/face-study.svg). The R2 bench build sends one-way Art-Net. Validate the radio link, UI and input timing on hardware.

| Interface | Assignment |
|---|---|
| EC11E push encoder | GPIO36/39 A/B, GPIO25 high biases the pull-ups, GPIO32 press. LEFT names are retained on these nets for R10 continuity. |
| SW1 A1 and SW6 P1 | GPIO33 and 27 respectively, active low, direct inputs |
| SPI TFT J1 | SCK 18, MOSI 23, DC 19, CS 21, RESET 22, backlight PWM 26 |
| Battery and charge | GPIO35 ADC through 1 MΩ / 1 MΩ, status 16/17. Calibrate ADC settling and scaling. |
| J2 USB-C | 5 V charge input only. No USB programming. |
| J3 rear battery header | 1 BAT+, 2 pack NTC (10 kΩ B3435), 3 GND. Verify polarity before mating. |
| TP1 through TP9 | GND, VDD, TX0, RX0, EN, BOOT, SYS, VBUS, BAT in order |

Use a protected 1S pack rated for 4.2 V full charge and the programmed 300 mA charge current. Confirm the [BQ25185](https://www.ti.com/lit/ds/symlink/bq25185.pdf) settings with R32 18 kΩ (4.2 V, 500 mA input limit) and R33 1 kΩ. Test abnormal pack temperature, charge termination, power sharing, USB insertion and enclosure temperature. Check the [TPS63802](https://www.ti.com/product/TPS63802) rail at roughly 3.16 V from (510 + 22) kΩ over 100 kΩ under Wi-Fi bursts with backlight at maximum and a depleted pack. Record brownout margin, charging heat and sleep current before choosing cell capacity.

The 2-inch 320 × 240 display is provisional. Confirm HS20HS072RX suffix, 12-pin flex direction and length, backlight LED count and current with samples. The face assumes 40.8 × 30.6 mm active area and 51.8 × 36.2 mm glass centered at PCB (31,24) mm. Raise the carrier above the radio can, fasteners and antenna lead. Check J1 at (44,24), dial axis at (31,61), 22 mm knob travel and key centers at (10,61) and (52,61). The 68 × 98 mm face study has no tooling allowance. Reserve an insulated cell tray with swelling clearance. Confirm RF cable bend radius, antenna match and enclosure fit on both products before transmitting.

## M1 and P40 interfaces

Design inputs are 5, 12 and 24 V DC for compatible constant-voltage LED loads. The output is a low-side switch. Keep all load current out of M1. Use a protected supply with independent disconnection. The two J1 references have completely different functions.

| Connection | Function |
|---|---|
| M1 J1.1 | A1 buffered 5 V pixel data only. Feed the pixels separately with a common PSU reference. Verify pixel input compatibility. |
| M1 J1.2 | Positive logic supply input. F1 1.5 A and Q9 protect the logic branch only. Reversal with data can put supply voltage on the pixel input. |
| M1 J7 ↔ P40 J7 | Straight through 1 regulated 5 V, 2 enable active high, 3 PWM, 4 logic ground. Short soldered harness, keyed assembly fixture and strain relief. No hot plug. |
| P40 J1 DRAIN | P1 load negative, switched. Load positive goes to the independently protected supply positive. |
| P40 J2 GND | PSU negative via rated high-current return. M1 references this through J7.4. Prevent parallel returns via UART, cable shields or other equipment. |
| M1 J5 DNP | 1 GND, 2 TX0, 3 RX0, 4 3V3. SW1 BOOT and SW2 RESET. |

A1 uses GPIO16 RMT and 74AHCT245 level conversion. P1 uses GPIO23 LEDC. GPIO25 high inhibits the driver. Require PWM low and inhibit asserted until rails, interlock and command state are healthy. Define safe timeout, reset and restart behavior. Verify both channels with Wi-Fi active, including brownouts, boot strapping and cable faults. Physical protection must operate independently of firmware.

The LMR51610X and TPS61023 supply chain follows Rev E. R83/R84 are 75 kΩ / 10 kΩ. Check boost startup and 5 V regulation at maximum radio activity with the gate driver switching. Check the TPTLV803EA46 supervisor and MX27524ES enable and undervoltage thresholds against actual lots. R70 10 kΩ and two 47 kΩ pull-downs give about 3.5 V high at 5 V. Measure local gate-source voltage on all devices for at least 4.5 V in the settled on state. Check ground bounce, undershoot, ringing and the unequal gate trace lengths. The unused driver input and enable are grounded.

## P40 engineering limits

**40 A continuous is the design target.** There is no onboard load fuse, active current limit, temperature shutdown, galvanic isolation or reverse-load protection. A shorted MOSFET can leave the load energized. Require a coordinated DC fuse, independent current limit, thermal trip and high-side disconnect upstream. Select fault interruption capacity for the actual source. The SMCJ28A clamp requires waveform and energy checks with real cable inductance. Do not rely on repetitive MOSFET avalanche. Restrict evaluation to compatible resistive LED loads.

The 5.4 mm holes and 11.6 mm M5 lands provide a geometry for clamping. They do not establish terminal ampacity. Specify current-rated crimp lugs, cable, plated copper interfaces, controlled clamp pressure and independent mechanical support. Avoid carrying current through steel fasteners or loading laminate in bending. Verify anti-rotation, insulation, terminal covers, strain relief, torque retention, cable clearance and heat spreading. Confirm finished copper, via plating, spacing and solder-mask capability with the fabricator.

Four [TI CSD18540Q5B](https://www.ti.com/lit/ds/symlink/csd18540q5b.pdf) MOSFETs have individual 22 Ω gate resistors and 10 kΩ pull-downs. The model assumes identical devices at twice the 3.3 mΩ max at 4.5 V gate drive and 25 °C, giving 6.6 mΩ each. This hot multiplier is an engineering assumption. Check tolerances, transient sharing and cooling per [TI's parallel MOSFET guidance](https://www.ti.com/lit/ab/slpa020/slpa020.pdf).

[DC screening results](P40/verification/dc.json) at 40 A, full on, from the filled P40 layout

| Raster pitch | Combined PCB and MOSFET conduction loss |
|---|---:|
| 0.40 mm | 2.834 W |
| 0.25 mm | 2.925 W |
| 0.20 mm | 2.936 W |

The finest solution gives 73.389 mV, approximately 2.640 W MOSFET loss and 0.295 W copper loss. Modeled Q1–Q4 currents are 9.856, 9.993, 10.113 and 10.037 A. The sparse resistance network uses warm copper resistivity 0.022 Ω·mm²/m, four 70 µm layers, 20 µm via walls and ideal equipotential top contact annuli. It credits the via banks around the studs without relying on M5 hole plating. Rasterization approximates drill voids, polygon edges and via connections. It may bridge small gaps. The calculation does not predict junction temperature or dynamic current sharing.

Cables, joints, terminal resistance, gate power, control electronics and switching are additional. Each 0.1 mΩ contact adds 0.16 W at 40 A. Two 0.25 mΩ contacts add 0.8 W. A linear overlap illustration at 24 V, 40 A, 1 kHz and 500 ns combined transitions adds about 0.24 W during PWM. Actual transitions must be measured.

## Release gates

1. Independently review symbols, pin numbers, power paths, protection, creepage, terminal mechanics, film thicknesses and fab limits. Inspect assembly samples and check all net polarities unpowered. Several custom symbols use passive pins, limiting ERC coverage.
2. Use a protected current-limited fixture with independent shutdown and qualified supervision. Verify logic first with the load disconnected. Confirm safe off under reset, lost link, loss of ground, loss of drive supply and brownout before raising load.
3. Increase load in supervised steps within device and fixture limits. Log four-wire drops at each terminal and branch, current sharing, gate waveforms, overshoot, input rails and component temperatures. Evaluate full duty and intermediate PWM separately, initially at or below 1 kHz. Stop on abnormal heating, imbalance, oscillation or loss of margin.
4. Qualify the final enclosure at maximum specified ambient, worst wiring and cooling orientation through thermal equilibrium and cycling. Verify junction temperature margin, protection trips, faults, RF and EMC. Set a validated continuous rating or derate and revise the design.

## Rechecking the files

KiCad 10.0.8 saved zero reported ERC and DRC errors or warnings, zero unconnected items and zero schematic parity differences for each board. Review configured ignored checks in each verification folder. Run python verify.py to check the saved reports and exported pin contracts. After edits, regenerate the netlists and reports first. Example from the R2 directory, substituting the name for M1 and P40 as appropriate

~~~sh
kicad-cli sch export netlist --format kicadxml -o nets.xml R2.kicad_sch
kicad-cli sch erc -o verification/erc.txt R2.kicad_sch
kicad-cli pcb drc --refill-zones --save-board --schematic-parity --format json -o verification/drc.json R2.kicad_pcb
~~~

Run check_dc.py with KiCad Python, pcbnew, NumPy, SciPy and OpenCV to regenerate the P40 DC results. Revisit all assumptions if topology, geometry, gate voltage, temperature or stack-up changes.
