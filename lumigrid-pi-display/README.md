# LumiGrid Matrix

A local LED display controller for **Raspberry Pi 4 / Raspberry Pi OS Trixie
64-bit Lite (ARM64 / aarch64)**. The Pi serves the control page; no desktop,
cloud account, Node.js build, or internet connection is needed during normal
operation. Installing dependencies initially requires internet access.

This application is independent of the ESP32 firmware. It does not flash or
control the LED Node's PWM/addressable outputs.

## What is implemented

- Clock and temperature rotation, with optional humidity, date and scrolling text.
- Per-scene duration, color, sans/monospace font, clock format and temperature unit.
- Fade, slide and instant scene changes. Pause holds the playlist on a scene;
  a clock keeps showing the current time.
- Power, brightness and a night brightness cap, using an IANA timezone
  (`Europe/Riga` by default). Night periods can span midnight.
- Authenticated web controls, an actual rendered-frame preview, sensor health,
  service status and a visible simulator indicator.
- Reordering/editing scenes, JSON import/export, validated settings, atomic saves
  and revision checks so another browser's changes are not silently overwritten.
- Timed numbered-panel, RGB/white, checkerboard and moving row/column tests,
  including an automatic eight-pattern sequence. Test the whole display or one
  exactly mapped panel. Tests expire within 30 seconds, honor display power and
  the night cap, and limit brightness to 20%.
