"""Pure image rendering. No GPIO, HTTP or sensor reads on the render path."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

LABELS = {
    "clock": "Clock", "temperature": "Temperature", "humidity": "Humidity",
    "date": "Date", "text": "Custom text",
}
TEXT_LINE_SPACING = 2


@lru_cache(maxsize=256)
def _font(size: int, family: str = "sans") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    filename = "DejaVuSansMono-Bold.ttf" if family == "mono" else "DejaVuSans-Bold.ttf"
    for directory in ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu",
                      "/usr/local/share/fonts"):
        path = Path(directory) / filename
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    try:
        return ImageFont.truetype(filename, size=size)
    except OSError:
        return ImageFont.load_default(size=size)


@lru_cache(maxsize=1024)
def _text_bounds(text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont):
    """Measure exactly what is drawn, including line breaks and line spacing."""
    if "\n" not in text:
        return font.getbbox(text or " ")
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    return draw.multiline_textbbox((0, 0), text, font=font,
                                   spacing=TEXT_LINE_SPACING, align="center")


def _fit(text: str, width: int, height: int, family: str, *, fit_width: bool = True):
    low, high, chosen = 1, max(2, height * 2), _font(1, family)
    while low <= high:
        size = (low + high) // 2
        font = _font(size, family)
        left, top, right, bottom = _text_bounds(text, font)
        if bottom - top <= height and (not fit_width or right - left <= width):
            chosen, low = font, size + 1
        else:
            high = size - 1
    return chosen


def scene_text(scene: Any, now: datetime, sensor: dict) -> tuple[str, str]:
    """Return displayed text and an optional honesty label for sensor scenes."""
    if scene.kind == "clock":
        fmt = "%H:%M" if scene.format_24h else "%I:%M"
        if scene.show_seconds:
            fmt += ":%S"
        if not scene.format_24h:
            fmt += " %p"
        return now.strftime(fmt), ""
    if scene.kind == "date":
        return now.strftime(scene.date_format), ""
    if scene.kind == "text":
        text = scene.text.replace("\r\n", "\n").replace("\r", "\n")
        return text if text.strip() else "LUMIGRID", ""
    state = sensor.get("state", "starting")
    valid = state in ("ok", "demo")
    label = "DEMO" if state == "demo" else ""
    if not valid:
        label = {"disabled": "SENSOR OFF", "stale": "STALE SENSOR",
                 "starting": "WAITING FOR SENSOR"}.get(state, "SENSOR ERROR")
    if scene.kind == "temperature":
        temperature = sensor.get("temperature_c")
        if valid and temperature is not None:
            if scene.temperature_unit == "F":
                temperature = temperature * 9 / 5 + 32
            # Avoid a misleading '-0.0' after calibration / rounding.
            temperature = 0.0 if abs(temperature) < 0.05 else temperature
            return f"{temperature:+.1f}°{scene.temperature_unit}", label
        return f"--.-°{scene.temperature_unit}", label
    if scene.kind == "humidity":
        humidity = sensor.get("humidity_percent")
        return (f"{humidity:.0f}%" if valid and humidity is not None else "--%"), label
    raise ValueError(f"Unknown scene kind: {scene.kind}")


def render_scene(scene: Any, size: tuple[int, int], now: datetime,
                 sensor: dict, elapsed: float = 0.0) -> Image.Image:
    width, height = size
    image = Image.new("RGB", size, "black")
    draw = ImageDraw.Draw(image)
    text, label = scene_text(scene, now, sensor)
    if label and height < 24:
        # Even a short panel must distinguish demo/error data from a real sample.
        text, label = f"{label} {text}", ""
    margin = max(1, min(3, height // 16))
    label_height = max(7, height // 6) if label and height >= 24 else 0
    value_height = max(1, height - margin * 2 - label_height - (2 if label_height else 0))
    font = _fit(text, width - margin * 2, value_height, scene.font,
                fit_width=scene.kind != "text")
    left, top, right, bottom = _text_bounds(text, font)
    if "\n" in text and bottom - top > value_height:
        # A very short canvas cannot fit arbitrarily many lines, even at the
        # smallest font. Retain their content as a scrolling line instead.
        text = " ".join(part.strip() for part in text.splitlines() if part.strip())
        font = _fit(text, width - margin * 2, value_height, scene.font, fit_width=False)
        left, top, right, bottom = _text_bounds(text, font)
    text_width, text_height = right - left, bottom - top
    y = margin + (value_height - text_height) // 2 - top
    if scene.kind == "text" and text_width > width - margin * 2:
        gap = max(16, width // 4)
        offset = int(max(0.0, elapsed) * 28) % (text_width + gap)
        for x in (-offset, -offset + text_width + gap):
            draw.multiline_text((x - left, y), text, font=font, fill=scene.color,
                                spacing=TEXT_LINE_SPACING, align="center")
    else:
        draw.multiline_text(((width - text_width) // 2 - left, y), text, font=font, fill=scene.color,
                            spacing=TEXT_LINE_SPACING, align="center")
    if label_height:
        label_font = _fit(label, width - 2 * margin, label_height, "mono")
        ll, lt, lr, lb = label_font.getbbox(label)
        draw.text(((width - (lr - ll)) // 2 - ll, height - margin - (lb - lt) - lt),
                  label, font=label_font, fill="#ff9500")
    return image


def transition_frame(previous: Image.Image, current: Image.Image,
                     progress: float, effect: str) -> Image.Image:
    progress = max(0.0, min(1.0, progress))
    if effect == "none" or progress >= 1:
        return current
    if effect == "fade":
        return Image.blend(previous, current, progress)
    if effect == "slide":
        offset = round(current.width * progress)
        result = Image.new("RGB", current.size, "black")
        result.paste(previous, (-offset, 0))
        result.paste(current, (current.width - offset, 0))
        return result
    raise ValueError(f"Unknown transition: {effect}")


TEST_SEQUENCE = ("red", "green", "blue", "white", "grid", "checkerboard", "rows", "columns")
TEST_PATTERNS = frozenset((*TEST_SEQUENCE, "sequence"))


def resolve_test_panel(layout: dict | None, panel: dict | None) -> dict | None:
    """Resolve a physical panel only when its visible footprint is exact.

    A split panel's bounding rectangle can cover another panel's pixels. Never
    present drawing into that rectangle as an isolated physical-panel test.
    """
    if panel is None:
        return None
    if (not isinstance(panel, dict) or set(panel) != {"chain", "index"}
            or any(type(value) is not int or value < 0 for value in panel.values())):
        raise ValueError("Choose a panel using non-negative chain and index integers")
    if layout is None:
        raise ValueError("An active panel layout is required for a targeted test")
    if layout.get("approximate"):
        raise ValueError("This mapping has approximate panel bounds; use a whole-display test")
    selected = next((tile for tile in layout["panels"]
                     if tile["chain"] == panel["chain"] and tile["index"] == panel["index"]), None)
    if selected is None:
        raise ValueError("Choose a panel in the active display layout")
    if selected.get("discarded"):
        raise ValueError("The selected panel is discarded by the active mapper")
    if selected.get("approximate"):
        raise ValueError("The selected panel has approximate bounds; use a whole-display test")
    x, y, width, height = (selected[key] for key in ("x", "y", "width", "height"))
    if width < 1 or height < 1 or x < 0 or y < 0 or x + width > layout["width"] or y + height > layout["height"]:
        raise ValueError("The selected panel does not fit the active canvas")
    return selected


def render_test(size: tuple[int, int], pattern: str, cols: int, rows: int, *,
                layout: dict | None = None, panel: dict | None = None,
                progress: float = 0.0) -> Image.Image:
    """Render an active diagnostic stage, with all non-target pixels black.

    Sweeps use logical canvas rows/columns, not physical multiplex scan order.
    ``progress`` is the fractional position within this stage, not its sequence.
    """
    if not isinstance(pattern, str) or pattern not in TEST_SEQUENCE:
        raise ValueError("Unknown test pattern")
    if not isinstance(progress, (int, float)) or isinstance(progress, bool) or not math.isfinite(progress):
        raise ValueError("Diagnostic progress must be finite")
    progress = max(0.0, min(1.0, progress))
    selected = resolve_test_panel(layout, panel)
    x, y, width, height = ((selected[key] for key in ("x", "y", "width", "height"))
                            if selected is not None else (0, 0, *size))
    right, bottom = x + width - 1, y + height - 1
    result = Image.new("RGB", size, "black")
    draw = ImageDraw.Draw(result)
    if pattern in ("red", "green", "blue", "white"):
        color = {"red": "#ff0000", "green": "#00ff00", "blue": "#0000ff", "white": "#ffffff"}[pattern]
        draw.rectangle((x, y, right, bottom), fill=color)
        return result
    if pattern == "checkerboard":
        for tile_y in range(0, height, 8):
            for tile_x in range(0, width, 8):
                if ((tile_x // 8) + (tile_y // 8)) % 2 == 0:
                    draw.rectangle((x + tile_x, y + tile_y, min(right, x + tile_x + 7), min(bottom, y + tile_y + 7)),
                                   fill="#ffffff")
        return result
    if pattern == "rows":
        row = y + min(height - 1, int(progress * height))
        draw.line((x, row, right, row), fill="#ffffff")
        return result
    if pattern == "columns":
        column = x + min(width - 1, int(progress * width))
        draw.line((column, y, column, bottom), fill="#ffffff")
        return result
    tiles = ([selected] if selected is not None else layout["panels"]) if layout is not None else [
        {"x": x, "y": y, "width": cols, "height": rows,
         "label": str((y // rows) * (size[0] // cols) + x // cols + 1)}
        for y in range(0, size[1], rows) for x in range(0, size[0], cols)
    ]
    for tile in tiles:
        if tile.get("discarded"):
            continue
        x, y, width, height = (tile[key] for key in ("x", "y", "width", "height"))
        color = "#ffbf47" if tile.get("approximate") else "#ff2d55"
        draw.rectangle((x, y, x + width - 1, y + height - 1), outline=color)
        number = tile.get("label") or f'{tile["chain"] + 1}:{tile["index"] + 1}'
        font = _fit(number, max(1, width - 4), max(1, height - 6), "mono")
        l, t, r, b = font.getbbox(number)
        draw.text((x + (width - (r - l)) // 2 - l, y + (height - (b - t)) // 2 - t),
                  number, font=font, fill="#ffffff")
        # The green corner represents the source panel's top-left, including
        # its reflection and clockwise rotation. Approximate split bounds have
        # no single orientation, so omit that marker instead of inventing one.
        if not tile.get("approximate"):
            corner = (1, 0) if tile.get("mirrored") else (0, 0)
            for _ in range(tile.get("rotation", 0) // 90):
                corner = (1 - corner[1], corner[0])
            marker_x = x + (max(1, width - 3) if corner[0] else 1)
            marker_y = y + (max(1, height - 3) if corner[1] else 1)
            draw.rectangle((marker_x, marker_y, marker_x + 1, marker_y + 1), fill="#00ff00")
    if selected is not None:
        # Tiny tiles can have a one-pixel font/marker overhang. Mask after
        # drawing too, so even that cannot illuminate a neighbouring panel.
        isolated = Image.new("RGB", size, "black")
        isolated.paste(result.crop((selected["x"], selected["y"],
                                    selected["x"] + selected["width"], selected["y"] + selected["height"])),
                       (selected["x"], selected["y"]))
        return isolated
    return result
