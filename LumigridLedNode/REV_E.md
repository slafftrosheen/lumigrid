# LumiGrid Compact Rev E · 1.0.0-rev-e.1

**Bench candidate for the 8 MB ESP32-WROOM-32UE-N8.** Use the external antenna. Keep loads disconnected for the first boot. The normal factory environment targets the earlier PCB. Its GPIO assignment is incompatible.

## First installation on blank Rev E hardware

Use the four files in the firmware ZIP. Check SHA256SUMS after extraction. Connect a 3.3 V UART to the service pads with common ground and crossed RX/TX. Use a current-limited board supply. Enter the ESP32 serial loader by holding BOOT low during reset. Substitute the actual port below. This example uses esptool 4.5.1.

```sh
python -m esptool --chip esp32 --port PORT --baud 115200 write_flash --flash_mode dio --flash_freq 40m --flash_size 8MB 0x1000 bootloader.bin 0x8000 partitions.bin 0xd000 ota_data_initial.bin 0x10000 firmware.bin
```

Release BOOT and reset. Confirm the application reports revision E and version 1.0.0-rev-e.1. Complete local Wi-Fi provisioning and administrator setup. Do not initialize OTA metadata on an installed unit. Use only a Rev E application image for subsequent OTA updates. The application preflight checks the project name `lumigrid_rev_e`. It cannot protect against a wrong serial flash or an earlier image already installed in a rollback slot.

## Output setup

In Hardware, enable the populated ports and set the actual pixel counts, color order, PWM full-load power and limits. Save as an administrator. Use RGB or GRB for WS2812 and RGBW or GRBW for SK6812. Each lane supports up to 256 pixels. Power strips separately with common ground. The software power model cannot replace wiring protection or current limits.

| Outputs | GPIO in order | Stored IDs | Driver |
|---|---|---|---|
| A1–A5 | 16, 4, 17, 18, 19 | 0–4 | Five parallel RMT transmitters |
| P1–P5 · R G B WW CW | 23, 26, 27, 32, 33 | 8–12 | Five LEDC channels, 1 kHz, 12 bits |
| PWM inhibit | 25 | — | HIGH disables all MOSFET drivers |
| Shield | 21, 22, 13, 14 | — | SDA, SCL, two spare GPIOs |

IDs 5–7 and 13–15 stay disabled to preserve scene and network numbering. The shield also has input-only pins 34, 35, 36 and 39. The Rev E output driver does not initialize an I²C expander.

The Wi-Fi task runs on CPU0. CPU1 allocates the five priority-3 RMT channels with IRAM-safe interrupt handling. The hardware PWM timer continues driving the previous values during each pixel transfer. A successful transfer permits the next duty update. The two output types do not have a guaranteed common edge. The PWM inhibit does not cut power to addressable LEDs.

## Bench verification over Wi-Fi

1. Use an isolated test network, logic probes or current-limited dummy loads. Stop live sources and automatic tests. Configure and arm the node using its normal controls. Use the maximum pixel counts with logic probes for the worst-case timing run. The controller must be connected by Wi-Fi.
2. Set the environment variable `LUMIGRID_TOKEN` to an installer or admin session token. Use a trusted isolated network because the device API uses HTTP. In the ZIP directory run `python check_rev_e_wifi.py NODE_IP` for a read-only pin and peripheral check.
3. With the setup safe to energize, run `python check_rev_e_wifi.py NODE_IP --bench`. From the source tree the script is in `scripts/`. It requests the hardware coexistence effect at brightness 16/255 for at most 30 seconds. PWM pulses can draw the full instantaneous load current. The script polls status and diagnostics over Wi-Fi, then requests blackout and checks inhibit. Disconnect the bench load if communication is lost.
4. Save the output. The script checks counter deltas, completed symbols, timing faults and changing duty readbacks on every PWM channel. The factory effect targets 25 frames/s. A telemetry pass alone cannot confirm correct data on the wire. Use a logic analyzer to verify five pixel streams against the patterns in FactoryEffects.cpp, five independent 1 kHz outputs and correct inhibit timing. Repeat under sustained traffic, Wi-Fi reconnects, flash operations, reset and full application workloads. Check the rails during transmit bursts. Qualify maximum loads and temperatures separately before production.

## Rebuild and regression

Use Node with the locked dashboard dependencies installed in `lumigrid-lander-main`. Run `pio run -e rev-e` in `LumigridLedNode` with PlatformIO and espressif32 6.7.0. If Git converted the managed dependencies to CRLF, build in a clean source copy excluding `.pio` and `managed_components` so ESP-IDF restores dependencies from the lock file. Preserve the sibling dashboard and docs directories. Never substitute the default environment.

Run `python scripts/test_rev_e.py` with a C++17 host compiler, then `python scripts/test_output_drivers.py` for earlier boards. These tests use simulated peripheral boundaries. The built firmware still requires physical Wi-Fi, timing and power verification.
