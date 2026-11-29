# Validation — 2026-11-29

## Verified in the development environment

The complete Python suite passes: **117 tests** for version **0.2.0**.

```bash
cd lumigrid-pi-display
python3 -m unittest discover -s tests -v
python3 -m compileall -q lumigrid_matrix
bash -n install.sh uninstall.sh
node --check lumigrid_matrix/web/app.js
git diff --check
python3 -m lumigrid_matrix --config config/defaults.json --check-config
```

| Area | Tests | Evidence |
| --- | ---: | --- |
| Configuration and persistence | 17 | Strict types, bounds, topology, I²C conflicts, corrupt-file preservation, atomic replacement, racing revision writes, default profile consistency |
| Runtime and rendering | 21 | Rotation, pause/live clock, night boundaries, blackout, diagnostics, pending geometry, sensor staleness, Unicode/multiline text, transitions, PNG frames, blocked-output responsiveness and heartbeat recovery |
| API and CLI | 17 | Authentication, rejected cross-origin writes, validation, HTTP 409 conflicts, failed writes, bounded streamed bodies, PNG content, root refusal, read-only checks and unhealthy-renderer readiness |
| Native/sensor adapter contracts | 15 | Injected identity and GPIO objects, failed privilege drop, frame dimensions, VSync, brightness zero, duplicate-frame suppression, retry after failed swap, CRC/type failures and sensor reconnect |
| Legacy migration | 8 | Preference/argument conversion, unknown fields, account overrides, non-execution of argument strings, source preservation, exclusive output and source-size bounds |
| Hotspot provisioning | 24 | Injected NetworkManager/radio responses; credential persistence, private-file protections, capability/country/subnet checks, deferred preparation, real-mode contract checks, rollback, complete disable, idempotency and bounded late-device readiness |
| Read-only network monitoring | 12 | Escaped names, active UUID/interface/address/mode matching, missing NetworkManager, malformed metadata, secret exclusion, cached snapshots and unknown versus disabled boot state |
| Network/diagnostics API | 3 | Authentication, failed network inspection leaving renderer readiness intact, report downloads excluding keys, scenes and raw error logs |

The host used Python 3.12.14, FastAPI 0.141.1, Pydantic 2.13.4, Pillow 13.0.0
and Uvicorn 0.52.1. The test environment emits a Starlette/httpx deprecation
warning; it does not fail the tests. This environment is not the target Pi.

A Python wheel was built with `pip wheel --no-deps --no-build-isolation .`.
Inspection confirms the package includes the Python application, migration,
hotspot and network modules and all three local dashboard assets. A real local Uvicorn process
started successfully; readiness, authenticated configuration/status and rendered
PNG requests were exercised.

The real dashboard JavaScript was also exercised against the running API using
a temporary jsdom harness. These flows passed:

- Rejected key, successful login, connected state and the 7 × 2 preview grid.
- Pause, next scene, brightness save and persistent settings.
- Add a text scene immediately after saving; save/show Cyrillic content.
- Start a timed diagnostic and return to normal output automatically.
- A second writer changes config; stale save preserves the first tab's draft.
- Explicit reload and saving geometry while active geometry stays unchanged.
- Network/diagnostics authentication and the host's actual unavailable/not-configured
  network result while the controller remains connected.
- Scene duplication with a new ID, persisted reordering/deletion and keyboard
  focus recovery.
- Downloading the actual diagnostics report through the UI, with no saved
  configuration, scene content or test access key in its JSON.

An additional fixture-based DOM harness checked active/inactive hotspot states,
failed network queries with retained details, clipboard/manual-copy fallback,
tri-state boot status, the 32-scene cap, stalled preview treatment despite
successful PNG requests, and Pi/browser clock discrepancy and recovery. These
responses were fixtures; they do not establish physical AP operation.

These checks exposed and led to fixes for an Add-scene button left disabled
after saving, and a DEMO label omitted on very short canvases. The latter has
a permanent Python regression test. The expanded suite also catches a valid
multiline text scene failing single-line font measurement and a blocked driver
being incorrectly reported healthy. The DOM harness cannot decode Node blob
URLs or verify browser layout; API tests separately decode the returned PNG.

## Not verified here

- Real Chromium layout, screenshots, mobile overflow and browser CSP behavior.
  The environment's Chromium wrapper has no executable behind it, and the
  Playwright browser download was denied. DOM execution is not a substitute
  for those visual checks.
- Installation through apt/systemd on Raspberry Pi OS Trixie ARM64.
- Actual hotspot broadcasting, WPA2 association, DHCP leases, offline phone UI
  access, reboot persistence and recovery after physical network failures.
- Building/importing the native extension on the target Pi.
- Actual GPIO timing, panel scan correctness, refresh rate, flicker, power
  delivery, adapter jumpers or native privilege dropping on a live matrix.
- Communication, accuracy or wiring of the physical FS400-SHT2X probe.

Both service files were inspected with `systemd-analyze verify`; their only reported
issues were the expected missing installed interpreter under `/opt/` on this host.
This is a configuration parse check, not a running systemd deployment test.
Complete the commissioning steps in [HARDWARE.md](HARDWARE.md) on the actual Pi.
Direct Wi-Fi commissioning is documented in [NETWORK.md](NETWORK.md).

A dedicated GitHub Actions workflow now runs host tests on Python 3.11 and 3.13
for Pi-target changes. Local results above do not imply that GitHub-hosted jobs
have run or passed, and that workflow does not exercise ARM64, GPIO or a radio.
