# Panel setup from the dashboard

LumiGrid Matrix 0.4 supports one panel, two panels, the recorded 7 × 2 wall,
and custom layouts through **Panel setup**. The dashboard obtains the available
choices and limits from the installed server, so the controls match the pinned
driver build. No JSON file editing is required for normal panel setup.

The physical output backend is **HUB75 RGB on Raspberry Pi 4**. A single
HUB75 panel uses the same application as a large wall. Addressable LED strips,
HUB12 monochrome panels, Pi 5 and Ethernet receiving cards need different
output adapters; selecting a different multiplex or mapper does not add those
protocols.

## Prepare the controller once

Follow [HARDWARE.md](HARDWARE.md) for power, adapter wiring and the Pi's boot
settings. The application does not automatically disable audio, change serial
overlays or identify a panel's scan wiring.

For a new supported Pi installation:

```bash
cd lumigrid/lumigrid-pi-display
sudo bash install.sh --simulate
```

For an existing installation, update the checkout and managed service:

```bash
git pull --ff-only
cd lumigrid-pi-display
sudo bash install.sh --with-hub75
```

Run the update commands from the repository root. The installer preserves the
saved backend and hotspot credentials. Use `--keep-network` to preserve the
current hotspot enablement state.
On Pi 4 Model B / Trixie ARM64, a normal install prepares native HUB75 support
even when the active backend is simulator. `--without-hub75` skips that build;
the UI then explains why HUB75 apply is unavailable. Standalone host
development can validate and preview panel settings but has no managed restart
helper.

Join the controller's Wi-Fi network and open the address from its connection
card, normally `http://192.168.50.1:8080`. The dashboard key is separate from the
Wi-Fi password. See [NETWORK.md](NETWORK.md) for connection setup.

## Set up one or two panels

1. Open **Panel setup** and choose an arrangement preset. Presets change the
   layout draft; they do not select physical output or confirm wiring for you.
2. Set the **physical size of one panel**. A 64 × 32 panel remains 64 columns
   and 32 rows when two panels are connected.
3. Choose the actual adapter mapping and the number of panels wired in series
   on each output. Parallel outputs are separate cables from the adapter.
4. Match the panel's scan mapping, row-address method and initialization IC.
   A scan ratio such as 1/32 is not the numeric multiplexing option; the option
   describes the panel's internal routing.
5. Check the draft dimensions and labelled layout. **Preview setup** renders a
   PNG without changing GPIO or saving the configuration.
6. Select **HUB75** when ready, confirm the hardware settings, and press
   **Save & apply**. The page reconnects after the display service restarts.
7. In **Panel test**, choose the whole display or one panel, then run the
   orientation test or automatic eight-pattern sequence. A process starting successfully
   cannot establish that the physical picture has the correct colours or scan
   order. Tests expire automatically and cap brightness at 20%.

For 64 × 64 panels, these recipes produce:

| Arrangement | Panels per chain | Parallel outputs | Mapper | Canvas |
| --- | ---: | ---: | --- | --- |
| One panel | 1 | 1 | Empty/direct | 64 × 64 |
| Two beside each other | 2 | 1 | Empty/direct | 128 × 64 |
| Two stacked, two adapter outputs | 1 | 2 | Empty/direct | 64 × 128 |
| Two stacked, one serial chain | 2 | 1 | `V-mapper` | 64 × 128 |
| Recorded wall, two straight chains | 7 | 2 | Empty/direct | 448 × 128 |
| Recorded wall, one folded chain | 14 | 1 | `U-mapper` | 448 × 128 |

The vertical arrangements have different cable routes despite identical canvas
dimensions. An Adafruit HAT exposes one supported chain; use the single-chain
recipe when appropriate. The U-shaped arrangement requires the returning row's
documented orientation. It is not a substitute for arbitrary serpentine wiring.

Layout labels use **chain:panel**, beginning at `1:1`. Panel 1 is nearest the
Pi/adapter in its serial chain. In the driver's initial direct canvas that
panel is on the right. The green corner marks the source panel's top-left after
mapping. It can move to another corner after a rotation or reflection.

## Place panels visually

Open **Panel setup → Place your panels → Edit draft layout**. The editor opens
an exact direct layout or a single `Remap` transform. Its canvas and panel list
use the same physical chain/panel identities as the draft preview.

1. Set the canvas width and height in pixels. These are the dimensions of the
   complete image; the physical panel resolution remains in the setup controls.
2. Select a panel in the canvas or the **chain:panel** list. Drag with a mouse
   or touch, or enter exact **X position** and **Y position** values.
