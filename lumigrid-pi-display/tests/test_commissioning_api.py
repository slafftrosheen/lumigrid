"""Authenticated commissioning commands drive bounded, isolated PNG output."""

from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from PIL import Image

from lumigrid_matrix.api import create_app
from lumigrid_matrix.config import AppConfig, ConfigStore, PanelConfig, SceneConfig
from lumigrid_matrix.drivers import SimulationOutput
from lumigrid_matrix.runtime import MatrixRuntime


class CommissioningApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.key = "commissioning-api-test-key-000000000000000"
        self.auth = {"Authorization": f"Bearer {self.key}"}
        self.now = 100.0
        self.config = AppConfig(
            panels=PanelConfig(cols=32, rows=16, chain_length=2, parallel=2,
                               pixel_mapper="Rotate:90"),
            scenes=[SceneConfig(id="private-scene", kind="text", duration=3600,
                                text="PRIVATE SCENE CONTENT")],
        )
        self.config.display.brightness = 80
        self.config.display.timezone = "UTC"
        self.config.display.transition_ms = 0
        self.store = ConfigStore(self.folder / "config.json")
        _, revision = self.store.snapshot()
        _, self.revision = self.store.save(self.config, revision)
        self.runtime = MatrixRuntime(
            self.config, SimulationOutput(self.config.panels),
            monotonic=lambda: self.now,
            wall_clock=lambda: datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
            + timedelta(seconds=self.now - 100),
        )
        self.network = Mock()
        self.network.status.return_value = {
            "available": False, "hostname": "test-controller", "interfaces": [],
        }
        self.apply = Mock()
        self.apply.status.return_value = {"available": False, "state": "unavailable"}
        self.apply.busy.return_value = False
        app = create_app(self.runtime, self.store, token=self.key,
                         network_monitor=self.network, panel_apply=self.apply)
        self.stack.enter_context(patch("lumigrid_matrix.api.os.geteuid", return_value=1000))
        # Advance real rendering explicitly so deadlines and decoded frames do
        # not race a background loop. Lifespan still owns runtime cleanup.
        self.stack.enter_context(patch.object(self.runtime, "start", side_effect=self.runtime.tick))
        self.client = self.stack.enter_context(TestClient(app, raise_server_exceptions=False))

    def post(self, command, **kwargs):
        return self.client.post("/api/control", json=command, headers=self.auth, **kwargs)

    def state(self):
        response = self.client.get("/api/status", headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def frame(self):
        response = self.client.get("/api/frame.png", headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text[:100])
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["cache-control"], "no-store")
        with Image.open(io.BytesIO(response.content)) as image:
            self.assertEqual(image.format, "PNG")
            return image.convert("RGB")

    def assert_isolated(self, image, tile):
        box = (tile["x"], tile["y"], tile["x"] + tile["width"], tile["y"] + tile["height"])
        self.assertIsNotNone(image.crop(box).getbbox(), "selected physical panel stayed dark")
        outside = image.copy()
        outside.paste((0, 0, 0), box)
        self.assertIsNone(outside.getbbox(), "pixels outside the selected panel were illuminated")

    def test_diagnostic_control_status_frames_and_download_require_authentication(self):
        command = {"action": "test", "pattern": "sequence", "seconds": 16,
                   "panel": {"chain": 1, "index": 0}}
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic invalid"}):
            for path in ("/api/status", "/api/frame.png", "/api/diagnostics"):
                with self.subTest(path=path, headers=headers):
                    response = self.client.get(path, headers=headers)
                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(response.headers["www-authenticate"], "Bearer")
                    self.assertEqual(response.headers["cache-control"], "no-store")
            response = self.client.post("/api/control", json=command, headers=headers)
            self.assertEqual(response.status_code, 401)
        self.assertIsNone(self.runtime.status()["diagnostic"])
        self.network.status.assert_not_called()

    def test_cross_origin_and_non_json_diagnostics_do_not_start_output(self):
        command = {"action": "test", "pattern": "white", "seconds": 5,
                   "panel": {"chain": 1, "index": 0}}
        foreign = self.client.post("/api/control", json=command,
                                   headers={**self.auth, "Origin": "https://foreign.example"})
        self.assertEqual(foreign.status_code, 403)
        wrong_type = self.client.post("/api/control", content=json.dumps(command),
                                      headers={**self.auth, "Content-Type": "text/plain"})
        self.assertEqual(wrong_type.status_code, 415)
        self.assertIsNone(self.state()["diagnostic"])
        self.assertEqual(self.store.snapshot()[1], self.revision)

    def test_targeted_sequence_status_and_png_cover_each_stage_then_expire(self):
        target = {"chain": 1, "index": 0}
        response = self.client.post(
            "/api/control", json={"action": "test", "pattern": "sequence", "seconds": 16,
                                  "panel": target},
            headers={**self.auth, "Origin": "http://testserver"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["diagnostic"], {
            "pattern": "sequence", "current_pattern": "red", "target": target,
            "duration_seconds": 16, "elapsed_seconds": 0, "remaining_seconds": 16,
            "step_index": 0, "step_count": 8, "step_remaining_seconds": 2, "brightness_cap": 20,
        })
        tile = next(tile for tile in response.json()["panel_layout"]["panels"]
                    if (tile["chain"], tile["index"]) == (1, 0))
        self.assertEqual((tile["width"], tile["height"]), (16, 32))
        stages = ("red", "green", "blue", "white", "grid", "checkerboard", "rows", "columns")
        for index, pattern in enumerate(stages):
            with self.subTest(pattern=pattern):
                self.now = 100 + 2 * index
                self.runtime.tick()
                state = self.state()
                diagnostic = state["diagnostic"]
                self.assertEqual(state["test_pattern"], "sequence")
                self.assertEqual(state["test_remaining_seconds"], 16 - 2 * index)
                self.assertEqual(diagnostic["current_pattern"], pattern)
                self.assertEqual(diagnostic["target"], target)
                self.assertEqual(diagnostic["step_index"], index)
                self.assertEqual(diagnostic["remaining_seconds"], 16 - 2 * index)
                self.assertEqual(diagnostic["step_remaining_seconds"], 2)
                self.assertEqual(state["brightness"], 20)
                frame = self.frame()
                self.assertEqual(frame.size, (32, 64))
                self.assert_isolated(frame, tile)
                if index < 4:
                    # The PNG shows the same 20% brightness cap as the output.
                    color = ((51, 0, 0), (0, 51, 0), (0, 0, 51), (51, 51, 51))[index]
                    self.assertEqual(frame.getpixel((tile["x"], tile["y"])), color)
        self.now = 116
        self.runtime.tick()
        state = self.state()
        self.assertIsNone(state["diagnostic"])
        self.assertIsNone(state["test_pattern"])
        self.assertEqual(state["test_remaining_seconds"], 0)
        self.assertEqual(state["brightness"], 80)
        self.assertEqual(self.store.snapshot()[1], self.revision)

    def test_individual_new_patterns_and_stop_are_wired(self):
        target = {"chain": 0, "index": 1}
        for pattern in ("checkerboard", "rows", "columns"):
            with self.subTest(pattern=pattern):
                response = self.post({"action": "test", "pattern": pattern, "seconds": 1,
                                      "panel": target})
                self.assertEqual(response.status_code, 200, response.text)
                diagnostic = response.json()["diagnostic"]
                self.assertEqual(diagnostic["current_pattern"], pattern)
                self.assertEqual(diagnostic["step_count"], 1)
                self.assertEqual(diagnostic["duration_seconds"], 1)
                self.assertEqual(diagnostic["target"], target)
                self.runtime.tick()
                tile = next(tile for tile in self.state()["panel_layout"]["panels"]
                            if (tile["chain"], tile["index"]) == (0, 1))
                self.assert_isolated(self.frame(), tile)
        cancelled = self.post({"action": "stop_test"})
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertIsNone(cancelled.json()["diagnostic"])
        self.runtime.tick()
        self.assertEqual(self.state()["brightness"], 80)

    def test_invalid_commands_leave_running_diagnostic_and_deadline_unchanged(self):
        valid = {"action": "test", "pattern": "sequence", "seconds": 16,
                 "panel": {"chain": 1, "index": 0}}
        accepted = self.post(valid)
        self.assertEqual(accepted.status_code, 200)
        baseline = accepted.json()["diagnostic"]
        commands = [
            {"action": "test"}, {**valid, "pattern": "unknown"}, {**valid, "pattern": None},
            *({**valid, "seconds": seconds} for seconds in (0, 7.999, 31, True, "16", None)),
            {**valid, "action": "pause"}, {**valid, "restart": True},
        ]
        targets = ({}, {"chain": 0}, {"chain": -1, "index": 0}, {"chain": 3, "index": 0},
                   {"chain": 0, "index": 255}, {"chain": True, "index": 0},
                   {"chain": "0", "index": 0}, {"chain": 0, "index": 0.0},
                   {"chain": 0, "index": 2}, {"chain": 0, "index": 0, "extra": True}, [0, 0])
        commands.extend({**valid, "panel": target} for target in targets)
        for command in commands:
            with self.subTest(command=command):
                response = self.post(command)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn("detail", response.json())
                self.assertEqual(self.state()["diagnostic"], baseline)
                self.assertFalse(self.state()["paused"])

    def test_nonfinite_durations_return_json_validation_errors_without_replacing_test(self):
        accepted = self.post({"action": "test", "pattern": "red", "seconds": 10})
        self.assertEqual(accepted.status_code, 200)
        for literal in ("NaN", "1e999", "-1e999"):
            with self.subTest(literal=literal):
                response = self.client.post(
                    "/api/control",
                    content='{"action":"test","pattern":"white","seconds":' + literal + '}',
                    headers={**self.auth, "Content-Type": "application/json"},
                )
                self.assertEqual(response.status_code, 422, response.text)
                for error in response.json()["detail"]:
                    self.assertEqual(set(error), {"type", "loc", "msg"})
                    self.assertEqual(error["loc"], ["body", "seconds"])
                self.assertEqual(self.state()["diagnostic"], accepted.json()["diagnostic"])

    def test_nonfinite_draft_validation_and_preview_are_json_422_without_side_effects(self):
        accepted = self.post({"action": "test", "pattern": "red", "seconds": 10})
        self.assertEqual(accepted.status_code, 200)
        original = self.store.path.read_bytes()
        active = self.runtime.hardware_state()
        for path in ("/api/panels/validate", "/api/panels/preview"):
            for section, field in (("sensor", "poll_seconds"), ("panels", "rows")):
                for literal in ("NaN", "1e999"):
                    with self.subTest(path=path, section=section, field=field, literal=literal):
                        document = self.config.model_dump(mode="json")
                        document[section][field] = "NONFINITE"
                        body = json.dumps({"config": document}).replace('"NONFINITE"', literal)
                        response = self.client.post(path, content=body,
                                                    headers={**self.auth, "Content-Type": "application/json"})
                        self.assertEqual(response.status_code, 422, response.text)
                        self.assertEqual(response.headers["content-type"], "application/json")
                        errors = response.json()["detail"]
                        self.assertEqual(len(errors), 1)
                        self.assertEqual(set(errors[0]), {"type", "loc", "msg"})
                        self.assertEqual(errors[0]["loc"], [section, field])
                        self.assertEqual(self.store.path.read_bytes(), original)
                        self.assertEqual(self.runtime.hardware_state(), active)
                        self.assertEqual(self.state()["diagnostic"], accepted.json()["diagnostic"])

    def test_target_validation_uses_active_panels_after_saving_new_geometry(self):
        draft = self.config.model_dump(mode="json")
        draft["panels"]["chain_length"] = 3
        saved = self.client.put("/api/config", json={"config": draft, "revision": self.revision},
                                headers=self.auth)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()["restart_required"])
        rejected = self.post({"action": "test", "pattern": "white", "seconds": 5,
                              "panel": {"chain": 0, "index": 2}})
        self.assertEqual(rejected.status_code, 422, rejected.text)
        self.assertIsNone(self.state()["diagnostic"])
        accepted = self.post({"action": "test", "pattern": "white", "seconds": 5,
                              "panel": {"chain": 0, "index": 1}})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual((accepted.json()["width"], accepted.json()["height"]), (32, 64))

    def test_diagnostics_download_includes_safe_test_metadata(self):
        response = self.post({"action": "test", "pattern": "sequence", "seconds": 16,
                              "panel": {"chain": 1, "index": 1}})
        self.assertEqual(response.status_code, 200)
        self.now += 6
        self.runtime.tick()
        with self.runtime._lock:
            self.runtime._output_error = "PRIVATE DRIVER DETAILS"
            self.runtime._sensor_error = "PRIVATE SENSOR DETAILS"
        response = self.client.get("/api/diagnostics", headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["content-disposition"],
                         'attachment; filename="lumigrid-diagnostics.json"')
        report = response.json()
        self.assertEqual(report["schema_version"], 1)
        self.assertIsNotNone(datetime.fromisoformat(report["generated_at"]).tzinfo)
        self.assertEqual(report["runtime"]["diagnostic"], self.state()["diagnostic"])
        self.assertEqual(report["runtime"]["diagnostic"]["current_pattern"], "white")
        self.assertTrue(report["runtime"]["output_error_present"])
        self.assertTrue(report["runtime"]["sensor"]["error_present"])
        for secret in (self.key, "PRIVATE SCENE CONTENT", "private-scene",
                       "PRIVATE DRIVER DETAILS", "PRIVATE SENSOR DETAILS"):
            self.assertNotIn(secret, response.text)
        self.assertNotIn("config", report)
        self.assertNotIn("scenes", report["runtime"])
        self.assertNotIn("output_error", report["runtime"])
        self.assertNotIn("error", report["runtime"]["sensor"])
        self.post({"action": "stop_test"})
        self.assertIsNone(self.client.get("/api/diagnostics", headers=self.auth).json()["runtime"]["diagnostic"])


if __name__ == "__main__":
    unittest.main()
