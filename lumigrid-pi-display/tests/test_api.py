"""Authenticated API, streamed body bounds, and safe CLI preflight checks."""

from contextlib import ExitStack, redirect_stdout
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from lumigrid_matrix.__main__ import main
from lumigrid_matrix.access import DEFAULT_PASSWORD
from lumigrid_matrix.api import MAX_REQUEST_BYTES, RequestSizeLimit, create_app
from lumigrid_matrix.config import AppConfig, ConfigStore, panel_geometry
from lumigrid_matrix.runtime import MatrixRuntime


class FakeOutput:
    def __init__(self, size):
        self.width, self.height = size
        self.closed = False

    def show(self, frame, brightness):
        if frame.size != (self.width, self.height):
            raise ValueError("wrong output dimensions")

    def close(self):
        self.closed = True


class ApiTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        self.store = ConfigStore(Path(directory) / "config.json")
        config, revision = self.store.snapshot()
        config.display.fps = 1
        self.store.save(config, revision)
        self.output = FakeOutput(panel_geometry(config.panels))
        self.runtime = MatrixRuntime(config, self.output)
        self.token = "test-matrix-key-00000000000000000000000000000000"
        self.auth = {"Authorization": f"Bearer {self.token}"}
        self.app = create_app(self.runtime, self.store, token=self.token)
        stack.enter_context(patch("lumigrid_matrix.api.os.geteuid", return_value=1000))
        self.client = stack.enter_context(TestClient(self.app))

    def test_network_mode_requires_authentication_and_queues_both_modes(self):
        path = "/api/network/mode"
        with (
            patch("lumigrid_matrix.api.NetworkMonitor.status", return_value={"hotspot": {"configured": True}}),
            patch("lumigrid_matrix.api.wifi_join.queue_mode") as queue_mode,
        ):
            self.assertEqual(self.client.post(path, json={"mode": "wifi"}).status_code, 401)
            self.assertEqual(self.client.post(path, json={"mode": "other"}, headers=self.auth).status_code, 422)
            queue_mode.assert_not_called()
            for mode in ("hotspot", "wifi"):
                response = self.client.post(path, json={"mode": mode}, headers=self.auth)
                self.assertEqual(response.status_code, 202)
                self.assertEqual(response.json(), {"state": "queued", "mode": mode})
                queue_mode.assert_called_once_with(mode)
                queue_mode.reset_mock()

    def test_dashboard_credentials_can_be_changed_and_persisted(self):
        path = "/api/access"
        new_token = "updated-matrix-token-000000000000"
        password = "new dashboard passphrase"
        change = {"token": new_token, "password": password}
        self.assertEqual(self.client.patch(path, json=change).status_code, 401)
        updated = self.client.patch(path, json=change, headers=self.auth)
        self.assertEqual(updated.status_code, 200)
        session = updated.json()["session"]
        self.assertNotIn(password, session)
        self.assertEqual(self.client.get("/api/status", headers=self.auth).status_code, 401)
        new_auth = {"Authorization": f"Bearer {new_token}"}
        self.assertEqual(self.client.get("/api/status", headers=new_auth).status_code, 200)

        restarted = create_app(self.runtime, self.store, token=self.token, default_web_password=True)
        with TestClient(restarted) as client:
            login = client.post(path + "/login", json={"credential": password})
            self.assertEqual(login.json(), {"session": session})
            session_auth = {"Authorization": f"Bearer {session}"}
            changed = client.patch(path, json={"password": "another dashboard passphrase"}, headers=session_auth)
            self.assertEqual(changed.status_code, 200)
            self.assertEqual(client.get("/api/status", headers=session_auth).status_code, 401)
            self.assertEqual(client.get("/api/status", headers=new_auth).status_code, 200)

    def test_installed_dashboard_default_password(self):
        app = create_app(self.runtime, self.store, token=self.token, default_web_password=True)
        with TestClient(app) as client:
            response = client.post("/api/access/login", json={"credential": DEFAULT_PASSWORD})
            self.assertEqual(response.status_code, 200)
            self.assertNotEqual(response.json()["session"], self.token)
            headers = {"Authorization": f"Bearer {response.json()['session']}"}
            self.assertEqual(client.get("/api/status", headers=headers).status_code, 200)

    def get_settings(self):
        response = self.client.get("/api/config", headers=self.auth)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def update_body(self):
        settings = self.get_settings()
        return {"config": settings["config"], "revision": settings["revision"]}

    def test_health_is_public_but_every_data_route_requires_the_key(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["auth_required"], True)
        self.assertEqual(self.client.get("/healthz").json(), {"ok": True})
        for route in ["/api/status", "/api/config", "/api/frame.png"]:
            for headers in [{}, {"Authorization": "Bearer incorrect"}, {"Authorization": "Basic invalid"}]:
                with self.subTest(route=route, headers=headers):
                    response = self.client.get(route, headers=headers)
                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(response.headers["www-authenticate"], "Bearer")
        body = self.update_body()
        self.assertEqual(self.client.put("/api/config", json=body).status_code, 401)
        self.assertEqual(self.client.post("/api/control", json={"action": "next"}).status_code, 401)
        self.assertEqual(self.runtime.status()["scene_id"], "clock")

    def test_config_persists_and_stale_revision_returns_conflict(self):
        body = self.update_body()
        old_revision = body["revision"]
        body["config"]["display"]["brightness"] = 72
        first = self.client.put("/api/config", json=body, headers=self.auth)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(self.store.load().display.brightness, 72)
        self.assertNotEqual(first.json()["revision"], old_revision)
        body["config"]["display"]["brightness"] = 20
        second = self.client.put("/api/config", json=body, headers=self.auth)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["detail"]["revision"], first.json()["revision"])
        self.assertEqual(self.store.load().display.brightness, 72)

    def test_saved_geometry_requires_restart_and_keeps_current_frame_dimensions(self):
        body = self.update_body()
        body["config"]["panels"]["cols"] = 32
        changed = self.client.put("/api/config", json=body, headers=self.auth)
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertTrue(changed.json()["restart_required"])
        self.assertEqual(changed.json()["config"]["panels"]["cols"], 32)
        status = self.client.get("/api/status", headers=self.auth).json()
        self.assertTrue(status["restart_required"])
        self.assertEqual((status["width"], status["height"]), (448, 128))
        with Image.open(io.BytesIO(self.client.get("/api/frame.png", headers=self.auth).content)) as image:
            self.assertEqual(image.size, (448, 128))

    def test_validation_errors_including_embedded_value_errors_are_json_422(self):
        original = self.update_body()
        invalid_configs = []
        duplicate = copy.deepcopy(original)
        duplicate["config"]["scenes"][1]["id"] = "clock"
        invalid_configs.append(duplicate)
        all_disabled = copy.deepcopy(original)
        for scene in all_disabled["config"]["scenes"]:
            scene["enabled"] = False
        invalid_configs.append(all_disabled)
        invalid_night = copy.deepcopy(original)
        invalid_night["config"]["display"]["night"].update(enabled=True, start="07:00", end="07:00")
        invalid_configs.append(invalid_night)
        brightness = copy.deepcopy(original)
        brightness["config"]["display"]["brightness"] = 101
        invalid_configs.append(brightness)
        unknown = copy.deepcopy(original)
        unknown["config"]["unexpected"] = True
        invalid_configs.append(unknown)
        for index, body in enumerate(invalid_configs):
            with self.subTest(index=index):
                response = self.client.put("/api/config", json=body, headers=self.auth)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIsInstance(response.json()["detail"], list)
        self.assertEqual(self.store.snapshot()[1], original["revision"])

    def test_failed_disk_write_returns_503_without_applying_draft(self):
        body = self.update_body()
        body["config"]["display"]["power"] = False
        with patch.object(self.store, "save", side_effect=OSError("disk full")):
            response = self.client.put("/api/config", json=body, headers=self.auth)
        self.assertEqual(response.status_code, 503)
        self.assertTrue(self.runtime.status()["power"])
        self.assertTrue(self.store.load().display.power)
        self.assertNotIn("Traceback", response.text)

    def test_corrupt_config_read_is_503_and_preserves_running_configuration(self):
        self.store.path.write_bytes(b"{broken")
        response = self.client.get("/api/config", headers=self.auth)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.store.path.read_bytes(), b"{broken")
        self.assertTrue(self.runtime.status()["power"])

    def test_origin_and_content_type_checks_prevent_cross_origin_writes(self):
        command = {"action": "next"}
        rejected = self.client.post("/api/control", json=command,
                                    headers={**self.auth, "Origin": "https://unrelated.example"})
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(self.runtime.status()["scene_id"], "clock")
        wrong_type = self.client.post("/api/control", content=json.dumps(command),
                                      headers={**self.auth, "Content-Type": "text/plain"})
        self.assertEqual(wrong_type.status_code, 415)
        accepted = self.client.post("/api/control", json=command,
                                    headers={**self.auth, "Origin": "http://testserver"})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["scene_id"], "temperature")

    def test_invalid_controls_are_422_and_valid_controls_are_wired(self):
        for command in [{"action": "show", "scene_id": "missing"}, {"action": "test", "seconds": 31, "pattern": "white"}, {"action": "test"}, {"action": "wrong"}]:
            with self.subTest(command=command):
                response = self.client.post("/api/control", json=command, headers=self.auth)
                self.assertEqual(response.status_code, 422)
        paused = self.client.post("/api/control", json={"action": "pause"}, headers=self.auth)
        self.assertTrue(paused.json()["paused"])
        resumed = self.client.post("/api/control", json={"action": "resume"}, headers=self.auth)
        self.assertFalse(resumed.json()["paused"])

    def test_response_headers_and_real_png_preview(self):
        response = self.client.get("/api/frame.png", headers=self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
        self.assertIn("script-src 'self'", response.headers["content-security-policy"])
        with Image.open(io.BytesIO(response.content)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (448, 128))
            self.assertIsNotNone(image.getbbox())
        denied = self.client.get("/api/status")
        self.assertIn("content-security-policy", denied.headers)
        index = self.client.get("/")
        self.assertEqual(index.status_code, 200)
        self.assertIn("LumiGrid", index.text)

    def test_oversized_http_body_is_rejected_before_json_parsing(self):
        response = self.client.put("/api/config", content=b"x" * (MAX_REQUEST_BYTES + 1),
                                   headers={**self.auth, "Content-Type": "application/json"})
        self.assertEqual(response.status_code, 413)

    def test_health_reports_unhealthy_output_even_while_thread_is_alive(self):
        actual = self.runtime.status()
        self.assertTrue(actual["output"]["healthy"])
        self.assertIn("last_frame_age_seconds", actual["output"])
        self.assertIn("failure_count", actual["output"])
        for state in ["starting", "stalled", "error", "stopped"]:
            status = copy.deepcopy(actual)
            status["running"] = True
            status["output"].update(state=state, healthy=False)
            with self.subTest(state=state), patch.object(self.runtime, "status", return_value=status):
                health = self.client.get("/api/health")
                self.assertEqual(health.status_code, 503)
                self.assertFalse(health.json()["ok"])
                self.assertTrue(health.json()["auth_required"])
                self.assertEqual(health.json()["output_state"], state)
                readiness = self.client.get("/healthz")
                self.assertEqual(readiness.status_code, 503)
                self.assertEqual(readiness.json(), {"ok": False})


class StreamLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_chunked_body_limit_does_not_trust_content_length(self):
        reached_app = False
        sent = []
        chunks = iter([
            {"type": "http.request", "body": b"x" * (MAX_REQUEST_BYTES // 2), "more_body": True},
            {"type": "http.request", "body": b"x" * (MAX_REQUEST_BYTES // 2 + 1), "more_body": False},
        ])

        async def receive():
            return next(chunks)

        async def send(message):
            sent.append(message)

        async def app(scope, receive, send):
            nonlocal reached_app
            reached_app = True

        scope = {"type": "http", "method": "PUT", "path": "/api/config", "headers": [(b"content-length", b"1")]}
        await RequestSizeLimit(app)(scope, receive, send)
        self.assertFalse(reached_app)
        self.assertEqual(sent[0]["status"], 413)
        self.assertEqual(json.loads(sent[1]["body"])["detail"], "Request exceeds 64 KiB")

    async def test_valid_stream_is_reassembled_without_changing_bytes(self):
        received = []
        sent = []
        chunks = iter([
            {"type": "http.request", "body": b'{"action":', "more_body": True},
            {"type": "http.request", "body": b'"next"}', "more_body": False},
        ])

        async def receive():
            return next(chunks)

        async def send(message):
            sent.append(message)

        async def app(scope, receive, send):
            received.append(await receive())
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        await RequestSizeLimit(app)({"type": "http", "method": "POST"}, receive, send)
        self.assertEqual(received, [{"type": "http.request", "body": b'{"action":"next"}', "more_body": False}])
        self.assertEqual(sent[0]["status"], 204)


class CliPreflightTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "config.json"

    def test_non_loopback_without_key_is_rejected_before_creating_configuration(self):
        with patch.dict(os.environ, {"LUMIGRID_TOKEN": ""}), self.assertLogs(level="ERROR"):
            code = main(["--host", "0.0.0.0", "--port", "8080", "--config", str(self.path)])
        self.assertEqual(code, 2)
        self.assertFalse(self.path.exists())

    def test_check_config_is_read_only_and_never_initializes_missing_file(self):
        with self.assertLogs(level="ERROR"):
            missing = main(["--config", str(self.path), "--check-config"])
        self.assertEqual(missing, 2)
        self.assertFalse(self.path.exists())
        self.path.write_text(AppConfig().model_dump_json(), encoding="utf-8")
        before = self.path.read_bytes()
        with redirect_stdout(io.StringIO()) as output:
            code = main(["--config", str(self.path), "--check-config"])
        self.assertEqual(code, 0)
        self.assertIn("448 × 128", output.getvalue())
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_write_defaults_preserves_existing_operator_settings(self):
        config = AppConfig()
        config.display.brightness = 67
        self.path.write_text(config.model_dump_json(), encoding="utf-8")
        before = self.path.read_bytes()
        with redirect_stdout(io.StringIO()):
            code = main(["--config", str(self.path), "--write-defaults"])
        self.assertEqual(code, 0)
        self.assertEqual(self.path.read_bytes(), before)

    def test_api_rejects_starting_as_root(self):
        store = ConfigStore(self.path)
        config = store.load()
        runtime = MatrixRuntime(config, FakeOutput(panel_geometry(config.panels)))
        self.addCleanup(runtime.close)
        app = create_app(runtime, store, token="a" * 32)
        with patch("lumigrid_matrix.api.os.geteuid", return_value=0):
            with self.assertRaisesRegex(RuntimeError, "root"):
                with TestClient(app):
                    pass


if __name__ == "__main__":
    unittest.main()
