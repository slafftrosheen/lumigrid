"""Draft panel setup never touches GPIO; managed apply is revision-bound."""

from contextlib import ExitStack
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from PIL import Image

from lumigrid_matrix.api import create_app
from lumigrid_matrix.config import ConfigStore, PanelConfig, panel_geometry
from lumigrid_matrix.drivers import SimulationOutput
from lumigrid_matrix.geometry import panel_layout
from lumigrid_matrix.panel_apply import ApplyError
from lumigrid_matrix.render import render_test
from lumigrid_matrix.runtime import MatrixRuntime


class PanelApiTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.store = ConfigStore(folder / "config.json")
        self.config, self.revision = self.store.snapshot()
        self.runtime = MatrixRuntime(self.config, SimulationOutput(self.config.panels))
        self.apply = Mock()
        self.apply.capabilities.return_value = {
            "apply_available": True, "native_available": True, "board_supported": True, "reason": None,
        }
        self.apply.status.return_value = {"available": True, "state": "idle", "job_id": None,
                                         "revision": None, "message": "No apply pending."}
        self.apply.busy.return_value = False
        self.auth = {"Authorization": "Bearer test-panel-controller-key-00000000"}
        app = create_app(self.runtime, self.store, token="test-panel-controller-key-00000000", panel_apply=self.apply)
        stack.enter_context(patch("lumigrid_matrix.api.os.geteuid", return_value=1000))
        self.client = stack.enter_context(TestClient(app))

    def draft(self, **panels):
        document = self.config.model_dump(mode="json")
        document["panels"].update(panels)
        return {"config": document}

    def test_every_panel_route_requires_authentication(self):
        for path in ("options", "state"):
            self.assertEqual(self.client.get(f"/api/panels/{path}").status_code, 401)
        for path, body in (("validate", self.draft()), ("preview", self.draft()), ("apply", {"revision": self.revision})):
            self.assertEqual(self.client.post(f"/api/panels/{path}", json=body).status_code, 401)
        self.apply.queue.assert_not_called()

    def test_catalog_exposes_exact_pinned_supported_choices_and_limits(self):
        response = self.client.get("/api/panels/options", headers=self.auth)
        self.assertEqual(response.status_code, 200)
        catalog = response.json()
        self.assertEqual(len(catalog["choices"]["multiplexing"]), 25)
        self.assertEqual(sum(item["available"] for item in catalog["choices"]["mapping"]), 6)
        self.assertEqual(len(catalog["pixel_mappers"]), 6)
        self.assertEqual(catalog["bounds"]["rows"], {"min": 8, "max": 64, "step": 2})
        self.assertEqual(catalog["driver"]["revision"], "a8dd6854580b7e2b18d0f697cec94415dd8824cd")
        self.assertTrue(catalog["capabilities"]["apply_available"])

    def test_one_and_two_panel_drafts_return_actual_geometry_without_saving(self):
        for chain, parallel, mapper, size in (
            (1, 1, "", (64, 64)), (2, 1, "", (128, 64)),
            (1, 2, "", (64, 128)), (2, 1, "V-mapper", (64, 128)),
            (2, 1, "Rotate:90", (64, 128)),
        ):
            with self.subTest(chain=chain, parallel=parallel, mapper=mapper):
                response = self.client.post("/api/panels/validate", headers=self.auth,
                                            json=self.draft(chain_length=chain, parallel=parallel, pixel_mapper=mapper))
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assertEqual((data["layout"]["width"], data["layout"]["height"]), size)
                self.assertEqual(data["layout"]["physical_panel_count"], chain * parallel)
                self.assertEqual((data["active_layout"]["width"], data["active_layout"]["height"]), (448, 128))
                self.assertTrue(data["restart_required"])
        self.assertEqual(self.store.snapshot()[1], self.revision)

    def test_unconfirmed_hardware_can_preview_but_cannot_be_saved_or_activated(self):
        draft = self.draft(backend="hub75", confirmed=False, chain_length=1, parallel=1)
        response = self.client.post("/api/panels/validate", json=draft, headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["confirmation_required"])
        self.assertFalse(response.json()["config"]["panels"]["confirmed"])
        preview = self.client.post("/api/panels/preview", json=draft, headers=self.auth)
        self.assertEqual(preview.status_code, 200, preview.text[:200])
        with Image.open(io.BytesIO(preview.content)) as image:
            self.assertEqual(image.size, (64, 64))
            self.assertEqual(image.getpixel((1, 1)), (0, 255, 0))
        saved = self.client.put("/api/config", json={**draft, "revision": self.revision}, headers=self.auth)
        self.assertEqual(saved.status_code, 422)
        self.assertEqual(self.runtime.status()["mode"], "simulator")
        self.assertEqual(self.store.snapshot()[1], self.revision)

    def test_old_configuration_is_normalized_with_new_driver_defaults(self):
        draft = self.draft()
        fields = ("scan_mode", "inverse_colors", "pwm_dither_bits", "limit_refresh_rate_hz",
                  "disable_busy_waiting", "luminance_correction")
        for key in fields:
            draft["config"]["panels"].pop(key)
        response = self.client.post("/api/panels/validate", json=draft, headers=self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["restart_required"])
        for key in fields:
            self.assertEqual(response.json()["config"]["panels"][key], getattr(self.config.panels, key))

    def test_invalid_hardware_drafts_stay_bounded_and_return_json_errors(self):
        invalid = (
            {"rows": 63}, {"cols": 15}, {"multiplexing": 25}, {"gpio_slowdown": 61},
            {"pwm_dither_bits": 3}, {"pixel_mapper": "Shell:echo"},
            {"mapping": "adafruit-hat", "parallel": 2},
            {"cols": 4096, "rows": 64, "chain_length": 255},
            {"chain_length": 1, "parallel": 1, "pixel_mapper": "Remap:64,64|64,0"},
        )
        for panels in invalid:
            with self.subTest(panels=panels):
                response = self.client.post("/api/panels/validate", json=self.draft(**panels), headers=self.auth)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIsInstance(response.json()["detail"], list)
        self.assertEqual(self.store.snapshot()[1], self.revision)

    def test_saved_panel_state_remains_separate_from_active_runtime(self):
        response = self.client.put("/api/config", json={**self.draft(chain_length=1, parallel=1), "revision": self.revision}, headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["restart_required"])
        state = self.client.get("/api/panels/state", headers=self.auth).json()
        self.assertEqual(state["active"]["panels"]["chain_length"], 7)
        self.assertEqual(state["layout"]["physical_panel_count"], 14)
        self.assertEqual(self.store.load().panels.chain_length, 1)
        status = self.client.get("/api/status", headers=self.auth).json()
        self.assertEqual(status["panel_layout"], state["layout"])
        state["layout"]["panels"][0]["x"] = -100
        self.assertGreaterEqual(self.runtime.hardware_state()["layout"]["panels"][0]["x"], 0)

    def test_apply_delegates_only_saved_revision_and_blocks_saves_until_completion(self):
        queued = {"state": "queued", "revision": self.revision, "job_id": "sample"}
        self.apply.queue.return_value = queued
        response = self.client.post("/api/panels/apply", json={"revision": self.revision}, headers=self.auth)
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json(), queued)
        self.apply.queue.assert_called_once_with(self.revision)
        self.apply.busy.return_value = True
        blocked = self.client.put("/api/config", json={**self.draft(chain_length=1, parallel=1), "revision": self.revision}, headers=self.auth)
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.store.snapshot()[1], self.revision)

    def test_apply_rejections_leave_runtime_and_saved_settings_untouched(self):
        for message in ("Settings changed; reload", "Managed panel apply is unavailable"):
            self.apply.queue.side_effect = ApplyError(message)
            response = self.client.post("/api/panels/apply", json={"revision": self.revision}, headers=self.auth)
            self.assertEqual(response.status_code, 409)
            self.assertIn(message, response.text)
        for body in ({"revision": "bad"}, {"revision": self.revision, "command": "reboot"}):
            self.assertEqual(self.client.post("/api/panels/apply", json=body, headers=self.auth).status_code, 422)
        self.assertEqual(self.store.snapshot()[1], self.revision)
        self.assertFalse(self.runtime.restart_required)


