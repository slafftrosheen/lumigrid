"""Saved panel presets have a protected API and independent revision boundary."""

from contextlib import ExitStack
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from lumigrid_matrix.api import create_app
from lumigrid_matrix.config import AppConfig, ConfigStore, PanelConfig
from lumigrid_matrix.drivers import SimulationOutput
from lumigrid_matrix.panel_profiles import PanelProfileStore
from lumigrid_matrix.runtime import MatrixRuntime


class PanelProfilesApiTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.store = ConfigStore(folder / "config.json")
        _, revision = self.store.snapshot()
        self.config = AppConfig(panels=PanelConfig(cols=32, rows=16, chain_length=2, parallel=1))
        self.config.display.fps = 1
        _, self.revision = self.store.save(self.config, revision)
        self.profiles = PanelProfileStore.for_config(self.store.path)
        self.runtime = MatrixRuntime(self.config, SimulationOutput(self.config.panels))
        self.key = "profiles-api-test-key-0000000000000000000"
        self.auth = {"Authorization": f"Bearer {self.key}"}
        self.network = Mock()
        self.network.status.return_value = {"available": False, "hostname": "test-controller", "interfaces": []}
        self.apply = Mock()
        self.apply.status.return_value = {"available": False, "state": "unavailable"}
        self.apply.busy.return_value = False
        app = create_app(self.runtime, self.store, token=self.key, network_monitor=self.network,
                         panel_apply=self.apply, panel_profiles=self.profiles)
        stack.enter_context(patch("lumigrid_matrix.api.os.geteuid", return_value=1000))
        self.client = stack.enter_context(TestClient(app, raise_server_exceptions=False))

    def collection(self):
        response = self.client.get("/api/panels/profiles", headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()

    def body(self, name="Bench panel", **changes):
        return {
            "name": name, "notes": "", "revision": self.collection()["revision"],
            "panels": PanelConfig(chain_length=1, parallel=1).model_dump(mode="json"),
            **changes,
        }

    def save(self, body):
        return self.client.post("/api/panels/profiles", json=body, headers=self.auth)

    def delete(self, profile_id, revision):
        return self.client.post("/api/panels/profiles/delete",
                                json={"id": profile_id, "revision": revision}, headers=self.auth)

    def assert_config_unchanged(self):
        self.assertEqual(self.store.snapshot()[1], self.revision)
        self.assertEqual(self.runtime.hardware_state()["active"]["panels"],
                         self.config.panels.model_dump(mode="json"))
        self.assertFalse(self.runtime.restart_required)
        self.apply.queue.assert_not_called()

    def test_profile_routes_require_authentication_before_creating_storage(self):
        body = {"name": "Bench panel", "panels": {"chain_length": 1, "parallel": 1}, "revision": "a" * 64}
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic invalid"}):
            responses = (
                self.client.get("/api/panels/profiles", headers=headers),
                self.client.post("/api/panels/profiles", json=body, headers=headers),
                self.client.post("/api/panels/profiles/delete", headers=headers,
                                 json={"id": "a" * 32, "revision": "a" * 64}),
            )
            for response in responses:
                self.assertEqual(response.status_code, 401, response.text)
                self.assertEqual(response.headers["www-authenticate"], "Bearer")
                self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertFalse(self.profiles.path.exists())
        self.assert_config_unchanged()

    def test_writes_require_json_and_same_origin(self):
        body = self.body()
        before = self.profiles.path.read_bytes()
        for path, command in (("/api/panels/profiles", body),
                              ("/api/panels/profiles/delete", {"id": "a" * 32, "revision": body["revision"]})):
            with self.subTest(path=path):
                foreign = self.client.post(path, json=command,
                                           headers={**self.auth, "Origin": "https://foreign.example"})
                self.assertEqual(foreign.status_code, 403)
                wrong_type = self.client.post(path, content=json.dumps(command),
                                              headers={**self.auth, "Content-Type": "text/plain"})
                self.assertEqual(wrong_type.status_code, 415)
                self.assertEqual(self.profiles.path.read_bytes(), before)
        accepted = self.client.post("/api/panels/profiles", json=body,
                                    headers={**self.auth, "Origin": "http://testserver"})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        profile = accepted.json()["profiles"][0]
        removed = self.client.post("/api/panels/profiles/delete",
                                   json={"id": profile["id"], "revision": accepted.json()["revision"]},
                                   headers={**self.auth, "Origin": "http://testserver"})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(removed.json()["profiles"], [])
        self.assert_config_unchanged()

    def test_create_update_delete_preserve_driver_settings_and_normalize_hardware(self):
        empty = self.collection()
        self.assertEqual(empty["profiles"], [])
        self.assertEqual(empty["schema_version"], 1)
        self.assertEqual(empty["max_profiles"], 16)
        self.assertRegex(empty["revision"], r"^[0-9a-f]{64}$")
        panels = PanelConfig(backend="hub75", confirmed=True, cols=64, rows=32,
                             chain_length=1, parallel=1, mapping="regular", scan_mode=1,
                             row_address_type=2, gpio_slowdown=4, pwm_bits=9,
                             pwm_lsb_nanoseconds=120, pwm_dither_bits=1,
                             limit_refresh_rate_hz=120, rgb_sequence="BGR", panel_type="FM6126A",
                             inverse_colors=True, luminance_correction=False,
                             disable_busy_waiting=True, disable_hardware_pulsing=True,
                             show_refresh_rate=True).model_dump(mode="json")
        original = copy.deepcopy(panels)
        created = self.save(self.body("  Bench one panel  ", notes="  Tested timing  ", panels=panels))
        self.assertEqual(created.status_code, 200, created.text)
        data = created.json()
        self.assertNotEqual(data["revision"], empty["revision"])
        self.assertEqual(data["max_profiles"], 16)
        self.assertEqual(len(data["profiles"]), 1)
        profile = data["profiles"][0]
        self.assertRegex(profile["id"], r"^[0-9a-f]{32}$")
        self.assertEqual(profile["name"], "Bench one panel")
        self.assertEqual(profile["notes"], "Tested timing")
        self.assertEqual(profile["panels"], {**panels, "backend": "simulator", "confirmed": False})
        self.assertEqual(panels, original)
        self.assertEqual(self.collection(), data)
        self.assert_config_unchanged()
        panels.update(chain_length=2, pixel_mapper="Rotate:90", confirmed=False)
        updated = self.save(self.body("Two panel column", id=profile["id"], panels=panels,
                                      revision=data["revision"]))
        self.assertEqual(updated.status_code, 200, updated.text)
        changed = updated.json()
        self.assertNotEqual(changed["revision"], data["revision"])
        self.assertEqual(len(changed["profiles"]), 1)
        self.assertEqual(changed["profiles"][0]["id"], profile["id"])
        self.assertEqual(changed["profiles"][0]["panels"], {**panels, "backend": "simulator", "confirmed": False})
        deleted = self.delete(profile["id"], changed["revision"])
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(deleted.json()["profiles"], [])
        self.assertEqual(self.collection(), deleted.json())
        self.assert_config_unchanged()

    def test_stale_create_update_and_delete_report_current_profile_revision(self):
        command = self.body()
        created = self.save(command).json()
        profile_id = created["profiles"][0]["id"]
        before = self.profiles.path.read_bytes()
        responses = (
            self.save({**command, "name": "Stale new profile"}),
            self.save({**command, "id": profile_id, "name": "Stale rename"}),
            self.delete(profile_id, command["revision"]),
        )
        for response in responses:
            self.assertEqual(response.status_code, 409, response.text)
            detail = response.json()["detail"]
            self.assertEqual(detail["revision"], created["revision"])
            self.assertIsInstance(detail["message"], str)
            self.assertIn("reload", detail["message"])
        self.assertEqual(self.profiles.path.read_bytes(), before)
        self.assertEqual(self.collection(), created)
        self.assert_config_unchanged()

    def test_profile_and_display_revisions_are_independent(self):
        created = self.save(self.body()).json()
        self.assert_config_unchanged()
        profile = created["profiles"][0]
        config = self.config.model_dump(mode="json")
        config["display"]["brightness"] = 17
        saved = self.client.put("/api/config", json={"config": config, "revision": self.revision},
                                headers=self.auth)
        self.assertEqual(saved.status_code, 200, saved.text)
        display_revision = saved.json()["revision"]
        self.assertNotEqual(display_revision, self.revision)
        self.assertEqual(self.collection(), created)
        wrong_revision = self.save(self.body("Changed", id=profile["id"], revision=display_revision))
        self.assertEqual(wrong_revision.status_code, 409)
        self.assertEqual(wrong_revision.json()["detail"]["revision"], created["revision"])
        updated = self.save(self.body("Changed", id=profile["id"], revision=created["revision"]))
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(self.store.snapshot()[1], display_revision)
        self.assertEqual(self.store.load().display.brightness, 17)
        self.assertFalse(self.runtime.restart_required)
        self.apply.queue.assert_not_called()

    def test_duplicate_casefold_names_and_missing_ids_preserve_profiles(self):
        first = self.save(self.body("Straße")).json()["profiles"][0]
        created = self.save(self.body("Other")).json()
        other = next(profile for profile in created["profiles"] if profile["id"] != first["id"])
        before = self.profiles.path.read_bytes()
        for profile_id in (None, other["id"]):
            response = self.save(self.body("  STRASSE  ", id=profile_id))
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIn("already exists", response.json()["detail"])
        for response in (self.save(self.body("Missing", id="0" * 32)),
                         self.delete("0" * 32, created["revision"])):
            self.assertEqual(response.status_code, 404, response.text)
            self.assertIn("no longer exists", response.json()["detail"])
        self.assertEqual(self.profiles.path.read_bytes(), before)
        self.assert_config_unchanged()

    def test_invalid_metadata_geometry_and_delete_payloads_are_json_422(self):
        command = self.body()
        before = self.profiles.path.read_bytes()
        changes = (
            {"name": "   "}, {"name": "Two\nlines"}, {"name": "x" * 65},
            {"notes": "x" * 241}, {"notes": None}, {"revision": "invalid"},
            {"id": "../../file"}, {"scenes": []}, {"panels": None},
            {"panels": {**command["panels"], "rows": True}},
            {"panels": {**command["panels"], "rows": "32"}},
            {"panels": {**command["panels"], "rows": 63}},
            {"panels": {**command["panels"], "pixel_mapper": "Unknown:1"}},
            {"panels": {**command["panels"], "pixel_mapper": "Remap:64,64|64,0n"}},
            {"panels": {**command["panels"], "mapping": "adafruit-hat", "parallel": 2}},
            {"panels": {**command["panels"], "sensor": {"backend": "sht2x"}}},
        )
        for change in changes:
            with self.subTest(change=change):
                response = self.save({**command, **change})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIsInstance(response.json()["detail"], list)
        for body in ({"id": "bad", "revision": command["revision"]},
                     {"id": "0" * 32, "revision": True},
                     {"id": "0" * 32, "revision": command["revision"], "name": "ignored"}):
            response = self.client.post("/api/panels/profiles/delete", json=body, headers=self.auth)
            self.assertEqual(response.status_code, 422, response.text)
            self.assertIsInstance(response.json()["detail"], list)
        self.assertEqual(self.profiles.path.read_bytes(), before)
        self.assert_config_unchanged()

    def test_numeric_overflow_in_profile_returns_json_422(self):
        command = self.body()
        command["panels"]["rows"] = "OVERFLOW"
        body = json.dumps(command).replace('"OVERFLOW"', "1e999")
        before = self.profiles.path.read_bytes()
        response = self.client.post("/api/panels/profiles", content=body,
                                    headers={**self.auth, "Content-Type": "application/json"})
        self.assertEqual(response.status_code, 422, response.text)
        errors = response.json()["detail"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(set(errors[0]), {"type", "loc", "msg"})
        self.assertEqual(errors[0]["loc"], ["body", "panels", "rows"])
        self.assertEqual(self.profiles.path.read_bytes(), before)
        self.assert_config_unchanged()

    def test_profile_capacity_is_16_and_existing_entries_can_still_be_edited(self):
        for index in range(16):
            response = self.save(self.body(f"Panel {index}"))
            self.assertEqual(response.status_code, 200, response.text)
        full = self.collection()
        before = self.profiles.path.read_bytes()
        rejected = self.save(self.body("Overflow"))
        self.assertEqual(rejected.status_code, 422)
        self.assertIn("16", rejected.json()["detail"])
        self.assertEqual(self.profiles.path.read_bytes(), before)
        updated = self.save(self.body("Updated", id=full["profiles"][0]["id"]))
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(len(updated.json()["profiles"]), 16)
        self.assertEqual(updated.json()["profiles"][0]["name"], "Updated")
        self.assert_config_unchanged()

    def test_malformed_profile_file_returns_503_without_harming_display_readiness(self):
        command = self.body()
        original_config = self.store.path.read_bytes()
        active = self.runtime.hardware_state()
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        for malformed in (b'{"PRIVATE MALFORMED PROFILES":', b'{"schema_version":true,"profiles":[]}'):
            with self.subTest(malformed=malformed):
                self.profiles.path.write_bytes(malformed)
                responses = (self.client.get("/api/panels/profiles", headers=self.auth),
                             self.save(command), self.delete("0" * 32, command["revision"]))
                for response in responses:
                    self.assertEqual(response.status_code, 503, response.text)
                    self.assertIn("unchanged", response.json()["detail"])
                    self.assertNotIn("PRIVATE MALFORMED PROFILES", response.text)
                    self.assertNotIn(str(self.profiles.path), response.text)
                self.assertEqual(self.profiles.path.read_bytes(), malformed)
                self.assertEqual(self.client.get("/healthz").status_code, 200)
                self.assertEqual(self.client.get("/api/health").status_code, 200)
                status = self.client.get("/api/status", headers=self.auth)
                self.assertEqual(status.status_code, 200)
                self.assertTrue(status.json()["output"]["healthy"])
                self.assertEqual(self.client.get("/api/frame.png", headers=self.auth).status_code, 200)
                self.assertEqual(self.client.get("/api/config", headers=self.auth).status_code, 200)
                self.assertEqual(self.store.path.read_bytes(), original_config)
                self.assertEqual(self.runtime.hardware_state(), active)
                self.assert_config_unchanged()

    def test_diagnostics_download_does_not_include_saved_profile_notes(self):
        created = self.save(self.body("PRIVATE PROFILE NAME", notes="PRIVATE PROFILE NOTES"))
        self.assertEqual(created.status_code, 200, created.text)
        response = self.client.get("/api/diagnostics", headers=self.auth)
        self.assertEqual(response.status_code, 200, response.text)
        for secret in (self.key, "PRIVATE PROFILE NAME", "PRIVATE PROFILE NOTES"):
            self.assertNotIn(secret, response.text)
        self.assertNotIn("profiles", response.json())
        self.assert_config_unchanged()


if __name__ == "__main__":
    unittest.main()
