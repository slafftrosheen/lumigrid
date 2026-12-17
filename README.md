# LumiGrid

Local lighting control for an ESP32 LED node, with a device-hosted interface and a SvelteKit dashboard. The Raspberry Pi display target drives a HUB75 matrix wall for time and temperature.

**Compact Rev E** uses five addressable lanes and five hardware PWM channels on a 50 × 71 mm board. Use the `rev-e` environment for this PCB. The default `factory` image targets earlier 8 + 8 controllers with a PCA9685 and uses different pins.

### Hardware and enclosures

- [All current PCBs, Gerber ZIPs, assembly BOMs and CPLs](hardware/README.md)
- [Mini M1 and R2 hardware](hardware/mini/) with [enclosure prototypes](hardware/mini/cases/), [M1 firmware](LumigridLedNode/MINI_M1.md) and [R2 firmware](R2Remote/). The 40 A target requires physical qualification.

- [Compact and R10 enclosure drawings, prototype prints and fit reports](hardware/enclosures/README.md)
- [R10 Rev A handset electronics](hardware/remote-r10/README.md) · [PET panel](hardware/remote-r10/R10-panel.svg)
- [Public product site source](https://github.com/slafftrosheen/RFWS)

### Rev E prototype files

- [KiCad project and wiring](hardware/controller-rev-e/) · [Assembly guide](hardware/controller-rev-e/assembly/README.txt) · [Power and bench checks](hardware/controller-rev-e/POWER.md)
- JLCPCB uploads in order — [Gerbers and drills](hardware/controller-rev-e/LumiGrid-RevE-JLCPCB.zip) · [BOM](hardware/controller-rev-e/assembly/JLCPCB-BOM.csv) · [CPL](hardware/controller-rev-e/assembly/CPL.csv)
- [Firmware ZIP](hardware/controller-rev-e/LumiGrid-RevE-firmware.zip) · [Installation and Wi-Fi test](LumigridLedNode/REV_E.md)

Confirm JLCPCB part matches and rotations before assembly. Physical Wi-Fi, timing and full-load tests remain open.

### Documentation

- [First-time setup](docs/GETTING_STARTED.md)
- [Documentation index](docs/README.md)
- [Hardware and channel mapping](docs/LED_NODE.md)
- [API reference](docs/API_REFERENCE.md)
- [Source-backed audit](docs/SOURCE_OF_TRUTH.md)
- [Build and contribute](docs/CONTRIBUTING.md)
- [Firmware candidate 1.0.0-rc2 and bench acceptance](docs/FIRMWARE_RELEASE_CANDIDATE.md)
- [Hardware, playback, sync and UI polish — 2026-11-01](docs/qualification/2026-11-01-POLISH.md)
- [Power accounting and editor continuity — 2026-11-01, second batch](docs/qualification/2026-11-01-POWER-CONTINUITY.md)
- [Output recovery, cue admission and verified updates — 2026-11-01, third batch](docs/qualification/2026-11-01-RECOVERY-UPDATES.md)
- [Raspberry Pi matrix controller — clock, temperature and local web controls](lumigrid-pi-display/README.md)

## Projects in this repository

| Path | Responsibility |
| --- | --- |
| `LumigridLedNode/` | ESP-IDF firmware, PlatformIO environments and hardware validation scripts |
| [`hardware/controller/`](hardware/controller/) | KiCad board, wiring, fabrication, assembly and electrical review for prototype qualification |
| `firmware-ui/` | Firmware dashboard, commissioning tools, local guides and embedded HTML source |
| [`lumigrid-pi-display/`](lumigrid-pi-display/) | Raspberry Pi 4 matrix controller, scene playlist, sensor, simulator and local web controls |
| `docs/` | Shared current guides and historical evidence |
| `design/` | Shared visual tokens and component guidance |
| `scripts/` | Cross-project checks and documentation synchronization |

The firmware generates its compressed dashboard from `firmware-ui/embedded/dashboard.html`. This is separate from the SvelteKit dashboard.

From the firmware-ui folder run `npm ci`, then `npm run dev` (Node.js 20+). Run `python scripts/sync_documentation.py` from the repository root after changing firmware routes, limits or guides; add `--check` to detect drift. Web dev/build commands refresh the same bundle.

Historical reports under `docs/history/2026-10-21/` apply only to their recorded revisions. Source inspection, host tests, browser checks and physical measurements are distinct evidence.
