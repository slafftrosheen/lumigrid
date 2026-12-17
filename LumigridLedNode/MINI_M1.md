# M1 + P40 bench profile

Build in LumigridLedNode using `pio run -e mini-m1` after installing the locked firmware-ui dependencies with npm ci. Use a clean checkout and let ESP-IDF restore the locked managed components if the local dependency copy fails validation. Follow the [hardware wiring and release gates](../hardware/mini/README.md). Use the 8 MB ESP32-WROOM-32UE-N8. Attach the antenna. Keep loads disconnected during programming and initial setup.

The M1 uses the LEDC and RMT implementation shared with Rev E. Firmware reports M1 and identifies OTA images by lumigrid_mini_m1. Only ID 0 (A1, GPIO16) and ID 8 (P1, GPIO23, LEDC at 1 kHz) are available. GPIO25 HIGH inhibits the driver. The other fourteen stored IDs are unavailable. Do not select factory, rev-e or the R2 project. They target different hardware.

Program only the matching files for the first installation. Use a 3.3 V isolated UART and a protected board supply. J5 is unpopulated. Cross TX and RX, connect the logic reference and do not backfeed power. Hold BOOT during reset for the serial loader. Use the PlatformIO upload target for the selected board. On blank M1 flash the bootloader, partition table, initial OTA data and app start at 0x1000, 0x8000, 0xd000 and 0x10000 respectively. Do not initialize OTA data during a field update. The inherited LittleFS partition uses the existing 0x82 subtype and triggers an IDF naming warning. The partition-budget validator checks the existing layout. Serial programming bypasses OTA identity checks.

Use the [R2 bench configuration](../R2Remote/README.md) for a one-way unicast control trial. The local factory coexistence effect is a separate test. The Rev E five-lane Wi-Fi script is unsuitable for M1. Check both pins on a scope with Wi-Fi active, boot, reset, dropped packets, lost J7 connections and brownouts. The application cannot measure terminal current, provide a guaranteed disconnect or qualify the 40 A target.

For the host test set TEST_MINI_M1=1 and run `python scripts/test_rev_e.py` with a C++17 compiler. Unset the variable to test Rev E. The simulation tests 1,000 mixed frames, boot inhibit, unavailable IDs, output faults, recovery and stop.
