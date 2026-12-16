# Rev E purchasing

[1,000 sets including antennas](LumiGrid-E-1000-with-antennas.csv) · [1,000 PCB sets only](LumiGrid-E-1000.csv) · [1% extra SMT and antennas](LumiGrid-E-1000-plus1pct-SMT-with-antennas.csv) · [Five pilots with antennas](LumiGrid-E-5-pilot-with-antennas.csv)

These two-column files hold LCSC batch quantities. Use the separate single-board assembly BOM and placement file for assembly. The fitted socket is included. The future shield, its mating pins, PCB, assembly, testing, enclosure, wires, shipment, duty and VAT are excluded.

| Build | USD | EUR | EUR each |
|---|---:|---:|---:|
| 5 including antennas | 60.68 | 56.42 | 11.28 |
| 100 including antennas | 805.80 | 749.30 | 7.49 |
| 1,000 fitted | 6,824.10 | 6,345.64 | 6.35 |
| 1,000 including antennas | 7,100.60 | 6,602.75 | 6.60 |
| 1,000 including antennas and 1% extra SMT before pack rounding | 7,164.12 | 6,661.82 | 6.66 |

The [15 December 2026 LCSC snapshot](price-audit.csv) holds exact codes, links, price tiers, immediate inventory and order multiples. All 38 codes covered the batch at capture. C5252682 had 4,330 for 4,000 required. C701345 had 1,315 for 1,000. Recheck both before committing. The C30926 quantity is deliberately 8,000 for 7,000 fitted because of the price break. ANT1 is a loose external accessory. Confirm mating, antenna gain, regulatory suitability and placement in the box.

The calculation uses the same [ECB reference](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) assumption as Rev D, 1.0754 USD/EUR. Run `python check_order.py --usd-per-eur 1.0754` from the hardware folder to verify against [saved tiers](price-tiers.csv). See [sensitivity](scenarios.csv) for list pricing and extra SMT allowances. With the antenna and without promotions, the 1,000-unit estimate is €6.69 each. This is a dated estimate. No inventory is reserved.

Compared with Rev D at 1,000 units, the PCA9685 saves $1,649.40, three fewer output switches save $568.80 and the smaller field blocks save $294.60. One fewer driver saves $48.40 after repricing. The female header adds $78.20. With passive changes, total savings are $2,502.70 or about €2,327.23 for the batch.

