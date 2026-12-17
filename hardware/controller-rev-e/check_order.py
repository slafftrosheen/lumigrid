"""Verify Rev E placements with standard Python."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
A = ROOT / "assembly"

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))

def check():
    if not __debug__:
        raise ValueError("Enable assertions")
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

    print("Verified 83 placements across 37 BOM rows")

if __name__ == "__main__":
    check()
