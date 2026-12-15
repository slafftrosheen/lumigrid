LUMIGRID COMPACT  /  PCB REV A  /  ASSEMBLY A.1
Prototype qualification only. Pair with LumiGrid-RevA-fabrication.zip.

Use the supplied bom.csv for all 111 placements. Fit the precision boost
divider even though the unchanged PCB legend reads Rev A.

R83   41.2 kOhm   Yageo RT0603BRD0741K2L   0603   0.1%   25 ppm/K
R84   10.0 kOhm   Yageo RT0603BRD0710KL    0603   0.1%   25 ppm/K

Keep R84 separate from the ordinary 10 kOhm reel. Verify both values
before placement. Do not populate the earlier 402 kOhm / 100 kOhm pair.
Do not substitute regulator versions or magnetics without a new review.

105 SMT placements on top. Check machine angles and pin 1 against
top-map.svg. Positions in mm from upper left, X right and Y up.
Confirm exposed pads, paste openings and panel fiducials before stencil
release. Fit six through-hole connectors per through-hole.csv. Confirm
field-wire access and pin numbering against connector-pinout.csv.

Inspect for shorts before powering. Fit a separate compatible external
antenna to U1 for RF tests. Verify the 3.327 V and 5.12 V nominal rails
with outputs disabled before connecting loads. Follow POWER.md in the
repository for first-article acceptance and keep the serial field legible.
