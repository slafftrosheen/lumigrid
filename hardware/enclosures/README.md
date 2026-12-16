# LumiGrid enclosures · mechanical review 02

![Compact and R10](website/LumiGrid.webp)

[Open the packed Blender scene](LumiGrid.blend) · [Website image pack](LumiGrid-web.zip) · [Controller assembly](cad/E-interfaces.step) · [Handset assembly](cad/R-interfaces.step)

[Prototype STL kit](LumiGrid-prototypes.zip) · [Print quantities and orientation](stl/PRINT.md) · [Tooling review kit](LumiGrid-tooling.zip)

**Prototype review only. Hold tool cutting.** Both products use the photographed style of bulkhead cable. The round mounting hole is provisional. Match a sample before ordering fixtures. Neither PCB was changed.

## Visual assets

Blender 4.5 LTS, Cycles, metric, one scene unit per mm. Frame 1 shows the pair. Frame 70 switches cameras and separates the parts for inspection. Use the Outliner to isolate either product or a layer, and move each product with its assembly root. Use F12 for the final material appearance. The exploded view illustrates order, without simulating flexible cable motion or screw removal.

[Hero](website/LumiGrid.png) · [Controller](website/Compact.png) · [Handset](website/R10.png) · [Fronts](website/Face.png) · [Antenna detail](website/Antenna.png) · [Inside](website/Boards.png) · [Exploded](website/Exploded.png)

Use WebP for the site, PNG for the master images. Compact, R10, Face and Exploded have alpha backgrounds. [Dimensions and suggested alternative text](website/images.json). The renders are product concepts. The graphic interface, bought-in components, connector termination, battery, flex folds, feet and cable dress are representative. The board textures and package locations come from the KiCad projects. Use the STEP parts for dimensions. The Blender components use simplified geometry, including the knob interiors, mating threads, board drills and plated contacts.

## Nominal geometry

All dimensions in mm. The origin is at the PCB bounding-box center on front copper, with +Y toward the top of the printed legends and +Z toward the user. Front and rear refer to the graphic side and the battery or solder side. Body sizes exclude feet, graphic, controls and connector hardware.

| Item | Compact Rev E | R10 Rev A |
|---|---|---|
| ABS body | 72 × 76.2 × 24.6, R5 | 84 × 144 × 26, R8.4 |
| PCB | 50 × 71 × 1.6 | 78 × 138 × 1.6 with RF notch |
| Rear, split, front Z | −7.2, 0.1, 17.4 | −14.4, 1.65, 11.6 |
| Wall, faces | 2, 2 | 1.9, 2 |
| Main wall draft | 2.2° toward the seam | 2.2° toward the seam |
| Jack | X17 Y12 on upper face along +Z | X0 Z1.65 in north wall along +Y |
| Fasteners | 4 at X ±29.2 and Y ±22 | 6 at X ±34 and Y 64, −10, −64 |

### Antenna hardware for both units

Use one 2.4 GHz compatible, module-matched micro-coax pigtail and a matching external antenna per unit. It replaces the adhesive antenna in the original build plan. No external whip is included in the visualisations. Confirm RF plug variant, pin gender, impedance, cable length, loss, approved antenna gain and product compliance with the module vendor.

The photo has no scale. Both designs assume a Ø6.28 barrel in a provisional Ø6.5 opening, a Ø9.56 hardware envelope and about 8.4 exposed length including the nut. The controller hole has a small core taper. The remote bore is drilled after moulding. Measure the actual thread, shoulder, washer, flats, nut driver and anti-rotation needs before approving metal. Verify clamp load, cable bend and heat-shrink space in the RF recess. Remove the nut before separating the shells.

### Compact assembly

[Front](cad/RevE-front.step) · [Rear](cad/RevE-rear.step) · [Rail](cad/RevE-rail.step) · [Fit model](cad/E-fit.step)

