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

| Physical wiring | `panels.chain_length` | `panels.parallel` | `panels.pixel_mapper` |
| --- | --- | --- | --- |
| Two horizontal chains, seven panels per chain | 7 | 2 | `""` |
| One fourteen-panel chain folded into a U | 14 | 1 | `"U-mapper"` |

Both arrangements produce `7 × cols` pixels wide and `2 × rows` pixels high.
For two chains, each chain connects to its own adapter output and provides one
row. The adapter must expose both channels. Adafruit HAT/Bonnet mappings support
only one channel, so those adapters require the single-chain arrangement.

The U mapper assumes the returning row has the orientation shown in the
[upstream layout guide](https://github.com/hzeller/rpi-rgb-led-matrix/blob/master/lib/README.md):
the lower row's panels are rotated 180° relative to the upper row. It does not
mean every possible serpentine cable route has the same mapping. Verify the
panel-number test before showing content.

With the `regular` GPIO mapping, two parallel chains leave GPIO2/GPIO3 free for
I²C bus 1. A third chain uses those pins and conflicts with the SHT2x sensor.
The application rejects that combination. Verify other connected peripherals
against the [actual GPIO table](https://github.com/hzeller/rpi-rgb-led-matrix/blob/master/wiring.md);
an adapter sold as “HUB75 for Pi” is not enough to identify its pin mapping.
The recorded Joy-IT RB-MatrixCTRL adapter supports three outputs. Match its
E/GND jumpers to the panel, following the
[Joy-IT controller manual](https://joy-it.net/files/files/Produkte/RB-MatrixCtrl/RB-MatrixCtrl_Manual_2021-08-05.pdf).
The regular mapping uses **GPIO15 for address E** on these 64-row panels, so
the GPIO serial port must not claim GPIO15.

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
Test patterns expire automatically and are limited to 20% brightness. Check
panel numbers, upper-left orientation markers, RGB order, scan lines and seams.

## Trixie preparation

The installer does not edit boot settings, disable unrelated services, or reboot
the Pi. For HUB75 hardware pulses, follow upstream's
[audio conflict guidance](https://github.com/hzeller/rpi-rgb-led-matrix#bad-interaction-with-sound).
On Trixie, settings live in `/boot/firmware/config.txt`.

Edit that file and ensure the effective settings include:

```ini
dtparam=audio=off
```

If a confirmed I²C SHT2x probe is connected, enable the I²C interface in
`sudo raspi-config`, or set its documented boot parameter:

```ini
dtparam=i2c_arm=on
```

For the regular mapping with 64-row panels, leave both the GPIO serial console
and serial port disabled in `raspi-config`; GPIO15 is needed for the E address
line. This requirement is separate from the I²C settings.

Reboot after changing boot configuration. Check that `/dev/i2c-1` exists when
using I²C and that `snd_bcm2835` is not loaded when using hardware pulses.
Some images also require blacklisting the audio module and regenerating the
initramfs as described upstream. Do not disable time synchronization for this
clock application without providing an alternative accurate clock source.

`disable_hardware_pulsing=true` is available for diagnosis. It is not a promise
of good production refresh. Avoid GPIO daemons or overlays that claim the same
pins, including 1-Wire on GPIO4 with the regular mapping.

## Installing and switching to hardware

If the previous `lumigrid-display-render`/`lumigrid-display-web` services are
installed, follow [MIGRATION.md](MIGRATION.md) first. The installer refuses an
active or enabled old service to avoid two renderers claiming GPIO or port 8080.

First run the simulator using the main README instructions. A standard service
installation is:

```bash
cd lumigrid-pi-display
sudo bash install.sh --simulate
```

Settings remain at `/var/lib/lumigrid-matrix/config.json`, with a private lock
file beside them. The access token and listener settings are in
`/etc/lumigrid-matrix/environment`. Read the token locally with:

```bash
sudo cat /etc/lumigrid-matrix/environment
```

To switch an installed simulator to real output, stop the service first, edit
the saved settings to the verified hardware profile, and rerun the installer:

```bash
sudo systemctl stop lumigrid-matrix
sudoedit /var/lib/lumigrid-matrix/config.json
sudo bash install.sh --hub75
```

In that JSON, set `panels.backend` to `"hub75"`, set `panels.confirmed` to `true`,
and enter the verified dimensions, mapping, topology and scan settings. JSON
numbers for the I²C address use decimal: `64` represents `0x40`.

For a first hardware installation, supply an already checked complete JSON
configuration with `--hub75 --config /path/to/config.json`. `--config` seeds only
an absent configuration; updates preserve existing settings and token.
The installer rejects an output-mode mismatch instead of changing the saved
backend silently.

`--no-start` performs installation and validation but leaves the service stopped.
Use it if boot changes still need a reboot before the driver can initialize.
When ready:

```bash
sudo systemctl enable --now lumigrid-matrix
sudo journalctl -u lumigrid-matrix -f
```

The installer builds a new release and virtual environment under
`/opt/lumigrid-matrix/releases/`, then switches the stable `app` and `venv`
symlinks while the service is stopped. Failed readiness restores the previous
release and managed service definition. Old releases remain available for
recovery; updates do not remove user state. Configuration migrations are not
performed automatically.

`sudo bash uninstall.sh` stops and removes the managed service. It preserves
configuration, token, releases and the service account so the installation can
be recovered.

## Driver version and privileges

The hardware installer pins the native driver to upstream commit
[`a8dd6854580b7e2b18d0f697cec94415dd8824cd`](https://github.com/hzeller/rpi-rgb-led-matrix/tree/a8dd6854580b7e2b18d0f697cec94415dd8824cd).
This revision uses the modern repository-root CMake/Cython Python package,
requiring Python 3.11 or newer. It has not been built or physically tested on
the user's Pi as part of the simulator checks.

The normal service runs as `lumigrid`. Hardware installation adds a systemd
drop-in that starts the process as root solely for native GPIO initialization.
Before constructing the matrix, the adapter initializes the supplementary
groups of the `lumigrid` account. It asks the native library to drop UID/GID to
that account and verifies the result before the HTTP listener starts. The
`LUMIGRID_REQUIRE_HUB75=1` guard prevents the hardware unit from accidentally
starting a root simulator/web process after a configuration change.

Upstream itself does not clear supplementary groups and ignores the return
value of its privilege-dropping helper; the application therefore checks the
result explicitly. Do not remove that check or set `drop_privileges=False`.
Do not add `PrivateDevices=true` to the hardware service because GPIO setup
needs `/dev/mem`. The service deliberately does not use `StateDirectory`, which
could change configuration ownership when switching the service's start user.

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
