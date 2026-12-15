"""Audit Rev B plotted artwork and estimate PWM loop resistance.
Run with KiCad Python and the dependencies listed in POWER.md.
This is a steady DC approximation. It cannot certify thermal performance.
"""

from pathlib import Path
import gerbonara as gb
import collections, os

root = Path(__file__).resolve().parent
if not __debug__:
    raise RuntimeError("Enable Python assertions for audit checks")
from shapely import Point, LineString, Polygon, STRtree, union_all, get_parts
import pcbnew as k
import re, csv, json, math

b = k.LoadBoard(str(root / "main.kicad_pcb"))


def pos(p):
    return (p.x / 1e6, -p.y / 1e6)


fab = root / "fabrication"
report = {}


def primitives(name):
    g = gb.GerberFile.open(fab / ("main-" + name + ".gbr"))
    for obj in g.objects:
        for pr in obj.to_primitives(unit=gb.MM):
            assert pr.polarity_dark
            typ = type(pr).__name__
            if typ == "Circle":
                yield Point(pr.x, pr.y).buffer(pr.r, quad_segs=32)
            elif typ == "Line":
                yield LineString([(pr.x1, pr.y1), (pr.x2, pr.y2)]).buffer(
                    pr.width / 2, quad_segs=32
                )
            else:
                poly = pr.to_arc_poly()
                assert not any(poly.arc_centers)
                if len(poly.outline) >= 3:
                    yield Polygon(poly.outline).buffer(0)


copper = []
trees = []


def measure(g):
    t = STRtree(g)
    return min(
        g[i].distance(g[j])
        for i, j in t.query(g, predicate="dwithin", distance=3).T
        if i < j
    )


for name in ["F_Cu", "In1_Cu", "In2_Cu", "B_Cu", "F_Mask", "B_Mask"]:
    parts = list(get_parts(union_all(list(primitives(name)))))
    print(name, len(parts), flush=True)
    if name.endswith("Mask"):
        report[name + "_opening_count"] = len(parts)
        report[name + "_smallest_separate_web_mm"] = round(measure(parts), 5)
        if name == "F_Mask":
            mask = union_all(parts)
    else:
        trees.append(STRtree(parts))
        copper.append(parts)
        if len(parts) > 1:
            report[name + "_min_gap_between_islands_mm"] = round(measure(parts), 5)
parent = {}


def find(i):
    if i not in parent:
        parent[i] = i
    if parent[i] != i:
        parent[i] = find(parent[i])
    return parent[i]


holes = []
tool = {}
pins = []
vias = []
for t in b.GetTracks():
    if isinstance(t, k.PCB_VIA):
        xy = pos(t.GetPosition())
        holes.append((*xy, t.GetDrillValue() / 1e6))
        vias.append(
            (Point(xy).distance(mask) - t.GetDrillValue() / 2e6, t.GetNetname(), xy)
        )
for f in b.GetFootprints():
    for pad in f.Pads():
        xy = pos(pad.GetPosition())
        if pad.GetDrillSize().x:
            holes.append((*xy, pad.GetDrillSize().x / 1e6))
        if pad.GetNetname() and pad.GetNumber():
            pins.append((f.GetReference(), pad.GetNumber(), pad.GetNetname(), xy))
actual = []
for s in (fab / "main-PTH.drl").read_text().splitlines():
    if s.startswith("T"):
        if "C" in s:
            a, c = s.split("C")
            tool[a] = float(c)
        else:
            drill = tool[s]
    if s.startswith("X"):
        x, y = s[1:].split("Y")
        actual.append((float(x), float(y), drill))

assert len(actual) == len(holes)
errors = [
    min(math.dist((x, y), (xx, yy)) for xx, yy, dd in actual if d == dd)
    for x, y, d in holes
]
assert (
    max(errors) <= 0.000708
    and len(set(actual)) == len(actual)
    and len({(round(x, 3), round(y, 3)) for x, y, d in holes}) == len(holes)
)
report["max_drill_center_rounding_mm"] = round(max(errors), 6)
assert not re.search("^X", (fab / "main-NPTH.drl").read_text(), re.M)
report.update(
    plated_drill_locations_and_diameters_matched=len(holes),
    npth=0,
    via_drill_to_front_mask_opening_min_mm=round(min(vias)[0], 5),
)