1. Slide two identical insulating rails onto the reserved long edges of the 1.6 PCB. Rotate the opposite rail 180° around Z. The 52 × 8.4 × 6.75 rails have 1.8 slots and bear on 1.2 of each board edge. Machine the channels from insulating stock for production. The case is 3 mm wider than the first study to clear the post roots.
2. Drop the assembly into the rear and line up the clearance holes. Confirm retention, board thickness variation, lateral movement, terminal lead lengths and the nominal 0.9 floor margin for a 4.3 lead.
3. Fit the bulkhead through the lid, connect the radio, dress the cable away from J8 and close. Trial four Ø2.5 × 16 plastic thread-forming screws from the back.
4. PWM is at the top. Pixel data and DC input are at the bottom. J3 and J4 share one cable entry. The lid provides screwdriver slots for every field pin. Programming, reset and the expansion connector need the lid off. No add-on shield is included in the clearance check.

[Path test](review/controller-paths.txt) covers 12 straight cylindrical driver paths of Ø2.96 or Ø3.9 for power and 12 wire paths of Ø3.7 or Ø4.8 for power. It checks each path against the shells separately. Larger ferrules, adjacent conductors and tool handles need a physical fit test. Confirm stripping and torque. Verify full-load heat rise, vent placement, finger and debris access, and the suitability of the final resin and flame rating. No ingress protection or enclosed current rating has been established.

### R10 assembly

[Front](cad/R10-front.step) · [Rear](cad/R10-rear.step) · [Key stem](cad/R10-stem.step) · [Fit model](cad/R-fit.step) · [Original artwork](../remote-concept/R10-panel.svg)

1. Fit a protected pack with compatible NTC and insulated retention to the base. Reserved volume is 56 × 44 × 9 at X0 Y−32. The 9 mm allowance must include maximum swollen thickness. Nominal spacing to PCB underside is 0.8, to the base floor 1.0. Select a smaller cell if adhesive, harness, insulation, solder tails or swelling need more room. Check the actual J3 mated plug, lead exit and battery safety with the pack supplier. No screw or sharp lead may load the pouch.
2. Connect J3, seat the board on all six supports, mate the antenna cable, and place the bulkhead at the split. The USB-C socket has a split 15.4 × 8 nominal access opening. Try a real cable overmould and verify seating. Verify no antenna torque transfers into the radio connector.
3. Bond the LCD behind the front with two side tape strips and an insulated backer. Insert the flex into J1 and verify the bend. The active area is centered at Y36. The panel opening follows the artwork at Y35.6. Verify edge pixels, viewing angle and registration through a physical lens. The proposed 80 × 140 graphic uses an optically clear display region or separate bonded lens.
4. Ten stepped plungers sit behind the embossed film at X −30, −15, 0, 15, 30 and Y −31, −48. Use sample turned stems for fit. Nominal rest gap is 0.15 over each switch. Test release, guides, film bond, key travel and life before finalizing stem length. The stem model assumes bonding to the moving film and needs a retention test.
5. Start with six Ø2.5 × 20 thread-forming screws and removable protective feet. Check actual PCB holes, pilots and boss stacks before tightening. Trial-fit 22 mm knobs at X ±20 Y2. A 1.5 mm push leaves only 0.23 nominal bezel clearance. Verify the shaft flat, axial stack, full travel, wobble and knob retention. The round bore in the STEP envelope is illustrative.

## Moulding and secondary operations

The four [ABS blanks](cad/mould/) define the parts at ejection. The finished parts directly in [cad](cad/) include subsequent machining. Use the finished versions for assembly and printing. Moulding the finished side holes directly would require a new tooling review. Quote fixture setup, machining and deburring separately.

The original 202 warnings were addressed with tapered through cores, cored posts with root radii, drafted windows, vents and a planar seam. The side openings moved to a second operation. No rules were disabled. The cad 0.11.30 general ABS screen was run on individual blanks with one cavity.

| Blank | Pull | Minimum wall draft | Zero draft area | Undercut candidate area | Warnings |
|---|---|---:|---:|---:|---:|
| [Compact front](review/RevE-front.txt) | −Z | 2° | 0 | 0 | 0 |
| [Compact rear](review/RevE-rear.txt) | +Z | 2° | 0 | 0 | 0 |
| [R10 front](review/R10-front.txt) | −Z | 2° | 0 | 0 | 0 |
| [R10 rear](review/R10-rear.txt) | +Z | 2.1° | 0 | 0 | 0 |

Machine in a supported nest, with electronics removed. Use the PCB datum above and verify against the finished STEP files.

