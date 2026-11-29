# Migrating an existing LumiGrid Pi Display installation

The current package lives in `lumigrid-pi-display/`. The original standalone
`display.py`/`web.py` implementation, assets, installer and service definitions
are preserved together in `legacy/`.

An installation of the original software is not replaced automatically.
The old and current programs both use the LED GPIO and normally port 8080;
running them simultaneously can conflict. The current installer refuses to
proceed while either `lumigrid-display-render` or `lumigrid-display-web` is
active **or enabled**. The old program and its data stay available for rollback.

## Behavior that changes

The original deployment had separate renderer and web services. Its renderer
continued showing content during a web-service restart. The current version
uses one `lumigrid-matrix` process: **restarting that service also restarts the
display renderer**. The renderer runs independently of individual HTTP requests,
but it is not isolated from process failure or service restart.

The current version adds editable scene playlists, humidity/date/text scenes,
transitions, durable revision-checked settings, output controls and token-based
API access. An unavailable sensor is represented by unavailable-data placeholders;
the original program instead showed only the clock when temperature was absent.
The access token is newly generated; the old `admin` HTTP Basic password is not
imported. Simulator mode with a disabled sensor is the migration's initial state.

The hardware target remains the recorded Joy-IT LED-Matrix01 profile: 64 × 64
per panel and 448 × 128 for two rows of seven. An imported single-panel profile
remains single-panel; migration does not turn on fourteen panels automatically.

## Files and services

| Original installation | Current installation |
| --- | --- |
| `lumigrid-display-render.service` and `lumigrid-display-web.service` | `lumigrid-matrix.service` |
| `/opt/lumigrid-display` | `/opt/lumigrid-matrix` |
| `/var/lib/lumigrid-display/settings.json` | `/var/lib/lumigrid-matrix/config.json` |
| `/etc/lumigrid-display/hardware.env` | `panels`/`sensor` fields in current JSON |
| `/etc/lumigrid-display/web.env` | `/etc/lumigrid-matrix/environment`, with a new token |
| `lumigrid-render`/`lumigrid-web` accounts | `lumigrid` account |

The migration tool reads only the two explicitly supplied input files. It does
not read the old password, change service state, modify the original files or
overwrite an existing output file. Input files are bounded to 256 KiB and fully
validated before an output file is created. `DISPLAY_ARGS` is parsed as data
using `shlex`; it is never sourced or executed by a shell.

## 1. Prepare and convert settings

From the repository's current `lumigrid-pi-display/` directory, create the
development environment described in the main README. For example:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install .
```

If the existing web interface is in use, finish pending edits before taking the
copy. Run the converter with root access only because the original environment
file is normally mode 0600:

```bash
sudo .venv/bin/python -m lumigrid_matrix.migrate \
  --settings /var/lib/lumigrid-display/settings.json \
  --hardware-env /etc/lumigrid-display/hardware.env \
  --output /tmp/lumigrid-matrix-import.json
```

The command imports:

- Timezone, clock and temperature durations, and both scene colors.
- Normal brightness and all night-schedule settings.
- `--chain`, `--parallel`, `--slowdown`, `--pwm-bits`, `--i2c-bus` and
  `--show-refresh` from `DISPLAY_ARGS`.

Unknown settings or arguments fail explicitly. Explicit `--drop-user` and
`--drop-group` overrides also fail because service identities are not portable
between these deployments. If those options are present, inspect them, make a
copy of `hardware.env`, remove only the account overrides from that copy, and
pass the copy to the converter. Never edit the original just to satisfy import.

`--hardware-env` is optional. Without it, the converter uses the documented
default Joy-IT wall profile; it does not infer settings from the running Pi.

The output always has `panels.backend="simulator"`, `panels.confirmed=false`
and `sensor.backend="disabled"`. The imported I²C bus setting is retained for
later use, but migration does not open it. If the chosen output file already
exists, inspect it or choose another filename; the converter will not replace it.

## 2. Review, then stop the old installation

```bash
sudo .venv/bin/python -m lumigrid_matrix \
  --config /tmp/lumigrid-matrix-import.json --check-config
sudo cat /tmp/lumigrid-matrix-import.json
```

When ready to switch:

```bash
sudo systemctl disable --now lumigrid-display-render lumigrid-display-web
sudo bash install.sh --simulate --config /tmp/lumigrid-matrix-import.json
```

The installer creates the current service, settings and a new random control
token. It leaves `/opt/lumigrid-display`, `/etc/lumigrid-display`,
`/var/lib/lumigrid-display`, the original service definitions and accounts intact.
If a current `/var/lib/lumigrid-matrix/config.json` already exists, the installer
preserves it; `--config` is used only when seeding an absent configuration.
Do not assume rerunning the command replaces current settings.

Read the new access token locally with:

```bash
sudo cat /etc/lumigrid-matrix/environment
```

Open `http://<pi-ip>:8080`, enter that token, and verify the imported scene and
brightness settings in the simulator.

## 3. Enable verified hardware explicitly

Follow [HARDWARE.md](HARDWARE.md) for boot settings and commissioning. Confirm
the probe's physical interface before selecting the SHT2x sensor. Check the
panel/adapter settings and start with a single panel before restoring the full
wall profile.

```bash
sudo systemctl stop lumigrid-matrix
sudoedit /var/lib/lumigrid-matrix/config.json
sudo bash install.sh --hub75
```

In that JSON, set the verified `panels` values, then `panels.backend="hub75"`
and `panels.confirmed=true`. Select `sensor.backend="sht2x"` only for a confirmed
direct I²C SHT2x probe. Hardware initialization and sensor values still require
bench checks; importing a configuration does not establish physical compatibility.

## Returning to the original implementation

First stop and disable the current service, then restart the preserved original
services. Never enable both sets simultaneously:

```bash
sudo systemctl disable --now lumigrid-matrix
sudo systemctl enable --now lumigrid-display-render lumigrid-display-web
```

This uses the original installation and its unchanged settings/password.
If those original service definitions were removed separately, consult
`legacy/README.md` and its original installer before restoring them. The current
uninstaller also preserves current state if a later return is needed.
