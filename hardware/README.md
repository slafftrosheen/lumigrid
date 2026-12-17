# Current hardware

The four current products use five PCBs. The M1 controller requires both M1 and P40. These are engineering prototypes. Verify the [fabrication and assembly notes](ASSEMBLY.md) before any sample order.

| Product | Board | JLCPCB Gerbers and drills | Assembly BOM | Placement | Assembly pack |
|---|---|---|---|---|---|
| Compact | [Rev E](controller-rev-e/) | [PCB](controller-rev-e/LumiGrid-RevE-JLCPCB.zip) | [BOM](controller-rev-e/assembly/JLCPCB-BOM.csv) | [CPL](controller-rev-e/assembly/CPL.csv) | [ZIP](controller-rev-e/LumiGrid-RevE-assembly.zip) |
| R10 | [R10](remote-r10/) | [PCB](remote-r10/LumiGrid-R10-JLCPCB.zip) | [BOM](remote-r10/assembly/JLCPCB-BOM.csv) | [CPL](remote-r10/assembly/CPL.csv) | [ZIP](remote-r10/LumiGrid-R10-assembly.zip) |
| M1 logic | [M1](mini/M1/) | [PCB](mini/M1/LumiGrid-M1-JLCPCB.zip) | [BOM](mini/M1/assembly/JLCPCB-BOM.csv) | [CPL](mini/M1/assembly/CPL.csv) | [ZIP](mini/M1/LumiGrid-M1-assembly.zip) |
| M1 power | [P40](mini/P40/) | [PCB](mini/P40/LumiGrid-P40-JLCPCB.zip) | [BOM](mini/P40/assembly/JLCPCB-BOM.csv) | [CPL](mini/P40/assembly/CPL.csv) | [ZIP](mini/P40/LumiGrid-P40-assembly.zip) |
| R2 | [R2](mini/R2/) | [PCB](mini/R2/LumiGrid-R2-JLCPCB.zip) | [BOM](mini/R2/assembly/JLCPCB-BOM.csv) | [CPL](mini/R2/assembly/CPL.csv) | [ZIP](mini/R2/LumiGrid-R2-assembly.zip) |

The PCB ZIP contains artwork and drills only. Upload this first. Match the extracted BOM and CPL separately. Run prepare_cam.py with KiCad 10.0.8 kicad-cli on PATH to recheck the boards and regenerate supplier files. The Rev E export additionally checks the drawing commands against the reviewed X2 set. Review the footprint offsets again after layout changes.

## Enclosures

- [Compact and R10](enclosures/README.md) with [print files](enclosures/stl/) and [case assembly models](enclosures/cad/).
- [M1 and R2](mini/cases/README.md) with [STEP, STL and Blender files](mini/cases/) and [print set](mini/cases/Mini-fit-kit.zip).

## Firmware

- [Compact Rev E](../LumigridLedNode/REV_E.md) uses five A and five P outputs.
- [M1](../LumigridLedNode/MINI_M1.md) uses A1 and P1. [R2](../R2Remote/README.md) is a separate offline-first bench build with optional unicast control.
- R10 has a [hardware interface](remote-r10/README.md#firmware-interface). There is no R10 firmware image in this release. The R2 image is incompatible.

The [Mini engineering review](mini/README.md) explains the 40 A target, independent protection and qualification requirements. No component or case file establishes a continuous-current rating.