| Feature | Finished geometry in mm |
|---|---|
| Compact north, Y +38.1 | Mill front only from seam Z0.1 to Z6.55 at X−13 width 12.8 and X4.75 width 9.3. Top corner R1.5. |
| Compact south, Y −38.1 | Mill front only from seam to Z6.55 at X−11.7 width 22.4 and to Z9.3 at X16.95 width 12.3. Top corner R1.5. |
| R10 south, Y −72 | Clamp both halves together. Mill USB opening centered on X0 Z1.65, 15.4 × 8, R2. |
| R10 north, Y +72 | Drill Ø6.5 centered on X0 Z1.65 across split. Spotface Ø10.8 outside to Y71.75 and reverse spotface inside to Y70.15 for 1.6 remaining seat. Confirm available cutter access. |

The Compact RF opening at X17 Y12 and top tool paths are formed in the mould. Confirm nominal positions, fit and tolerances on both products before approving fixtures. Keep matched R10 halves together during pilot assembly.

Post walls are about 1.18 with parallel 2.1° tapers. Front pilots start near Ø1.93 at the screw entry and open toward the visible face. Cover the four Compact holes with Ø5.1 black adhesive dots and the six R10 holes under the graphic. Start trials with low-profile wide heads around Ø5.9. Sample drive and strip torque, depth, head bearing, cracking and retention with the screw supplier. The screw sizes are provisional. See the [EJOT supplier guide](https://www.ejot.com/medias/sys_master/Industry_Flyer/Industry_Flyer/h11/hc7/9331662782494/EJOT-DELTA-PT-Flyer-08.23-en.pdf).

Use smooth tool surfaces for the current draft. The satin grain in renders is visual. Have the toolmaker review texture allowance, steel around ports, sink, wall transitions, seam registration, flow, warp, gate and weld lines, venting, ejection and shrink for the chosen resin. Dimensions are nominal with no mould shrink compensation. Require physical fit, thermal and first-article checks before series release.

[Controller intersections](review/E-fit.json) · [Remote intersections](review/R-fit.json) · [Interface audit](review/interfaces.txt) · [Blender audit](review/blender.json)

The STEP interface check tests solid intersections at nominal rest using bounding boxes followed by B-rep intersections. It covers the shells, board substrate and selected mechanical envelopes, including RF hardware. The separate JSON studies use extra conservative allowance volumes. The R10 study also checks the old antenna space as a keep-clear volume. Purchased components are approximations. The checks exclude full wiring, assembly sweeps, fastener threads, tolerances, material strength, RF, thermal, impact, flame and environmental tests.

## Rebuild

[Source scripts](src/) use the adjacent KiCad projects and R10 artwork. Work from this directory. Keep the source scripts, product STEP files and Blender file together. Rebuilding replaces generated files.

1. Run src/placements.py with KiCad 10 Python. Export each PCB F.Silkscreen with kicad-cli pcb export svg using --mode-single --page-size-mode 2 --layers F.Silkscreen --exclude-drawing-sheet and outputs work/E.svg and work/R.svg respectively.
2. Use build123d 0.13.0 with bd_materials from the cad environment. Run src/shells.py then src/interfaces.py. Review placements and update the mechanical constants when PCB or connector dimensions change. Recheck each blank in cad/mould with cad step dfm, --process molding, --material abs and --pull=-z or --pull=z as above.
3. With Python 3.11, bpy 4.5.3, numpy 1.26, Pillow 13, resvg-py 0.5 and Windows Segoe UI installed, run src/ink.py and then src/studio.py LumiGrid Boards R10 Compact Antenna Face Exploded. A tilde before a shot name makes a small preview in work. The shell mesh comes from the same solids as the STEP exports.
4. Run src/stage.py once on the new master to set the inspection view, then src/verify.py and src/web.py. Verify the images visually.
5. Run src/prototype.py in the CAD environment. Run src/verify_stl.py with trimesh, numpy and manifold3d. Refresh the reports with cad stl dfm using the settings in [PRINT.md](stl/PRINT.md), and save the fit and interface logs. Run src/package.py last. [File hashes](SHA256SUMS) cover the exported assets and reports.
