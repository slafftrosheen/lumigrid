"""Bounded diagnostic sequences and exact physical-panel isolation without GPIO."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import threading
import unittest
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from lumigrid_matrix.config import AppConfig, PanelConfig, SceneConfig, panel_geometry
from lumigrid_matrix.geometry import panel_layout
from lumigrid_matrix.render import TEST_SEQUENCE, render_scene, render_test
from lumigrid_matrix.runtime import MatrixRuntime


class Clock:
    def __init__(self):
        self.value = 100.0
        self.wall = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)

    def advance(self, seconds):
        self.value += seconds
        self.wall += timedelta(seconds=seconds)


class Output:
    def __init__(self, size):
        self.width, self.height = size
        self.frame = None
        self.brightness = None
        self.frames = 0

    def show(self, frame, brightness):
        self.frame = frame.copy()
        self.brightness = brightness
        self.frames += 1

    def close(self):
        pass


class CommissioningTests(unittest.TestCase):
    def make_runtime(self, panels=None, config=None, output_type=Output):
        self.config = config or AppConfig(
            panels=panels or PanelConfig(chain_length=2, parallel=1),
            scenes=[SceneConfig(id="clock", kind="clock", duration=3600)],
        )
        self.clock = Clock()
        self.output = output_type(panel_geometry(self.config.panels))
        runtime = MatrixRuntime(self.config, self.output, monotonic=lambda: self.clock.value,
                                wall_clock=lambda: self.clock.wall)
        self.addCleanup(runtime.close)
        return runtime

    def active_tile(self, runtime, panel):
        return next(tile for tile in runtime.hardware_state()["layout"]["panels"]
                    if (tile["chain"], tile["index"]) == (panel["chain"], panel["index"]))

    def assert_isolated(self, image, tile):
        box = (tile["x"], tile["y"], tile["x"] + tile["width"], tile["y"] + tile["height"])
        self.assertIsNotNone(image.crop(box).getbbox(), "selected panel was not illuminated")
        outside = image.copy()
        ImageDraw.Draw(outside).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill="black")
        self.assertIsNone(outside.getbbox(), "another panel or a canvas gap was illuminated")

    def test_sequence_visits_all_stages_and_ends_at_total_deadline(self):
        runtime = self.make_runtime()
        state = runtime.control("test", pattern="sequence", seconds=16)
        self.assertEqual(state["diagnostic"]["step_count"], 8)
        self.assertEqual(state["diagnostic"]["duration_seconds"], 16)
        for index, pattern in enumerate(TEST_SEQUENCE):
            if index:
                self.clock.advance(2)
            runtime.tick()
            diagnostic = runtime.status()["diagnostic"]
            self.assertEqual(diagnostic["pattern"], "sequence")
            self.assertEqual(diagnostic["current_pattern"], pattern)
            self.assertEqual(diagnostic["step_index"], index)
            self.assertEqual(diagnostic["step_remaining_seconds"], 2)
            self.assertEqual(diagnostic["remaining_seconds"], 16 - 2 * index)
            self.assertEqual(diagnostic["brightness_cap"], 20)
            self.assertIsNone(diagnostic["target"])
            self.assertLessEqual(self.output.brightness, 20)
        self.clock.advance(2)
        self.assertIsNone(runtime.status()["diagnostic"])
        self.assertIsNone(runtime.status()["test_pattern"])
        runtime.tick()
        self.assertEqual(self.output.brightness, self.config.display.brightness)
        self.assertEqual(self.output.frame.getpixel((0, 0)), (0, 0, 0))

    def test_large_monotonic_jump_skips_expired_stages_without_extending_test(self):
        runtime = self.make_runtime()
        runtime.control("test", pattern="sequence", seconds=24)
        self.clock.advance(22.5)
        runtime.tick()
        state = runtime.status()["diagnostic"]
        self.assertEqual(state["current_pattern"], "columns")
        self.assertEqual(state["step_remaining_seconds"], 1.5)
        self.assertEqual(self.output.frames, 1)
        self.clock.advance(1000)
        runtime.tick()
        self.assertIsNone(runtime.status()["diagnostic"])
        self.assertEqual(self.output.frames, 2)

    def test_every_stage_isolated_to_rotated_rectangular_panel(self):
        runtime = self.make_runtime(PanelConfig(cols=64, rows=32, chain_length=2, parallel=1,
                                                pixel_mapper="Rotate:90"))
        target = {"chain": 0, "index": 0}
        tile = self.active_tile(runtime, target)
        self.assertEqual((tile["width"], tile["height"]), (32, 64))
        runtime.control("test", pattern="sequence", seconds=16, panel=target)
        for index, _pattern in enumerate(TEST_SEQUENCE):
            if index:
                self.clock.advance(2)
            runtime.tick()
            self.assert_isolated(self.output.frame, tile)
            self.assertEqual(runtime.status()["diagnostic"]["target"], target)

    def test_targeted_sweeps_traverse_selected_panel_instead_of_entire_wall(self):
        runtime = self.make_runtime(PanelConfig(cols=32, rows=16, chain_length=3, parallel=2))
        target = {"chain": 1, "index": 0}
        tile = self.active_tile(runtime, target)
        for pattern in ("rows", "columns"):
            runtime.control("test", pattern=pattern, seconds=10, panel=target)
            runtime.tick()
            start = self.output.frame.getbbox()
            if pattern == "rows":
                self.assertEqual(start, (tile["x"], tile["y"], tile["x"] + 32, tile["y"] + 1))
            else:
                self.assertEqual(start, (tile["x"], tile["y"], tile["x"] + 1, tile["y"] + 16))
            self.clock.advance(5)
            runtime.tick()
            middle = self.output.frame.getbbox()
            self.assertEqual(middle[1 if pattern == "rows" else 0], tile["y"] + 8 if pattern == "rows" else tile["x"] + 16)
            self.assert_isolated(self.output.frame, tile)

    def test_discarded_and_approximate_targets_are_rejected_without_replacing_current_test(self):
        configurations = (
            (PanelConfig(cols=32, rows=16, chain_length=2, parallel=1,
                         pixel_mapper="Remap:80,16|0,0n|0,0x"), {"chain": 0, "index": 1}, "discarded"),
            (PanelConfig(cols=64, rows=32, chain_length=2, parallel=1,
                         pixel_mapper="Rotate:90;Remap:32,128|0,0n|16,0n"), {"chain": 0, "index": 0}, "approximate"),
            (PanelConfig(rows=16, cols=32, chain_length=1, parallel=1, multiplexing=19),
             {"chain": 0, "index": 0}, "approximate"),
        )
        for panels, target, message in configurations:
            with self.subTest(mapper=panels.pixel_mapper, multiplexing=panels.multiplexing):
                runtime = self.make_runtime(panels)
                runtime.control("test", pattern="red", seconds=5)
                with self.assertRaisesRegex(ValueError, message):
                    runtime.control("test", pattern="white", seconds=5, panel=target)
                self.assertEqual(runtime.status()["test_pattern"], "red")
                runtime.tick()  # Whole-display testing is still available.
                self.assertEqual(self.output.frame.getpixel((0, 0)), (255, 0, 0))

    def test_saved_geometry_does_not_change_the_targetable_active_panels(self):
        runtime = self.make_runtime()
        updated = self.config.model_copy(deep=True)
        updated.panels.chain_length = 3
        runtime.apply_config(updated)
        self.assertTrue(runtime.restart_required)
        runtime.control("test", pattern="white", seconds=5, panel={"chain": 0, "index": 1})
        runtime.tick()
        self.assert_isolated(self.output.frame, self.active_tile(runtime, {"chain": 0, "index": 1}))
        with self.assertRaisesRegex(ValueError, "active"):
            runtime.control("test", pattern="white", seconds=5, panel={"chain": 0, "index": 2})

    def test_bad_durations_and_targets_never_overwrite_a_running_diagnostic(self):
        runtime = self.make_runtime()
        runtime.control("test", pattern="red", seconds=20)
        for seconds in (0, 31, True, None, "10", float("nan"), float("inf")):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                runtime.control("test", pattern="white", seconds=seconds)
        for seconds in (1, 7.999):
            with self.subTest(sequence_seconds=seconds), self.assertRaisesRegex(ValueError, "8–30"):
                runtime.control("test", pattern="sequence", seconds=seconds)
        for target in ({}, {"chain": 0}, {"chain": True, "index": 0}, {"chain": "0", "index": 0},
                       {"chain": 0, "index": -1}, {"chain": 3, "index": 0},
                       {"chain": 0, "index": 0, "command": "restart"}, [0, 0]):
            with self.subTest(target=target), self.assertRaises(ValueError):
                runtime.control("test", pattern="white", seconds=5, panel=target)
        with self.assertRaises(ValueError):
            runtime.control("next", panel={"chain": 0, "index": 0})
        self.assertEqual(runtime.status()["test_pattern"], "red")
        self.assertEqual(runtime.status()["test_remaining_seconds"], 20)

    def test_target_and_status_are_immutable_snapshots(self):
        runtime = self.make_runtime()
        requested = {"chain": 0, "index": 0}
        status = runtime.control("test", pattern="white", seconds=5, panel=requested)
        requested["index"] = 1
        status["diagnostic"]["target"]["chain"] = 2
        runtime.tick()
        self.assertEqual(runtime.status()["diagnostic"]["target"], {"chain": 0, "index": 0})
        self.assert_isolated(self.output.frame, self.active_tile(runtime, {"chain": 0, "index": 0}))

    def test_power_and_night_brightness_apply_without_pausing_diagnostic_deadline(self):
        config = AppConfig(panels=PanelConfig(chain_length=1, parallel=1))
        config.display.brightness = 100
        config.display.timezone = "UTC"
        config.display.night.enabled = True
        config.display.night.start, config.display.night.end = "11:00", "13:00"
        config.display.night.brightness = 7
        runtime = self.make_runtime(config=config)
        runtime.control("test", pattern="sequence", seconds=16)
        runtime.tick()
        self.assertEqual(self.output.brightness, 7)
        config.display.power = False
        runtime.apply_config(config)
        self.clock.advance(5)
        runtime.tick()
        self.assertIsNone(self.output.frame.getbbox())
        self.assertEqual(self.output.brightness, 0)
        self.assertEqual(runtime.status()["diagnostic"]["current_pattern"], "blue")
        config.display.power = True
        runtime.apply_config(config)
        self.clock.advance(11)
        runtime.tick()
        self.assertIsNone(runtime.status()["diagnostic"])
        self.assertEqual(self.output.brightness, 7)

    def test_cancel_or_expiry_does_not_fade_a_test_frame_into_the_playlist(self):
        for cancelled in (True, False):
            with self.subTest(cancelled=cancelled):
                config = AppConfig(panels=PanelConfig(chain_length=1, parallel=1), scenes=[
                    SceneConfig(id="clock", kind="clock", duration=1),
                    SceneConfig(id="message", kind="text", text="Ready", duration=100),
                ])
                config.display.transition_ms = 3000
                runtime = self.make_runtime(config=config)
                runtime.control("test", pattern="white", seconds=2)
                runtime.tick()
                self.clock.advance(1.1)
                runtime.tick()  # The playlist advances behind the test.
                self.assertEqual(runtime.status()["scene_id"], "message")
                if cancelled:
                    runtime.control("stop_test")
                else:
                    self.clock.advance(0.9)
                runtime.tick()
                normal = render_scene(config.scenes[1], panel_geometry(config.panels),
                                      self.clock.wall.astimezone(ZoneInfo(config.display.timezone)),
                                      runtime.sensor_status(), runtime.status()["elapsed_seconds"])
                self.assertEqual(self.output.frame.tobytes(), normal.tobytes())
                self.assertIsNone(runtime.status()["diagnostic"])

    def test_pause_and_replacement_preserve_playlist_state(self):
        runtime = self.make_runtime()
        runtime.control("pause")
        runtime.control("test", pattern="sequence", seconds=8, panel={"chain": 0, "index": 0})
        self.clock.advance(3)
        runtime.control("test", pattern="checkerboard", seconds=2, panel={"chain": 0, "index": 1})
        self.assertEqual(runtime.status()["diagnostic"]["step_count"], 1)
        self.assertEqual(runtime.status()["test_remaining_seconds"], 2)
        self.clock.advance(2)
        runtime.tick()
        self.assertIsNone(runtime.status()["diagnostic"])
        self.assertTrue(runtime.status()["paused"])
        self.assertEqual(runtime.status()["elapsed_seconds"], 0)
        runtime.control("resume")
        self.clock.advance(1)
        self.assertEqual(runtime.status()["elapsed_seconds"], 1)

    def test_stopping_a_test_does_not_wait_for_a_blocked_output(self):
        entered, release = threading.Event(), threading.Event()

        class BlockedOutput(Output):
            def show(inner, frame, brightness):
                entered.set()
                if not release.wait(timeout=2):
                    raise TimeoutError("Output was not released")
                super().show(frame, brightness)

        runtime = self.make_runtime(output_type=BlockedOutput)
        runtime.control("test", pattern="sequence", seconds=16, panel={"chain": 0, "index": 0})
        with ThreadPoolExecutor(max_workers=2) as pool:
            rendered = pool.submit(runtime.tick)
            self.assertTrue(entered.wait(timeout=1))
            try:
                cancelled = pool.submit(runtime.control, "stop_test").result(timeout=0.5)
                self.assertIsNone(cancelled["diagnostic"])
            finally:
                release.set()
            rendered.result(timeout=1)
        runtime.tick()
        self.assertIsNone(runtime.status()["diagnostic"])

    def test_closed_runtime_has_no_active_diagnostic(self):
        runtime = self.make_runtime()
        runtime.control("test", pattern="white", seconds=10)
        runtime.close()
        self.assertIsNone(runtime.status()["diagnostic"])
        self.assertIsNone(runtime.status()["test_pattern"])


class DiagnosticPatternTests(unittest.TestCase):
    def test_checkerboard_and_sweep_endpoints_are_bounded_to_the_selected_tile(self):
        panels = PanelConfig(rows=16, cols=32, chain_length=2, parallel=1,
                             pixel_mapper="Remap:96,32|48,8n|0,0n")
        layout = panel_layout(panels)
        kwargs = {"layout": layout, "panel": {"chain": 0, "index": 0}}
        image = render_test(panel_geometry(panels), "checkerboard", panels.cols, panels.rows, **kwargs)
        self.assertEqual(image.getpixel((48, 8)), (255, 255, 255))
        self.assertEqual(image.getpixel((56, 8)), (0, 0, 0))
        self.assertEqual(image.getpixel((48, 16)), (0, 0, 0))
        for pattern, expected in (("rows", (48, 23, 80, 24)), ("columns", (79, 8, 80, 24))):
            image = render_test(panel_geometry(panels), pattern, panels.cols, panels.rows, progress=1, **kwargs)
            self.assertEqual(image.getbbox(), expected)

    def test_renderer_rejects_targets_without_layout_and_nonfinite_progress(self):
        for arguments in ({"panel": {"chain": 0, "index": 0}}, {"progress": float("nan")},
                          {"progress": float("inf")}, {"progress": "0.5"}):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                render_test((64, 64), "grid", 64, 64, **arguments)


if __name__ == "__main__":
    unittest.main()
