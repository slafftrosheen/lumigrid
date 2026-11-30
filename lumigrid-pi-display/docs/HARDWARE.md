# Raspberry Pi and panel setup

## What is established, and what is still unknown

The repository's recorded target is a Raspberry Pi 4 running Raspberry Pi OS
**Trixie ARM64 Lite**, with fourteen **Joy-IT LED-Matrix01** panels arranged as
seven columns and two rows. ARM64 means
`aarch64`; an x86-64 image cannot run on a Pi 4.

The included physical output adapter targets **HUB75 RGB panels** through
[hzeller/rpi-rgb-led-matrix](https://github.com/hzeller/rpi-rgb-led-matrix).
HUB12 monochrome panels, addressable strips, and network receiving cards need
different adapters and are not supported by this driver.

The [manufacturer's LED-Matrix01 specification](https://joy-it.net/en/products/LED-Matrix01)
lists **64 × 64 pixels, 1/32 scan and a 5 V supply**. The default profile therefore
produces a **448 × 128** logical display, matching the existing repository target.
This identifies the intended model; it does not mean the actual installation,
adapter jumpers or signal timing have been inspected or bench-tested here.
The earlier reference photographs are not present in this checkout, and the
complete FS400 probe's pinout still needs to be checked against its own tag or
manufacturer documentation.

The default sensor is disabled, so absent data displays a placeholder. Selecting
the demo sensor explicitly produces labelled example values; a failing physical
sensor never falls back to demo data.

## Layout options

LumiGrid Matrix 0.4 provides these arrangements through **Panel setup**. Choose
the physical size of one panel, the actual cable arrangement and the adapter
mapping, then validate the draft before applying it. See [PANELS.md](PANELS.md)
for the complete UI workflow, visual panel placement, reusable profiles and
named driver options.

For the recorded 64 × 64 panels:

| Physical wiring | Panels per chain | Parallel outputs | Mapper | Canvas |
| --- | ---: | ---: | --- | --- |
| One panel | 1 | 1 | Empty/direct | 64 × 64 |
| Two panels beside each other, one chain | 2 | 1 | Empty/direct | 128 × 64 |
| Two panels stacked, two adapter outputs | 1 | 2 | Empty/direct | 64 × 128 |
| Two panels stacked, one serial chain | 2 | 1 | `V-mapper` | 64 × 128 |
| Two horizontal chains, seven panels per chain | 7 | 2 | Empty/direct | 448 × 128 |
| One fourteen-panel chain folded into a U | 14 | 1 | `U-mapper` | 448 × 128 |

Keep `cols` and `rows` equal to the resolution of **one physical panel**, even
when building a larger wall. Separate parallel chains connect to separate
adapter outputs. Adafruit HAT/Bonnet mappings support one channel, so use a
compatible single-chain layout with those adapters. Two vertical panels on two
outputs and two vertical panels in one chain need different wiring despite
having the same logical dimensions.

The U mapper assumes the returning row has the orientation shown in the
[pinned upstream mapper implementation](https://github.com/hzeller/rpi-rgb-led-matrix/blob/a8dd6854580b7e2b18d0f697cec94415dd8824cd/lib/pixel-mapper.cc):
the lower row's panels are rotated 180° relative to the upper row. It does not
mean every possible serpentine cable route has the same mapping. Verify the
panel-number test before showing content. `V-mapper` stacks the panels in a
chain; its optional `Z` parameter changes alternating panel orientations and
must match the physical cable route.

With the `regular` GPIO mapping, two parallel chains leave GPIO2/GPIO3 free for
I²C bus 1. A third chain uses those pins and conflicts with the SHT2x sensor.
The application rejects that combination. Verify other connected peripherals
against the [pinned GPIO table](https://github.com/hzeller/rpi-rgb-led-matrix/blob/a8dd6854580b7e2b18d0f697cec94415dd8824cd/wiring.md);
an adapter sold as “HUB75 for Pi” is not enough to identify its pin mapping.
The recorded Joy-IT RB-MatrixCTRL adapter supports three outputs. Match its
E/GND jumpers to the panel, following the
[Joy-IT controller manual](https://joy-it.net/files/files/Produkte/RB-MatrixCtrl/RB-MatrixCtrl_Manual_2021-08-05.pdf).
The recorded regular/direct-addressing profile uses **GPIO15 for address E**
on these 64-row panels, so the GPIO serial port must not claim GPIO15.

## Before activating output

1. Read the panel label and verify the input connector is HUB75 RGB.
2. Count the pixels per panel and obtain the scan ratio and driver IC. Keep
   `rows`/`cols` as the real per-panel resolution; select the appropriate
   multiplexing/address settings for the panel.
3. Identify the adapter and its supported GPIO mapping and parallel outputs.
4. Follow the panel's supply rating and polarity. Use an appropriately rated
   panel supply and common signal ground; do not power fourteen panels through
   the Pi's GPIO header. Joy-IT publishes 40 W maximum per LED-Matrix01, giving
   a stated total of 560 W for fourteen panels before headroom. Verify supply,
   fusing and connector ratings against the installed wiring. The RB-MatrixCTRL
   power terminal supplies the Pi, not the matrix wall.
5. Start at low brightness, verify one panel, then one chain, then both rows.
6. Set `panels.confirmed=true` only after checking these facts and making the
   configuration match the wiring.

The software cannot identify scan patterns, power capacity or cable direction
automatically. Higher GPIO slowdown can resolve some signal timing problems,
but also reduces achievable refresh. The profile retains the earlier project's
**GPIO slowdown 2 and 7 PWM bits** as starting settings, not a proven optimum.

Commission one section at a time, using the temporary numbered panel test:

| Stage | `panels.chain_length` | `panels.parallel` | Canvas |
| --- | --- | --- | --- |
| Single panel | 1 | 1 | 64 × 64 |
| Top row | 7 | 1 | 448 × 64 |
| Complete wall | 7 | 2 | 448 × 128 |

Keep `panels.rows=64` and `panels.cols=64` throughout these stages. Set
`panels.show_refresh_rate=true` while measuring refresh; the native driver
reports it to the service journal. Set it back to `false` for normal operation.

On the installed 7 × 2 wall, changing `panels.pwm_bits` from 11 to 10
raised median native refresh from 93.1 to 93.8 Hz in a short comparison.
The 10th percentile rose from 83.5 to 88.2 Hz. The comparison used
GPIO slowdown 3, two dither bits and a 500 ns PWM base pulse. The live
wall now uses 10 PWM bits. To restore its prior color depth, set
`panels.pwm_bits` back to 11.

Test patterns expire automatically and are limited to 20% brightness. Check
panel numbers, orientation markers, RGB order, scan lines and seams. Labels use
`chain:panel`, counting each chain outward from its adapter connection. The
green marker is the source panel's top-left corner **after mapping**; it can
move to another displayed corner after rotation or reflection. Some composed
pipelines split a panel into separate regions; the preview labels their
bounding outlines as approximate.

## Trixie preparation

The installer does not edit boot settings, disable unrelated services, or reboot
the Pi. For HUB75 hardware pulses, follow upstream's
[audio conflict guidance](https://github.com/hzeller/rpi-rgb-led-matrix#bad-interaction-with-sound).
On Trixie, settings live in `/boot/firmware/config.txt`.

Edit that file and ensure the effective settings include:

```ini
dtparam=audio=off
```

If a confirmed I²C SHT2x probe is connected to GPIO2/3 and LumiGrid reports
that `/dev/i2c-1` is missing, enable the interface in `sudo raspi-config`
under **Interface Options → I2C**, or run:

```sh
sudo raspi-config nonint do_i2c 0
```

This sets `dtparam=i2c_arm=on` and configures the `i2c-dev` module for boot.
Once `/dev/i2c-1` appears, LumiGrid retries the sensor on its next poll.

For the recorded regular/direct-addressing profile with 64-row panels, leave
both the GPIO serial console and serial port disabled in `raspi-config`;
GPIO15 is needed for the E address line. This requirement is separate from the
I²C settings.

Reboot after changing boot configuration. Check that `/dev/i2c-1` exists when
using I²C and that `snd_bcm2835` is not loaded when using hardware pulses.
Some images also require blacklisting the audio module and regenerating the
initramfs as described upstream. Do not disable time synchronization for this
clock application without providing an alternative accurate clock source.

`disable_hardware_pulsing=true` is available for diagnosis. It is not a promise
of good production refresh. Avoid GPIO daemons or overlays that claim the same
pins, including 1-Wire on GPIO4 with the regular mapping.

## Install or upgrade the managed controller once

If the previous `lumigrid-display-render`/`lumigrid-display-web` services are
installed, follow [MIGRATION.md](MIGRATION.md) first. The installer refuses an
active or enabled old service to avoid two renderers claiming GPIO or port 8080.

From the repository root, a new supported Pi installation can start in
simulation:

```bash
cd lumigrid-pi-display
sudo bash install.sh --simulate
```

On a **Raspberry Pi 4 Model B running Trixie ARM64**, the installer prepares
native HUB75 support automatically, including when the selected output is
simulator. This prepares the controller for a later UI switch without changing
its active output mode. `--without-hub75` skips the native build, and the UI then
reports that HUB75 apply is unavailable.

For an existing installation, update the checkout from the repository root and
perform the one-time managed-service upgrade:

```bash
git pull --ff-only
cd lumigrid-pi-display
sudo bash install.sh --with-hub75
```

`--with-hub75` builds the pinned native support on the supported Pi target and
preserves the saved output backend. Subsequent simulator/HUB75 changes and
panel arrangement changes are available in **Panel setup**. A development host
can validate and preview configurations; actual Pi hardware and the managed
service are needed to apply HUB75 output.

Settings remain at `/var/lib/lumigrid-matrix/config.json`. Use **Dashboard
access** in the web interface to change the access token or web password.

The default installation prepares the controller’s Wi-Fi network for the next
boot. Follow [NETWORK.md](NETWORK.md) to connect.
The Wi-Fi password and dashboard key are separate credentials.

## Configure and apply panels in the UI

Open the dashboard, sign in, and use **Panel setup**:

1. Choose one panel, two horizontal, two vertical, the 7 × 2 wall, or a custom
   arrangement. Presets update the draft; they do not confirm physical wiring.
2. Enter the per-panel resolution and actual adapter/chain settings. Select the
   named scan mapping, row-address method and panel initialization type that
   match the hardware.
3. Use **Preview setup** to check the validated canvas, panel order and
   orientation. This does not save settings or enable LEDs.
4. Select **HUB75**, confirm the checked hardware settings, and press
   **Save & apply**. The page reconnects after the display service restarts.
5. Run the timed orientation and RGB tests or the automatic eight-pattern
   sequence. Select one physical panel to isolate it while the others stay dark.
   Begin with one panel at low brightness, then expand to the complete wall once
   the smaller section is correct. Moving rows/columns follow logical image
   coordinates; they do not measure electrical scan timing.

For direct layouts or a single Remap, **Place your panels** provides a visual
canvas with dragging, keyboard movement, rotation and panel exclusion. **Use
this layout** validates and copies its placements into the setup draft. **Saved
panel profiles** keeps up to 16 named geometry/driver setups; loading a profile
preserves the selected output backend and requires fresh hardware confirmation.
Neither operation changes the live output until the setup is saved and applied.

The apply request is bound to the saved configuration revision. The root helper
records the active hardware, restarts the fixed display service and checks its
readiness and active configuration. If the replacement fails to start, the
helper restores the previous panel settings and sensor backend/bus/address,
then restarts again. Display preferences, scenes and sensor calibration are
preserved. Newer manual edits are protected by the revision check and shared
configuration lock.

The installer seeds a last-good checkpoint from a healthy controller before
enabling UI apply. An interrupted in-flight apply can be recovered before the
next service start. The transaction begins when the queue request is accepted:
a manual reboot after saving but before queue acceptance uses the saved
configuration without an apply transaction. A healthy process cannot determine
whether the physical wall has incorrect colours, reversed panels or the wrong
scan wiring; inspect the test pattern and correct those settings in the UI.

The complete option catalog and custom layout instructions are in
[PANELS.md](PANELS.md). Its six pixel mappers and multiplex options match the
[pinned pixel-mapper source](https://github.com/hzeller/rpi-rgb-led-matrix/blob/a8dd6854580b7e2b18d0f697cec94415dd8824cd/lib/pixel-mapper.cc)
and [multiplex-mapper registration](https://github.com/hzeller/rpi-rgb-led-matrix/blob/a8dd6854580b7e2b18d0f697cec94415dd8824cd/lib/multiplex-mappers.cc).
Availability of a scan option does not establish compatibility with every panel.

Useful status and log commands:

```bash
sudo systemctl status lumigrid-matrix lumigrid-matrix-apply.path --no-pager
sudo journalctl -u lumigrid-matrix -u lumigrid-matrix-apply -n 100 --no-pager
```

### Manual recovery and installation details

If the dashboard is unavailable, a local console or SSH connection can still
validate and load a checked configuration. Wait for any queued apply to finish
before stopping its watcher, then:

```bash
sudo systemctl stop lumigrid-matrix-apply.path
sudo systemctl stop lumigrid-matrix
sudoedit /var/lib/lumigrid-matrix/config.json
sudo -u lumigrid /opt/lumigrid-matrix/venv/bin/lumigrid-matrix \
  --check-config --config /var/lib/lumigrid-matrix/config.json
sudo systemctl reset-failed lumigrid-matrix
sudo systemctl start lumigrid-matrix
sudo systemctl start lumigrid-matrix-apply.path
```

Proceed to the start commands only after validation succeeds. For real output,
the JSON must select `panels.backend="hub75"` with `panels.confirmed=true` and
the verified settings. To recover a preview-only controller, select
`panels.backend="simulator"`. JSON numbers for the I²C address use decimal:
`64` represents `0x40`. This manual restart is outside a managed apply
transaction.

For a first hardware installation, supply an already checked complete JSON
configuration with `--hub75 --config /path/to/config.json`. `--config` seeds only
an absent configuration; updates preserve existing settings and token.
The installer rejects an output-mode mismatch instead of changing the saved
backend silently.

`--no-start` installs and validates the release while leaving the service
stopped. It preserves an existing boot-enabled state, so an already-enabled
service returns on reboot. A new installation is not enabled, and managed UI
apply remains unavailable. After completing required boot changes, rerun the
installer without `--no-start` to start the service, check health and enable
managed apply.

The installer builds a new release and virtual environment under
`/opt/lumigrid-matrix/releases/`, then switches the stable `app` and `venv`
symlinks while the service is stopped. Failed readiness restores the previous
release and managed service definition. Old releases remain available for
recovery; updates do not remove user state. Configuration migrations are not
performed automatically.

`sudo bash uninstall.sh` stops and removes the managed display/apply services.
It preserves configuration, token, releases and the service account so the
installation can be recovered.

## Driver version and privileges

The hardware installer pins the native driver to upstream commit
[`a8dd6854580b7e2b18d0f697cec94415dd8824cd`](https://github.com/hzeller/rpi-rgb-led-matrix/tree/a8dd6854580b7e2b18d0f697cec94415dd8824cd).
This revision uses the repository-root CMake/Cython Python package, requiring
Python 3.11 or newer. The installer applies a minimal, hash-checked binding
patch exposing the existing C++ `disable_busy_waiting` field and building the
bindings with Pillow’s public pixel interface.
The patch rejects source drift and accepts an exact already-patched tree.
The user's physical Pi and complete wall have not been bench-tested here.

The managed service starts as root for **both** output backends, then verifies
that it has dropped to the non-root `lumigrid` account before opening HTTP.
For the simulator, the CLI sets the account's supplementary groups, GID and
UID before creating the runtime. For HUB75, it initializes the supplementary
groups before native GPIO setup, asks the native library to drop UID/GID and
verifies the result. This fixed service definition permits a UI backend change
without rewriting the process's privilege policy.

The separate root apply helper can restart only `lumigrid-matrix.service` and
write its fixed managed state files. Queue data cannot select a command, service,
path or URL. Root-owned state under `/var/lib/lumigrid-matrix-control` contains
the last-good panel configuration, sensor connection fields and apply status;
the checkpoint contains no dashboard key, Wi-Fi password, playlist or sensor
readings. The web process has no broad sudo or NetworkManager grant and cannot
write this checkpoint. On startup, the fixed recovery command checks for an
interrupted apply before the main process opens hardware or HTTP.

Upstream itself does not clear supplementary groups and ignores the return
value of its privilege-dropping helper; the application therefore checks the
result explicitly. Do not remove that check or set `drop_privileges=False`.
Do not add `PrivateDevices=true` to the display service because GPIO setup
needs `/dev/mem`. The service deliberately does not use `StateDirectory`:
persisted configuration must remain owned by `lumigrid` despite the service's
initial root identity.

Frames use double buffering and `SwapOnVSync`. Unchanged RGB content at unchanged
brightness skips the pixel transfer while the native refresh thread continues.
Brightness is applied by the
native driver; zero brightness sends a black frame because upstream clamps
native brightness to at least 1%. The adapter uses the supported safe Pillow
transfer path rather than direct access to private image-buffer structures.
Application frame rate and LED PWM refresh rate are different: actual PWM
refresh must be measured on the connected panel setup.

## FS400-SHT2X / SHT2x sensor

The included sensor adapter implements Sensirion's **SHT20/21/25 I²C protocol**.
It is appropriate only if the FS400 probe exposes that protocol directly.
The FS400 model string alone is insufficient to establish wiring, voltage or
whether there is an intermediate interface board. No manufacturer source for
the complete probe has been verified in this project.

Obtain the probe's own pinout before connecting it. Do not infer power or signal
connections from wire colors. Sensirion's bare SHT2x silicon operates at
2.1–3.6 V; this is not a specification for an unknown encapsulated probe.
The Pi's GPIO signals are 3.3 V. A probe requiring RS485/Modbus is not supported
by this I²C adapter.

After the interface is confirmed, set `sensor.backend` to `"sht2x"`. Typical
direct-sensor settings are I²C bus `1`, address `64` (hex `0x40`), with a five
second polling interval. The `lumigrid` account receives membership of the
`i2c` group during installation.

The adapter uses no-hold measurement commands, waits beyond the default
maximum conversion times, reads two data bytes and a CRC, checks both CRC and
measurement type, and clears status bits before conversion. A transport,
checksum or range error discards the sample, closes the bus and causes the next
poll to reopen/reset the sensor. Calibration offsets are applied by the runtime,
not the driver, and stale samples are identified rather than presented as fresh.
No automatic substitute reading is generated.

Protocol reference:
[Sensirion SHT21 datasheet](https://admin.sensirion.com/media/documents/120BBE4C/63500094/Sensirion_Datasheet_Humidity_Sensor_SHT21.pdf).
The datasheet also describes a rare no-hold command timing corner case; if
unexplained persistent offsets occur, investigate I²C timing and wiring rather
than hiding them with a calibration offset.

## Physical acceptance

Before leaving the installation unattended, check panel orientation and order,
red/green/blue correspondence, legible full-screen clock/temperature values,
safe supply voltage under load, brightness at night, sensor disconnection and
reconnection, power-loss restart, and real refresh/flicker. The application
should recover missing sensor data without inventing readings; a native driver
failure should be visible in status/logs and should not become simulator output.

Simulator and injected-driver tests establish software behavior. They cannot
certify electrical wiring, thermal margins, panel compatibility, sensor
calibration, CE readiness or unattended reliability of the physical sign.
