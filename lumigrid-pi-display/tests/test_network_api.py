"""Network and downloadable diagnostics use the same auth boundary as controls."""

from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from lumigrid_matrix.api import create_app
from lumigrid_matrix.config import ConfigStore, panel_geometry
from lumigrid_matrix.runtime import MatrixRuntime


class NetworkStub:
    def __init__(self):
        self.calls = 0

    def status(self):
        self.calls += 1
        return {"available": False, "error": "Network details unavailable", "hostname": "lumigrid",
                "hotspot": {"configured": True, "ssid": "LumiGrid-123456", "state": "unavailable"},
                "interfaces": []}


class Output:
    def __init__(self, size):
        self.width, self.height = size

    def show(self, frame, brightness):
        pass

    def close(self):
        pass


class NetworkApiTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(tempfile.TemporaryDirectory())
        self.store = ConfigStore(Path(directory) / "config.json")
        config, revision = self.store.snapshot()
        config.scenes[0].text = "PRIVATE DISPLAY CONTENT"
        self.store.save(config, revision)
        self.runtime = MatrixRuntime(config, Output(panel_geometry(config.panels)))
        self.network = NetworkStub()
        self.key = "private-controller-key-0000000000000"
        self.auth = {"Authorization": f"Bearer {self.key}"}
        app = create_app(self.runtime, self.store, token=self.key, network_monitor=self.network)
        stack.enter_context(patch("lumigrid_matrix.api.os.geteuid", return_value=1000))
        self.client = stack.enter_context(TestClient(app))

    def test_unauthenticated_requests_cannot_query_network_or_download_report(self):
        for endpoint in ["/api/network", "/api/diagnostics"]:
            response = self.client.get(endpoint)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.network.calls, 0)

    def test_clock_changes_require_authentication_and_explicit_valid_input(self):
        endpoint = "/api/clock"
        timestamp = 1796036400
        with patch("lumigrid_matrix.system_clock.set_clock") as set_clock:
            self.assertEqual(self.client.post(endpoint, json={"unix_seconds": timestamp}).status_code, 401)
            for invalid in ({}, {"unix_seconds": str(timestamp)}, {"unix_seconds": 0}):
                self.assertEqual(self.client.post(endpoint, json=invalid, headers=self.auth).status_code, 422)
            set_clock.assert_not_called()
            result = self.client.post(endpoint, json={"unix_seconds": timestamp}, headers=self.auth)
            self.assertEqual(result.json(), {"automatic": False})
            set_clock.assert_called_once_with(timestamp)
            result = self.client.post(endpoint, json={"unix_seconds": None}, headers=self.auth)
            self.assertEqual(result.json(), {"automatic": True})
            set_clock.assert_called_with(None)

    def test_wifi_join_requires_authentication_and_does_not_echo_credentials(self):
        endpoint = "/api/network/join"
        credentials = {"ssid": "Workshop", "password": "test-secret-password", "hidden": True}
        with patch("lumigrid_matrix.wifi_join.queue") as queue:
            self.assertEqual(self.client.get(endpoint).status_code, 401)
            self.assertEqual(self.client.post(endpoint, json=credentials).status_code, 401)
            queue.assert_not_called()
            result = self.client.post(endpoint, json=credentials, headers=self.auth)
            self.assertEqual(result.status_code, 202)
            self.assertEqual(result.json(), {"state": "queued"})
            queue.assert_called_once_with("Workshop", "test-secret-password", True)
            invalid = self.client.post(endpoint, json={**credentials, "hidden": "yes"}, headers=self.auth)
            self.assertEqual(invalid.status_code, 422)
            self.assertNotIn(credentials["password"], invalid.text)

    def test_network_lookup_failure_does_not_change_controller_readiness(self):
        response = self.client.get("/api/network", headers=self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["available"])
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/api/status", headers=self.auth).status_code, 200)

    def test_report_includes_health_but_excludes_credentials_scenes_and_raw_errors(self):
        with self.runtime._lock:
            self.runtime._sensor_error = "private sensor details"
            self.runtime._output_error = "private driver details"
        report = self.client.get("/api/diagnostics", headers=self.auth)
        self.assertEqual(report.status_code, 200)
        self.assertIn("attachment", report.headers["content-disposition"])
        self.assertEqual(report.headers["cache-control"], "no-store")
        data = report.json()
        self.assertEqual(data["schema_version"], 1)
        self.assertIn("output", data["runtime"])
        self.assertEqual(data["network"]["hotspot"]["ssid"], "LumiGrid-123456")
        text = json.dumps(data)
        for private in [self.key, "PRIVATE DISPLAY CONTENT", "private sensor details", "private driver details"]:
            self.assertNotIn(private, text)
        self.assertNotIn("config", data)
        self.assertNotIn("scenes", data["runtime"])


if __name__ == "__main__":
    unittest.main()
