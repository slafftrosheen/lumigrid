LUMIGRID COMPACT / REV E / PCA-FREE FIRST ARTICLE

Use only the Rev E fabrication archive and the Rev E BOM and CPL.
The JLCPCB preview pair is JLCPCB-BOM.csv and CPL.csv. The LCSC
procurement files already contain batch quantities and do not belong
in the placement importer. Check actual assembly stock separately.

83 top placements per board. 77 SMT, five field blocks and J8 socket.
J5 is four unpopulated service holes. The antenna is an accessory.
CPL.csv uses body centers in mm with top-left origin, X right and Y up.
Negative Y is intentional. top-position.csv is SMT only. Never combine
both placement lists. Check every rotation against vendor part previews,
top-map.svg, pin one and package drawings before releasing a job.

Upper end J2 and J6 open toward the top, screw access from above.
Pin one of each upper block is on the RIGHT. Read P1 to P5 from left
to right. At the lower end J3, J4 and J1 open toward the bottom.
Pin one is on the LEFT. J1 left is VIN positive. J1 right is ground.
Verify that all entries face outwards. Check lead tolerances before
bulk assembly. J8 is a vertical dual-row female socket with its first
pad at upper left. Check for 180 degree shield reversal and offset.

Q1 through Q5 use onsemi case 488AA rotated 90 degrees on the PCB.
Sources 1 through 3 are along the lower edge, gate 4 is lower right,
drain 5 toward the PWM blocks. Check segmented paste, wetting and voids.
Check Q9 and D2 polarity. Inspect U1 and U10 to U12 thermal pads.
U8 is LMR51610XDBVR, 400 kHz. Fit L1 NR5040S220MT, 22 uH.
U9 is TPS61023DRLR, six SOT563 pads with no exposed center pad.
Pin order 1 FB, 2 EN, 3 VIN, 4 GND, 5 SW, 6 VOUT. L2 is 1 uH.
R81 = 69.8k, R82 = 22.1k, R83 = 75k, R84 = 10k. All four 0.1%,
25 ppm/K. Keep R84 separate from the ordinary 10k reel.

Protect the 2 mm guide strips from solder, tabs and component overhang.
Verify real end openings, screw access, lead trim, shield standoff and
coax clearance before committing the enclosure. Fit the external antenna
before enabling Wi-Fi. Do not program Rev D firmware. Read FIRMWARE.md
and POWER.md from the full prototype package before powered testing.

