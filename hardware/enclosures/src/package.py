"""Package reviewed deliverables after running the CAD and print checks."""
from pathlib import Path
import hashlib
import json
import zipfile

root = Path(__file__).resolve().parents[1]
checks = json.loads((root / "review/mesh-check.json").read_text())
assert len(checks) == 8
for name, record in checks.items():
    assert record["watertight"] and record["manifold"] and record["single_volume"]
    assert "OK stl/" + name in (root / f"review/printing/{name}.txt").read_text()
blanks = sorted((root / "cad/mould").glob("*.step"))
assert len(blanks) == 4
for part in blanks:
    log = (root / "review" / (part.stem + ".txt")).read_text()
    assert "OK cad/mould/" + part.name in log and "warn" not in log.lower()


def package(name, entries):
    target = root / ("LumiGrid-" + name + ".zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for folder in entries:
            src = root / folder
            for f in sorted(src.rglob("*")) if src.is_dir() else [src]:
                if f.is_file():
                    out.write(f, f.relative_to(root))
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        print(target.name, len(archive.namelist()), "files")


package("prototypes", ["stl"])
package("tooling", ["cad", "review", "README.md", "stl/PRINT.md"])
files = list(root.glob("*.zip")) + [root / "README.md", root / "LumiGrid.blend"]
for folder in ("website", "cad", "stl", "review"):
    files.extend(f for f in (root / folder).rglob("*") if f.is_file())
with (root / "SHA256SUMS").open("w", newline="\n") as out:
    for f in sorted(files):
        out.write(hashlib.sha256(f.read_bytes()).hexdigest() + "  " + f.relative_to(root).as_posix() + "\n")
