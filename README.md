# LumiGrid

Local lighting control for an ESP32 LED node, with a device-hosted interface and a SvelteKit dashboard. The Raspberry Pi display target drives a HUB75 matrix wall for time and temperature.

The firmware implements eight addressable lanes (WS2812 RGB or SK6812 RGBW), eight independent PCA9685 PWM channels, saved scenes, timelines, cue lists, Art-Net/sACN input and optional node synchronization. These are implemented capabilities, not a claim that every hardware combination has been bench-certified.

- [First-time setup](docs/GETTING_STARTED.md)
- [Documentation index](docs/README.md)
- [Hardware and channel mapping](docs/LED_NODE.md)
- [Compact Rev C controller and JLCPCB files](hardware/controller-rev-c/) · [Common PSU ground and new J3 pinout](hardware/controller-rev-c/#field-wiring) · [Five-board BOM](hardware/controller-rev-c/five-board-bom.csv)
- [Compact Rev B controller, screw terminals and JLCPCB files](hardware/controller-rev-b/) · [Power analysis and first-article tests](hardware/controller-rev-b/POWER.md)
- [Compact Rev A controller PCB, assembly A.1 and prototype files](hardware/controller/) · [Wi-Fi power budget and bench checks](hardware/controller/POWER.md)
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
| `lumigrid-lander-main/` | Public site, docs reader, operator dashboard and embedded HTML source |
| [`lumigrid-pi-display/`](lumigrid-pi-display/) | Raspberry Pi 4 matrix controller, scene playlist, sensor, simulator and local web controls |
| `docs/` | Shared current guides and historical evidence |
| `design/` | Shared visual tokens and component guidance |
| `scripts/` | Cross-project checks and documentation synchronization |

The firmware generates its compressed dashboard from `lumigrid-lander-main/embedded/dashboard.html`. This is separate from the SvelteKit dashboard.

From the web project run `npm ci`, then `npm run dev` (Node.js 20+). Run `python scripts/sync_documentation.py` from the repository root after changing firmware routes, limits or guides; add `--check` to detect drift. Web dev/build commands refresh the same bundle.

Historical reports under `docs/history/2026-10-21/` apply only to their recorded revisions. Source inspection, host tests, browser checks and physical measurements are distinct evidence.
