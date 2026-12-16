"""Recalculate the Rev E controller design screen. No external Python modules."""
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
        "Q9": "TPMV100EPAR", "U6": "74AHCT245PW",
        **{f"Q{i}": "NTMFS5C670NLT1G" for i in range(1,6)},
        "U1": "ESP32-WROOM-32UE-N8", "U8": "LMR51610XDBVR", "U9": "TPS61023DRLR",
        "U22": "TPTLV803EA46DCKR", "L1": "NR5040S220MT", "L2": "WIP252012P-1R0ML",
        "R81": "RT0603BRD0769K8L", "R82": "RT0603BRD0722K1L",
        "R83": "RT0603BRD0775KL", "R84": "RT0603BRD0710KL",
    }
    for ref, mpn in expected.items():
        fp = PCB.split(f'(property "Reference" "{ref}"', 1)[1].split('\n\t)', 1)[0]
        comp = NET.split(f'(comp (ref "{ref}")', 1)[1].split('\n    )', 1)[0]
        if bom[ref]["MPN"] != mpn or f'(property "Mpn" "{mpn}"' not in fp or mpn not in comp:
            raise ValueError(f"{ref} part mismatch. Revisit the analysis.")
    for ref, value in zip(("R81", "R82", "R83", "R84"), ("69.8k", "22.1k", "75k", "10k")):
        if bom[ref]["Value"].split()[0] != value:
            raise ValueError(f"{ref} feedback divider mismatch")


def path(net, start, end):
    """Trace forward resistance from KiCad centerlines and plated barrels."""
    graph = defaultdict(list)
    def connect(a,b,l,r):
        graph[a].append((b,l,r))
        graph[b].append((a,l,r))
    for segment in PCB.split("\n\t(segment\n")[1:]:
        s = segment.split("\n\t)", 1)[0]
        if f'(net "{net}")' not in s:
            continue
        def point(key):
            return tuple(map(float, re.search(r'\(' + key + r' ([^)]+)\)', s)[1].split()))
        layer = re.search(r'\(layer "([^"]+)"', s)[1]
        a, b = point("start"), point("end")
        width = point("width")[0]
        length = math.dist(a,b)
        connect((*a,layer),(*b,layer),length,.022*length/width/(.070 if layer in ("F.Cu","B.Cu") else .035))
    for via in PCB.split("\n\t(via\n")[1:]:
        s = via.split("\n\t)", 1)[0]
        if f'(net "{net}")' not in s:
            continue
        xy=tuple(map(float, re.search(r'\(at ([^)]+)\)',s)[1].split()))
        connect((*xy,"F.Cu"),(*xy,"In2.Cu"),1.25,.022*1.25/(math.pi*.30*.020))
    start=(*start,"F.Cu")
    end=(*end,"F.Cu")
    queue = [(0.,start,0.)]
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
        "L1_to_ESP32": path("VCC_3V3", (41.5,42.65), (4.91,46.75)),
        "L1_to_R81": path("VCC_3V3", (41.5,42.65), (36.2,30.975)),
        "L1_to_U9": path("VCC_3V3", (41.5,42.65), (43.5,8.34)),
        "U9_to_U22": path("VCC_5V", (42.5,6.86), (43.4875,17.5)),
    }
    v33 = limits(69800, 22100, .788, .812, .2e-9)
    v5 = limits(75000, 10000, .580, .610, 50e-9)
    release = 4.75
    cases = []
    # mA. U1 reservation, remaining direct 3V3 loads and entire 5V branch.
    for esp, other, aux in [(500, 25, 50), (600, 25, 100), (600, 45, 110)]:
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
                   inputs=[])
        if min(u1_low, u9_low) < 3.10 or l1_high > 3.6 or u22_low < release or v5[1] > 5.35:
            raise ValueError("Voltage screen failed")
        for vin in (5, 12, 24):
            # CCM estimate at minimum switching frequency, -20% L and extra 10% bias allowance.
            ripple = l1_high * (1-l1_high/vin) / (.340 * 22 * .8 * .9)
            peak = buck/1000 + ripple/2
            # 80% assumed buck efficiency, protected input after 0.5 V allowance.
            input_ma = buck * l1_high / (.8 * (vin-.5))
            # Duty estimate with 0.168 ohm L1 DCR at room temperature,
            # typical TI high/low switch resistances and 0.5 V input loss.
            i = buck/1000
            duty = (l1_high + i*(.168+.36))/(vin-.5-i*(.70-.36))
            row["inputs"].append(dict(vin=vin, logic_input_ma=round(input_ma, 1),
                                      duty_estimate=round(duty,4), buck_peak_a=round(peak, 3), ripple_pp_a=round(ripple, 3)))
            if buck >= 900 or peak >= 1.25 or input_ma >= 1500:
                raise ValueError("Current screen failed")
        cases.append(row)
    return dict(model="Steady-load engineering screen only. See POWER.md for assumptions and bench gates.",
                buck_setpoint_v=round(.8*(1+69.8/22.1), 5), boost_pwm_nominal_v=5.0575, boost_pfm_typical_v=5.1085,
                buck_divider_range_v=v33, boost_divider_range_v=v5,
                supervisor_release_screen_v=round(release, 5), paths=paths, cases=cases)


if __name__ == "__main__":
    print(json.dumps(calculate(), indent=2))
