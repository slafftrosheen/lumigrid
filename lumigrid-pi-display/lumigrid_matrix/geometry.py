"""Validated canvas geometry for the pinned rpi-rgb-led-matrix mappers.

Mapper dimensions follow a8dd685, including its unusual multiplex-19 height.
The size calculation is shared by configuration, native output and previews.
Panel rectangles describe physical panels in logical canvas coordinates; when
a pipeline splits a panel they are conservative, explicitly marked bounds.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re
from typing import Any

from .panel_options import MULTIPLEXERS


MAX_DIMENSION = 4096
MAX_PIXELS = 262144
MAX_MAPPER_LENGTH = 8192
MAX_MAPPER_STEPS = 16

_MAPPER_NAMES = {
    name.lower(): name
    for name in ("Rotate", "Mirror", "U-mapper", "V-mapper", "StackToRow", "Remap")
}
_INTEGER = re.compile(r"[+-]?[0-9]+\Z")
_SIZE = re.compile(r"([0-9]+)\s*,\s*([0-9]+)\Z")
_PLACEMENT = re.compile(r"([+-]?[0-9]+)\s*,\s*([+-]?[0-9]+)\s*([neswx])\Z", re.I)


@dataclass(frozen=True)
class _Placement:
    x: int
    y: int
    direction: str


@dataclass(frozen=True)
class _Mapper:
    name: str
    parameter: str = ""
    size: tuple[int, int] | None = None
    placements: tuple[_Placement, ...] = ()

    @property
    def canonical(self) -> str:
        return self.name + (":" + self.parameter if self.parameter else "")


def _bounded_integer(value: str, label: str, minimum: int, maximum: int) -> int:
    if not _INTEGER.fullmatch(value) or len(value) > 12:
        raise ValueError(f"{label} must be an integer from {minimum} to {maximum}")
    number = int(value)
    if not minimum <= number <= maximum:
        raise ValueError(f"{label} must be an integer from {minimum} to {maximum}")
    return number


def _check_canvas(width: int, height: int, label: str) -> None:
    if not (1 <= width <= MAX_DIMENSION and 1 <= height <= MAX_DIMENSION):
        raise ValueError(f"{label} must fit within {MAX_DIMENSION} × {MAX_DIMENSION} pixels")
    if width * height > MAX_PIXELS:
        raise ValueError(f"{label} exceeds the {MAX_PIXELS}-pixel canvas budget")


@lru_cache(maxsize=128)
def _parse_mappers(expression: str) -> tuple[_Mapper, ...]:
    if len(expression) > MAX_MAPPER_LENGTH:
        raise ValueError(f"pixel_mapper must contain at most {MAX_MAPPER_LENGTH} characters")
    if not expression.strip():
        return ()
    parts = expression.split(";")
    if len(parts) > MAX_MAPPER_STEPS:
        raise ValueError(f"pixel_mapper supports at most {MAX_MAPPER_STEPS} mapper stages")
    result: list[_Mapper] = []
    remap_seen = False
    for part in parts:
        raw_name, _, parameter = part.strip().partition(":")
        name = _MAPPER_NAMES.get(raw_name.strip().lower())
        if name is None:
            raise ValueError("unknown pixel mapper; use Rotate, Mirror, U-mapper, V-mapper, StackToRow or Remap")
        parameter = parameter.strip()
        if name == "Rotate":
            angle = _bounded_integer(parameter or "0", "Rotate angle", -(2**31), 2**31 - 1)
            if angle % 90:
                raise ValueError("Rotate angle must be a multiple of 90 degrees")
            # The native (angle + 360) % 360 is negative below -360. Passing a
            # canonical positive angle avoids an uninitialized native mapping.
            result.append(_Mapper(name, str(angle % 360)))
        elif name == "Mirror":
            direction = parameter.upper() or "H"
            if direction not in ("H", "V"):
                raise ValueError("Mirror accepts H or V")
            result.append(_Mapper(name, direction))
        elif name == "U-mapper":
            if parameter:
                raise ValueError("U-mapper does not take parameters")
            result.append(_Mapper(name))
        elif name == "V-mapper":
            if parameter.upper() not in ("", "Z"):
                raise ValueError("V-mapper accepts only the optional Z parameter")
            result.append(_Mapper(name, parameter.upper()))
        elif name == "StackToRow":
            flags = parameter.upper().replace(",", "").replace(" ", "")
            if any(flag not in "ZF" for flag in flags):
                raise ValueError("StackToRow accepts only Z and/or F")
            result.append(_Mapper(name, "".join(flag for flag in "ZF" if flag in flags)))
        else:
            if remap_seen:
                raise ValueError("Remap may appear only once in a pipeline in the pinned native driver")
            remap_seen = True
            fields = parameter.split("|")
            dimensions = _SIZE.fullmatch(fields[0].strip())
            if not dimensions or len(fields) < 2:
                raise ValueError("Remap requires WIDTH,HEIGHT|X,Yorientation for each panel")
            width, height = (
                _bounded_integer(value, "Remap dimension", 1, MAX_DIMENSION)
                for value in dimensions.groups()
            )
            _check_canvas(width, height, "Remap output")
            placements: list[_Placement] = []
            for field in fields[1:]:
                match = _PLACEMENT.fullmatch(field.strip())
                if not match:
                    raise ValueError("each Remap placement must be X,Y followed by n, e, s, w or x")
                x, y = (_bounded_integer(value, "Remap position", 0, MAX_DIMENSION)
                        for value in match.groups()[:2])
                placements.append(_Placement(x, y, match[3].lower()))
            canonical = f"{width},{height}|" + "|".join(
                f"{tile.x},{tile.y}{tile.direction}" for tile in placements
            )
            result.append(_Mapper(name, canonical, (width, height), tuple(placements)))
    return tuple(result)


def canonicalize_mapper(expression: str) -> str:
    """Normalize spelling and parameters before passing a mapper to native code."""
    return ";".join(mapper.canonical for mapper in _parse_mappers(expression))


def _stage_size(mapper: _Mapper, width: int, height: int, chain: int, parallel: int) -> tuple[int, int]:
    if mapper.name == "Rotate":
        return (height, width) if int(mapper.parameter) % 180 else (width, height)
    if mapper.name == "Mirror":
        return width, height
    if mapper.name == "U-mapper":
        if chain < 2 or chain % 2:
            raise ValueError("U-mapper requires an even chain_length of at least two")
        if width % 64:
            raise ValueError("U-mapper input width must be divisible by 64 to avoid discarded pixels")
        if height % parallel:
            raise ValueError("U-mapper input height must be divisible by parallel")
        return width // 2, height * 2
    if mapper.name in ("V-mapper", "Remap"):
        if width % chain or height % parallel:
            raise ValueError(f"{mapper.name} input must divide evenly into the original chain_length and parallel grid")
    if mapper.name == "V-mapper":
        return width * parallel // chain, height * chain // parallel
    if mapper.name == "StackToRow":
        if height % parallel:
            raise ValueError("StackToRow input height must be divisible by parallel")
        return width * parallel, height // parallel
    assert mapper.name == "Remap" and mapper.size is not None
    if len(mapper.placements) != chain * parallel:
        raise ValueError(f"Remap requires exactly {chain * parallel} panel placements")
    panel_width, panel_height = width // chain, height // parallel
    placed: list[tuple[int, int, int, int]] = []
    for tile in mapper.placements:
        if tile.direction == "x":
            continue
        tile_width, tile_height = ((panel_height, panel_width)
                                   if tile.direction in "ew" else (panel_width, panel_height))
        right, bottom = tile.x + tile_width, tile.y + tile_height
        if right > mapper.size[0] or bottom > mapper.size[1]:
            raise ValueError("each Remap panel must fit completely inside its output canvas")
        if any(tile.x < x1 and right > x0 and tile.y < y1 and bottom > y0
               for x0, y0, x1, y1 in placed):
            raise ValueError("Remap panel placements must not overlap")
        placed.append((tile.x, tile.y, right, bottom))
    if not placed:
        raise ValueError("Remap must keep at least one visible panel")
    return mapper.size


def _geometry(config: Any) -> tuple[int, int, list[tuple[_Mapper, int, int]]]:
    width = config.cols * config.chain_length
    height = config.rows * config.parallel * MULTIPLEXERS[config.multiplexing]["logical_height_factor"]
    _check_canvas(width, height, "Initial logical display")
    stages: list[tuple[_Mapper, int, int]] = []
    for mapper in _parse_mappers(config.pixel_mapper):
        stages.append((mapper, width, height))
        width, height = _stage_size(mapper, width, height, config.chain_length, config.parallel)
        _check_canvas(width, height, f"{mapper.name} output")
    return width, height, stages


def panel_geometry(config: Any) -> tuple[int, int]:
    """Return exact visible dimensions, validating every intermediate canvas."""
    width, height, _ = _geometry(config)
    return width, height


# Source rectangles are half-open. Each affine transform maps source pixel
# coordinates to destination pixel coordinates, including rotation/reflection.
@dataclass(frozen=True)
class _Region:
    x: int
    y: int
    width: int
    height: int
    a: int = 1
    b: int = 0
    c: int = 0
    d: int = 1
    tx: int = 0
    ty: int = 0


def _regions(mapper: _Mapper, width: int, height: int, chain: int, parallel: int) -> list[_Region]:
    name, parameter = mapper.name, mapper.parameter
    if name == "Rotate":
        transform = {
            "0": (1, 0, 0, 1, 0, 0), "90": (0, 1, -1, 0, 0, width - 1),
            "180": (-1, 0, 0, -1, width - 1, height - 1),
            "270": (0, -1, 1, 0, height - 1, 0),
        }[parameter]
        return [_Region(0, 0, width, height, *transform)]
    if name == "Mirror":
        transform = (-1, 0, 0, 1, width - 1, 0) if parameter == "H" else (1, 0, 0, -1, 0, height - 1)
        return [_Region(0, 0, width, height, *transform)]
    result: list[_Region] = []
    band_height = height // parallel
    if name == "U-mapper":
        half_width = width // 2
        for band in range(parallel):
            y = band * band_height
            result.append(_Region(half_width, y, half_width, band_height, tx=-half_width, ty=y))
            result.append(_Region(0, y, half_width, band_height, -1, 0, 0, -1,
                                  half_width - 1, (3 * band + 2) * band_height - 1))
    elif name == "StackToRow":
        for band in range(parallel):
            y = band * band_height
            flipped = ("Z" in parameter and band % 2 == 1) != ("F" in parameter and band >= parallel // 2)
            if flipped:
                result.append(_Region(0, y, width, band_height, -1, 0, 0, -1,
                                      (band + 1) * width - 1, (band + 1) * band_height - 1))
            else:
                result.append(_Region(0, y, width, band_height, tx=band * width, ty=-y))
    else:
        tile_width = width // chain
        for band in range(parallel):
            for column in range(chain):
                x, y = column * tile_width, band * band_height
                if name == "V-mapper":
                    flipped = parameter == "Z" and chain % 2 == column % 2
                    if flipped:
                        result.append(_Region(x, y, tile_width, band_height, -1, 0, 0, -1,
                                              (band + column + 1) * tile_width - 1,
                                              (column + band + 1) * band_height - 1))
                    else:
                        result.append(_Region(x, y, tile_width, band_height,
                                              tx=(band - column) * tile_width,
                                              ty=(column - band) * band_height))
                else:
                    tile = mapper.placements[band * chain + chain - column - 1]
                    if tile.direction == "x":
                        continue
                    transforms = {
                        "n": (1, 0, 0, 1, tile.x - x, tile.y - y),
                        "e": (0, -1, 1, 0, tile.x + band_height + y - 1, tile.y - x),
                        "s": (-1, 0, 0, -1, tile.x + tile_width + x - 1, tile.y + band_height + y - 1),
                        "w": (0, 1, -1, 0, tile.x - y, tile.y + tile_width + x - 1),
                    }
                    result.append(_Region(x, y, tile_width, band_height, *transforms[tile.direction]))
    return result


def _transform_tile(tile: dict, regions: list[_Region]) -> None:
    if tile["discarded"]:
        return
    left, top = tile["x"], tile["y"]
    right, bottom = left + tile["width"], top + tile["height"]
    pieces: list[tuple[int, int, int, int]] = []
    orientations = set()
    old_orientation = tile["_orientation"]
    for region in regions:
        x0, y0 = max(left, region.x), max(top, region.y)
        x1, y1 = min(right, region.x + region.width), min(bottom, region.y + region.height)
        if x0 >= x1 or y0 >= y1:
            continue
        xs = [region.a * x + region.b * y + region.tx for x, y in ((x0, y0), (x1 - 1, y0), (x0, y1 - 1), (x1 - 1, y1 - 1))]
        ys = [region.c * x + region.d * y + region.ty for x, y in ((x0, y0), (x1 - 1, y0), (x0, y1 - 1), (x1 - 1, y1 - 1))]
        pieces.append((min(xs), min(ys), max(xs) + 1, max(ys) + 1))
        if old_orientation is not None:
            a, b, c, d = old_orientation
            orientations.add((region.a * a + region.b * c, region.a * b + region.b * d,
                              region.c * a + region.d * c, region.c * b + region.d * d))
    if not pieces:
        tile.update(x=0, y=0, width=0, height=0, discarded=True)
        return
    x0, y0 = min(piece[0] for piece in pieces), min(piece[1] for piece in pieces)
    x1, y1 = max(piece[2] for piece in pieces), max(piece[3] for piece in pieces)
    area = sum((p[2] - p[0]) * (p[3] - p[1]) for p in pieces)
    # Even when pieces fill one rectangle, a split can change pixel order
    # within the panel. A single outline/rotation would conceal that fact.
    approximate = tile["approximate"] or len(pieces) > 1 or area != (x1 - x0) * (y1 - y0) or len(orientations) != 1
    tile.update(x=x0, y=y0, width=x1 - x0, height=y1 - y0, approximate=approximate,
                _orientation=next(iter(orientations)) if len(orientations) == 1 and len(pieces) == 1 else None)


def panel_layout(config: Any) -> dict:
    """Return JSON-ready dimensions and panel bounds for the setup preview.

    ``chain`` and ``index`` are zero-based. Index zero is nearest the Pi, the
    rightmost panel in the initial canvas. Rotation is clockwise in canvas
    coordinates. ``mirrored`` means a horizontal reflection before rotation.
    An approximate rectangle bounds all of that panel's remaining pixels; it
    must not be presented as an exact physical tiling or wiring diagram.
    """
    width, height, stages = _geometry(config)
    height_factor = MULTIPLEXERS[config.multiplexing]["logical_height_factor"]
    tile_height = config.rows * height_factor
    panels = [{
        "chain": chain, "index": index, "x": (config.chain_length - index - 1) * config.cols,
        "y": chain * tile_height, "width": config.cols, "height": tile_height,
        "discarded": False, "approximate": height_factor != 1, "_orientation": (1, 0, 0, 1),
    } for chain in range(config.parallel) for index in range(config.chain_length)]
    for mapper, before_width, before_height in stages:
        regions = _regions(mapper, before_width, before_height, config.chain_length, config.parallel)
        for tile in panels:
            _transform_tile(tile, regions)
    for tile in panels:
        orientation = tile.pop("_orientation")
        if orientation is not None:
            a, b, c, d = orientation
            mirrored = a * d - b * c < 0
            if mirrored:
                a, c = -a, -c
            tile["rotation"] = {(1, 0, 0, 1): 0, (0, -1, 1, 0): 90,
                                (-1, 0, 0, -1): 180, (0, 1, -1, 0): 270}[(a, b, c, d)]
            tile["mirrored"] = mirrored
    approximate = any(tile["approximate"] for tile in panels)
    warnings: list[str] = []
    if height_factor != 1:
        warnings.append("Multiplexing 19 reports double the usual logical height in the pinned driver; panel outlines are approximate.")
    elif approximate:
        warnings.append("This mapper pipeline splits or reorients parts of physical panels; outlines show bounding rectangles, not an exact wiring layout.")
    discarded = sum(tile["discarded"] for tile in panels)
    if discarded:
        warnings.append(f"The mapper discards {discarded} physical panel(s).")
    if not approximate and sum(tile["width"] * tile["height"] for tile in panels) < width * height:
        warnings.append("The mapped canvas contains unused space between panels.")
    return {
        "width": width, "height": height, "physical_panel_count": config.chain_length * config.parallel,
        "panel_width": config.cols, "panel_height": config.rows,
        "panels": panels, "approximate": approximate, "warnings": warnings,
    }
