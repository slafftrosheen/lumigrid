"""Output and sensor adapters. Importing this module never touches hardware.

The native matrix driver is pinned by install.sh. GPIO is opened only for an
explicitly confirmed HUB75 configuration; failed hardware never becomes a demo.
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
import time
from threading import Lock
from typing import Any, Callable

from PIL import Image

from .config import panel_geometry


class HardwareError(RuntimeError):
    """Hardware initialization or output failed."""


def hub75_pulse_error(config: Any) -> str | None:
    if (config.backend == "hub75" and not config.disable_hardware_pulsing
            and Path("/sys/module/snd_bcm2835").exists()):
        return (
            "Pi onboard audio (snd_bcm2835) is loaded and blocks HUB75 hardware pulses. "
            "Disable onboard audio and unload the module, or enable Software timing in "
            "All driver options for a temporary test."
        )
    return None


class SensorReadError(RuntimeError):
    """No trustworthy sensor sample is available."""


def logical_size(config: Any) -> tuple[int, int]:
    """Use the same validated geometry as previews and saved configuration."""
    return panel_geometry(config)


def _brightness(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise ValueError("Brightness must be an integer from 0 to 100")
    return value


class SimulationOutput:
    """Memory-only output; the application serves its own preview frames."""

    def __init__(self, config: Any, initial_brightness: int = 25) -> None:
        self.width, self.height = logical_size(config)
        self.brightness = _brightness(initial_brightness)
        self.closed = False

    def show(self, frame: Image.Image, brightness: int) -> None:
        if self.closed:
            raise HardwareError("Output is closed")
        if frame.size != (self.width, self.height):
            raise ValueError("Frame dimensions do not match the configured display")
        self.brightness = _brightness(brightness)

    def close(self) -> None:
        self.closed = True


class Hub75Output:
    """Native output with a verified privilege drop before application startup.

    matrix_module, identity and account_lookup can be injected by tests. Never
    supply test implementations in a deployed process.
    """

    def __init__(
        self,
        config: Any,
        initial_brightness: int,
        drop_user: str | None,
        *,
        matrix_module: Any = None,
        identity: Any = None,
        account_lookup: Callable[[str], Any] | None = None,
    ) -> None:
        self.width, self.height = logical_size(config)
        self.brightness = _brightness(initial_brightness)
        self._matrix: Any = None
        self._canvas: Any = None
        self._last_submission: tuple[int, bytes] | None = None
        if not config.confirmed:
            raise HardwareError("Confirm the panel wiring and settings before enabling HUB75")
        system = identity if identity is not None else os
        if not hasattr(system, "geteuid") or system.geteuid() != 0:
            raise HardwareError("HUB75 must start as root to initialize GPIO, then drop privileges")
        if not drop_user:
            raise HardwareError("HUB75 requires LUMIGRID_DROP_USER to name a non-root account")
        if account_lookup is None:
            import pwd

            account_lookup = pwd.getpwnam
        try:
            account = account_lookup(drop_user)
        except KeyError as exc:
            raise HardwareError(f"Service account {drop_user!r} does not exist") from exc
        if account.pw_uid == 0 or account.pw_gid == 0:
            raise HardwareError("The target service account and group must both be non-root")
        if matrix_module is None:
            if error := hub75_pulse_error(config):
                raise HardwareError(error)
            try:
                matrix_module = importlib.import_module("rgbmatrix")
            except ImportError as exc:
                raise HardwareError("Native rgbmatrix bindings are missing; install with --hub75") from exc

        options = matrix_module.RGBMatrixOptions()
        values = {
            "rows": config.rows,
            "cols": config.cols,
            "chain_length": config.chain_length,
            "parallel": config.parallel,
            "hardware_mapping": config.mapping,
            "pixel_mapper_config": config.pixel_mapper,
            "gpio_slowdown": config.gpio_slowdown,
            "multiplexing": config.multiplexing,
            "row_address_type": config.row_address_type,
            "pwm_bits": config.pwm_bits,
            "pwm_lsb_nanoseconds": config.pwm_lsb_nanoseconds,
            "pwm_dither_bits": config.pwm_dither_bits,
            "scan_mode": config.scan_mode,
            "inverse_colors": config.inverse_colors,
            "limit_refresh_rate_hz": config.limit_refresh_rate_hz,
            "disable_busy_waiting": config.disable_busy_waiting,
            "led_rgb_sequence": config.rgb_sequence,
            "panel_type": config.panel_type,
            "disable_hardware_pulsing": config.disable_hardware_pulsing,
            "show_refresh_rate": config.show_refresh_rate,
            # Native brightness 0 is clamped to 1; blackout is an empty frame.
            "brightness": max(1, self.brightness),
            "drop_privileges": True,
            "drop_priv_user": account.pw_name,
            "drop_priv_group": str(account.pw_gid),
            # The service owns daemonization and targets the Pi 4 GPIO backend.
            "daemon": 0,
            "rp1_pio": 0,
        }
        for name, value in values.items():
            # Some native string getters dereference NULL until first set.
            if not hasattr(type(options), name):
                raise HardwareError(f"Installed rgbmatrix lacks {name}; install LumiGrid's pinned driver build")
            setattr(options, name, value)

        # Upstream drops UID/GID but leaves supplementary groups untouched.
        # Resolve only the service account's groups while this process is root.
        system.initgroups(account.pw_name, account.pw_gid)
        try:
            self._matrix = matrix_module.RGBMatrix(options=options)
            # Upstream ignores its privilege-drop helper's return value.
            if system.geteuid() != account.pw_uid or system.getegid() != account.pw_gid:
                raise HardwareError("Native matrix initialization failed to drop process privileges")
            if (self._matrix.width, self._matrix.height) != (self.width, self.height):
                raise HardwareError("Native panel mapping dimensions differ from the configured display")
            if not hasattr(self._matrix, "luminanceCorrect"):
                raise HardwareError("Installed rgbmatrix lacks luminance correction control")
            # Set the active buffer and the inherited setting for the new
            # offscreen canvas before creating that canvas (upstream semantics).
            self._matrix.luminanceCorrect = config.luminance_correction
            self._canvas = self._matrix.CreateFrameCanvas()
            self._matrix.Clear()
        except Exception:
            self.close()
            raise

    def show(self, frame: Image.Image, brightness: int) -> None:
        if self._matrix is None or self._canvas is None:
            raise HardwareError("Output is closed")
        if frame.size != (self.width, self.height):
            raise ValueError("Frame dimensions do not match the configured display")
        value = _brightness(brightness)
        rgb_frame = frame.convert("RGB") if value else None
        # The native thread keeps refreshing the active frame. Avoid repeating
        # the safe per-pixel transfer for an unchanged clock/sensor value.
        # All frames at zero brightness have the same black physical output.
        submission = (value, rgb_frame.tobytes() if rgb_frame is not None else b"")
        if submission == self._last_submission:
            return
        # Re-render every submitted frame after changing native brightness.
        # Upstream brightness affects newly written pixels, not existing ones.
        if self.brightness != value:
            self._matrix.brightness = max(1, value)
            self.brightness = value
        if value == 0:
            self._canvas.Clear()
        else:
            # The safe Pillow path avoids relying on private Pillow struct ABI.
            self._canvas.SetImage(rgb_frame, unsafe=False)
        self._canvas = self._matrix.SwapOnVSync(self._canvas)
        # Never memoize a failed transfer/swap; the next call must retry it.
        self._last_submission = submission

    def close(self) -> None:
        matrix, self._matrix = self._matrix, None
        self._canvas = None
        self._last_submission = None
        if matrix is not None:
            try:
                matrix.Clear()
            except Exception:
                pass  # Preserve the original startup/output exception.


def make_output(config: Any, initial_brightness: int, drop_user: str | None = None) -> Any:
    if config.backend == "simulator":
        return SimulationOutput(config, initial_brightness)
    if config.backend == "hub75":
        return Hub75Output(config, initial_brightness, drop_user)
    raise HardwareError(f"Unsupported output backend: {config.backend}")


def sht2x_crc8(data: bytes | list[int]) -> int:
    """Sensirion SHT2x CRC-8: polynomial x^8+x^5+x^4+1, initial value 0."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class SHT2xSensor:
    """SHT20/21/25 I²C protocol; complete FS400 probe wiring is unverified."""

    def __init__(
        self,
        config: Any,
        *,
        bus_factory: Callable[[int], Any] | None = None,
        message_factory: Any = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._bus_number = int(config.i2c_bus)
        self._address = int(config.address)
        self._bus_factory = bus_factory
        self._messages = message_factory
        self._sleep = sleep
        self._bus: Any = None
        self._lock = Lock()

    def _open(self) -> None:
        if self._bus is not None:
            return
        if self._bus_factory is None or self._messages is None:
            try:
                from smbus2 import SMBus, i2c_msg
            except ImportError as exc:
                raise SensorReadError("smbus2 is required for the SHT2x sensor") from exc
            self._bus_factory = self._bus_factory or SMBus
            self._messages = self._messages or i2c_msg
        try:
            self._bus = self._bus_factory(self._bus_number)
        except FileNotFoundError as exc:
            device = f"/dev/i2c-{self._bus_number}"
            setup = "Check that the configured I²C bus is enabled."
            if self._bus_number == 1:
                setup = "On Raspberry Pi OS, enable I²C in sudo raspi-config and reboot if needed."
            raise SensorReadError(f"SHT2x I²C device {device} is missing. {setup}") from exc
        self._bus.write_byte(self._address, 0xFE)
        self._sleep(0.020)

    def _sample(self, command: int, wait_seconds: float, status_bit: int) -> int:
        self._bus.write_byte(self._address, command)
        self._sleep(wait_seconds)
        # A raw I²C read sends no extra register address/SMBus block header.
        message = self._messages.read(self._address, 3)
        self._bus.i2c_rdwr(message)
        packet = bytes(message)
        if len(packet) != 3 or sht2x_crc8(packet[:2]) != packet[2]:
            raise SensorReadError("SHT2x checksum mismatch; sample discarded")
        raw = int.from_bytes(packet[:2], "big")
        if raw & 0x02 != status_bit:
            raise SensorReadError("SHT2x returned the wrong measurement type")
        return raw & 0xFFFC

    def read(self) -> tuple[float, float]:
        with self._lock:
            try:
                self._open()
                raw_t = self._sample(0xF3, 0.090, 0)
                raw_rh = self._sample(0xF5, 0.035, 2)
                temperature = -46.85 + 175.72 * raw_t / 65536.0
                humidity = -6.0 + 125.0 * raw_rh / 65536.0
                if not -40.0 <= temperature <= 125.0:
                    raise SensorReadError("SHT2x temperature is outside its specified measurement range")
                return temperature, min(100.0, max(0.0, humidity))
            except Exception as exc:
                # Reopen/reset on the next poll; never manufacture a substitute.
                self._close_bus()
                if isinstance(exc, SensorReadError):
                    raise
                raise SensorReadError(f"SHT2x I²C read failed: {exc}") from exc

    def _close_bus(self) -> None:
        bus, self._bus = self._bus, None
        if bus is not None:
            try:
                bus.close()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            self._close_bus()


class DisabledSensor:
    def read(self) -> tuple[float, float]:
        raise SensorReadError("Sensor is disabled")

    def close(self) -> None:
        pass


class DemoSensor:
    """Explicit, deterministic example data, labelled as demo by the runtime."""

    def read(self) -> tuple[float, float]:
        return 21.5, 52.0

    def close(self) -> None:
        pass


def make_sensor(config: Any) -> Any:
    factories = {"disabled": DisabledSensor, "demo": DemoSensor}
    if config.backend == "sht2x":
        return SHT2xSensor(config)
    if config.backend in factories:
        return factories[config.backend]()
    raise SensorReadError(f"Unsupported sensor backend: {config.backend}")
