"""Recalculate the Rev B controller design screen. No external Python modules."""
import csv
import heapq
import json
import math
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PCB = (ROOT / "main.kicad_pcb").read_text(encoding="utf-8")
NET = (ROOT / "default.net").read_text(encoding="utf-8")


def check_parts():
    with (ROOT / "assembly/bom.csv").open(encoding="utf-8-sig") as file:
        bom = {ref: row for row in csv.DictReader(file) for ref in row["Designators"].split(", ")}
    expected = {
        "U1": "ESP32-WROOM-32UE-N16", "U8": "LMR51610YDBVR", "U9": "TPS61099DRVR",
        "U22": "TPTLV803EA46DCKR", "L1": "FHD4020S-8R2MT", "L2": "WIP252012P-2R2ML",
        "R81": "RT0603BRD0769K8L", "R82": "RT0603BRD0722K1L",
        "R83": "RT0603BRD0741K2L", "R84": "RT0603BRD0710KL",
    }
    for ref, mpn in expected.items():
        fp = PCB.split(f'(property "Reference" "{ref}"', 1)[1].split('\n\t)', 1)[0]
        comp = NET.split(f'(comp (ref "{ref}")', 1)[1].split('\n    )', 1)[0]
        if bom[ref]["MPN"] != mpn or f'(property "Mpn" "{mpn}"' not in fp or mpn not in comp:
            raise ValueError(f"{ref} part mismatch. Revisit the analysis.")
    for ref, value in zip(("R81", "R82", "R83", "R84"), ("69.8k", "22.1k", "41.2k", "10k")):
        if bom[ref]["Value"].split()[0] != value:
            raise ValueError(f"{ref} feedback divider mismatch")


def path(net, start, end):
    """Trace centerline only, F.Cu 70 um. Coordinates are KiCad millimeters."""
    graph = defaultdict(list)
    for segment in PCB.split("\n\t(segment\n")[1:]:
        s = segment.split("\n\t)", 1)[0]
        if f'(net "{net}")' not in s or '(layer "F.Cu")' not in s:
            continue
        def point(key):
            return tuple(map(float, re.search(r'\(' + key + r' ([^)]+)\)', s)[1].split()))
        a, b = point("start"), point("end")
        width = point("width")[0]
        if net == "VCC_5V" and {a, b} == {(43.138, 18.15), (43.138, 15.9)}:
            # The supervisor feed joins the vertical segment at y = 17.4.
            b = (43.138, 17.4)
            a = (43.138, 18.15)
        if net == "VCC_5V" and {a,b} == {(39.238,20.05),(33.754,14.566)}:
            a,b = (39.238,20.05),(38.98,19.792)
        length = math.dist(a, b)
        # 0.022 ohm mm^2/m is a warm copper assumption near 90 C.
        milliohms = 0.022 * length / (width * .070)
        for u, v in ((a, b), (b, a)):
            graph[u].append((v, length, milliohms))
    queue = [(0., start, 0.)]
    seen = set()
    while queue:
        r, node, length = heapq.heappop(queue)
        if node == end:
            return dict(length_mm=round(length, 2), resistance_mohm=round(r, 2))
        if node not in seen:
            seen.add(node)
            for other, mm, dr in graph[node]:
                heapq.heappush(queue, (r + dr, other, length + mm))
    raise ValueError(f"Trace path changed on {net}. Review the tap coordinates.")


def limits(top, bottom, low, high, leak):
    tol = .001 + 100 * .000025
    return [round(v * (1 + top * (1 + sign * tol) / (bottom * (1 - sign * tol)))
                  + sign * leak * top * (1 + sign * tol), 5)
            for v, sign in ((low, -1), (high, 1))]


def calculate():
    check_parts()
    paths = {
        "L1_to_ESP32": path("VCC_3V3", (26.15, 82.9), (4.91, 20.65)),
        "L1_to_R81": path("VCC_3V3", (26.15, 82.9), (14.475, 88.)),
        "R81_branch_to_U1": path("VCC_3V3", (15.338, 91.474), (4.91, 20.65)),
        "L1_to_U9": path("VCC_3V3", (26.15, 82.9), (43.975, 46.05)),
        "U9_to_U22": path("VCC_5V", (42.025, 46.7), (43.138, 19.1)),
    }
    v33 = limits(69800, 22100, .788, .812, .2e-9)
    v5 = limits(41200, 10000, .98, 1.03, 50e-9)
    release = 4.75
    cases = []
    # mA. U1 reservation, remaining direct 3V3 loads and entire 5V branch.
    for esp, other, aux in [(500, 25, 50), (600, 25, 100)]:
        boost = aux * 5.35 / (3.10 * .80)
        buck = esp + other + boost
        def drop(key, ma):
            return paths[key]["resistance_mohm"] * ma / 1e6
        # Treat the full path drop as uncompensated for the low-side screen.
        u1_low = v33[0] - drop("L1_to_ESP32", buck)
        u9_low = v33[0] - drop("L1_to_U9", buck)
        u22_low = v5[0] - drop("U9_to_U22", aux)
        l1_high = v33[1] + drop("L1_to_R81", buck)
        row = dict(esp_ma=esp, other_ma=other, aux_ma=aux,
                   boost_input_ma=round(boost, 2), buck_output_ma=round(buck, 2),
                   buck_reserve_ma=round(1000-buck, 2), u1_low_v=round(u1_low, 4),
                   u9_low_v=round(u9_low, 4), l1_high_v=round(l1_high, 4),
                   u22_low_v=round(u22_low, 4), release_margin_mv=round(1000*(u22_low-release), 1),
                   boost_ccm_peak_estimate_ma=round(boost+175, 2), inputs=[])
        if min(u1_low, u9_low) < 3.10 or l1_high > 3.6 or u22_low < release or v5[1] > 5.35:
            raise ValueError("Voltage screen failed")
        for vin in (5, 12, 24):
            # CCM estimate at minimum switching frequency, -20% L and extra 10% bias allowance.
            ripple = l1_high * (1-l1_high/vin) / (.935 * 8.2 * .8 * .9)
            peak = buck/1000 + ripple/2
            # 80% assumed buck efficiency, protected input after 0.5 V allowance.
            input_ma = buck * l1_high / (.8 * (vin-.5))
            row["inputs"].append(dict(vin=vin, logic_input_ma=round(input_ma, 1),
                                      buck_peak_a=round(peak, 3), ripple_pp_a=round(ripple, 3)))
            if buck >= 900 or peak >= 1.25 or boost+175 >= 800 or input_ma >= 1500:
                raise ValueError("Current screen failed")
        cases.append(row)
    return dict(model="Steady-load engineering screen only. See POWER.md for assumptions and bench gates.",
                buck_setpoint_v=round(.8*(1+69.8/22.1), 5), boost_setpoint_v=5.12,
                buck_divider_range_v=v33, boost_divider_range_v=v5,
                supervisor_release_screen_v=round(release, 5), paths=paths, cases=cases)


if __name__ == "__main__":
    print(json.dumps(calculate(), indent=2))