- An explicit simulator and a native HUB75 backend using
  [rpi-rgb-led-matrix](https://github.com/hzeller/rpi-rgb-led-matrix).
- An SHT2x I²C driver with CRC validation, calibration offsets, reconnect/reset
  after failures and stale-data detection. Failed/stale measurements show a
  placeholder on the display. Explicit demo readings are labeled **DEMO**.
- systemd startup, staged releases, activation health checks and code rollback
  if installation fails. Saved settings and the access key survive updates.
- Direct Wi-Fi access through a persistent WPA2 hotspot, with a default
  passphrase, a fixed address and a separate boot service. Setup can wait for
  reboot so a Wi-Fi SSH session can finish before its radio changes mode.
- Observed hotspot/Ethernet status, copyable connection details and a diagnostics
  download that excludes passwords, control keys and saved scene content.
- Renderer heartbeat monitoring: a blocked output is reported as stalled even
  if its thread is alive. The dashboard identifies stale previews and compares
  the Pi's clock with the browser's clock to flag a possible offline clock error.
- Complete [panel setup through the UI](docs/PANELS.md): one panel, two horizontal
  or vertical panels, a 7 × 2 wall, and custom wiring/placement. Draft previews
  use the same geometry calculations as the native driver adapter.
- A visual whole-panel editor with mouse/touch dragging, keyboard movement,
  snapping, quarter-turn rotation, canvas sizing and excluded panels. It opens
  direct layouts or a single Remap and validates placements before copying them
  into the setup draft.
- Up to 16 named panel profiles, with notes, saved independently of live settings.
  Profiles retain geometry, adapter and timing choices; loading one preserves
  the selected output backend and requires fresh hardware confirmation.
- The pinned driver's available GPIO mappings, all 25 multiplex choices, all
  six pixel mappers, row-address/scan modes, colour order, special panel ICs,
  PWM depth/timing/dithering, refresh limiting and luminance correction.
- **Save & apply** with automatic browser reconnection and a separate managed
  service that restores previous hardware settings if the replacement fails
  its startup health check. Scene/display preferences survive that rollback.
  Each apply keeps its own previous-hardware snapshot, including when recovery
  is itself interrupted before completion.

The repository records **Joy-IT LED-Matrix01 panels: 64 × 64 pixels each**, in
seven columns and two rows. The default canvas therefore matches the recorded
wall: **448 × 128**. Joy-IT confirms the panel resolution and 1/32 scan in its
[product specification](https://joy-it.net/en/products/LED-Matrix01).

**Physical operation still needs bench validation.** Check the installed model,
controller jumpers, adapter mapping and cable orientation. The complete
FS400-SHT2X probe pinout/transport still needs its own verified documentation.
No refresh-rate, flicker or sensor-accuracy claim follows from host tests.

## Upgrading the initial Pi target

This is the current application in the existing `lumigrid-pi-display/` target.
The earlier standalone implementation is preserved under [legacy/](legacy/)
with its source, installer and two service definitions intact. An existing Pi
installation is not changed just by updating the repository.

Follow [migration instructions](docs/MIGRATION.md) before replacing an installed
`lumigrid-display-render` / `lumigrid-display-web` pair. The importer preserves
clock/temperature preferences and wiring parameters in a new config; it never
changes old state or reuses the old password. The new installer refuses to run
alongside active or enabled legacy services.

The current application uses one rendering/HTTP service plus a short-lived
managed apply helper. Restarting the display restarts rendering and HTTP; the
retained legacy implementation has separate processes. Sensor I/O
is still isolated in its own thread, and ordinary HTTP request errors do not
stop the renderer. A failed sensor scene shows an explicit placeholder; the
legacy implementation instead skipped temperature and held the clock.

## First run on the Pi

Use an internet connection for the initial dependency installation. Start with
the simulator, and prepare the controller's own Wi-Fi network for the next boot:

```bash
git clone https://github.com/slafftrosheen/lumigrid.git
cd lumigrid/lumigrid-pi-display
sudo bash install.sh --simulate
```

On the supported Pi 4/Trixie ARM64 target, this also builds the pinned native
driver while leaving GPIO output disabled. You can then select HUB75 in the
dashboard without reinstalling. Host simulator installations skip the native
build. `--without-hub75` explicitly skips it; `--with-hub75` requests it on a
supported Pi when updating an earlier installation.

The hotspot uses the Pi's configured Wi-Fi country; set the actual installation
country through Raspberry Pi Imager or `raspi-config` first. The installer
refuses an unconfigured country or incompatible Wi-Fi adapter.

Reboot when ready, then join **LumiGrid-<device suffix>**. The Wi-Fi password for
a newly configured hotspot is **`lumigrid1234!`**. Stay connected if your phone
reports that this network has no internet. Open **http://192.168.50.1:8080** and
sign in with the initial web password **`lumigrid1234!`** or your access token.

Open **Dashboard access** using the lock button to set a new web password or
access token. Both changes take effect immediately and survive restarts.
Existing hotspot passwords are preserved on updates.

The controller works locally without a router or internet connection.

If you are using Ethernet or a local console and want activation without
rebooting, use `--hotspot` instead: it schedules activation **60 seconds after
successful installation**.
Switching the selected radio from client Wi-Fi to an AP disconnects a Wi-Fi
SSH session. Other interfaces and saved client profiles are retained.

Use `--keep-network` to retain the current networking
choice. For client Wi-Fi, time sync and remote SSH, follow
[Internet access and Tailscale SSH](docs/NETWORK.md#internet-access-and-tailscale-ssh).
Without a hotspot, open `http://<PI-IP>:8080` using an address reported by
`hostname -I`. Full setup, customization and recovery steps are in
[NETWORK.md](docs/NETWORK.md).

The default playlist shows the clock for 8 seconds and a temperature placeholder
for 5 seconds. The temperature input is deliberately disabled. The browser has
real controls and preview output, but the simulator does not drive GPIO.

The **Save changes** action applies the draft brightness/power, playlist and
schedule settings. Pause/resume, next scene, show scene and diagnostic buttons
are immediate controls. **Panel setup → Save & apply** saves the complete draft
and applies hardware connection settings through a managed service restart.
**Save changes** alone leaves those settings pending for the next service start;
the active output remains identified separately in the status panel.
Duplicate/reorder scene actions edit the draft playlist. The **Connection**
card reports observed network state independently of browser connectivity;
saved hotspot details alone do not mean the radio is broadcasting.

## Enable physical output

Read [hardware setup](docs/HARDWARE.md) before connecting or enabling a driver.
This implementation targets **HUB75 RGB** panels. HUB12 monochrome panels,
addressable LED strips, Ethernet receiving cards and Pi 5 GPIO are not covered
by this driver.

For two confirmed horizontal HUB75 chains of seven:

| Setting | Value / meaning |
| --- | --- |
| Output backend | `hub75` |
| Panel columns / rows | Actual pixel resolution of one physical panel |
| Chain length | `7` |
| Parallel chains | `2` |
| Pixel mapper | Empty / direct layout |
| GPIO mapping | Match the actual adapter; `regular` is not universal |
| Confirm hardware | Enable only after checking the panel and adapter settings |

The recorded 64 × 64 panel profile resolves to **448 × 128 pixels**. If a
different installation uses 64 × 32 panels, the same arrangement is **448 × 64**;
32 × 16 panels give **224 × 32**.
An Adafruit single-chain HAT needs a different physical arrangement. The
supported `U-mapper` option uses one even-length folded chain and requires the
returning row's documented orientation; it is not a generic serpentine mapper.

Complete the documented OS/audio/I²C setup and reboot if needed. For an existing
0.2 installation, update the service and build native support once:

```bash
cd lumigrid/lumigrid-pi-display
sudo bash install.sh --with-hub75
```

Then open **Panel setup**, choose the arrangement and actual driver settings,
select **HUB75**, confirm the wiring, and use **Save & apply**. A current managed
installation with native support needs no shell command for later backend,
panel, topology or sensor-connection changes. See [PANELS.md](docs/PANELS.md)
for one/two-panel recipes, custom placement and the complete option reference.

Start with one panel (`chain_length=1`, `parallel=1`), then one row, then the
full 7 × 2 layout. Enable **Log panel refresh rate** during commissioning and
read the service journal; disable it for normal operation. The initial Joy-IT
timing profile uses slowdown 2 and 7 PWM bits, both adjustable after measurement.

The installer builds the native Python binding from the pinned upstream commit
`a8dd6854580b7e2b18d0f697cec94415dd8824cd`, with a checked, minimal Python-binding
patch exposing the existing C++ `disable_busy_waiting` option. The managed
service starts as root for recovery and, when selected, GPIO initialization.
The simulator drops privileges before creating output. The native adapter
initializes the service account's groups,
requests the native UID/GID drop, and verifies it before starting HTTP. The
network server refuses to run as root.
Keep Ethernet connected for dependency downloads if the Wi-Fi radio is already
serving the hotspot. Simultaneous client Wi-Fi and AP operation on one radio is
not configured by this application.

The SHT2x driver can be enabled once the **probe itself** is confirmed to expose
compatible I²C. It uses bus 1, address `0x40` by default. This does not establish
the FS400 probe's wire colors or supply voltage. Start with clock output and
panel diagnostics, then check real temperature/humidity against a reference.

For a manual restart outside the UI apply/rollback transaction:

```bash
sudo systemctl restart lumigrid-matrix
```

The managed service supports both simulator and HUB75 startup. The dashboard
reports native-driver availability and disables managed apply when the helper
is absent, as on a standalone development server. A healthy startup cannot
prove that the selected scan pattern, colour order or cable direction is right;
use the timed orientation and RGB tests on the actual panels.

## Local development without a Pi

Linux and Python 3.11+ are supported for host development. The persistence layer
uses POSIX locks. A hardware binding is not required for the simulator.

```bash
cd lumigrid-pi-display
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m lumigrid_matrix --config config/local.json
```

Open `http://127.0.0.1:8080`. With no token, the CLI permits only a loopback
listener. Run as a normal user. To expose development controls on a LAN, set
`LUMIGRID_TOKEN` to a random value of at least 24 characters before supplying
`--host 0.0.0.0`.

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m lumigrid_matrix --config config/local.json --check-config
```

`--check-config` reads and validates an existing file without opening hardware
or creating a lock. `--write-defaults` creates safe defaults only if the file is
absent. Invalid existing files cause an error and are preserved.

## Files and service operation

| Path on Pi | Purpose |
| --- | --- |
| `/var/lib/lumigrid-matrix/config.json` | Durable display and sensor settings |
| `/var/lib/lumigrid-matrix/config.panel-profiles.json` | Named panel setups; separate from settings import/export |
| `/var/lib/lumigrid-matrix/panel-apply-request.json` | Temporary revision-bound request from the authenticated UI |
| `/var/lib/lumigrid-matrix-control/` | Root-owned apply status, capabilities and last verified hardware checkpoint |
| `/etc/lumigrid-matrix/environment` | Access key, bind address, port and runtime identity |
| `/etc/lumigrid-matrix/hotspot.json` | Root-only Wi-Fi credentials and managed profile identity |
| `/etc/lumigrid-matrix/hotspot-public.json` | Non-secret connection details for the dashboard |
| `/opt/lumigrid-matrix/app` | Active source release symlink |
| `/opt/lumigrid-matrix/venv` | Active Python environment symlink |
| `/opt/lumigrid-matrix/releases/` | Installed releases and activation rollback files |

```bash
sudo systemctl status lumigrid-matrix --no-pager
sudo journalctl -u lumigrid-matrix -f
curl --fail http://127.0.0.1:8080/healthz
```

To update, pull the repository and rerun the installer. It preserves the saved
output backend unless an explicit mode is requested; explicit modes must match
the saved configuration. Existing config and credentials are retained. `--config FILE` supplies
initial settings only; it does not overwrite a prior installation.
`--no-start` stages and activates a release but leaves the service stopped. A
new service is not enabled; an existing enabled state is preserved, so that
service returns on the next reboot. Managed UI apply remains disabled until a
successful installation/start enables its helper. Rerun the installer without
`--no-start` when ready. `--no-start` also skips hotspot setup.

The installer restores the previous code/service definition if activation
fails. It does **not** undo settings the operator saved before the update. If
those settings contain an incompatible driver or wiring choice, correct them
before restarting the restored service.

To remove the service while preserving recoverable settings and code:

```bash
sudo bash uninstall.sh
```

Uninstalling the display service preserves an existing hotspot for SSH recovery.
To stop that hotspot and its future boot activation separately:

```bash
sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot disable
```

Use the Pi's OS time synchronization or a correctly configured RTC. The
application does not set the system clock; an unsynchronized Pi can show the
wrong date/time after power loss. Playlist timing uses monotonic time so NTP
adjustments do not skip or stall scene duration. Timezone/DST conversion is
handled by `zoneinfo`.

## API

Authenticated routes require `Authorization: Bearer <access-key>`. The
dashboard keeps the key in the current browser tab's session storage; it is
never appended to a URL. Requests are same-origin; the application does not
enable cross-origin controls.

| Method and route | Behavior |
| --- | --- |
| `GET /healthz` | Minimal unauthenticated render-loop readiness |
| `GET /api/health` | Readiness, application version, whether a key is required |
| `POST /api/access/login` | Exchange a web password or access token for a browser session |
| `PATCH /api/access` | Change the access token, web password, or both using a valid bearer credential |
| `GET /api/status` | Active backend/geometry, current scene, sensor health and pending restart |
| `GET /api/network` | Cached observed interfaces/hotspot state; no passwords and no network mutation |
| `GET /api/diagnostics` | Downloadable version, system, render health and network report; excludes secrets and scenes |
| `GET /api/frame.png` | Latest rendered preview with effective brightness |
| `GET /api/config` | `{config, revision, restart_required}` |
| `PUT /api/config` | Save `{config, revision}`; stale revisions return HTTP 409 |
| `GET /api/panels/options` | Exact pinned driver catalog, limits and managed-apply capabilities |
| `GET /api/panels/state` | Active hardware settings, mapped physical panel layout and apply job status |
| `GET /api/panels/profiles` | `{schema_version, revision, max_profiles, profiles}`; up to 16 named setups |
| `POST /api/panels/profiles` | Create `{revision, name, notes, panels}` or update an existing profile with its `id` |
| `POST /api/panels/profiles/delete` | Delete `{revision, id}`; stale profile revisions return HTTP 409 |
| `POST /api/panels/validate` | Validate/normalize `{config}` draft, dimensions and warnings without saving or GPIO |
| `POST /api/panels/preview` | Render a numbered PNG of a validated draft layout without changing output |
| `POST /api/panels/apply` | Queue the already-saved `{revision}`; HTTP 202, brief restart and startup rollback |
| `POST /api/control` | Pause/resume/next/show/test/stop_test; never invokes shell commands |

Examples of control bodies:

```json
{"action":"show","scene_id":"clock"}
```

```json
{"action":"test","pattern":"grid","seconds":10}
```

```json
{"action":"test","pattern":"sequence","seconds":16,"panel":{"chain":0,"index":0}}
```

Panel targets use zero-based chain and panel indices; the dashboard labels the
same panel **1:1**. Omit `panel` or use `null` to test the whole display. A sequence
needs 8–30 seconds total, shared equally by its eight stages; other tests accept
1–30 seconds. Status includes the active stage, target and remaining time under
`diagnostic`. Targeted tests use the running layout and reject discarded panels
or approximate/split-panel mappings. Row and column sweeps move through logical
image coordinates, independently of the panel's electrical scan order.

Profiles have their own revision and do not change `/api/config`. Stored profile
backend/confirmation values are normalized to simulator/unconfirmed. The UI
preserves its current draft backend when loading a profile and clears hardware
confirmation. Profile updates/deletes use the same revision conflict protection
as configuration saves. A corrupt profile file is preserved and reported as
unavailable while display rendering and ordinary settings remain independent.

The initial service uses ordinary HTTP on the LAN. For access outside a trusted
network, place it behind an authenticated HTTPS endpoint or a private VPN;
the bearer key alone does not encrypt traffic. The installer does not expose
ports on a router or configure a cloud tunnel.

## Runtime boundaries and validation

- Panel settings and sensor connection fields are captured at startup. The UI
  reports pending changes and shows the **active** output mode and dimensions.
- An accepted apply job blocks API saves while queued/running. A failed startup
  restores only panel settings and sensor backend/bus/address, preserving other
  preferences. A newer manual config edit is never overwritten by rollback.
- Sensor polling is isolated from rendering; communication errors cannot be
  turned into a successful sample. A stale/error sample is withheld from both
  the primary status values and LED temperature/humidity scenes.
- Display-output errors are reported and retried once per second. Hardware
  initialization failure aborts startup; it never silently enables simulation.
- Playlist settings, brightness and power survive reboots. Pause, temporary
  show/next commands and diagnostics are session controls, not persistent modes.
- Request bodies, scene count, text length and canvas size are bounded.
- Host tests exercise configuration/persistence, scheduler behavior, sensor and
  GPIO-adapter contracts, authentication and API integration. The native driver
  is tested here with injected adapters; live GPIO and systemd installation
  require the physical Pi.

See [hardware setup and primary sources](docs/HARDWARE.md) for driver protocol,
electrical constraints and physical acceptance checks. Upstream driver licensing
is separate from this application; review its provided license when bundling or
distributing the native dependency.

The [validation record](docs/VALIDATION.md) distinguishes host tests and browser
checks against the simulator from physical-Pi work still pending.
