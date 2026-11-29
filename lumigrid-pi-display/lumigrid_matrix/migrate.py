"""Explicit, non-destructive import of the original Pi display settings.

Only settings.json and hardware.env are read. The old web password, runtime
files, system services and source files are never modified or executed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import sys
from typing import Annotated

from pydantic import Field, model_validator

from .config import AppConfig, ClockTime, SettingsModel


MAX_SOURCE_BYTES = 262144


class LegacySettings(SettingsModel):
    timezone: str = "Europe/Riga"
    clock_seconds: Annotated[int, Field(ge=1, le=120)] = 8
    temperature_seconds: Annotated[int, Field(ge=1, le=120)] = 5
    brightness: Annotated[int, Field(ge=1, le=100)] = 25
    clock_color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$", max_length=7)] = "#00d4ff"
    temperature_color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$", max_length=7)] = "#ff9500"
    night_enabled: bool = False
    night_start: ClockTime = "22:00"
    night_end: ClockTime = "07:00"
    night_brightness: Annotated[int, Field(ge=1, le=100)] = 8

    @model_validator(mode="after")
    def validate_night_window(self) -> LegacySettings:
        if self.night_enabled and self.night_start == self.night_end:
            raise ValueError("legacy night schedule start and end must differ")
        return self


def _read_source(path: Path) -> str:
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError(f"Source file exceeds {MAX_SOURCE_BYTES} bytes: {path}")
    return raw.decode("utf-8")


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate legacy JSON field: {key}")
        result[key] = value
    return result


class _DataArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ValueError(f"Unsupported legacy DISPLAY_ARGS: {message}")


def _hardware_arguments(text: str) -> argparse.Namespace:
    argument_text: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or key.strip() != "DISPLAY_ARGS":
            raise ValueError("hardware.env may contain only DISPLAY_ARGS and comments")
        if argument_text is not None:
            raise ValueError("hardware.env contains more than one DISPLAY_ARGS assignment")
        argument_text = value.strip()
    # shlex removes quoting as data. There is no shell, expansion or execution.
    outer = shlex.split(argument_text or "", comments=True, posix=True)
    arguments = shlex.split(outer[0], posix=True) if len(outer) == 1 else outer
    parser = _DataArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--chain", type=int, choices=range(1, 8))
    parser.add_argument("--parallel", type=int, choices=(1, 2))
    parser.add_argument("--slowdown", type=int, choices=range(0, 6))
    parser.add_argument("--pwm-bits", type=int, choices=range(1, 12))
    parser.add_argument("--i2c-bus", type=int)
    parser.add_argument("--show-refresh", action="store_true", default=None)
    parser.add_argument("--drop-user")
    parser.add_argument("--drop-group")
    options = parser.parse_args(arguments)
    if options.drop_user is not None or options.drop_group is not None:
        raise ValueError(
            "Legacy --drop-user/--drop-group overrides cannot be migrated. "
            "The new service uses lumigrid; remove those options from a COPY "
            "of hardware.env after reviewing the account change."
        )
    return options


def convert_legacy(settings_path: Path, hardware_env: Path | None = None) -> AppConfig:
    """Validate and convert legacy input without changing any filesystem state."""
    source = json.loads(_read_source(settings_path), object_pairs_hook=_unique_keys)
    legacy = LegacySettings.model_validate(source)
    document = AppConfig().model_dump(mode="json")
    document["display"].update(timezone=legacy.timezone, brightness=legacy.brightness)
    document["display"]["night"].update(
        enabled=legacy.night_enabled,
        start=legacy.night_start,
        end=legacy.night_end,
        brightness=legacy.night_brightness,
    )
    for scene in document["scenes"]:
        if scene["kind"] == "clock":
            scene.update(duration=legacy.clock_seconds, color=legacy.clock_color)
        elif scene["kind"] == "temperature":
            scene.update(duration=legacy.temperature_seconds, color=legacy.temperature_color)
    if hardware_env is not None:
        values = vars(_hardware_arguments(_read_source(hardware_env)))
        for old_name, new_name in {
            "chain": "chain_length",
            "parallel": "parallel",
            "slowdown": "gpio_slowdown",
            "pwm_bits": "pwm_bits",
            "show_refresh": "show_refresh_rate",
        }.items():
            if values[old_name] is not None:
                document["panels"][new_name] = values[old_name]
        if values["i2c_bus"] is not None:
            document["sensor"]["i2c_bus"] = values["i2c_bus"]
    # Preserve the recorded hardware values for review, but open no GPIO/I²C.
    document["panels"].update(backend="simulator", confirmed=False)
    document["sensor"]["backend"] = "disabled"
    return AppConfig.model_validate(document)


def write_new_config(output: Path, config: AppConfig) -> None:
    """Create one new durable 0640 file, refusing existing files or symlinks."""
    output = Path(output)
    raw = (json.dumps(config.model_dump(mode="json"), indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
    descriptor = os.open(output, flags, 0o640)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            os.fchmod(stream.fileno(), 0o640)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, required=True, help="existing legacy settings.json")
    parser.add_argument("--hardware-env", type=Path, help="optional existing hardware.env")
    parser.add_argument("--output", type=Path, required=True, help="new config path; existing files are refused")
    args = parser.parse_args(argv)
    try:
        config = convert_legacy(args.settings, args.hardware_env)
        write_new_config(args.output, config)
    except (ValueError, OSError, UnicodeError) as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 2
    print(f"Created {args.output}; source files are unchanged.")
    print("Output is simulator with sensor disabled. Review hardware and enable the sensor/output explicitly.")
    print("Legacy web credentials and service-account identities were not imported.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