class LayoutRenderingTests(unittest.TestCase):
    def test_rotation_and_mirror_move_source_orientation_marker(self):
        # Native Rotate maps visible coordinates into the source canvas; the
        # physical source corner moves in the opposite visible direction.
        for mapper, marker in (("", (1, 1)), ("Rotate:90", (1, 61)),
                               ("Mirror:H", (61, 1)), ("Rotate:180", (61, 61)),
                               ("Rotate:270", (61, 1))):
            with self.subTest(mapper=mapper):
                panels = PanelConfig(chain_length=1, parallel=1, pixel_mapper=mapper)
                image = render_test(panel_geometry(panels), "grid", panels.cols, panels.rows, layout=panel_layout(panels))
                self.assertEqual(image.getpixel(marker), (0, 255, 0))

    def test_remap_leaves_unused_canvas_black_and_draws_only_visible_panels(self):
        panels = PanelConfig(chain_length=2, parallel=1, pixel_mapper="Remap:192,64|0,0n|128,0n")
        image = render_test(panel_geometry(panels), "grid", panels.cols, panels.rows, layout=panel_layout(panels))
        self.assertEqual(image.getpixel((80, 0)), (0, 0, 0))
        self.assertEqual(image.getpixel((128, 0)), (255, 45, 85))


if __name__ == "__main__":
    unittest.main()
