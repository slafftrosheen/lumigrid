# LumiGrid Compact · Rev B

**Engineering sample for fit, electrical and thermal qualification.** Rev B keeps the 50 × 93 mm board, eight data outputs, eight low-side PWM outputs and nominal 5, 12 and 24 V inputs. The design targets 7.5 A per PWM channel and 15 A combined. No hardware current limiter enforces those values. Read [power and first-article tests](POWER.md) before applying power. The Rev B drill pattern, copper, components and placements must be used together. [Rev A.1](../controller/) remains separate.

![Rev B front and back legend from Gerbers](assembly/silkscreen-proof.png)

## Order files

| JLCPCB step | File | What to check |
| --- | --- | --- |
| PCB upload | [Rev B fabrication ZIP](LumiGrid-RevB-fabrication.zip) | 50 × 93 mm, FR-4, four layers, 1.6 mm, ENIG, 2 oz outside and 1 oz inside, black mask, white legend both sides |
| BOM | [Rev B BOM.xlsx](assembly/LumiGrid-RevB-JLCPCB-BOM.xlsx) | 38 unique part codes. Verify the matched MPN and current stock for each line. |
| Placement | [CPL.csv](assembly/CPL.csv) | 103 top placements. Use the raw file directly so local spreadsheet settings preserve commas and decimal points. |
| Assembly review | [Top map](assembly/top-map.svg) · [Instructions](assembly/README.txt) · [Assembly ZIP](LumiGrid-RevB-assembly.zip) | 97 SMT parts and six through-hole connectors. Review lead fit, wire entry, polarity, paste apertures, pin 1, panel rails and fiducials. |

The BOM and CPL were read back locally and checked for identical designators. JLCPCB's [BOM](https://jlcpcb.com/help/article/bill-of-materials-for-pcb-assembly) and [CPL](https://jlcpcb.com/help/article/pick-place-file-for-pcb-assembly) imports and machine rotations still need confirmation. The origin is at the upper left. X increases rightward and Y increases upward, so the CSV has negative Y in mm. Rotations use KiCad angles modulo 360. Through-hole coordinates use body centers. Check the actual openings and all IC orientations against the map, especially U1, U22, U10–U13 and Q1–Q8. Use one BOM and one CPL. [CSV BOM](assembly/JLCPCB-BOM.csv) and [Excel CPL](assembly/LumiGrid-RevB-JLCPCB-CPL.xlsx) are alternate formats. The [engineering BOM](assembly/bom.csv) and [SMT-only positions](assembly/top-position.csv) serve as references.

