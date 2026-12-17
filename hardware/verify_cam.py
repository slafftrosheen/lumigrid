"""Offline fabrication ZIP checks. Requires gerbonara==1.6.3."""
from pathlib import Path
import warnings
import zipfile

from gerbonara import LayerStack

# KiCad puts absolute mode just after the Excellon tool table.
warnings.filterwarnings("ignore", message=".*G90 header statement found after end of header.*",
                        category=SyntaxWarning)
ROOT = Path(__file__).resolve().parent
# Width, height, plated and non-plated hole counts.
BOARDS = {
    "controller-rev-e/LumiGrid-RevE-JLCPCB.zip": (50, 71, 206, 0),
    "remote-r10/LumiGrid-R10-JLCPCB.zip": (78, 138, 160, 6),
    "mini/R2/LumiGrid-R2-JLCPCB.zip": (62, 92, 97, 4),
    "mini/M1/LumiGrid-M1-JLCPCB.zip": (46, 55, 60, 0),
    "mini/P40/LumiGrid-P40-JLCPCB.zip": (50, 48, 94, 0),
}

def check(path, width, height, pth, npth):
    layers = {("top", "copper"), ("inner_1", "copper"), ("inner_2", "copper"),
              ("bottom", "copper"), ("top", "mask"), ("bottom", "mask"),
              ("mechanical", "outline"), ("top", "silk")}
    if path.parent.name != "P40":
        layers.add(("bottom", "silk"))
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert len(names) == len(set(names)) == len(layers) + 1 + bool(npth)
        assert all(Path(n).name == n and n.isascii() for n in names)
        outline, = [n for n in names if n.endswith(".gm1")]
        assert archive.read(outline).count(b"D02*") == 1
    stack = LayerStack.open(path)
    assert set(stack.graphic_layers) == layers, stack.graphic_layers.keys()
    for key, layer in stack.graphic_layers.items():
        assert any(obj.polarity_dark for obj in layer.objects), key
    edges = stack["mechanical", "outline"].objects
    assert all(prev.p2 == cur.p1 for prev, cur in zip(edges[-1:] + edges[:-1], edges))
    assert len(list(stack.outline_polygons())) == 1
    # Gerbonara bounds include half the profile pen on each side.
    pen = edges[0].aperture.diameter / 2
    (left, bottom), (right, top) = stack.board_bounds()
    assert max(map(abs, (left+pen, top-pen, right-pen-width, bottom+pen+height))) < 1e-6
    assert len(stack.drill_pth.objects) == pth
    assert (len(stack.drill_npth.objects) if stack.drill_npth else 0) == npth
    assert sum(len(layer.objects) for layer in stack.drill_layers) == pth + npth
    print(f"{path.name}  4 layers  {width} x {height} mm  {pth} PTH  {npth} NPTH")

if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Run without -O")
    for filename, spec in BOARDS.items():
        check(ROOT / filename, *spec)