3. Choose movement steps of one panel, eight pixels or one pixel. Arrow keys
   move the selected panel by that step; **Shift + arrow** moves ten steps.
4. Rotate with **R**, **Rotate 90° clockwise**, or the rotation selector.
   Rectangular panels swap their displayed width and height after a quarter turn.
   The green corner follows the physical panel's original top-left corner.
5. Clear **Include this panel in the canvas** to discard its image while keeping
   its physical position in the chain. Its list entry remains available so it
   can be included again. At least one panel must remain visible.
6. Resolve any overlap or out-of-bounds message, then press **Use this layout**.
   The server validates the generated Remap before it enters the setup draft.
7. Review the draft preview, confirm the actual hardware, and use **Save & apply**
   when ready to change the running driver.

Editor changes stay separate from both the setup draft and the running output.
**Save changes** does not include placements that have not been copied with
**Use this layout**. **Reset editor** returns to the arrangement last loaded or
copied into the draft. If another setup control changes the panel draft, the
editor retains its work and asks you to reload before continuing.

Using the visual editor creates one explicit Remap transform and clears hardware
confirmation. Multi-stage, mirrored and approximate/split-panel layouts remain
editable through the mapper controls below; the visual editor refuses to flatten
them into a different layout. It cannot discover physical cable routing or fix
incorrect scan wiring automatically.

## Save reusable panel profiles

Expand **Saved panel profiles** to keep up to **16** named setups on this
controller. A profile contains physical dimensions, chain counts, adapter
mapping, mapper pipeline, scan/colour options and driver timing. It does not
contain scenes, brightness, sensor settings or network credentials.

- Enter a name and optional notes, then select **Save draft as new profile**.
  This saves the current panel draft, including edits not yet applied to output.
- Select a profile and press **Load into draft** to reuse its settings. Loading
  preserves the current draft's Simulator/HUB75 selection and clears hardware
  confirmation. Review and apply it through the normal setup controls.
- **Update selected from draft** replaces that profile's setup, name and notes
  after confirmation. **Delete profile** removes only the saved profile.
- If another browser changes the profile collection, a stale write is rejected.
  **Refresh profiles** loads the new collection while retaining the panel draft
  and the entered name/notes.

Names are limited to 64 characters and must be unique without regard to case;
notes accept up to 240 characters. Profiles are stored separately in
`/var/lib/lumigrid-matrix/config.panel-profiles.json`, so include that file in a
controller backup. **Export settings** and **Import settings** continue to cover
the display configuration, not the named profile collection. Existing profile
files survive service updates. An invalid profile file produces a profile error
without changing saved display settings or stopping the renderer.

## Test and identify panels

**Panel test** operates on the **active** output arrangement. A pending setup
draft does not change its target list. Choose **Whole display** or an individual
chain/panel; for an individual target, pixels on all other panels stay black.
Discarded panels and mappings whose physical panel boundaries are approximate
are not available as individual targets.

| Pattern | What to inspect |
| --- | --- |
| Numbered orientation grid | Chain/panel identity, edges and the original top-left marker |
| Red, green, blue | Missing, swapped or incorrect colour channels |
| White | All three colour channels together |
| Checkerboard | Alternating 8 × 8 blocks and visible addressing artifacts |
| Moving rows | A horizontal white line advancing through logical image rows |
| Moving columns | A vertical white line advancing through logical image columns |
| Automatic sequence | Red → green → blue → white → orientation grid → checkerboard → rows → columns |

An individual pattern lasts **1–30 seconds**. The automatic sequence lasts
**8–30 seconds total**, with equal time for every stage; 16 seconds gives two
seconds per stage. The dashboard shows the stage and remaining time. **Stop
test** cancels it, and expiry returns to normal scene output. Existing playlist
pause state is retained. Display power, brightness and the night cap remain in
force; diagnostics additionally cap brightness at **20%**.

Row/column movement follows logical image coordinates. It is not a native
multiplex timing test or a measurement of electrical refresh. A correct preview
also cannot establish physical scan wiring, colour order or signal integrity;
inspect the connected panel while testing.

## Available driver controls

