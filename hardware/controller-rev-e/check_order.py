"""Verify Rev E placements and reprice the included LCSC snapshot with standard Python."""
import csv
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parent
P = ROOT / "procurement"
A = ROOT / "assembly"

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))

def check(rate=D("1.0754")):
    if not __debug__ or rate <= 0:
        raise ValueError("Enable assertions and supply a positive USD per EUR rate")
    bom = read(A / "bom.csv")
    fitted = {r["LCSC"]: r for r in bom}
    assert len(bom) == len(fitted) == 37
    refs = [s for r in bom for s in r["Designators"].split(", ")]
    cpl = read(A / "CPL.csv")
    assert len(refs) == len(set(refs)) == len(cpl) == 83
    assert {r["Designator"] for r in cpl} == set(refs) and "J5" not in refs
    assert {s for r in bom if r["Mounting"] == "SMT" for s in r["Designators"].split(", ")} == {r["Ref"] for r in read(A / "top-position.csv")}
    jlc = read(A / "JLCPCB-BOM.csv")
    assert len(jlc) == 37
    assert {r["JLCPCB Part #"]: r["Designator"] for r in jlc} == {k: v["Designators"].replace(" ", "") for k,v in fitted.items()}
    tiers = read(P / "price-tiers.csv")
    rows = read(P / "price-audit.csv")
    parts = {r["LCSC Part Number"]: r for r in rows}
    assert len(rows) == len(parts) == 38 and set(parts) == set(fitted) | {"C496563"}
    for code, item in fitted.items():
        rec = parts[code]
        assert item["MPN"] == rec["MPN"]
        assert item["Designators"].replace(" ","") == rec["Designators"]
        assert int(item["Quantity"]) == len(rec["Designators"].split(",")) == int(rec["Per controller"])
    for f in sorted(P.glob("LumiGrid-E-*.csv")):
        n = 5 if "-5-" in f.name else 1000
        extra = "plus1pct" in f.name
        target = parts if "with-antennas" in f.name else fitted
        order = read(f)
        assert len(order) == len(target) and set(target) == {r["LCSC Part Number"] for r in order}
        total = D(0)
        for r in order:
            code = r["LCSC Part Number"]
            a = parts[code]
            needed = n * int(a["Per controller"])
            if extra and code in fitted and fitted[code]["Mounting"] == "SMT":
                needed += (needed + 99) // 100
            q = int(r["Quantity"])
            assert int(a["Immediate stock"]) >= q >= max(needed,int(a["MOQ"])),code
            assert q % int(a["Multiple"]) == 0
            tier = max((x for x in tiers if x["LCSC Part Number"] == code and int(x["From qty"]) <= q),key=lambda x:int(x["From qty"]))
            cost = D(tier["Displayed USD"]) * q
            if n == 1000 and not extra:
                assert q == int(a["Quantity"]) >= needed and cost == D(a["Cost USD"])
            total += cost
        def rounded(x):
            return x.quantize(D(".01"),rounding=ROUND_HALF_UP)
        print(f.name, "USD", rounded(total), "EUR", rounded(total/rate), "EUR/unit", rounded(total/rate/n))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd-per-eur", type=D, default=D("1.0754"))
    check(parser.parse_args().usd_per_eur)

