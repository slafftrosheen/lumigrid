# LumiGrid prototype fabrication and assembly

Upload one LumiGrid-…-JLCPCB.zip per PCB. Wait for the four-layer board preview and check the dimensions below before uploading the extracted JLCPCB-BOM.csv and CPL.csv separately. Each PCB archive contains four copper layers, two masks, one closed outline and Excellon drills. P40 has only a top legend. All other boards have both legends. Only the two remotes have a separate NPTH drill file. Confirm hole types, layer order, dimensions, copper and finish with the fabricator. Do not mix the two controller families or combine their placement lists.

| PCB | Outline | Proposed copper in µm from front | Placements | Assembly |
|---|---|---|---:|---|
| Compact Rev E | 50 × 71 | 70/35/35/70 | 83 | Top only. Leave J5 empty. Follow assembly/README.txt. |
| R10 | 78 × 138 | 35/35/35/35 | 78 | Two top encoders. J3 on back. |
| R2 | 62 × 92 | 35/35/35/35 | 51 | One top encoder. J3 on back. |
| M1 | 46 × 55 | 70/35/35/70 | 43 | J1 opens outward. Leave J5 empty. J7 is a harness. |
| P40 | 50 × 48 | 70/70/70/70 | 18 | J1 and J2 are terminal lands. J7 is a harness. D3 candidate C53260910 needs approval. |

Target 1.6 mm FR-4, ENIG, black solder mask and white legend. Request an explicit fabrication review of P40 heavy internal copper, minimum spacings, finished thickness, drill plating, pad and via geometry. Do not accept changes silently. All files are for engineering review. No supplier import, assembly orientation or production qualification is implied.

## Placement review

KiCad 10, millimetres, X right and Y up from the top left. Negative Y is intentional. Rotation is the board footprint angle. Confirm supplier-specific zero, polarity, pin one, IC exposed pads, paste, aperture reduction, vias and connector bodies in the assembly preview. The remote encoders use shaft axes and J3 uses the housing center instead of pin 1. Check bottom orientation viewed through the top. Confirm through-hole service or hand fit the encoders, battery headers, terminal blocks and shield socket. Solder USB retention tabs. The LCD, battery, RF assembly, dial caps, lens, overlays, wiring and cases are separate mechanical operations. Keep test pads bare.

## Integration

Inspect unpowered assemblies for shorts and correct polarity. For R2 and R10, verify BAT+, NTC and GND on J3 with the actual protected pack disconnected. Verify charge current, thermistor response, display orientation and insulation before enclosure fitting. Use an external compatible antenna before enabling the radio.

Use M1 with P40 only. Solder J7 straight through 1 to 1, 2 to 2, 3 to 3, 4 to 4. Check continuity for regulated 5 V, enable, PWM and GND in that order. Keep load current entirely out of M1. Mechanically support the crimp terminals, insulate them and fit independent protection before bench evaluation. M1 J1.1 is data and M1 J1.2 is logic VIN+. P40 J1 is load negative and P40 J2 is supply negative. Follow the Mini engineering review and release gates. The 40 A target has no validated continuous rating.
