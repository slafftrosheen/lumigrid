"""A monotonic scene scheduler and independently polled sensor service."""

from __future__ import annotations

import copy
import io
import logging
import math
import threading
import time
from datetime import datetime, timezone
from typing import Callable
from zoneinfo import ZoneInfo

from PIL import Image, ImageEnhance

from .config import AppConfig
from .geometry import panel_layout
from .render import LABELS, TEST_PATTERNS, TEST_SEQUENCE, render_scene, render_test, resolve_test_panel, transition_frame

LOG = logging.getLogger(__name__)
SENSOR_CONNECTION_FIELDS = ("backend", "i2c_bus", "address")
RENDER_STALL_SECONDS = 5.0


def effective_brightness(display, local_time: datetime) -> int:
    """Night settings cap the daytime brightness; midnight-spanning windows work."""
    value = display.brightness if display.power else 0
    night = display.night
    if not night.enabled:
        return value
    minute = local_time.hour * 60 + local_time.minute
    start = int(night.start[:2]) * 60 + int(night.start[3:])
    end = int(night.end[:2]) * 60 + int(night.end[3:])
    active = start <= minute < end if start < end else minute >= start or minute < end
    return min(value, night.brightness) if active else value


class MatrixRuntime:
    def __init__(self, config: AppConfig, output, *, sensor_factory: Callable | None = None,
                 monotonic: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._config = config.model_copy(deep=True)
        self._active_panels = config.panels.model_copy(deep=True)
        self._active_sensor = config.sensor.model_copy(deep=True)
        # Layout mapping can be expensive for unusual pipelines. It is fixed
        # for this output's lifetime, so compute it once rather than per frame.
        self._active_layout = panel_layout(self._active_panels)
        self._output = output
        self._sensor_factory = sensor_factory
        self._monotonic, self._wall_clock = monotonic, wall_clock
        self._started = monotonic()
        self._scene_started = self._started
        self._scene_id = next(s.id for s in config.scenes if s.enabled)
        self._paused_at: float | None = None
        self._transition_from: Image.Image | None = None
        self._transition_started = self._started
        self._test_pattern: str | None = None
        self._test_target: dict | None = None
        self._test_started = 0.0
        self._test_until = 0.0
        self._last_raw = Image.new("RGB", (output.width, output.height), "black")
        self._frame = self._last_raw.copy()
        self._frame_id = 0
        self._png: bytes | None = None
        self._png_at = -math.inf
        self._sensor_sample: tuple[float, float] | None = None
        self._sensor_at: float | None = None
        self._sensor_error: str | None = None
        self._output_error: str | None = None
        self._last_frame_at: float | None = None
        self._output_failure_count = 0
        self._consecutive_output_failures = 0
        self._render_thread: threading.Thread | None = None
        self._sensor_thread: threading.Thread | None = None
        self._closed = False
        self._brightness = 0

    @property
    def restart_required(self) -> bool:
        with self._lock:
            return (self._config.panels != self._active_panels or any(
                getattr(self._config.sensor, field) != getattr(self._active_sensor, field)
                for field in SENSOR_CONNECTION_FIELDS
            ))

    def apply_config(self, config: AppConfig) -> None:
        """Publish a validated immutable snapshot; hardware changes wait for restart."""
        with self._lock:
            self._config = config.model_copy(deep=True)
            enabled = [scene for scene in config.scenes if scene.enabled]
            if not any(scene.id == self._scene_id for scene in enabled):
                self._select(enabled[0].id, self._monotonic())
            self._png_at = -math.inf

    def hardware_state(self) -> dict:
        with self._lock:
            return {
                "active": {
                    "panels": self._active_panels.model_dump(mode="json"),
                    "sensor_connection": {field: getattr(self._active_sensor, field) for field in SENSOR_CONNECTION_FIELDS},
                },
                "layout": copy.deepcopy(self._active_layout),
            }

    def start(self) -> None:
        if self._render_thread is not None:
            return
        if self._closed:
            raise RuntimeError("A closed runtime cannot be restarted")
        # A valid first frame exists before the HTTP listener opens.
        self.tick()
        if self._active_sensor.backend != "disabled":
            self._sensor_thread = threading.Thread(target=self._poll_sensor, name="matrix-sensor", daemon=True)
            self._sensor_thread.start()
        self._render_thread = threading.Thread(target=self._render_loop, name="matrix-render", daemon=True)
        self._render_thread.start()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        for thread in (self._render_thread, self._sensor_thread):
            if thread is not None:
                thread.join(timeout=3)
        # The renderer owns output while alive. Do not race a blocked native swap.
        if self._render_thread is None or not self._render_thread.is_alive():
            self._output.close()
        else:
            LOG.error("Renderer did not stop; process termination must release the native driver")

    def _elapsed(self, now: float) -> float:
        return max(0.0, (self._paused_at if self._paused_at is not None else now) - self._scene_started)

    def _select(self, scene_id: str, now: float) -> None:
        self._transition_from = self._last_raw.copy()
        self._transition_started = now
        self._scene_id, self._scene_started = scene_id, now
        if self._paused_at is not None:
            self._paused_at = now

    def control(self, action: str, *, scene_id: str | None = None,
                pattern: str | None = None, seconds: float = 10,
                panel: dict | None = None) -> dict:
        with self._lock:
            if panel is not None and action != "test":
                raise ValueError("A panel target is only used for a panel test")
            now = self._monotonic()
            enabled = [scene for scene in self._config.scenes if scene.enabled]
            if action == "pause":
                if self._paused_at is None:
                    self._paused_at = now
            elif action == "resume":
                if self._paused_at is not None:
                    self._scene_started += now - self._paused_at
                    self._paused_at = None
            elif action == "next":
                index = next(i for i, scene in enumerate(enabled) if scene.id == self._scene_id)
                self._select(enabled[(index + 1) % len(enabled)].id, now)
            elif action == "show":
                if scene_id not in {scene.id for scene in enabled}:
                    raise ValueError("Choose an enabled scene to show")
                self._select(scene_id, now)
            elif action == "test":
                if not isinstance(pattern, str) or pattern not in TEST_PATTERNS:
                    raise ValueError("Choose grid, red, green, blue, white, checkerboard, rows, columns or sequence")
                if (not isinstance(seconds, (int, float)) or isinstance(seconds, bool)
                        or not math.isfinite(seconds) or not 1 <= seconds <= 30):
                    raise ValueError("A panel test must last 1–30 seconds")
                if pattern == "sequence" and seconds < len(TEST_SEQUENCE):
                    raise ValueError("The full diagnostic sequence must last 8–30 seconds")
                resolve_test_panel(self._active_layout, panel)
                self._test_target = None if panel is None else dict(panel)
                self._test_started = now
                self._test_pattern, self._test_until = pattern, now + seconds
            elif action == "stop_test":
                self._finish_test()
            else:
                raise ValueError("Unknown control action")
            self._png_at = -math.inf
        return self.status()

    def _finish_test(self) -> None:
        was_testing = self._test_pattern is not None
        self._test_pattern = None
        self._test_target = None
        # The last raw frame may belong to the diagnostic. Do not fade it into
        # the playlist after expiry/cancellation, even when scenes advanced.
        if was_testing:
            self._transition_from = None

    def _diagnostic(self, now: float) -> dict | None:
        if self._closed or self._stop.is_set() or self._test_pattern is None or now >= self._test_until:
            return None
        duration = self._test_until - self._test_started
        elapsed = max(0.0, now - self._test_started)
        steps = TEST_SEQUENCE if self._test_pattern == "sequence" else (self._test_pattern,)
        dwell = duration / len(steps)
        index = min(len(steps) - 1, int(elapsed / dwell))
        return {
            "pattern": self._test_pattern, "current_pattern": steps[index],
            "target": None if self._test_target is None else dict(self._test_target),
            "duration_seconds": round(duration, 3), "elapsed_seconds": round(elapsed, 3),
            "remaining_seconds": round(max(0.0, self._test_until - now), 3),
            "step_index": index, "step_count": len(steps),
            "step_remaining_seconds": round(max(0.0, (index + 1) * dwell - elapsed), 3),
            "brightness_cap": 20,
        }

    def _advance(self, now: float):
        enabled = [scene for scene in self._config.scenes if scene.enabled]
        index = next(i for i, scene in enumerate(enabled) if scene.id == self._scene_id)
        if self._paused_at is None:
            elapsed = self._elapsed(now)
            total = sum(scene.duration for scene in enabled)
            if elapsed >= total:
                cycles = int(elapsed // total)
                self._scene_started += cycles * total
                elapsed -= cycles * total
            previous_id = self._scene_id
            while elapsed >= enabled[index].duration:
                duration = enabled[index].duration
                self._scene_started += duration
                elapsed -= duration
                index = (index + 1) % len(enabled)
            self._scene_id = enabled[index].id
            if self._scene_id != previous_id:
                self._transition_from = self._last_raw.copy()
                self._transition_started = now
        return enabled[index]

    def sensor_status(self, now: float | None = None) -> dict:
        with self._lock:
            now = self._monotonic() if now is None else now
            backend = self._active_sensor.backend
            age = None if self._sensor_at is None else max(0.0, now - self._sensor_at)
            state = "disabled" if backend == "disabled" else "starting"
            if self._sensor_sample is not None:
                state = "demo" if backend == "demo" else "ok"
            if self._sensor_error:
                state = "error"
            if age is not None and age > self._config.sensor.stale_seconds:
                state = "stale"
            temperature = humidity = None
            if state in {"ok", "demo"} and self._sensor_sample is not None:
                temperature = self._sensor_sample[0] + self._config.sensor.temperature_offset
                humidity = max(0, min(100, self._sensor_sample[1] + self._config.sensor.humidity_offset))
            return {
                "backend": backend, "state": state,
                "temperature_c": None if temperature is None else round(temperature, 2),
                "humidity_percent": None if humidity is None else round(humidity, 2),
                "age_seconds": None if age is None else round(age, 1),
                "error": self._sensor_error,
            }

    def tick(self) -> None:
        """One render step; exposed for deterministic host tests without threads."""
        try:
            self._render_frame()
        except Exception as exc:
            with self._lock:
                self._output_error = str(exc) or type(exc).__name__
                self._output_failure_count += 1
                self._consecutive_output_failures += 1
            raise

    def _render_frame(self) -> None:
        now = self._monotonic()
        with self._lock:
            config = self._config
            scene = self._advance(now)
            local_time = self._wall_clock().astimezone(ZoneInfo(config.display.timezone))
            brightness = effective_brightness(config.display, local_time)
            sensor = self.sensor_status(now)
            elapsed = self._elapsed(now)
            if self._test_pattern and now >= self._test_until:
                self._finish_test()
            diagnostic = self._diagnostic(now)
            diagnostic_progress = 0.0
            if diagnostic:
                dwell = (self._test_until - self._test_started) / diagnostic["step_count"]
                diagnostic_progress = ((now - self._test_started) / dwell) - diagnostic["step_index"]
            previous = self._transition_from
            transition_at = self._transition_started
        size = (self._output.width, self._output.height)
        if not config.display.power or brightness == 0:
            frame = Image.new("RGB", size, "black")
        elif diagnostic:
            frame = render_test(size, diagnostic["current_pattern"], self._active_panels.cols, self._active_panels.rows,
                                layout=self._active_layout, panel=diagnostic["target"], progress=diagnostic_progress)
            brightness = min(brightness, 20)
        else:
            frame = render_scene(scene, size, local_time, sensor, elapsed)
            duration = config.display.transition_ms / 1000
            if previous is not None and duration > 0:
                progress = (now - transition_at) / duration
                frame = transition_frame(previous, frame, progress, config.display.transition)
        self._output.show(frame, brightness)
        preview = frame if brightness == 100 else ImageEnhance.Brightness(frame).enhance(brightness / 100)
        with self._lock:
            self._last_raw, self._frame = frame, preview
            self._frame_id += 1
            self._brightness = brightness
            self._output_error = None
            self._last_frame_at = self._monotonic()
            self._consecutive_output_failures = 0

    def _render_loop(self) -> None:
        while not self._stop.is_set():
            before = self._monotonic()
            try:
                self.tick()
            except Exception:
                with self._lock:
                    first_failure = self._consecutive_output_failures == 1
                if first_failure:
                    LOG.exception("Display output failed; retrying once per second")
                self._stop.wait(1)
                continue
            with self._lock:
                interval = 1 / self._config.display.fps
            self._stop.wait(max(0.001, interval - (self._monotonic() - before)))

    def _poll_sensor(self) -> None:
        sensor = None
        try:
            while not self._stop.is_set():
                try:
                    if sensor is None:
                        factory = self._sensor_factory
                        if factory is None:
                            from .drivers import make_sensor
                            factory = make_sensor
                        sensor = factory(self._active_sensor)
                    temperature, humidity = sensor.read()
                    if not all(math.isfinite(v) for v in (temperature, humidity)):
                        raise ValueError("Sensor returned a non-finite measurement")
                    if not -60 <= temperature <= 150 or not 0 <= humidity <= 100:
                        raise ValueError("Sensor returned an out-of-range measurement")
                    with self._lock:
                        self._sensor_sample = (temperature, humidity)
                        self._sensor_at, self._sensor_error = self._monotonic(), None
                except Exception as exc:
                    with self._lock:
                        changed = self._sensor_error != str(exc)
                        self._sensor_error = str(exc)
                    if changed:
                        LOG.warning("Sensor read failed: %s", exc)
                    if sensor is not None:
                        try:
                            sensor.close()
                        except Exception:
                            LOG.debug("Error closing failed sensor", exc_info=True)
                        sensor = None
                with self._lock:
                    interval = self._config.sensor.poll_seconds
                self._stop.wait(interval)
        finally:
            if sensor is not None:
                sensor.close()

    def preview_png(self) -> bytes:
        now = self._monotonic()
        with self._lock:
            if self._png is not None and now - self._png_at < 0.45:
                return self._png
            frame = self._frame.copy()
        buffer = io.BytesIO()
        frame.save(buffer, format="PNG")
        with self._lock:
            self._png, self._png_at = buffer.getvalue(), now
            return self._png

    def status(self) -> dict:
        now = self._monotonic()
        with self._lock:
            enabled = [scene for scene in self._config.scenes if scene.enabled]
            index = next(i for i, scene in enumerate(enabled) if scene.id == self._scene_id)
            scene = enabled[index]
            warnings = []
            if self._active_panels.backend == "simulator":
                warnings.append("Simulator: no physical LED output")
            if self._active_sensor.backend == "demo":
                warnings.append("Sensor demonstration values are simulated")
            if self.restart_required:
                warnings.append("Saved hardware settings require a service restart")
            diagnostic = self._diagnostic(now)
            testing = diagnostic is not None
            if testing:
                warnings.append("Panel test brightness is capped at 20%; test stops automatically")
            elapsed = self._elapsed(now)
            running = self._render_thread is not None and self._render_thread.is_alive() and not self._stop.is_set()
            frame_age = None if self._last_frame_at is None else max(0.0, now - self._last_frame_at)
            if self._closed or self._stop.is_set():
                output_state = "stopped"
            elif self._output_error is not None:
                output_state = "error"
            elif self._render_thread is None:
                output_state = "starting"
            elif not running:
                output_state = "stopped"
            elif frame_age is None:
                output_state = "starting"
            elif frame_age > RENDER_STALL_SECONDS:
                output_state = "stalled"
            else:
                output_state = "ok"
            if output_state == "stalled":
                warnings.append("Output stalled: no rendered frame completed in the last 5 seconds")
            elif output_state == "error":
                warnings.append("Output error: showing the last successful frame while retrying")
            elif output_state == "stopped":
                warnings.append("Display renderer is stopped")
            return {
                "mode": self._active_panels.backend, "running": running,
                "power": self._config.display.power, "paused": self._paused_at is not None,
                "scene_id": scene.id, "scene_kind": scene.kind,
                "scene_label": LABELS[scene.kind], "scene_index": index,
                "scene_count": len(enabled), "elapsed_seconds": round(elapsed, 2),
                "remaining_seconds": round(max(0, scene.duration - elapsed), 2),
                "brightness": self._brightness, "width": self._output.width,
                "height": self._output.height, "panel_cols": self._active_panels.cols,
                "panel_rows": self._active_panels.rows,
                "panel_columns": self._output.width // self._active_panels.cols,
                "panel_rows_count": self._output.height // self._active_panels.rows,
                "panel_layout": copy.deepcopy(self._active_layout),
                "frame_id": self._frame_id, "uptime_seconds": round(max(0, now - self._started), 1),
                "local_time": self._wall_clock().astimezone(ZoneInfo(self._config.display.timezone)).isoformat(),
                "sensor": self.sensor_status(now), "restart_required": self.restart_required,
                "output_error": self._output_error, "warnings": warnings,
                "output": {
                    "state": output_state, "healthy": output_state == "ok",
                    "last_frame_age_seconds": None if frame_age is None else round(frame_age, 3),
                    "stall_timeout_seconds": RENDER_STALL_SECONDS,
                    "failure_count": self._output_failure_count,
                    "consecutive_failures": self._consecutive_output_failures,
                },
                "test_pattern": self._test_pattern if testing else None,
                "test_remaining_seconds": round(max(0, self._test_until - now), 1) if testing else 0,
                "diagnostic": diagnostic,
            }
