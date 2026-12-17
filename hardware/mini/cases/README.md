# M1 and R2 enclosure fit studies

[Blender scene](LumiGrid-Mini.blend) with packed artwork and approximate board envelopes. Frame 1 is assembled. Frame 70 separates the covers and power board for inspection. Use the individual STEP files for geometry and the matching STL files in mm for unpowered prototypes. The STLs have been oriented with the exterior face on the bed. Check bridging and add supports around openings and plunger flanges as needed. Print one of each housing part and two R2 stems.

| Product | Parts | Body dimensions |
|---|---|---|
| R2 | R2-front, R2-rear, two R2-stem | 68 × 98 × 25.6 mm |
| M1 | M1-base, M1-cover | 70 × 65 × 41 mm |

Dimensions exclude controls, wire boots and antenna fittings. These are print studies. They have no tooling release, validated seal, flammability rating or live load approval. Model geometry uses the PCB top center as origin and positive Y toward the upper short edge. The 6.5 mm RF openings are provisional. Measure threaded length, washer and wrench clearance against the actual jack.

## R2

1. Fit the board to the four rear bosses using trial M2.5 fasteners. The right lower mount is offset for the battery header. Check screw length, USB plug clearance and the cell tray. The Blender cell is a 35 × 48 × 6 mm space claim. Confirm protection, swelling clearance and the lead exit before choosing the pack.
2. Fit an insulated display carrier and clear lens. Confirm active center (0,22) and flex routing over the radio. Fit two floating stems on the inside at X ±21, Y −15 with the flanges below the front. Retain them under the overlay. Verify release without switch preload.
3. Fit the external RF connector at the upper split and use removable perimeter tape or a fixture for the seam during evaluation. Check the 22 mm knob on the dial axis at (0,−15) and full push travel. Final fasteners, retention, lens, overlay tooling, carrier and tray require samples.

## M1

1. Trial fit M1 on the lower rails with its data and logic connector toward the lower opening. Attach the keyed solder harness and route it around the board edge. The logic block must be wired before the upper board is installed. Install the RF pigtail in the upper end of the base.
2. Place the P40 board top at Z 20 mm. Load negative exits at the upper end, supply negative at the lower end. Verify J7 clearance below the lower cable and M5 head clearance above the logic board. Trial the four corner screws from the base into the cover. Measure engagement and post clearance. The case is wider than the PCB to allow access and corner bosses.
3. The supports locate the boards for an unpowered mock-up. Supply independent board retention, load-bearing insulated terminal supports, anti-rotation restraints, cable guards, cooling and fault protection before powered evaluation. The rendered boots, conductive hardware, board envelopes, wire paths and vent openings are illustrative. No live current rating follows from the case geometry.

Rebuild CAD with build123d 0.13 and cases.py. Render with Blender Python 4.5, Pillow and resvg-py using render.py. The board approximations use parts.csv. The front artwork represents a UI proposal. Verify the PCB and datasheets for exact component heights and outlines.