def at(l, xy):
    ix = trees[l].query(Point(xy), predicate="intersects")
    assert len(ix) == 1, (l, xy, ix)
    return (l, int(ix[0]))


for x, y, d in actual:
    for l in range(1, 4):
        parent[find(at(l, (x, y)))] = find(at(0, (x, y)))
by_net = collections.defaultdict(set)
by_group = collections.defaultdict(set)
for ref, num, n, xy in pins:
    a = find(at(0, xy))
    by_net[n].add(a)
    by_group[a].add(n)
report.update(
    named_pad_locations=len(pins),
    unique_terminals=len(set((a, b) for a, b, *_ in pins)),
    named_nets=len(by_net),
    split_nets=[n for n, ids in by_net.items() if len(ids) > 1],
    merged_nets=[sorted(ids) for ids in by_group.values() if len(ids) > 1],
)
print(report)
smt = set(
    re.findall(r"%TO.C,([^*]+)\*%", (root / "assembly/main-F_Paste.gbr").read_text())
)
rows = list(csv.DictReader((root / "assembly/top-position.csv").open()))
tht = {
    t["Designator"]
    for t in csv.DictReader(
        (root / "assembly/through-hole.csv").open(encoding="utf-8-sig")
    )
}
bom = {
    s
    for row in csv.DictReader((root / "assembly/bom.csv").open(encoding="utf-8-sig"))
    for s in row["Designators"].split(", ")
}
assert (
    {row["Ref"] for row in rows} == smt
    and len(rows) == len(smt) == 97
    and smt | tht == bom
    and len(bom) == 103
)
for row in rows:
    f = b.FindFootprintByReference(row["Ref"])
    assert pos(f.GetPosition()) == (
        float(row["PosX"]),
        float(row["PosY"]),
    ) and f.GetOrientationDegrees() == float(row["Rot"])
report.update(
    paste_and_placement_refs_matched=len(smt), tht_refs=len(tht), bom_refs=len(bom)
)
assert not report["split_nets"] and not report["merged_nets"]
report["method"] = (
    "Gerbonara 1.5.0 and Shapely. Combine plotted copper per layer, join copper islands at the checked plated drill centers, then compare pad connectivity with the saved board. Nominal geometry only."
)


trace_data = {}
for n in ["GND"] + ["DRAIN_P" + str(i) for i in range(1, 9)]:
    group = next(iter(by_net[n]))
    trace_data[n] = (
        [
            [g for i, g in enumerate(gs) if find((l, i)) == group]
            for l, gs in enumerate(copper)
        ],
        [(x, y, d) for x, y, d in actual if find(at(0, (x, y))) == group],
        [(ref, num, xy) for ref, num, nn, xy in pins if nn == n],
    )

for l, g in enumerate(copper):
    pair = [
        (g[i].distance(g[j]), i, j)
        for i, j in trees[l].query(g, predicate="dwithin", distance=0.5).T
        if i < j
    ]
    nets = [(d, i, j) for d, i, j in pair if find((l, i)) != find((l, j))]
    assert all(d >= 0.15999 for d, i, j in nets)
    layer = ["F_Cu", "In1_Cu", "In2_Cu", "B_Cu"][l]
    report[layer + "_min_gap_different_groups_mm"] = round(
        min(d for d, i, j in nets), 5
    )
    report[layer + "_same_group_gaps_below_0_16mm"] = sum(
        d < 0.15999 for d, i, j in pair
    )
print(report)
(root / "verification/cam-audit.json").write_text(json.dumps(report, indent=2) + "\n")

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import math
import numpy as np, shapely as sh, scipy.sparse as sp, scipy.sparse.linalg as la

data = trace_data


