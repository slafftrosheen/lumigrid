"""Deterministic runtime and rendering checks without GPIO or live sensors."""

from datetime import datetime, timedelta, timezone
import io
import threading
import unittest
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
