"""Deterministic runtime and rendering checks without GPIO or live sensors."""

from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import io
import threading
import time
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PIL import Image

from lumigrid_matrix.config import AppConfig, DisplayConfig, SceneConfig, panel_geometry
from lumigrid_matrix.render import render_scene, scene_text, transition_frame
from lumigrid_matrix.runtime import MatrixRuntime, effective_brightness


class FakeClock:
    def __init__(self):
        self.value = 100.0
        self.wall = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)

    def monotonic(self):
        return self.value

    def wall_clock(self):
        return self.wall

    def advance(self, seconds):
        self.value += seconds
        self.wall += timedelta(seconds=seconds)


class FakeOutput:
    def __init__(self, width=448, height=128):
        self.width, self.height = width, height
        self.image = None
        self.brightness = None
        self.closed = False

    def show(self, frame, brightness):
        if frame.size != (self.width, self.height):
            raise ValueError("driver received a frame with the wrong geometry")
        self.image = frame.copy()
        self.brightness = brightness

    def close(self):
        self.closed = True


class RuntimeTests(unittest.TestCase):
    def make_runtime(self, config=None, sensor_factory=None):
        config = config or AppConfig()
        self.clock = FakeClock()
        self.output = FakeOutput(*panel_geometry(config.panels))
        runtime = MatrixRuntime(config, self.output, sensor_factory=sensor_factory,
                                monotonic=self.clock.monotonic, wall_clock=self.clock.wall_clock)
        self.addCleanup(runtime.close)
        return runtime

    def test_rotation_at_boundaries_and_after_many_missed_cycles(self):
        config = AppConfig(scenes=[
            SceneConfig(id="a", kind="clock", duration=3),
            SceneConfig(id="b", kind="temperature", duration=5),
            SceneConfig(id="c", kind="date", duration=7),
        ])
        runtime = self.make_runtime(config)
        for advance, scene, elapsed in [(0, "a", 0), (2.5, "a", 2.5), (0.5, "b", 0), (5, "c", 0), (37, "a", 0)]:
            with self.subTest(advance=advance):
                self.clock.advance(advance)
                runtime.tick()
                state = runtime.status()
                self.assertEqual(state["scene_id"], scene)
                self.assertEqual(state["elapsed_seconds"], elapsed)
        self.clock.advance(1_000_003 - 45)
        runtime.tick()
        self.assertEqual(runtime.status()["scene_id"], "c")
        self.assertEqual(runtime.status()["elapsed_seconds"], 5)

    def test_pause_preserves_rotation_elapsed_but_clock_keeps_ticking(self):
        config = AppConfig()
        config.scenes[0].show_seconds = True
        config.scenes[0].duration = 10
        config.display.transition = "none"
        runtime = self.make_runtime(config)
        self.clock.advance(2)
        runtime.tick()
        before = self.output.image.tobytes()
        runtime.control("pause")
        self.clock.advance(30)
        runtime.tick()
        self.assertEqual(runtime.status()["scene_id"], "clock")
        self.assertEqual(runtime.status()["elapsed_seconds"], 2)
        self.assertNotEqual(before, self.output.image.tobytes())
        runtime.control("resume")
        self.clock.advance(7)
        runtime.tick()
        self.assertEqual(runtime.status()["elapsed_seconds"], 9)
        self.clock.advance(1)
        runtime.tick()
        self.assertEqual(runtime.status()["scene_id"], "temperature")
        self.assertEqual(runtime.status()["elapsed_seconds"], 0)

    def test_next_and_show_reset_duration_without_clearing_pause(self):
        runtime = self.make_runtime()
        self.clock.advance(4)
        runtime.control("pause")
        state = runtime.control("next")
        self.assertEqual(state["scene_id"], "temperature")
        self.assertTrue(state["paused"])
        self.assertEqual(state["elapsed_seconds"], 0)
        state = runtime.control("show", scene_id="clock")
        self.assertEqual(state["scene_id"], "clock")
        for scene in ["humidity", "does-not-exist", None]:
            with self.subTest(scene=scene), self.assertRaises(ValueError):
                runtime.control("show", scene_id=scene)
        with self.assertRaises(ValueError):
            runtime.control("unknown")

    def test_disabling_current_scene_selects_an_enabled_scene(self):
        runtime = self.make_runtime()
        runtime.control("pause")
        changed = AppConfig()
        changed.scenes[0].enabled = False
        runtime.apply_config(changed)
        runtime.tick()
        self.assertEqual(runtime.status()["scene_id"], "temperature")
        self.assertEqual(runtime.status()["scene_count"], 1)
        self.assertTrue(runtime.status()["paused"])

    def test_pending_hardware_changes_preserve_active_dimensions_and_sensor(self):
        runtime = self.make_runtime()
        changed = AppConfig()
        changed.panels.cols = 32
        changed.panels.backend = "hub75"
        changed.panels.confirmed = True
        changed.sensor.backend = "sht2x"
        runtime.apply_config(changed)
        runtime.tick()
        state = runtime.status()
        self.assertTrue(state["restart_required"])
        self.assertEqual((state["width"], state["height"]), (448, 128))
        self.assertEqual(state["panel_cols"], 64)
        self.assertEqual(state["mode"], "simulator")
        self.assertEqual(state["sensor"]["state"], "disabled")
        self.assertEqual(self.output.image.size, (448, 128))
        runtime.apply_config(AppConfig())
        self.assertFalse(runtime.restart_required)

    def test_night_schedule_caps_brightness_at_midnight_boundaries(self):
        display = DisplayConfig(brightness=60, night={"enabled": True, "start": "22:00", "end": "07:00", "brightness": 12})
        for hour, minute, expected in [(21, 59, 60), (22, 0, 12), (23, 59, 12), (0, 0, 12), (6, 59, 12), (7, 0, 60)]:
            with self.subTest(hour=hour, minute=minute):
                local = datetime(2026, 11, 29, hour, minute, tzinfo=ZoneInfo("Europe/Riga"))
                self.assertEqual(effective_brightness(display, local), expected)
        display.brightness = 5
        self.assertEqual(effective_brightness(display, datetime(2026, 11, 29, 23)), 5)
        display.power = False
        self.assertEqual(effective_brightness(display, datetime(2026, 11, 29, 12)), 0)
        self.assertEqual(effective_brightness(display, datetime(2026, 11, 29, 23)), 0)

    def test_same_day_night_window_is_end_exclusive(self):
        display = DisplayConfig(brightness=50, night={"enabled": True, "start": "12:00", "end": "14:00", "brightness": 8})
        for hour, expected in [(11, 50), (12, 8), (13, 8), (14, 50)]:
            self.assertEqual(effective_brightness(display, datetime(2026, 11, 29, hour)), expected)

    def test_diagnostics_are_timed_brightness_limited_and_obey_power(self):
        config = AppConfig()
        config.display.brightness = 80
        runtime = self.make_runtime(config)
        runtime.control("test", pattern="white", seconds=30)
        runtime.tick()
        self.assertEqual(self.output.brightness, 20)
        self.assertEqual(self.output.image.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(runtime.status()["test_pattern"], "white")
        config.display.power = False
        runtime.apply_config(config)
        runtime.tick()
        self.assertEqual(self.output.brightness, 0)
        self.assertIsNone(self.output.image.getbbox())
        config.display.power = True
        runtime.apply_config(config)
        self.clock.advance(30)
        runtime.tick()
        self.assertIsNone(runtime.status()["test_pattern"])
        self.assertEqual(self.output.brightness, 80)
        self.assertEqual(self.output.image.getpixel((0, 0)), (0, 0, 0))
        for seconds in [0, 31, float("nan")]:
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                runtime.control("test", pattern="white", seconds=seconds)

    def test_stopping_a_diagnostic_returns_to_the_playlist(self):
        runtime = self.make_runtime()
        runtime.control("test", pattern="blue", seconds=5)
        runtime.tick()
        runtime.control("stop_test")
        runtime.tick()
        self.assertIsNone(runtime.status()["test_pattern"])
        self.assertEqual(self.output.image.getpixel((0, 0)), (0, 0, 0))

    def run_sensor_reads(self, runtime, samples):
        """Run actual poll logic with deterministic reads and no real waits."""
        readings = iter(samples)
        captured = []

        class Sensor:
            def read(inner_self):
                value = next(readings)
                if isinstance(value, Exception):
                    raise value
                return value

            def close(inner_self):
                pass

        class StopAfterReads:
            stopped = False

            def is_set(inner_self):
                return inner_self.stopped or len(captured) >= len(samples)

            def wait(inner_self, interval):
                captured.append(runtime.sensor_status())
                self.clock.advance(interval)
                return inner_self.is_set()

            def set(inner_self):
                inner_self.stopped = True

        runtime._sensor_factory = lambda _config: Sensor()
        runtime._stop = StopAfterReads()
        runtime._poll_sensor()
        runtime._stop = threading.Event()
        return captured

    def test_failed_and_stale_readings_are_not_reported_as_live_numbers(self):
        config = AppConfig()
        config.sensor.backend = "sht2x"
        runtime = self.make_runtime(config)
        with self.assertLogs("lumigrid_matrix.runtime", level="WARNING"):
            snapshots = self.run_sensor_reads(runtime, [(20.5, 54.0), OSError("No ACK")])
        self.assertEqual(snapshots[0]["state"], "ok")
        self.assertEqual(snapshots[0]["temperature_c"], 20.5)
        self.assertEqual(snapshots[1]["state"], "error")
        self.assertIsNone(snapshots[1]["temperature_c"])
        self.assertIsNone(snapshots[1]["humidity_percent"])
        self.clock.advance(31)
        stale = runtime.sensor_status()
        self.assertEqual(stale["state"], "stale")
        self.assertIsNone(stale["temperature_c"])
        text, label = scene_text(config.scenes[1], self.clock.wall, stale)
        self.assertEqual(text, "--.-°C")
        self.assertEqual(label, "STALE SENSOR")

    def test_nonfinite_and_out_of_range_sensor_results_are_errors(self):
        config = AppConfig()
        config.sensor.backend = "sht2x"
        runtime = self.make_runtime(config)
        with self.assertLogs("lumigrid_matrix.runtime", level="WARNING"):
            snapshots = self.run_sensor_reads(runtime, [
                (float("nan"), 50.0), (20.0, float("inf")), (200.0, 50.0), (20.0, 101.0),
            ])
        for status in snapshots:
            self.assertEqual(status["state"], "error")
            self.assertIsNone(status["temperature_c"])
            self.assertIsNone(status["humidity_percent"])

    def test_demo_is_labeled_and_calibration_is_applied_only_to_valid_samples(self):
        config = AppConfig()
        config.sensor.backend = "demo"
        config.sensor.temperature_offset = -1.5
        config.sensor.humidity_offset = 20
        runtime = self.make_runtime(config)
        status = self.run_sensor_reads(runtime, [(22.0, 90.0)])[0]
        self.assertEqual(status["state"], "demo")
        self.assertEqual(status["temperature_c"], 20.5)
        self.assertEqual(status["humidity_percent"], 100)
        text, label = scene_text(config.scenes[1], self.clock.wall, status)
        self.assertEqual((text, label), ("+20.5°C", "DEMO"))
        self.assertIn("Sensor demonstration values are simulated", runtime.status()["warnings"])

    def test_preview_is_a_real_png_of_active_dimensions(self):
        runtime = self.make_runtime()
        runtime.tick()
        with Image.open(io.BytesIO(runtime.preview_png())) as preview:
            self.assertEqual(preview.format, "PNG")
            self.assertEqual(preview.size, (448, 128))
            self.assertIsNotNone(preview.getbbox())

    def test_render_failures_are_counted_and_success_clears_current_error(self):
        runtime = self.make_runtime()
        runtime.tick()
        self.clock.advance(2)
        with patch.object(self.output, "show", side_effect=OSError("output unavailable")):
            for _ in range(2):
                with self.assertRaises(OSError):
                    runtime.tick()
        failed = runtime.status()
        self.assertEqual(failed["output"]["state"], "error")
        self.assertFalse(failed["output"]["healthy"])
        self.assertEqual(failed["output"]["failure_count"], 2)
        self.assertEqual(failed["output"]["consecutive_failures"], 2)
        self.assertEqual(failed["output"]["last_frame_age_seconds"], 2)
        self.assertEqual(failed["output_error"], "output unavailable")
        runtime.tick()
        recovered = runtime.status()
        self.assertIsNone(recovered["output_error"])
        self.assertEqual(recovered["output"]["failure_count"], 2)
        self.assertEqual(recovered["output"]["consecutive_failures"], 0)
        self.assertEqual(recovered["output"]["last_frame_age_seconds"], 0)

    def test_blocked_output_is_stalled_without_blocking_status_or_png_reads(self):
        entered, release = threading.Event(), threading.Event()

        class BlockingOutput(FakeOutput):
            calls = 0

            def show(inner_self, frame, brightness):
                inner_self.calls += 1
                if inner_self.calls == 2:
                    entered.set()
                    if not release.wait(timeout=3):
                        raise TimeoutError("test output was not released")
                super().show(frame, brightness)

        clock = FakeClock()
        output = BlockingOutput()
        runtime = MatrixRuntime(AppConfig(), output, monotonic=clock.monotonic,
                                wall_clock=clock.wall_clock)
        self.addCleanup(runtime.close)
        self.addCleanup(release.set)
        runtime.start()
        self.assertTrue(entered.wait(timeout=1), "background renderer did not reach output")
        clock.advance(6)
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                # The blocking GPIO call must not retain the runtime status lock.
                status = pool.submit(runtime.status).result(timeout=0.5)
                png = pool.submit(runtime.preview_png).result(timeout=0.5)
                self.assertTrue(png.startswith(b"\x89PNG"))
                self.assertTrue(status["running"])
                self.assertEqual(status["output"]["state"], "stalled")
                self.assertFalse(status["output"]["healthy"])
                self.assertEqual(status["output"]["last_frame_age_seconds"], 6)
                self.assertEqual(status["output"]["failure_count"], 0)
                clock.advance(1)
                runtime.preview_png()
                self.assertEqual(runtime.status()["output"]["last_frame_age_seconds"], 7)
            finally:
                release.set()
        deadline = time.monotonic() + 1
        while not runtime.status()["output"]["healthy"] and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(runtime.status()["output"]["state"], "ok")
        self.assertEqual(runtime.status()["output"]["last_frame_age_seconds"], 0)
        runtime.close()
        self.assertEqual(runtime.status()["output"]["state"], "stopped")
        self.assertFalse(runtime.status()["output"]["healthy"])


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 29, 12, 34, 56, tzinfo=timezone.utc)
        self.sensor = {"state": "ok", "temperature_c": -5.5, "humidity_percent": 62.5}

    def test_every_scene_and_cyrillic_text_produces_pixels(self):
        for kind in ["clock", "temperature", "humidity", "date", "text"]:
            for family in ["sans", "mono"]:
                with self.subTest(kind=kind, family=family):
                    scene = SceneConfig(id="scene", kind=kind, text="Привет, Даугавпилс!", font=family)
                    result = render_scene(scene, (448, 64), self.now, self.sensor)
                    self.assertEqual(result.mode, "RGB")
                    self.assertEqual(result.size, (448, 64))
                    self.assertIsNotNone(result.getbbox())

    def test_long_text_moves_and_sensor_failure_does_not_reuse_a_number(self):
        scene = SceneConfig(id="text", kind="text", text="LUMIGRID LONG MESSAGE Привет!")
        first = render_scene(scene, (64, 32), self.now, self.sensor, 0)
        second = render_scene(scene, (64, 32), self.now, self.sensor, 1)
        self.assertNotEqual(first.tobytes(), second.tobytes())
        scene = SceneConfig(id="temp", kind="temperature", temperature_unit="F")
        self.assertEqual(scene_text(scene, self.now, self.sensor)[0], "+22.1°F")
        for state in ["disabled", "starting", "error", "stale"]:
            with self.subTest(state=state):
                text, label = scene_text(scene, self.now, {**self.sensor, "state": state})
                self.assertEqual(text, "--.-°F")
                self.assertTrue(label)

    def test_demo_label_is_visible_even_on_a_small_supported_canvas(self):
        scene = SceneConfig(id="temp", kind="temperature")
        live = render_scene(scene, (224, 16), self.now, self.sensor)
        demo = render_scene(scene, (224, 16), self.now, {**self.sensor, "state": "demo"})
        self.assertTrue(live.tobytes() != demo.tobytes(), "small displays must distinguish demonstration numbers")

    def test_multiline_custom_text_fits_all_lines_without_render_error(self):
        scene = SceneConfig(id="message", kind="text", text="FIRST\nSECOND")
        frame = render_scene(scene, (448, 128), self.now, self.sensor)
        occupied_rows = [frame.crop((0, y, frame.width, y + 1)).getbbox() is not None
                         for y in range(frame.height)]
        bands = sum(occupied and (index == 0 or not occupied_rows[index - 1])
                    for index, occupied in enumerate(occupied_rows))
        self.assertEqual(bands, 2, "both full text lines should be visible")
        self.assertGreaterEqual(frame.getbbox()[1], 3)
        self.assertLessEqual(frame.getbbox()[3], 125)
        scene.text = "FIRST\r\nSECOND"
        windows_text = render_scene(scene, (448, 128), self.now, self.sensor)
        self.assertTrue(frame.tobytes() == windows_text.tobytes())

    def test_excessive_line_breaks_preserve_content_as_one_line_on_tiny_canvas(self):
        lines = ["A", "B", "C", "D", "E", "F", "G", "H"]
        multiline = SceneConfig(id="dense", kind="text", text="\n".join(lines))
        single = SceneConfig(id="flat", kind="text", text=" ".join(lines))
        actual = render_scene(multiline, (128, 8), self.now, self.sensor)
        expected = render_scene(single, (128, 8), self.now, self.sensor)
        self.assertIsNotNone(actual.getbbox())
        self.assertTrue(actual.tobytes() == expected.tobytes())

    def test_transitions_have_correct_endpoints_and_pixel_content(self):
        red = Image.new("RGB", (4, 2), "red")
        blue = Image.new("RGB", (4, 2), "blue")
        for effect in ["fade", "slide"]:
            with self.subTest(effect=effect):
                self.assertEqual(transition_frame(red, blue, 0, effect).tobytes(), red.tobytes())
                self.assertEqual(transition_frame(red, blue, 1, effect).tobytes(), blue.tobytes())
        self.assertEqual(transition_frame(red, blue, 0.5, "fade").getpixel((0, 0)), (127, 0, 127))
        slide = transition_frame(red, blue, 0.5, "slide")
        self.assertEqual(slide.getpixel((0, 0)), (255, 0, 0))
        self.assertEqual(slide.getpixel((3, 0)), (0, 0, 255))
        self.assertEqual(transition_frame(red, blue, 0, "none").tobytes(), blue.tobytes())


if __name__ == "__main__":
    unittest.main()
