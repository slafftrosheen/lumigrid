# LumiGrid Compact • Rev E

**PCA-free hardware prototype. Do not flash the Rev D application.** GPIO23, GPIO26 and GPIO27 have moved from pixel data to PWM. Use only the dedicated `rev-e` firmware build with five RMT and five LEDC outputs. Use [the Rev E interface and qualification plan](FIRMWARE.md) before attaching loads. The firmware is ready for bench testing. Physical measurements and production approval are pending.

## Files for the first build

| Step | File | Instructions |
|---|---|---|
| PCB | [Gerbers and drill files](LumiGrid-RevE-fabrication.zip) | Check the 50 × 71 mm preview and [four-layer stack](fabrication/build-notes.txt). |
| JLCPCB BOM | [JLCPCB-BOM.csv](assembly/JLCPCB-BOM.csv) | Match all 37 part numbers. |
| JLCPCB placement | [CPL.csv](assembly/CPL.csv) | Check 83 top placements against the [assembly guide](assembly/README.txt). Six require through-hole assembly. Leave J5 empty. |
| Programming | [Firmware 1.0.0-rev-e.1](LumiGrid-RevE-firmware.zip) | Follow the [installation and Wi-Fi test guide](../../LumigridLedNode/REV_E.md). Attach the antenna before first boot. |

The full [engineering BOM](assembly/bom.csv) and [LCSC purchasing lists](procurement/) are separate from the JLCPCB upload pair. [SHA-256 checksums](verification/SHA256SUMS) cover the project and archives.

[KiCad 10 project](main.kicad_pro) · [Layout](main.kicad_pcb) · [Pin reference netlist](default.net) · [Top placement](assembly/top-map.svg) · [Silkscreen proof](assembly/silkscreen-proof.png) · [Power checks](POWER.md)

## Size and cost

50 × 71 mm saves 22 mm of length and 23.66% of area from 50 × 93 mm. The controller fits 83 parts, down from 101, including the new shield socket. All five field blocks face out of the 50 mm ends. The long edges remain available for the guides. The nominal minimum clearance to a pad or outlined part is 2.225 mm at Q10. See [measurements](verification/edge-clearance.csv). The guides must be insulated. Copper and tented vias may extend into the 2 mm band.

I would keep this length for a first build. The screw heads need tool access, the input block needs wire clearance, and the shield must clear components below. The 2 mm strip excludes bodies and pads on the nominal board. Check enclosure end cutouts, terminal tolerances, underside leads, header height, coax bend and the actual slide fit. There is no enclosure model in this package.

At 1,000 controllers the [LCSC estimate](procurement/README.md) is €6.35 fitted or €6.60 with an antenna. The module alone is about €3.05. Further substantial savings would require a radio platform change or a supplier discount. Removing the boost would lose the regulated data and driver rail. Keep the 5 V buffer, gate drivers, hardware inhibit, ESD arrays, fuse, reverse protection, TVS and decoupling.

## Field wiring

View the component side with PWM at the top. Follow the printed output names. Pin order differs between ends. See [all connector pins](assembly/connector-pinout.csv).

| Position | Left to right |
|---|---|
| Upper, J2 | P1 red, P2 green, P3 blue. Physical pins 3, 2, 1 |
| Upper, J6 | P4 warm white, P5 cool white. Physical pins 2, 1 |
| Lower, J3 and J4 | A1, A2, A3 then A4, A5. Each is a 5 V data output |
| Lower right, J1 | VIN+ then GND. Use nominal 5, 12 or 24 V DC |
| J5, bare | GND, TX, RX, 3V3. Cross TX/RX to 3.3 V UART. Leave 3V3 open with J1 powered |

PWM switches common-positive load negatives. Fuse and distribute the positives externally. Bring each strip's power and return directly to the shared PSU. Keep data beside its return, minimize length and confirm the waveform relative to local pixel ground. The shield and service grounds cannot carry lighting current. The PWM target is 7.5 A per output, 15 A combined including simultaneous peaks, subject to [terminal and thermal limits](POWER.md). F1 protects only the logic branch.

## Expansion

J8 is a fitted [BOOMELE 2 × 6 socket](https://www.lcsc.com/product-detail/C36191.html) at 2.54 mm pitch. A shield above this PCB uses matching downward male pins. The top view below uses PCB coordinates in mm, measured right and down from the upper left corner. Pin 1 has a square pad. Maintain this orientation on a shield viewed from above. The underside legend is mirrored for reading from below.

| Y | Left column X = 25.10 | Right column X = 27.64 |
|---:|---|---|
| 32.00 | 1 · 3V3 | 2 · GND |
| 34.54 | 3 · SDA GPIO21 | 4 · SCL GPIO22 |
| 37.08 | 5 · GPIO13 | 6 · GPIO14 |
| 39.62 | 7 · input 34 | 8 · input 35 |
| 42.16 | 9 · input 36 | 10 · input 39 |
| 44.70 | 11 · GND | 12 · 5V |

Use 3.3 V logic throughout. I²C already has 4.7 kΩ pullups to 3V3. GPIO13/14 share JTAG functions. Inputs 34, 35, 36 and 39 have no internal pull resistors. Avoid interrupts on GPIO36/39 with radio sleep. Boot straps, flash and programming UART stay reserved. See [Espressif pin restrictions](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/gpio.html).

Start with a shield drawing at most 20 mA at 3.3 V and 10 mA at 5 V simultaneously. This is a design allowance pending measurement. No hot plug or backfeed. Mark pin 1 on the mating board and check alignment before power. The socket is unkeyed. Allow for the external antenna lead and provide mechanical support for the shield.

## Build and verification

- [Build notes](fabrication/build-notes.txt), [assembly instructions](assembly/README.txt), [BOM](assembly/bom.csv), [CPL](assembly/CPL.csv) and [JLCPCB matching BOM](assembly/JLCPCB-BOM.csv) go together. Use [fabrication ZIP](LumiGrid-RevE-fabrication.zip) for the PCB preview. Keep [assembly](LumiGrid-RevE-assembly.zip) and [procurement](LumiGrid-RevE-procurement.zip) separate.
- [KiCad DRC](verification/kicad-drc.json) passed with configured rules. [Net check](verification/netlist-parity.json) compares Rev D's reference netlist plus explicit channel, inhibit, connector and shield changes with the board. The reference export has passive pin types. No schematic ERC was performed.
- [CAM review](verification/cam-audit.json) compares plotted connectivity, drills, paste and placements to the board. Independent supplier DFM and actual JLCPCB matching and rotation review remain open.
- Start with a current-limited pilot and the [bring-up tests](POWER.md). A 1,000-unit price comparison is not approval for a production run.

