LUMIGRID COMPACT / REV C / FIRST ARTICLE

Use LumiGrid-RevC-fabrication.zip, LumiGrid-RevC-JLCPCB-BOM.xlsx and CPL.csv.
Upload the original CSV directly. Its numeric coordinates are millimeters
from the upper left, X right and Y up. Negative Y is intentional.
JLCPCB-BOM.csv and LumiGrid-RevC-JLCPCB-CPL.xlsx are alternate formats.
bom.csv is the engineering list. top-position.csv covers SMT only.

101 top placements, 97 SMT and 4 through-hole. Check all 37 part codes
and all rotations in the assembly preview. Confirm the paste apertures,
pin 1 and polarity against top-map.svg and the component drawings.
U22 is SC70-3, pin 1 GND, pin 2 reset, pin 3 supply. Q1-Q8 have sources
on pins 1-3, gate on 4, drain on 5-8 and underside. U10-U13 pad 9 is GND.
Verify the exposed pads on U1, U9 and the drivers and drain paste on Q1-Q8.
Fit R83 = 41.2 kOhm and R84 = 10.0 kOhm, both 0.1%, 25 ppm/K.
Keep R84 separate from the 1% 10 kOhm reel.
Confirm panel rails, fiducials, stencil and through-hole process.
Inspect lead fit and trim through-hole tails for the enclosure.

Wire entries face out. J1 bottom, J2 and J6 right, J3 left.
Leave J5 as four bare plated service holes. J4 has been removed.
J3 pins 1-8 are DATA A1-A8. No J3 pin is ground. Never reuse the Rev B
alternating data/ground harness. J1 pin 2 and pixel returns share PSU 0 V.
U1 is ESP32-WROOM-32UE-N8 (8 MB, external antenna). U20/U21 are
TECH PUBLIC C2987062, pin 2 GND, pin 5 NC. Check pin 1 orientation.
Confirm all connector centers, pin 1
and opening directions against the drill pattern before approving assembly.
Keep 2 mm on all four sides clear of components, solder and extra fixtures.
Use insulated guides. Check that the case clears terminals, screws, antenna
cable and bottom lead tails during insertion.

Read POWER.md before powering. Fit an external 2.4 GHz antenna to U1.
Use current-limited DC with outputs disconnected for first power-up.
No batch release until the assembled sample passes electrical and thermal tests.