The catalog is derived from upstream revision
[`a8dd6854580b7e2b18d0f697cec94415dd8824cd`](https://github.com/hzeller/rpi-rgb-led-matrix/tree/a8dd6854580b7e2b18d0f697cec94415dd8824cd).
The relevant source files are linked by `GET /api/panels/options`.

### Panel geometry and wiring

| Control | Supported values / meaning |
| --- | --- |
| Backend | Simulator or HUB75 |
| Physical columns | 16–4096, subject to the total canvas budget |
| Physical rows | Even values 8–64, including 20 and 40 |
| Panels per chain | 1–255, subject to the canvas budget |
| Parallel outputs | 1–3, limited by the selected mapping |
| GPIO mapping | `regular`, `adafruit-hat`, `adafruit-hat-pwm`, `regular-pi1`, `classic`, `classic-pi1` |
| Scan mode | Progressive or interlaced |
| Row addressing | Direct binary; AB shift; direct ABCD row select; ABC shift; SM5266 ABC shift + DE; B707 ABC shift |
| Panel initialization | Standard, FM6126A or FM6127 |
| RGB sequence | RGB, RBG, GRB, GBR, BRG or BGR |
| Inverse colours | Native inverted colour output |

`regular` and `classic` support up to three chains. The HAT and Pi 1
compatibility mappings support one. Classic mappings have no E address line;
the validator rejects incompatible effective row counts with address methods
that need E. The validator also rejects the documented I²C pin conflicts when
the SHT2x sensor and the chosen mapping would claim the same pins.

The Compute Module wide-GPIO mapping is visible as unavailable because it is
not compiled into this Pi 4 build. Choosing a legacy wiring name does not
change the actual target board or create additional connector outputs.

### Multiplex mappings

All 25 entries in the pinned driver are available by name:

| Index | Mapping | Index | Mapping |
| ---: | --- | ---: | --- |
| 0 | Direct / normal | 13 | P10Outdoor1R1G1-2 |
| 1 | Stripe | 14 | P10Outdoor1R1G1-3 |
| 2 | Checkered | 15 | P10CoremanMapper |
| 3 | Spiral | 16 | P8Outdoor1R1G1 |
| 4 | ZStripe | 17 | FlippedStripe |
| 5 | ZnMirrorZStripe | 18 | P10Outdoor32x16HalfScan |
| 6 | coreman | 19 | P10Outdoor32x16QuarterScanMapper |
| 7 | Kaler2Scan | 20 | P3Outdoor64x64MultiplexMapper |
| 8 | ZStripeUneven | 21 | DoubleZ |
| 9 | P10-128x4-Z | 22 | P4Outdoor80x40Mapper |
| 10 | QiangLiQ8 | 23 | ZnMirrorZStripe40x20 |
| 11 | InversedZStripe | 24 | P10Outdoor1R1G1-2-40x20 |
| 12 | P10Outdoor1R1G1-1 | | |

Availability means the option exists in the build. It does not mean every
mapping fits every panel resolution. Effective rows must satisfy the native
mapper's divisibility requirements. In this exact revision, coreman requires
32 physical rows and P10-128x4-Z requires 16; those restrictions prevent unsafe
native mappings. Multiplex 19 has an unusual doubled logical height in this
revision; the preview reports that size and marks panel outlines approximate.

### Timing, colour and refresh

| Control | Range / behavior |
| --- | --- |
| GPIO slowdown | 0–60 |
| PWM colour depth | 1–11 bits |
| PWM base timing | 50–3000 ns |
| PWM dithering | 0, 1 or 2 lowest bits |
| Native refresh cap | 0 means unlimited; positive integer Hz |
| Reduce CPU use | Native sleep-based waiting when a refresh cap is set |
| Perceptual brightness correction | Native CIE1931 luminance correction |
| Software output-enable pulsing | Disable native hardware pulsing for compatibility/diagnosis |
| Log native refresh rate | Write measurements to the display service journal |
| Scene animation rate | 1–30 FPS; separate from the electrical panel refresh |

The native refresh cap is accepted up to the C++ signed-integer bound; choosing
an extremely high value does not make the hardware run faster. Increasing
slowdown or PWM time and increasing colour depth can reduce achievable
refresh. Measure the actual wall before choosing production timings.

Brightness and the night cap remain in the main display controls. They update
live and are not separate competing driver sliders. Zero brightness submits
a black frame because the native driver clamps its own brightness to at least
one percent.

The installation adds a minimal, hash-checked binding patch for
`disable_busy_waiting`: the existing C++ field is declared in Cython and exposed
as a Python property. No native timing algorithm is changed. The patch refuses
source drift and is idempotent on the expected patched source.

## Custom layouts and mapper pipelines

**All driver options → Custom mapper pipeline** supports all six built-in
mappers. Use **Add a transform** for a named starting point, or edit the
semicolon-separated pipeline. Stages are applied in order.

| Mapper | Parameters | Typical use |
| --- | --- | --- |
| `Rotate` | Multiple of 90, normalized to 0/90/180/270 | Rotate the complete logical canvas |
| `Mirror` | `H` or `V` | Reflect the logical canvas |
| `U-mapper` | None | Fold each even-length chain into two rows |
| `V-mapper` | Optional `Z` | Arrange serial chains vertically |
| `StackToRow` | Optional `Z`, `F` or `ZF` | Convert parallel stacks into a row |
| `Remap` | Canvas plus one placement per panel | Explicit positions, orientations and discarded panels |

For example, `V-mapper;Rotate:90` first creates the vertical arrangement, then
rotates it. The preview validates the complete pipeline rather than multiplying
the original panel dimensions and assuming a rectangular wall.

The **Custom panel placement helper** creates a Remap stage from a canvas size
and one placement per line. For two 64 × 64 panels stacked in a single chain:

```text
Canvas: 64 × 128
Panel placements:
0,0n
0,64n
```

That produces:

```text
Remap:64,128|0,0n|0,64n
```

Placements are ordered by chain, then outward from the Pi. Each entry contains
`X,Y` followed by `n`, `e`, `s` or `w` for orientation. Use `x` to discard a
panel, for example `0,0x`. Every physical panel needs an entry, including
discarded panels. Keep at least one visible panel.

Each visible placement must fit entirely in the output canvas; overlapping
placements are rejected. Unused canvas regions remain black. For rectangular
panels, east/west orientations swap width and height. A pipeline can contain
only one Remap stage because the pinned native mapper retains its placement
list between parameter updates.

The application limits the initial and every intermediate/final canvas to
4096 pixels per axis and 262144 total pixels. Mapper text is limited to 8192
characters and 16 stages. Pipelines that split a physical panel across the
canvas show explicitly approximate bounding outlines; exact logical dimensions
still match the native mapper. No preview can infer the actual physical cable
route.

## Save, apply and recovery

**Active output** describes the running driver. **Draft output** describes the
current edits. A valid draft preview does not save settings or enable LEDs.
Hardware confirmation is required for saving HUB75 settings, but an unconfirmed
draft can be previewed safely.

**Save changes** saves the complete configuration. Brightness, scenes and
schedule changes take effect immediately. Panel options and sensor
backend/bus/address wait for a service restart.

**Save & apply** saves the complete draft, then queues an apply request bound to
that exact saved revision. While the job is queued or running, additional API
saves are rejected. The root helper can restart only `lumigrid-matrix.service`;
requests contain no command, path, service name or URL.

The helper records the currently active hardware only after confirming renderer
health before and after reading it. If the running service is unhealthy or
unavailable, it uses the existing verified checkpoint instead. It
keeps an immutable previous-hardware snapshot for this apply job and restarts the display. It
checks renderer readiness and the new active hardware settings for up to 20
seconds after restart. If startup fails, it restores the previous panel setup
and sensor connection settings, then restarts again. It retains the current
playlist, display settings, calibration and other preferences. If a manual disk
edit has changed the configuration revision in the meantime, rollback preserves
that newer edit and reports the conflict.

Root-owned checkpoints also support recovery from an interrupted in-flight
transaction before the next service start. The per-job snapshot survives even
if the shared checkpoint advanced just before an interruption. Recovery also
handles an interruption after hardware settings were already restored, retaining
later scene/display/calibration edits while completing its status record.
The installer seeds the first checkpoint from a healthy running controller
before enabling UI apply. A recovery status that says settings were restored
**before startup** does not assert that the subsequent service start or physical
panel picture has been verified.

The transaction begins when the apply request is accepted. A power loss or
manual restart after **Save changes**, or between saving and queue acceptance,
loads the saved configuration without creating an apply transaction. A physical
image that is wrong despite healthy rendering also requires manual correction;
the controller cannot inspect the wall. The UI retains attempted settings for
review after a reported rollback and reconnects to the active configuration.

Useful service commands on the Pi:

```bash
sudo systemctl status lumigrid-matrix lumigrid-matrix-apply.path --no-pager
sudo journalctl -u lumigrid-matrix -u lumigrid-matrix-apply -n 100 --no-pager
```

Daemonization, privileged identity, GPIO initialization and Pi 5 RP1 selection
are not editable operator controls. The application owns that process boundary
and refuses to open HTTP while still root. The UI's driver-build section lists
these managed or unavailable options and explains each restriction.

See [VALIDATION.md](VALIDATION.md) for software checks and the remaining
physical-Pi validation requirements.
