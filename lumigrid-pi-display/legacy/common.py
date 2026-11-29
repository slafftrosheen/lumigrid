"""Configuration and small atomic files shared by the display and web services."""

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


SETTINGS_DIR = Path(os.getenv("LUMIGRID_STATE_DIR", "./state"))
RENDER_DIR = Path(os.getenv("LUMIGRID_RENDER_DIR", "./runtime/render"))
CONTROL_DIR = Path(os.getenv("LUMIGRID_CONTROL_DIR", "./runtime/control"))
TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")


@dataclass(frozen=True)
class Settings:
    timezone: str = "Europe/Riga"
    clock_seconds: int = 8
    temperature_seconds: int = 5
    brightness: int = 25
    clock_color: str = "#00d4ff"
    temperature_color: str = "#ff9500"
    night_enabled: bool = False
    night_start: str = "22:00"
    night_end: str = "07:00"
    night_brightness: int = 8

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict) or data.keys() - asdict(cls()).keys():
            raise ValueError("Settings must be an object containing only supported fields.")
        settings = cls(**data)
        limits = {
            "clock_seconds": (1, 120),
            "temperature_seconds": (1, 120),
            "brightness": (1, 100),
            "night_brightness": (1, 100),
        }
        for field, (minimum, maximum) in limits.items():
            value = getattr(settings, field)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f"{field} must be an integer between {minimum} and {maximum}.")
        for color in (settings.clock_color, settings.temperature_color):
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ValueError("Display colors must be six-digit hex colors.")
        if type(settings.night_enabled) is not bool:
            raise ValueError("Night schedule must be enabled or disabled.")
        for value in (settings.night_start, settings.night_end):
            if not isinstance(value, str) or not TIME.fullmatch(value):
                raise ValueError("Night schedule times must use HH:mm.")
        if settings.night_enabled and settings.night_start == settings.night_end:
            raise ValueError("Night schedule start and end must differ.")
        try:
            ZoneInfo(settings.timezone)
        except (ValueError, ZoneInfoNotFoundError, TypeError) as error:
            raise ValueError("Use an IANA timezone such as Europe/Riga.") from error
        return settings

    def local_time(self):
        return datetime.now(ZoneInfo(self.timezone))

    def effective_brightness(self, now):
        minute = now.strftime("%H:%M")
        start, end = self.night_start, self.night_end
        active = start <= minute < end if start < end else minute >= start or minute < end
        if self.night_enabled and active:
            return min(self.brightness, self.night_brightness)
        return self.brightness


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def load_settings():
    return Settings.parse(read_json(SETTINGS_DIR / "settings.json", {}))


def write_json(path, value, *, durable=False):
    # Readers see a complete old or new document, even across a concurrent save.
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temporary:
            os.fchmod(temporary.fileno(), 0o640)
            temporary.write(json.dumps(value, allow_nan=False).encode())
            if durable:
                temporary.flush()
                os.fsync(temporary.fileno())
        os.replace(temporary.name, path)
        if durable:
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        Path(temporary.name).unlink(missing_ok=True)
