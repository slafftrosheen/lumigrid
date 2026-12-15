# LumiGrid Compact · PCB Rev A · Assembly A.1

**Prototype release.** Read the [power budget and acceptance tests](POWER.md) before assembly. Use the A.1 BOM with **R83 = 41.2 kΩ** and **R84 = 10.0 kΩ**, both 0.1%, 25 ppm/°C. This sets the internal `VCC_5V` rail to 5.12 V nominal. The [assembly change](verification/assembly-delta.json) preserves PCB Rev A copper, footprints and legend.

Open `main.kicad_pro` in KiCad 10 and edit `main.kicad_pcb`. This directory is the release source. The earlier [Embedr project](https://studio.embedr.app/projects/tcbcc42dj978/qfs5jpdvjj2k) holds the original circuit. The included `default.net` reflects the A.1 resistor changes and the footprint libraries are local. There is no local KiCad schematic. Avoid updating the PCB from an empty schematic or regenerating it from the earlier cloud layout.

## Legend and wiring

![Front and back of the controller with connector labels](assembly/silkscreen-proof.png)

| Port | Connection |
| --- | --- |
| J1 | Pin 1 positive DC input, pin 2 common ground. Nominal test points are 5, 12 and 24 V. |
| J2 / J6 | P1–P4 / P5–P8 low-side PWM drains. Supply the positive side of each load separately. |
| J3 / J4 | A1–A4 / A5–A8 level-shifted data on odd pins, signal grounds on even pins. Power pixels separately and share ground. Keep load current out of signal returns. |
| J5 | 3.3 V UART. Connect GND, TX to adapter RX and RX to adapter TX. Leave pin 4 disconnected when powering from J1. SW1 selects boot mode and SW2 resets the ESP32. |

Fit a compatible external 2.4 GHz antenna before radio tests. The [ESP32-WROOM-32UE-N16](https://documentation.espressif.com/esp32-wroom-32e_esp32-wroom-32ue_datasheet_en.pdf) has 16 MB of flash and a U.FL-compatible connector. The antenna is external to the PCBA BOM. The [firmware configuration](../../LumigridLedNode/platformio.ini) uses 8 MB. Verify flash detection, partitions and OTA on the assembled module before deployment. The [pin definitions](../../LumigridLedNode/components/board/include/lg_board_pins.hpp) use GPIO 16, 4, 17, 18, 19, 23, 26, 27 in A1–A8 order, SDA 21, SCL 22, active-low OE 25 and PCA9685 address 0x55.

The [two-sided silkscreen proof](assembly/silkscreen-proof.png) shows each face as viewed directly. Both silk layers use white ink on black mask. The 18.35 mm reversed circle and the Barlow lettering come from the Reclame Fabriek brand kit in Picsart. The logo keeps its original inclination. The red print mark appears on the assembly drawings. The KiCad artwork uses grouped vector outlines and requires no font installation.

See the [connector pinout](assembly/connector-pinout.csv) for all 30 logical contacts. The back numbers identify connector pins. The P and A labels identify channels. For example, J6 pin 1 is P5 and J4 pin 1 is A5. Each paired terminal land represents a single contact. UART TX and RX are named from the controller side. The two waveform graphics identify the output families and do not specify timing. The white S/N field is blank for unit identification.

## Deliverables

- **[Fabrication archive](LumiGrid-RevA-fabrication.zip)** contains the four copper layers, two masks, front and back legends, board profile, plated Excellon file and build notes. The loose KiCad exports in `fabrication/` also contain the empty NPTH file and original job metadata.
- **[Assembly A.1 archive](LumiGrid-RevA1-assembly.zip)** contains the [build instructions](assembly/README.txt), [BOM](assembly/bom.csv), [top SMT positions](assembly/top-position.csv), [through-hole list](assembly/through-hole.csv), [placement map](assembly/top-map.svg), front paste Gerber, pinout and silkscreen proof. The assembly uses 38 manufacturer part numbers across 105 top SMT and six through-hole placements. The position file uses millimeters from the upper left of the board, positive X right and negative Y down. Confirm machine rotations, connector orientation, polarized parts, paste apertures and panel fiducials with the assembler.
- **[Electrical test netlist](verification/main.d356)** is the KiCad IPC-D-356A export. The SHA-256 manifest in `verification/` identifies the routed source, reports and manufacturing packages.

## JLCPCB assembly uploads

Upload the [JLCPCB BOM](assembly/LumiGrid-RevA1-JLCPCB-BOM.xlsx) and [CPL.csv](assembly/CPL.csv) separately with the Rev A fabrication archive. Download the raw CSV and upload it directly so that Excel regional settings cannot change its decimal points or commas. The coordinates are numeric millimeters. The [Excel CPL](assembly/LumiGrid-RevA1-JLCPCB-CPL.xlsx) contains the same placements in the sample workbook format. Use only one CPL.

The [BOM](https://jlcpcb.com/help/article/bill-of-materials-for-pcb-assembly) and [placement list](https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly) cover the same 111 designators, including 105 surface-mount parts and six through-hole connectors on top. The nearest centers are 1.70 mm apart (R81 and R82).

The BOM contains 34 verified catalog codes across 38 lines. Check availability and the manufacturer's part number for each selection. U5 uses the [PCA9685PW,118 reel option](https://jlcpcb.com/partdetail/NXPSemicon-PCA9685PW118/C2678753). Confirm [R83](https://www.lcsc.com/product-detail/C705776.html) and [R84](https://www.lcsc.com/product-detail/C95204.html) separately from the standard 1% resistors. Four optional code fields remain blank pending exact sourcing.

| Designators | Required manufacturer and part | Per board |
| --- | --- | ---: |
| D1 | STMicroelectronics SMBJ28CA | 1 |
| J3, J4 | Phoenix Contact 1862107 | 2 |
| L1 | Würth Elektronik 74437324082, 8.2 µH | 1 |
| L2 | Würth Elektronik 74404024022, 2.2 µH | 1 |

Use the Gerber origin at the upper left. Negative Y is intentional. The CPL uses component centers in mm, including the centers of the six connector body outlines in place of their pin 1 origins. Angles are KiCad rotations expressed counterclockwise from 0 to 359 degrees. Confirm the assembler's zero-angle convention in the placement preview against the [top map](assembly/top-map.svg), especially Q1–Q8, D2, the ICs, the module antenna connector and terminal openings. Resolve the five parts above and review through-hole assembly before approving the order.

## Verification

- KiCad 10.0.8 reported **zero unconnected items and zero violations** with all configured severities, all track errors and refilled zones. See [DRC](verification/kicad-drc.json) for the inherited ignored checks. No rule or exclusion was added. The original PWM_P6, PWM_P7, DATA_A6, DATA_A7 and DATA_A8 opens are closed.
- The [legend comparison](verification/legend-audit.json) records the branding step before the A.1 component change. The [routing comparison](verification/routing-delta.json) confirms unchanged placement, pad assignments, outline, zone boundaries and layer stack. Low-current signals were rerouted on F.Cu and In2.Cu. Three DRIVE_ENABLE vias moved 0.05 mm farther from the U11–U13 pads. The board now has 276 through vias, down from 279. Ground and power traces were preserved. Refilling the zones changed local copper around the new routes.
- All [420 unique terminal assignments](verification/netlist-parity.json) match the Embedr netlist. Repeated terminal and package pad numbers account for 462 named physical pad locations. This comparison covers connectivity only. Source ERC remains a separate check.
- The [independent CAM check](verification/cam-audit.json) combined the Gerber copper by layer and joined it at the plated drill centers. It found no split or merged nets across 106 named nets. All 332 [plated hole coordinates and diameters](verification/drill-report.txt) match the board. The paste, position and BOM references agree.
- The [board statistics](verification/board-stats.json) report 0.15 mm minimum trace width and 0.30 mm minimum drill. The smallest measured gap between separate electrical groups in the plots was about 0.162 mm. The tightest same-net inner-layer gaps are 0.05 mm. Review these separately with the fabricator.

## Release requirements

Obtain process-specific DFM acceptance for the [build specification](fabrication/build-notes.txt), including heavy outer copper, via tenting, drill registration and same-net gaps. The connected Embedr service returned an internal error and has no current manufacturing check for this local revision. The original online project and its order page do not contain this routed board.

Before series production, qualify the assembled prototype at the intended 5, 12 and 24 V nominal supply points. Verify startup and disable behavior, transients, data integrity and EMC, especially where inner signals pass below switched copper. Measure connector, copper and MOSFET temperatures in the enclosure under adjacent-channel loading and simultaneous phase-aligned pulses. Treat 10 A per PWM channel and 20 A aggregate common return as design targets until validated. No vendor upload, order or payment has been made.
