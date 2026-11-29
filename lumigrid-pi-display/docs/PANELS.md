# Panel setup from the dashboard

LumiGrid Matrix 0.3 supports one panel, two panels, the recorded 7 × 2 wall,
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
sudo bash install.sh --simulate --hotspot-on-reboot
```

For an existing installation, update the checkout and managed service:

```bash
git pull --ff-only
cd lumigrid-pi-display
sudo bash install.sh --with-hub75
```

Run the update commands from the repository root. The installer preserves the
saved backend and existing hotspot unless an explicit change is requested.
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
7. Run the orientation and red/green/blue tests. A process starting successfully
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

The helper records the currently active hardware and restarts the display. It
checks renderer readiness and the new active hardware settings for up to 20
seconds after restart. If startup fails, it restores the previous panel setup
and sensor connection settings, then restarts again. It retains the current
playlist, display settings, calibration and other preferences. If a manual disk
edit has changed the configuration revision in the meantime, rollback preserves
that newer edit and reports the conflict.

Root-owned checkpoints also support recovery from an interrupted in-flight
transaction before the next service start. The installer seeds the first
checkpoint from a healthy running controller before enabling UI apply.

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
