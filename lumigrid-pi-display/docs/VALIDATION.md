# Validation — 2026-11-29

## Verified in the development environment

The complete Python suite passes: **245 tests** for version **0.4.0**, including
58 additional commissioning, profile-storage/API and apply-recovery tests.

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
| Configuration and persistence | 25 | Strict types, complete driver bounds, topology, I²C/E-pin conflicts, corrupt-file preservation, atomic replacement, racing revision writes, safe preview-only confirmation bypass, backward-compatible defaults and symlink/hardlink/special-file rejection |
| Mapper geometry | 13 | All six mapper types and composed pipelines, Remap placement/count/overlap/orientation, native multiplex dimensions, U/V/Stack topology, resource bounds and explicitly approximate split-panel outlines |
| Runtime and rendering | 21 | Rotation, pause/live clock, night boundaries, blackout, diagnostics, pending geometry, sensor staleness, Unicode/multiline text, transitions, PNG frames, blocked-output responsiveness and heartbeat recovery |
| Commissioning runtime and API | 24 | All eight sequence stages, exact physical-panel targets, rotated-panel PNG isolation, discarded/approximate target rejection, logical row/column movement, 20% cap, blackout/night cap, retained pause state, absolute expiry/cancel, active versus saved geometry, blocked-output responsiveness and sanitized nonfinite-input errors |
| API and CLI | 23 | Authentication, rejected cross-origin writes, validation, HTTP 409 conflicts, failed writes, bounded streamed bodies, PNG content, root refusal, root startup without root-owned locks, verified UID/GID drop, read-only checks and unhealthy-renderer readiness |
| Panel API and test rendering | 11 | Catalog completeness, authenticated draft validation/PNG, one/two-panel layouts, normalized older configs, unconfirmed preview versus saved hardware, separate active/saved state, bounded apply authority, orientation corners and gaps |
| Native/sensor adapter contracts | 20 | Injected identity and GPIO objects, full native-option forwarding, luminance before canvas creation, required patched binding, failed privilege drop, frame dimensions, VSync, brightness zero, duplicate-frame suppression, retry after failed swap, CRC/type failures and sensor reconnect |
| Managed hardware apply | 29 | Checkpoint seeding, exclusive queues, revision checks, successful/no-op/recovery restarts, rollback preserving scenes/display/calibration, healthy checkpoint adoption, per-job rollback snapshots, interruption after checkpoint advancement or config restoration, missing/corrupt evidence, shared file locks, newer edit/request preservation, native availability, file protections and redirect/proxy rejection |
| Panel profile storage and API | 25 | Separate atomic storage, strict models/normalization, full CRUD, stable IDs, casefold unique names, 16-profile cap, racing/stale revisions, invalid-file preservation, symlink/hardlink/special-file rejection, auth/origin/JSON boundaries, safe numeric errors and profile failures independent of display readiness |
| Installer and service contracts | 7 | Fixed service authority, root initialization/drop boundary, helper independence, bounded lifetime, argument/syntax validation, actual extracted Bash rollback functions on temporary files, restored units/caps/checkpoints and preserving active or queued jobs |
| Legacy migration | 8 | Preference/argument conversion, unknown fields, account overrides, non-execution of argument strings, source preservation, exclusive output and source-size bounds |
| Hotspot provisioning | 24 | Injected NetworkManager/radio responses; credential persistence, private-file protections, capability/country/subnet checks, deferred preparation, real-mode contract checks, rollback, complete disable, idempotency and bounded late-device readiness |
| Read-only network monitoring | 12 | Escaped names, active UUID/interface/address/mode matching, missing NetworkManager, malformed metadata, secret exclusion, cached snapshots and unknown versus disabled boot state |
| Network/diagnostics API | 3 | Authentication, failed network inspection leaving renderer readiness intact, report downloads excluding keys, scenes and raw error logs |

The host used Python 3.12.14, FastAPI 0.141.1, Pydantic 2.13.4, Pillow 13.0.0
and Uvicorn 0.52.1. The test environment emits a Starlette/httpx deprecation
warning; it does not fail the tests. This environment is not the target Pi.

A Python wheel was built with `pip wheel --no-deps --no-build-isolation .`.
Inspection confirms the package includes the Python application, migration,
hotspot, network, geometry, driver catalog, panel profiles and managed-apply modules, plus all
local dashboard assets. A real local Uvicorn process
started successfully; readiness, authenticated configuration/status and rendered
PNG requests were exercised.

## Browser checks for version 0.4

The shipped dashboard was exercised against an isolated local simulator using
real headless **Chromium 158.0.8127.0**. Eleven integration groups and three
focused checks passed, including:

- Keyboard selection/movement/rotation with retained focus, mouse dragging and
  touch dragging with grid snapping.
- Editor changes leaving the draft mapper, saved settings and active output
  untouched until **Use this layout**; server validation of the resulting draft.