def model(n, grid):
    """Estimate the terminal resistance matrix in mΩ. Node spacing is in mm."""
    layers, holes, pads = data[n]
    rails = n == "GND"
    length = 8 if rails else 1
    coords = [
        (s, t, pt)
        for s, t, pt in pads
        if s in ["Q" + str(i) for i in range(1, 9)]
        or (s == "J1" if rails else s.startswith("J"))
    ]
    x = np.arange(0, 50, grid)
    y = np.arange(0, -93, -grid)
    N = 0
    inds = []
    res = []
    nodes = []
    for l, geoms in enumerate(layers):
        inc = np.zeros((len(y), len(x)), bool)
        for g in geoms:
            a, b, c, d = g.bounds
            X = slice(max(0, math.floor(a / grid)), math.ceil(c / grid) + 1)
            Y = slice(max(0, math.floor(-d / grid)), math.ceil(-b / grid) + 1)
            inc[Y, X] |= sh.intersects_xy(g, x[None, X], y[Y, None])
        m = np.full(inc.shape, -1, int)
        m[inc] = np.arange(N, N + inc.sum())
        N += inc.sum()
        nodes.append(m)
        for d1, d2 in [(m[:, :-1], m[:, 1:]), (m[:-1], m[1:])]:
            active = (d1 >= 0) & (d2 >= 0)
            inds.append(np.stack([d1[active], d2[active]]))
            res.append(np.full(active.sum(), 0.022 / [0.070, 0.035, 0.035, 0.070][l]))

    def add(i, j, r):
        inds.append(np.array([[i], [j]]))
        res.append([r])

    # Approximate a 20 um cylindrical barrel between adjacent copper layers.
    for hx, hy, d in holes:
        ix, iy = round(hx / grid), round(-hy / grid)
        for l, t in enumerate([0.25, 1.0, 0.25]):
            a = nodes[l][iy, ix]
            b = nodes[l + 1][iy, ix]
            assert min(a, b) >= 0
            add(a, b, 0.022 * t / (np.pi * d * 0.02))
    root = next(pt for s, t, pt in coords if s[0] == "J")

    def at(pt):
        return nodes[0][round(-pt[1] / grid), round(pt[0] / grid)]

    j = at(root)
    terminals = [[] for i in range(length)]
    for s, t, pt in coords:
        if s[0] == "Q":
            terminals[int(s[1:]) - 1 if rails else 0].append(at(pt))
    # Unit-current basis, one right-hand side per source group.
    i1, i2 = np.hstack(inds)
    conduct = 1.0 / np.concatenate(res)
    A = sp.coo_matrix((conduct, (i1, i2)), shape=(N, N)).tocsr()
    A = A + A.T
    _, label = sp.csgraph.connected_components(A)
    g = label == label[j]
    assert all(g[i] for t in terminals for i in t)
    g[j] = False
    L = sp.csgraph.laplacian(A).tocsc()[g, :][:, g]
    rhs = np.zeros((N, length))
    for i, t in enumerate(terminals):
        for p in t:
            rhs[p, i] += 1 / len(t)
    sol = la.splu(L.tocsc(), permc_spec="MMD_AT_PLUS_A").solve(rhs[g, :])
    return rhs[g, :].T @ sol


out = []
for d in [0.25, 0.17]:
    Z = model("GND", d)
    drains = np.array([model(n, d)[0, 0] for n in list(data)[1:]])
    evals = []
    for i in range(8):
        for j in range(i + 1, 8):
            I = np.zeros(8)
            I[i] = I[j] = 7.5
            v = Z @ I
            loss = I @ (v + drains * I) / 1000
            evals.append(
                dict(
                    pair=[i + 1, j + 1],
                    return_mV=round(max(v[[i, j]]), 2),
                    path_mV=round(max(v + drains * I), 2),
                    watts=round(loss, 4),
                )
            )
    out.append(
        dict(
            grid_mm=d,
            drains_mohm=drains.round(4).tolist(),
            return_mohm=Z.round(4).tolist(),
            pairs=evals,
        )
    )
    print(
        d,
        drains,
        max(evals, key=lambda r: r["watts"]),
        max(evals, key=lambda r: r["path_mV"]),
        flush=True,
    )
    json.dump(out, open(root / "verification/pwm-copper.json", "w"), indent=2)
