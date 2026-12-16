# LumiGrid fit prototypes · 02

Import each binary STL in **mm at 100%**, with its existing orientation. Verify the size in the slicer. Each file contains one finished part. All case openings are already present.

| File | Copies | Contact with the print bed |
|---|---:|---|
| RevE-front.stl | 1 | Flat exterior down, 72 × 76.2 footprint |
| RevE-rear.stl | 1 | Outside floor down |
| RevE-rail.stl | 2 | Spine down, slot up |
| R10-front.stl | 1 | Flat exterior down, 84 × 144 footprint |
| R10-rear.stl | 1 | Outside floor down |
| R10-stem.stl | 10 | Wide end down |
| R10-bezel.stl | 2 | Flat ring |
| R10-knob-gauge.stl | 2 optional | Closed face down, round Ø6.08 bore up |

Start with PETG, 0.4 mm nozzle and 0.16 mm layers. Inspect the layer preview on your printer. Each part was checked individually against a 180 × 180 × 180 volume. Use a flat bed and add a brim if corners lift. Check the horizontal rail bores, curved edges and small bridges for local supports. Keep supports out of pilots and key guides where possible. Mesh screening does not resolve every pin, hole or fine detail.

Print one rail and one stem first. Check the 1.8 slot against an actual 1.6 PCB and the Ø6.92 stem in the front. Remove first-layer flare and burrs. Dry-fit with dummy components and an unpowered board. Rotate one rail 180° about the assembled vertical axis. Start with a battery dummy and check for pressure points. Confirm jack hardware against both provisional Ø6.5 openings and plug access with a real cable.

The knob gauges are for checking size and push travel only. Match production knobs to the actual encoder shaft. The graphic film, lens, screws, adhesives and electronics are separate. Verify pilots, screw engagement, full button return, antenna nut seating, ventilation and lead clearance before powered testing. These files have not been physically printed or load tested.
