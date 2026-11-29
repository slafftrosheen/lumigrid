# Validation — 2026-11-29

## Verified in the development environment

The complete Python suite passes: **73 tests**.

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
| Runtime and rendering | 17 | Monotonic rotation, large time jumps, pause/resume, live clock, night boundaries, blackout, diagnostics, pending geometry, stale/error samples, demo labels, Unicode text, transitions and PNG frames |
| API and CLI | 16 | Authentication, rejected cross-origin writes, validation, HTTP 409 conflicts, failed writes, bounded streamed bodies, PNG content, root refusal and read-only configuration checks |
| Native/sensor adapter contracts | 15 | Injected identity and GPIO objects, failed privilege drop, frame dimensions, VSync, brightness zero, duplicate-frame suppression, retry after failed swap, CRC/type failures and sensor reconnect |
| Legacy migration | 8 | Preference/argument conversion, unknown fields, account overrides, non-execution of argument strings, source preservation, exclusive output and source-size bounds |

The host used Python 3.12.14, FastAPI 0.141.1, Pydantic 2.13.4, Pillow 13.0.0
and Uvicorn 0.52.1. The test environment emits a Starlette/httpx deprecation
warning; it does not fail the tests. This environment is not the target Pi.

A Python wheel was built with `pip wheel --no-deps --no-build-isolation .`.
Inspection confirms the package includes the Python application, migration
module and all three local dashboard assets. A real local Uvicorn process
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

These checks exposed and led to fixes for an Add-scene button left disabled
after saving, and a DEMO label omitted on very short canvases. The latter has
a permanent Python regression test. The DOM harness cannot decode Node blob
URLs or verify browser layout; API tests separately decode the returned PNG.

## Not verified here

- Real Chromium layout, screenshots, mobile overflow and browser CSP behavior.
  The environment's Chromium wrapper has no executable behind it, and the
  Playwright browser download was denied. DOM execution is not a substitute
  for those visual checks.
- Installation through apt/systemd on Raspberry Pi OS Trixie ARM64.
- Building/importing the native extension on the target Pi.
- Actual GPIO timing, panel scan correctness, refresh rate, flicker, power
  delivery, adapter jumpers or native privilege dropping on a live matrix.
- Communication, accuracy or wiring of the physical FS400-SHT2X probe.

The service file was inspected with `systemd-analyze verify`; its only reported
issue was the expected missing installed interpreter under `/opt/` on this host.
This is a configuration parse check, not a running systemd deployment test.
Complete the commissioning steps in [HARDWARE.md](HARDWARE.md) on the actual Pi.
