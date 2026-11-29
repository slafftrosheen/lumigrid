"""Validated device settings and durable, optimistic configuration storage.

Hardware is deliberately opt-in. The default profile renders a 7 x 2 preview
and leaves the temperature input disabled until its interface is confirmed.
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
from typing import Annotated, Iterator, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from .geometry import MAX_DIMENSION, MAX_MAPPER_LENGTH, canonicalize_mapper, panel_geometry
from .panel_options import HARDWARE_MAPPINGS, MAPPING_PARALLEL_LIMITS, MULTIPLEXERS


class SettingsModel(BaseModel):
    """Reject typos, non-finite numbers, and ambiguous JSON field types."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class PanelConfig(SettingsModel):
    backend: Literal["simulator", "hub75"] = "simulator"
    cols: Annotated[int, Field(ge=16, le=MAX_DIMENSION)] = 64
    rows: Annotated[int, Field(ge=8, le=64, multiple_of=2)] = 64
    chain_length: Annotated[int, Field(ge=1, le=255)] = 7
    parallel: Annotated[int, Field(ge=1, le=3)] = 2
    mapping: Literal[
        "regular", "adafruit-hat", "adafruit-hat-pwm", "regular-pi1", "classic", "classic-pi1"
    ] = "regular"
    pixel_mapper: Annotated[str, Field(max_length=MAX_MAPPER_LENGTH)] = ""
    gpio_slowdown: Annotated[int, Field(ge=0, le=60)] = 2
    multiplexing: Annotated[int, Field(ge=0, le=24)] = 0
    row_address_type: Annotated[int, Field(ge=0, le=5)] = 0
    scan_mode: Annotated[int, Field(ge=0, le=1)] = 0
    pwm_bits: Annotated[int, Field(ge=1, le=11)] = 7
    pwm_lsb_nanoseconds: Annotated[int, Field(ge=50, le=3000)] = 130
    pwm_dither_bits: Annotated[int, Field(ge=0, le=2)] = 0
    limit_refresh_rate_hz: Annotated[int, Field(ge=0, le=2**31 - 1)] = 0
    rgb_sequence: Literal["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"] = "RGB"
    panel_type: Literal["", "FM6126A", "FM6127"] = ""
    inverse_colors: bool = False
    luminance_correction: bool = True
    disable_busy_waiting: bool = False
    disable_hardware_pulsing: bool = False
    show_refresh_rate: bool = False
    confirmed: bool = False

    @field_validator("pixel_mapper")
    @classmethod
    def normalize_mapper(cls, value: str) -> str:
        return canonicalize_mapper(value)

    @model_validator(mode="after")
    def validate_wiring(self, info: ValidationInfo) -> PanelConfig:
        preview = isinstance(info.context, dict) and info.context.get("preview") is True
        if self.backend == "hub75" and not self.confirmed and not preview:
            raise ValueError("confirm the HUB75 panel and adapter settings before enabling output")
        if self.parallel > MAPPING_PARALLEL_LIMITS[self.mapping]:
            raise ValueError(f"{self.mapping} supports at most {MAPPING_PARALLEL_LIMITS[self.mapping]} parallel chain(s)")
        row_divisor = MULTIPLEXERS[self.multiplexing]["row_divisor"]
        if self.rows % (2 * row_divisor) or self.rows // row_divisor < 4:
            raise ValueError(f"multiplexing {self.multiplexing} requires rows divisible by {2 * row_divisor}, with at least {4 * row_divisor} rows")
        if self.multiplexing == 6 and self.rows != 32:
            raise ValueError("multiplexing 6 (coreman) requires 32 rows in the pinned driver")
        if self.multiplexing == 9 and self.rows != 16:
            raise ValueError("multiplexing 9 (P10-128x4-Z) requires 16 rows in the pinned driver")
        mapping = next(item for item in HARDWARE_MAPPINGS if item["value"] == self.mapping)
        if ("E" not in mapping["address_lines"] and self.rows // row_divisor > 32
                and self.row_address_type in (0, 4)):
            raise ValueError(f"{self.mapping} has no E address pin for this effective row count and row_address_type")
        panel_geometry(self)
        return self


