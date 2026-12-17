# LED node hardware contract

**Mini M1** uses the dedicated `mini-m1` build. A1 is GPIO16, P1 is GPIO23 and GPIO25 HIGH inhibits PWM. See the [M1 bench guide](https://github.com/slafftrosheen/lumigrid/blob/main/LumigridLedNode/MINI_M1.md) and [R2 remote](https://github.com/slafftrosheen/lumigrid/tree/main/R2Remote). Use only matching firmware.

Controller profiles target an ESP32 with 8 MB flash. Check the PCB revision before programming.

## Compact Rev E

Build with `pio run -e rev-e`. A1–A5 use GPIO16, 4, 17, 18 and 19. P1–P5 use GPIO23, 26, 27, 32 and 33. GPIO25 HIGH inhibits PWM. GPIO21 and GPIO22 remain available for shield I²C. The device retains 16 configuration slots for compatibility. Only indices 0–4 and 8–12 can be enabled. See the [Rev E wiring and assembly files](https://github.com/slafftrosheen/lumigrid/tree/main/hardware/controller-rev-e).

## Earlier 8 + 8 boards

The `factory` environment exposes A1–A8 and P1–P8 with an external PCA9685.

| Output | GPIO / interface |
| --- | --- |
| A1 | GPIO16 |
| A2 | GPIO4 |
| A3 | GPIO17 |
| A4 | GPIO18 |
| A5 | GPIO19 |
| A6 | GPIO23 |
| A7 | GPIO26 |
| A8 | GPIO27 |
| PCA9685 SDA / SCL | GPIO21 / GPIO22 |
| PCA9685 address | `0x55` (A0, A2, A4 high) |
| Active-low /OE | GPIO25 |

WS2812 accepts RGB/GRB; SK6812 accepts RGBW/GRBW. `MAX_FIXTURE_PIXELS` is 256. Topology admission also checks memory: a schema maximum does not promise every combination or fixed frame rate. Addressable output uses RMT; legacy SPI enum entries are not a supported new hardware family.

PWM outputs are independent dimmers. Compound RGB/RGBW fixture values remain for migration, not new configurations. Indices 0–7 mean A1–A8; 8–15 mean P1–P8. Group masks use those positions.

## Electrical boundaries

Early board safety holds /OE high and addressable data low. PWM enable depends on initialization and safe output state. Board flags report **no physical E-stop input** and **no addressable power gate**. Software blackout does not disconnect strip power.

Supply ratings, voltage, wiring, fusing, level conversion and environmental suitability must be established for the actual assembly. Power telemetry is modeled; see [configuration](CONFIGURATION.md).

Sources: `LumigridLedNode/components/board/include/lg_board_pins.hpp`, `board/BoardOutputSafety.cpp`, `config/include/OutputCapabilities.hpp`, `config/include/SignageTypes.hpp`, and `output/`.
