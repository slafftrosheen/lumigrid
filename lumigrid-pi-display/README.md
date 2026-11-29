# LumiGrid Pi Display

A Raspberry Pi 4B display target for two rows of seven Joy‑IT LED‑Matrix01 panels and an FS400‑SHT2X temperature probe. The logical canvas is **448 × 128**. It alternates the local clock and temperature and exposes a LAN dashboard with a live framebuffer preview, rotation, colors, brightness, a night schedule, and a temporary panel test.

The renderer and web interface run separately. The renderer keeps the clock on screen if the probe goes offline, and keeps running if the web interface restarts. Settings are stored locally. The preview shows framebuffer content and reports brightness separately.

## Run without hardware

Use Python 3.11+ with Pillow and the DejaVu Sans Bold system font. On Raspberry Pi OS or Debian, install `python3-pil` and `fonts-dejavu-core`. From this directory, run these commands in separate terminals:

```sh
python3 display.py --simulate --demo-temperature 18.4
python3 web.py
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080). The simulator uses its own local `state/` and `runtime/` directories. Do not run a second renderer against the same runtime directory.

## Install on Raspberry Pi OS Lite 64-bit (Trixie)

1. Run `./install.sh` as your regular sudo-capable user. The installer builds and installs a pinned [matrix driver](https://github.com/hzeller/rpi-rgb-led-matrix) revision and the two services. It preserves existing settings and service environment files. If upgrading, it stops the services after building the new wheel. Restart them as shown below.
2. In `/boot/firmware/config.txt` enable `dtparam=i2c_arm=on` and disable on-board audio with `dtparam=audio=off`. Leave the GPIO serial port disabled because the controller uses GPIO15 for panel address E. If you previously enabled it, disable both the serial console and serial port in `raspi-config`. Reboot.
3. With power off, connect the controller's **Panel 1** output to the first panel's **IN** connector. Match the controller's E/GND jumpers to the [Joy‑IT pinout](https://joy-it.net/files/files/Produkte/RB-MatrixCtrl/RB-MatrixCtrl_Manual_2021-08-05.pdf). The documented LED‑Matrix01 uses E on connector pin 8 and ground on pin 4.
4. For an I²C probe with the documented FS400‑SHT2X tag, connect VCC to Pi 3.3 V, SDA to GPIO2 (physical pin 3), SCL to GPIO3 (physical pin 5), and GND to a Pi ground. Use a pass-through or accessible test points if needed. Leave **Panel 3** unused because its signals share GPIO2/3. Check for `40` on I²C bus 1 via `sudo i2cdetect -y 1` before starting the display.
5. Power the matrix directly from its 5 V distribution. Use the panel's documented power input and a shared signal ground. The controller terminal is for Pi power. The [panel datasheet](https://joy-it.net/en/products/LED-Matrix01) specifies 40 W maximum per panel, or 560 W total for 14 panels before headroom. Size and fuse the individual branches for the installed wiring and connectors.

Start and inspect:

```sh
sudo systemctl enable --now lumigrid-display-render lumigrid-display-web
sudo journalctl -u lumigrid-display-render -f
```

The dashboard is at `http://<pi-ip>:8080`. Use username `admin` and read the generated password with `sudo cat /etc/lumigrid-display/web.env`. Use it on a trusted LAN. HTTP Basic credentials travel without encryption over HTTP. For access beyond the trusted LAN, bind to loopback and use an HTTPS reverse proxy or an SSH tunnel. Allow time synchronization before using the clock. An isolated installation that must keep accurate time through a power loss needs an RTC or a reachable local time source.

## Commission the wall

The installer starts with a **single panel** profile. Verify color stripes, the upper-left marker, and the temperature reading using **Run panel test**. The test automatically expires after 30 seconds and is limited to at most 20% brightness.

Edit `/etc/lumigrid-display/hardware.env` with `sudoedit` for each stage. Restart the renderer after changing it.

| Stage | `DISPLAY_ARGS` |
| --- | --- |
| Single panel | `"--chain 1 --parallel 1 --show-refresh"` |
| Top row | `"--chain 7 --parallel 1 --show-refresh"` |
| Full display | `"--chain 7 --parallel 2 --show-refresh"` |
| Installed operation | `"--chain 7 --parallel 2"` |

Use the same orientation for all panels. Daisy-chain from **OUT** to **IN** along each row. The driver's regular map places **Panel 1** on top and **Panel 2** on the bottom. Use the numbered test tiles to verify order, orientation and scan across each seam. For the full wall, check refresh and flicker under load and measure voltage at the connectors of the farthest panels. Refresh logging, `--slowdown` and `--pwm-bits` are available for bench tuning. Initial defaults are GPIO slowdown 2 and 7 PWM bits. The software preview can be tested without the Pi. The driver, sensor and full wall need bench qualification on the target hardware.