class SensorConfig(SettingsModel):
    backend: Literal["disabled", "sht2x", "demo"] = "disabled"
    i2c_bus: Annotated[int, Field(ge=0, le=10)] = 1
    address: Annotated[int, Field(ge=8, le=119)] = 0x40
    poll_seconds: Annotated[float, Field(ge=1, le=300)] = 5
    stale_seconds: Annotated[float, Field(ge=3, le=3600)] = 30
    temperature_offset: Annotated[float, Field(ge=-20, le=20)] = 0
    humidity_offset: Annotated[float, Field(ge=-50, le=50)] = 0

    @model_validator(mode="after")
    def adequate_stale_window(self) -> SensorConfig:
        if self.stale_seconds < 2 * self.poll_seconds:
            raise ValueError("stale_seconds must be at least twice poll_seconds")
        return self


ClockTime = Annotated[
    str,
    Field(min_length=5, max_length=5, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$"),
]


class NightConfig(SettingsModel):
    enabled: bool = False
    start: ClockTime = "22:00"
    end: ClockTime = "07:00"
    brightness: Annotated[int, Field(ge=0, le=100)] = 8

    @model_validator(mode="after")
    def nonzero_window(self) -> NightConfig:
        if self.enabled and self.start == self.end:
            raise ValueError("night schedule start and end must differ")
        return self


class DisplayConfig(SettingsModel):
    power: bool = True
    brightness: Annotated[int, Field(ge=0, le=100)] = 25
    timezone: Annotated[str, Field(min_length=1, max_length=64)] = "Europe/Riga"
    transition: Literal["fade", "slide", "none"] = "fade"
    transition_ms: Annotated[int, Field(ge=0, le=3000)] = 500
    fps: Annotated[int, Field(ge=1, le=30)] = 20
    night: NightConfig = Field(default_factory=NightConfig)

    @field_validator("timezone")
    @classmethod
    def existing_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("timezone must be an installed IANA timezone, for example Europe/Riga") from exc
        return value


class SceneConfig(SettingsModel):
    id: Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[a-z0-9_-]+$")]
    kind: Literal["clock", "temperature", "humidity", "date", "text"]
    enabled: bool = True
    duration: Annotated[float, Field(ge=1, le=3600)] = 10
    color: Annotated[str, Field(min_length=7, max_length=7, pattern=r"^#[0-9a-fA-F]{6}$")] = "#ff2d55"
    text: Annotated[str, Field(max_length=160)] = ""
    font: Literal["sans", "mono"] = "sans"
    show_seconds: bool = False
    format_24h: bool = True
    temperature_unit: Literal["C", "F"] = "C"
    date_format: Literal["%d.%m.%Y", "%Y-%m-%d", "%d %b"] = "%d.%m.%Y"


def default_scenes() -> list[SceneConfig]:
    return [
        SceneConfig(id="clock", kind="clock", duration=8, color="#00d4ff"),
        SceneConfig(id="temperature", kind="temperature", duration=5, color="#ff9500"),
        SceneConfig(id="humidity", kind="humidity", enabled=False, color="#00d4ff"),
        SceneConfig(id="date", kind="date", enabled=False, color="#f5f5f7"),
    ]


class AppConfig(SettingsModel):
    schema_version: Literal[1] = 1
    panels: PanelConfig = Field(default_factory=PanelConfig)
    sensor: SensorConfig = Field(default_factory=SensorConfig)
    display: DisplayConfig = Field(default_factory=DisplayConfig)
    scenes: Annotated[list[SceneConfig], Field(min_length=1, max_length=32)] = Field(
        default_factory=default_scenes
    )

    @field_validator("schema_version", mode="before")
    @classmethod
    def integer_version(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("schema_version must be integer 1")
        return value

    @model_validator(mode="after")
    def validate_configuration(self) -> AppConfig:
        scene_ids = [scene.id for scene in self.scenes]
        if len(set(scene_ids)) != len(scene_ids):
            raise ValueError("scene IDs must be unique")
        if not any(scene.enabled for scene in self.scenes):
            raise ValueError("at least one scene must be enabled")
        if self.panels.backend == "hub75" and self.sensor.backend == "sht2x":
            mapping = next(item for item in HARDWARE_MAPPINGS if item["value"] == self.panels.mapping)
            conflict_at = mapping.get(f"i2c_bus{self.sensor.i2c_bus}_conflict_at_parallel")
            if conflict_at is not None and self.panels.parallel >= conflict_at:
                pins = "GPIO2/3" if self.sensor.i2c_bus == 1 else "GPIO0/1"
                raise ValueError(f"{self.panels.mapping} with {self.panels.parallel} parallel chain(s) uses {pins} and conflicts with I2C bus {self.sensor.i2c_bus}")
        return self


class ConfigConflict(Exception):
    """A caller tried to overwrite a configuration it has not seen."""

    def __init__(self, expected_revision: str, actual_revision: str):
        super().__init__("Configuration changed since it was loaded; reload before saving.")
        self.expected_revision = expected_revision
        self.actual_revision = actual_revision


class ConfigStore:
    """Read validated settings and commit changes with a revision check.

    A separate flock file coordinates both processes and separate store objects
    while atomic replacement protects readers from partial JSON. Revisions hash
    the exact persisted bytes, so an external editor is also detected. Invalid
    existing settings are never silently replaced by defaults.
    """

    MAX_CONFIG_BYTES = 262144

    def __init__(self, path: Path):
        self.path = Path(path).expanduser().absolute()
        self._lock_path = self.path.with_name(f".{self.path.name}.lock")
        self._thread_lock = threading.RLock()

    @contextmanager
    def _locked(self) -> Iterator[None]:
        with self._thread_lock:
            self.path.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
            descriptor = os.open(self._lock_path, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            try:
                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("Invalid configuration lock file")
                fcntl.flock(descriptor, fcntl.LOCK_EX)
                yield
            finally:
                # Closing also releases the lock if an exception occurred.
                os.close(descriptor)

    @staticmethod
    def _revision(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    @staticmethod
    def _serialize(config: AppConfig) -> bytes:
        return (
            json.dumps(config.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n"
        ).encode("utf-8")

    def _write_locked(self, raw: bytes) -> None:
        descriptor, temporary = tempfile.mkstemp(
            dir=self.path.parent, prefix=f".{self.path.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "wb") as handle:
                os.fchmod(handle.fileno(), 0o640)
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    def _read_locked(self) -> tuple[AppConfig, bytes]:
        try:
            descriptor = os.open(self.path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("Invalid configuration file")
                if info.st_size > self.MAX_CONFIG_BYTES:
                    raise ValueError(f"configuration exceeds {self.MAX_CONFIG_BYTES} bytes")
                raw = handle.read(self.MAX_CONFIG_BYTES + 1)
        except FileNotFoundError:
            config = AppConfig()
            raw = self._serialize(config)
            self._write_locked(raw)
            return config, raw
        if len(raw) > self.MAX_CONFIG_BYTES:
            raise ValueError(f"configuration exceeds {self.MAX_CONFIG_BYTES} bytes")
        return AppConfig.model_validate_json(raw), raw

    def load(self) -> AppConfig:
        """Load a fresh validated model, creating defaults only if absent."""

        return self.snapshot()[0]

    def snapshot(self) -> tuple[AppConfig, str]:
        """Read current disk state and its revision under the shared lock."""

        with self._locked():
            config, raw = self._read_locked()
            return config, self._revision(raw)

    def save(self, config: AppConfig, expected_revision: str) -> tuple[AppConfig, str]:
        """Validate and atomically replace settings only at the expected revision."""

        # Revalidate even Pydantic objects: model_copy(update=...) and mutable
        # attribute assignment can otherwise bypass model validation.
        validated = AppConfig.model_validate(config.model_dump(mode="python"))
        raw = self._serialize(validated)
        with self._locked():
            _, current_raw = self._read_locked()
            actual_revision = self._revision(current_raw)
            if expected_revision != actual_revision:
                raise ConfigConflict(expected_revision, actual_revision)
            if raw != current_raw:
                self._write_locked(raw)
            return validated, self._revision(raw)
