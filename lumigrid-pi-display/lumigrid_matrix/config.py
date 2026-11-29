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
import tempfile
import threading
from typing import Annotated, Iterator, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SettingsModel(BaseModel):
    """Reject typos, non-finite numbers, and ambiguous JSON field types."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class PanelConfig(SettingsModel):
    backend: Literal["simulator", "hub75"] = "simulator"
    cols: Annotated[int, Field(ge=16, le=128, multiple_of=8)] = 64
    rows: Literal[8, 16, 32, 64] = 64
    chain_length: Annotated[int, Field(ge=1, le=32)] = 7
    parallel: Annotated[int, Field(ge=1, le=3)] = 2
    mapping: Literal["regular", "adafruit-hat", "adafruit-hat-pwm"] = "regular"
    pixel_mapper: Literal["", "U-mapper"] = ""
    gpio_slowdown: Annotated[int, Field(ge=0, le=6)] = 2
    multiplexing: Annotated[int, Field(ge=0, le=20)] = 0
    row_address_type: Annotated[int, Field(ge=0, le=5)] = 0
    pwm_bits: Annotated[int, Field(ge=1, le=11)] = 7
    pwm_lsb_nanoseconds: Annotated[int, Field(ge=50, le=3000)] = 130
    rgb_sequence: Literal["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"] = "RGB"
    panel_type: Literal["", "FM6126A", "FM6127"] = ""
    disable_hardware_pulsing: bool = False
    show_refresh_rate: bool = False
    confirmed: bool = False

    @field_validator("rows", mode="before")
    @classmethod
    def integer_rows(cls, value: object) -> object:
        # Literal[8, ...] alone accepts 8.0 in Pydantic, even in strict mode.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("panel rows must be an integer")
        return value

    @model_validator(mode="after")
    def validate_wiring(self) -> PanelConfig:
        if self.backend == "hub75" and not self.confirmed:
            raise ValueError("confirm the HUB75 panel and adapter settings before enabling output")
        if self.mapping.startswith("adafruit-") and self.parallel != 1:
            raise ValueError("Adafruit HAT mappings support one parallel chain")
        if self.pixel_mapper == "U-mapper" and (
            self.parallel != 1 or self.chain_length % 2 != 0
        ):
            raise ValueError("U-mapper needs one parallel chain with an even panel count")
        width, height = panel_geometry(self)
        if width > 4096 or height > 256 or width * height > 262144:
            raise ValueError("logical display must fit within 4096 x 256 and 262144 pixels")
        return self


def panel_geometry(config: PanelConfig) -> tuple[int, int]:
    """Return the logical dimensions after the supported pixel mapper."""

    width = config.cols * config.chain_length
    height = config.rows * config.parallel
    if config.pixel_mapper == "U-mapper":
        return width // 2, height * 2
    return width, height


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
        if (
            self.panels.backend == "hub75"
            and self.panels.mapping == "regular"
            and self.panels.parallel == 3
            and self.sensor.backend == "sht2x"
            and self.sensor.i2c_bus == 1
        ):
            raise ValueError("the third regular HUB75 chain uses GPIO2/3 and conflicts with I2C bus 1")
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
            descriptor = os.open(self._lock_path, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
            try:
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
            with self.path.open("rb") as handle:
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
