# Current hardware

The four current products use five PCBs. The M1 controller requires both M1 and P40. These are engineering prototypes. Verify the [fabrication and assembly notes](ASSEMBLY.md) before any sample order.

| Product | Board | JLCPCB Gerbers and drills | Assembly BOM | Placement | Assembly pack |
|---|---|---|---|---|---|
| Compact | [Rev E](controller-rev-e/) | [Download PCB ZIP](https://raw.githubusercontent.com/slafftrosheen/lumigrid/main/hardware/controller-rev-e/LumiGrid-RevE-JLCPCB.zip) | [BOM](controller-rev-e/assembly/JLCPCB-BOM.csv) | [CPL](controller-rev-e/assembly/CPL.csv) | [ZIP](controller-rev-e/LumiGrid-RevE-assembly.zip) |
| R10 | [R10](remote-r10/) | [Download PCB ZIP](https://raw.githubusercontent.com/slafftrosheen/lumigrid/main/hardware/remote-r10/LumiGrid-R10-JLCPCB.zip) | [BOM](remote-r10/assembly/JLCPCB-BOM.csv) | [CPL](remote-r10/assembly/CPL.csv) | [ZIP](remote-r10/LumiGrid-R10-assembly.zip) |
| M1 logic | [M1](mini/M1/) | [Download PCB ZIP](https://raw.githubusercontent.com/slafftrosheen/lumigrid/main/hardware/mini/M1/LumiGrid-M1-JLCPCB.zip) | [BOM](mini/M1/assembly/JLCPCB-BOM.csv) | [CPL](mini/M1/assembly/CPL.csv) | [ZIP](mini/M1/LumiGrid-M1-assembly.zip) |
| M1 power | [P40](mini/P40/) | [Download PCB ZIP](https://raw.githubusercontent.com/slafftrosheen/lumigrid/main/hardware/mini/P40/LumiGrid-P40-JLCPCB.zip) | [BOM](mini/P40/assembly/JLCPCB-BOM.csv) | [CPL](mini/P40/assembly/CPL.csv) | [ZIP](mini/P40/LumiGrid-P40-assembly.zip) |
| R2 | [R2](mini/R2/) | [Download PCB ZIP](https://raw.githubusercontent.com/slafftrosheen/lumigrid/main/hardware/mini/R2/LumiGrid-R2-JLCPCB.zip) | [BOM](mini/R2/assembly/JLCPCB-BOM.csv) | [CPL](mini/R2/assembly/CPL.csv) | [ZIP](mini/R2/LumiGrid-R2-assembly.zip) |

The download links serve the current main branch. Select the unopened file ending in `-JLCPCB.zip` at the PCB upload step. Wait for the preview and verify **four copper layers** and the [board dimensions](ASSEMBLY.md). The assembly ZIP contains the BOM and placement CSVs for the later assembly step. M1 and P40 each need their own upload.

### Offline verification

Run `python hardware/verify_cam.py` from the repository root with `gerbonara==1.6.3` installed. It opens all five ZIPs locally and checks their layer sets, outline continuity, dimensions and drill counts. Supplier preview and production approval remain separate checks.

To regenerate just the four newer boards with KiCad 10.0.8 on PATH, run `python hardware/prepare_cam.py kicad-cli R10 R2 M1 P40`. Omitting the board names rebuilds all five. Rev E also checks drawing commands against its reviewed X2 set. Review footprint offsets after any layout change and refresh the relevant SHA256SUMS files after regeneration.

## Enclosures

- [Compact and R10](enclosures/README.md) with [print files](enclosures/stl/) and [case assembly models](enclosures/cad/).
- [M1 and R2](mini/cases/README.md) with [STEP, STL and Blender files](mini/cases/) and [print set](mini/cases/Mini-fit-kit.zip).

## Firmware

- [Compact Rev E](../LumigridLedNode/REV_E.md) uses five A and five P outputs.
- [M1](../LumigridLedNode/MINI_M1.md) uses A1 and P1. [R2](../R2Remote/README.md) is a separate offline-first bench build with optional unicast control.
- R10 has a [hardware interface](remote-r10/README.md#firmware-interface). There is no R10 firmware image in this release. The R2 image is incompatible.

The [Mini engineering review](mini/README.md) explains the 40 A target, independent protection and qualification requirements. No component or case file establishes a continuous-current rating.
