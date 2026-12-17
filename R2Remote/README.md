# R2 A0 engineering firmware

Only for [R2 hardware](../hardware/mini/README.md). Never flash this on R10, Rev E or M1. Compile with PlatformIO from R2Remote using `pio run -e mini-r2`. The 8 MB ESP32-WROOM-32UE build uses ESP-IDF, a provisional ST7789 panel and the GPIO map in the hardware review. The supplied offline build leaves Wi-Fi disabled. It starts at zero brightness and displays OFFLINE. USB-C charges only. Use a 3.3 V service fixture on TP1–TP6 for programming. Connect the actual antenna before enabling the radio.

## Optional isolated bench network

For a private build, define R2_SSID, R2_PASS and R2_IP as quoted string macros in src/local.h. R2_IP is the M1 station IPv4 address. This ignored file and any resulting credential-bearing firmware must stay private. Use a dedicated test network. Art-Net has no application authentication or confirmation of output state. The WLAN label only indicates a local connection.

On the M1, set the Art-Net receiver on, global universe start to 0 and the individual channel patches to universe 1. Disable other sources and competing zone patches. Select A1 wash mode 0, starting at slot 1 (RGB with slot 4 reserved for white). P1 uses slot 5. R2 sends unicast ArtDMX to UDP 6454 at up to 20 Hz. Slot 6 pads the packet. R2 owns both outputs while transmitting. Verify with a packet capture and logic probes first. Confirm the configured receiver timeout and fallback before enabling any load. Loss of signal can expose a previous scene.

Choose A1 or P1 with its dedicated button. Turn to adjust by two points per nominal detent. Press the encoder for one of four A1 colors or to mute and restore P1. Hold both keys to set both commands to zero. This is a soft command. Provide independent physical isolation. The front render shows an illustrative UI. Firmware displays channel, level, preset or mute, and network status. No two-way pairing, battery gauge, sleep policy, installation provisioning or sensor fault handling is implemented.

## Checks

Compile and run test/controls.cpp with C++17 for packet, color, mute, clamp and zero-state tests. Check screen color order, inversion, flex orientation, LED current, fast dial response during redraws, switch debounce, brownouts and charger/pack behavior on samples. Battery protection and the charger NTC circuit must work independently of software.