Follow the [fabrication notes](fabrication/build-notes.txt). Confirm the heavy copper stack, hole plating, tenting, close same-net via lands and routing tolerance with the fabricator. [Published capabilities](https://jlcpcb.com/capabilities/pcb-capabilities) distinguish multilayer 2 oz width and spacing from two-layer limits. The design uses 0.16 mm minimum tracks. The process review remains open.

## Cost and parts

The [line-by-line estimate](sourcing.csv) uses the [KiCad JLCPCB Tools](https://github.com/Bouni/kicad-jlcpcb-tools) catalog accessed 2026-12-15. It uses exact quantities for five boards with USD tier prices. Rev B totals **$22.35 per board**, or **$111.76 for five** before extra parts, setup, assembly, PCBs, antenna, freight and tax. Eight lines are Basic and 30 Extended in this snapshot. All 38 codes showed sufficient catalog quantity. A live JLCPCB quote may have different stock, pricing and attrition requirements.

The 32 lines with prices in both revisions fell from $49.73 to $20.79 per board, saving $28.94. That comparison excludes C1, C80/C81, D1, J3/J4, L1 and L2 on both sides because the original prices were unavailable. Those six Rev B lines add $1.56. The parts count fell from 111 to 103 by using the driver input pulldowns. The external gate pulldowns, bypass pairs, ESD devices, reverse protection, logic fuse and reset interlock remain.

| Designators | Rev B selection | Per board |
| --- | --- | ---: |
| Q1–Q8 | [HUAYI HYG025N06LS1C2, C2827231](https://jlcpcb.com/partdetail/HUAYI-HYG025N06LS1C2/C2827231) | $3.696 |
| U10–U13 | [MX27524ES, C5341118](https://www.lcsc.com/product-detail/C5341118.html) | $0.452 |
| U22 | [TPTLV803EA46DCKR, C52146025](https://www.lcsc.com/product-detail/C52146025.html) | $0.141 |
| J1, J2/J6, J3/J4 | [C8269](https://jlcpcb.com/partdetail/Ningbo_KangnexElec-WJ128V_5_02P/C8269), [C2757925](https://jlcpcb.com/partdetail/DIBO-DB125_3_5_4P_GNS/C2757925), [C5184954](https://www.lcsc.com/product-detail/C5184954.html) | $2.166 |
| C1, C80/C81, D1 | [C29277](https://www.lcsc.com/product-detail/C29277.html), [C153036](https://www.lcsc.com/product-detail/C153036.html), [C78417](https://www.lcsc.com/product-detail/C78417.html) | $0.245 |
| L1, L2 | [C843302](https://www.lcsc.com/product-detail/C843302.html), [C964122](https://www.lcsc.com/product-detail/C964122.html) | $0.099 |

## Installation

The [placement map](assembly/top-map.png) highlights the slide clearance. Four KiCad rule areas prohibit pads within 2 mm on either face. The [pad and body check](verification/edge-clearance.csv) combines pad bounds and F.Fab outlines, with a conservative depth allowance for J2/J3/J4/J6. Minimum nominal gaps are 2.27 mm left, 2.195 mm top, 2.325 mm right and 2.18 mm bottom. Board outline error, part tolerance, solder fillets and assembly offset consume this margin. Request precision profiling and try a populated sample in the actual guides. The strip contains masked copper, tented vias and ink. Use insulated rails with no abrasion. Allow for terminal height, bottom lead tails, wire bend, antenna cable and screwdriver access.

| Port | Wiring from the component side |
| --- | --- |
| J1, bottom | Pin 1 supply positive and pin 2 common return. Supply load positives separately. |
| J2 / J6, right | P1–P4 / P5–P8. Screw terminals for low-side switched returns only. |
| J3 / J4, left | A1–A4 / A5–A8 on odd pins with signal grounds on even pins. Use separate pixel power and return wiring. |
| J5, service | GND, TX, RX, 3V3. Use a 3.3 V UART, cross TX and RX, leave pin 4 open with J1 powered. SW1 selects boot and SW2 resets U1. |

See the [30-contact pin list](assembly/connector-pinout.csv). The Reclame Fabriek logo and Barlow lettering use the existing Picsart brand artwork. Fit a separate compatible external 2.4 GHz antenna before radio testing. The [ESP32-WROOM-32UE-N16](https://documentation.espressif.com/esp32-wroom-32e_esp32-wroom-32ue_datasheet_en.pdf) has 16 MB flash. Check the [8 MB firmware configuration](../../LumigridLedNode/platformio.ini), partitions and OTA. The [GPIO mapping](../../LumigridLedNode/components/board/include/lg_board_pins.hpp) remains unchanged.

## Source and verification

Open [main.kicad_pro](main.kicad_pro) and [main.kicad_pcb](main.kicad_pcb) in KiCad 10. The local project includes its footprint libraries. [default.net](default.net) was derived from the [A.1 netlist](../controller/default.net) with explicit changes for U22, R70 and the eight removed resistors. This is a connectivity reference with passive pin types. There is no editable KiCad schematic or schematic ERC. The [earlier Embedr project](https://studio.embedr.app/projects/tcbcc42dj978/qfs5jpdvjj2k) predates these local changes.

- [KiCad 10.0.8 DRC](verification/kicad-drc.json) reports no violations or opens under the project rules. [Netlist parity](verification/netlist-parity.json) matches all 401 logical terminals.
- [Gerber and drill audit](verification/cam-audit.json) checks 309 holes, 105 named nets and 97 paste placements. No plotted nets split or merged. One drill was rounded by 0.0005 mm in Excellon.
- [Power and PWM analysis](POWER.md) records assumptions, limits and tests. [SHA-256 manifest](verification/SHA256SUMS) covers the release files.