- Overlap, canvas-fit, integer/blank-value, pixel-budget and all-hidden errors;
  reset and stale-editor handling without discarding work silently.
- Rectangular quarter-turn geometry and exact pure-Remap `n/e/s/w/x` round-trip;
  mirrored multi-stage pipelines retained with an explicit editor limitation.
- Profile creation, load, update/rename and deletion; text treated as text;
  backend/display-draft preservation and cleared hardware confirmation on load.
- A second profile writer producing HTTP 409, with the first tab's draft, name
  and notes retained through refresh and retry.
- Selected-panel automatic sequences, advancing stage/progress display,
  automatic completion and manual stop; approximate active layouts offering
  only whole-display targeting.
- A 390-pixel-wide mobile viewport with actual emulated touch input and no
  horizontal page overflow. Desktop and 390 × 844 mobile screenshots were
  inspected; no browser JavaScript errors were recorded.

Browser inspection exposed inherited icon stroke styling on the editor's SVG
text and edges. That is corrected and verified. Pending placement validation
also locks general configuration editing to prevent an apply request racing the
draft copy. These checks use a simulator and an emulated mobile viewport, not a
physical phone joined to the Pi hotspot. They are not a formal accessibility
conformance assessment.

## Retained checks from version 0.3

The previous release's real dashboard JavaScript was exercised against its
running API using a temporary jsdom harness. The following flows passed then;
they are historical evidence, not a claim that this harness was rerun for 0.4:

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
- A UI binding for every panel setting, all 25 multiplex choices, all six
  row-address methods and all six mapper types loaded from the real API.
- One-panel, two-horizontal, two-vertical and wall presets, including parallel
  versus V-mapped serial wiring and a single-output U-shaped wall.
- Rotated rectangular panels, real draft PNG responses, Remap helper entries,
  invalid-mapper feedback, persistence of the added driver options, capability
  gating and imported older files normalized through server validation.

An additional fixture-based DOM harness checked active/inactive hotspot states,
failed network queries with retained details, clipboard/manual-copy fallback,
tri-state boot status, the 32-scene cap, stalled preview treatment despite
successful PNG requests, and Pi/browser clock discrepancy and recovery. These
responses were fixtures; they do not establish physical AP operation.

Additional panel-apply DOM fixtures exercise save-before-apply revision
sequencing, reconnect, failed-start rollback/reload/review and a lost apply
acknowledgement without sending a duplicate apply request. A late terminal
result after the 270-second observation window clears the uncertainty, and an
unavailable/busy HTTP 409 is distinguished from a configuration revision conflict.
These are simulated
service outcomes, not a running systemd restart test.

For independent geometry verification in that release, the exact pinned upstream
`pixel-mapper.cc` and `multiplex-mappers.cc` were compiled into a temporary
**no-GPIO C++ oracle**. All 23 representative pipelines, 320000 individual pixel
placements, panel bounds/orientation metadata and 25 multiplex base dimensions
matched the Python geometry layer. This checks the actual native mapper
algorithms on the host; it does not compile or initialize the Python GPIO
extension or prove panel compatibility.

The `disable_busy_waiting` binding patch was applied to temporary copies of the
exact pinned originals. Both output hashes matched; a second application made
no changes; deliberate source drift was rejected before modifying either file.

These checks exposed and led to fixes for an Add-scene button left disabled
after saving, and a DEMO label omitted on very short canvases. The latter has
a permanent Python regression test. The expanded suite also catches a valid
multiline text scene failing single-line font measurement and a blocked driver
being incorrectly reported healthy. The DOM harness cannot decode Node blob
URLs or verify browser layout; API tests separately decode the returned PNG.

## Not verified here

- Other browser engines, a physical phone on the hotspot, or a formal
  accessibility conformance audit.
- Installation through apt/systemd on Raspberry Pi OS Trixie ARM64, or real
  managed restart/rollback and power-loss recovery on that Pi.
- Actual hotspot broadcasting, WPA2 association, DHCP leases, offline phone UI
  access, reboot persistence and recovery after physical network failures.
- Building/importing the native extension on the target Pi.
- Actual GPIO timing, panel scan correctness, refresh rate, flicker, power
  delivery, adapter jumpers or native privilege dropping on a live matrix.
- Communication, accuracy or wiring of the physical FS400-SHT2X probe.

The managed systemd definitions were inspected with `systemd-analyze verify`; their only reported
issues were the expected missing installed interpreter under `/opt/` on this host.
This is a configuration parse check, not a running systemd deployment test.
Complete the commissioning steps in [HARDWARE.md](HARDWARE.md) on the actual Pi.
Direct Wi-Fi commissioning is documented in [NETWORK.md](NETWORK.md).
Panel setup and apply behavior are documented in [PANELS.md](PANELS.md).

A dedicated GitHub Actions workflow now runs host tests on Python 3.11 and 3.13
for Pi-target changes. Local results above do not imply that GitHub-hosted jobs
have run or passed, and that workflow does not exercise ARM64, GPIO or a radio.
