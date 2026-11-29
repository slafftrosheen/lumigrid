"""Startup privilege boundaries and bounded configuration reads."""

from contextlib import ExitStack
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from lumigrid_matrix.__main__ import _drop_simulator_privileges, _read_existing_config, main
from lumigrid_matrix.config import AppConfig, ConfigStore


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "config.json"
        self.path.write_bytes(ConfigStore._serialize(AppConfig()))

    def test_read_only_validation_does_not_create_a_config_lock(self):
        self.assertEqual(_read_existing_config(self.path), AppConfig())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_read_rejects_symlink_hardlink_fifo_and_oversized_input(self):
        link = self.path.with_name("link.json")
        link.symlink_to(self.path)
        with self.assertRaises(OSError):
            _read_existing_config(link)
        link.unlink()
        os.link(self.path, link)
        with self.assertRaisesRegex(ValueError, "one link"):
            _read_existing_config(self.path)
        link.unlink()
        fifo = self.path.with_name("pipe.json")
        os.mkfifo(fifo)
        with self.assertRaisesRegex(ValueError, "regular file"):
            _read_existing_config(fifo)
        self.path.write_bytes(b" " * (ConfigStore.MAX_CONFIG_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "size limit"):
            _read_existing_config(self.path)

    def test_simulator_rejects_root_primary_group_before_any_identity_change(self):
        account = SimpleNamespace(pw_name="display", pw_uid=1000, pw_gid=0)
        with patch("os.geteuid", return_value=0), patch("pwd.getpwnam", return_value=account), \
                patch("os.initgroups") as groups, patch("os.setgid") as setgid, patch("os.setuid") as setuid:
            with self.assertRaisesRegex(ValueError, "primary group"):
                _drop_simulator_privileges("display")
        groups.assert_not_called()
        setgid.assert_not_called()
        setuid.assert_not_called()

    def _run_main(self, backend, *, driver_drops=True):
        config = AppConfig()
        config.panels.backend = backend
        config.panels.confirmed = backend == "hub75"
        self.path.write_bytes(ConfigStore._serialize(config))
        identity = {"uid": 0, "gid": 0}
        output, runtime = Mock(), Mock()
        observations = []

        def make_output(panels, brightness, drop_user):
            observations.append(("output", identity["uid"], identity["gid"],
                                 self.path.with_name(".config.json.lock").exists()))
            if panels.backend == "hub75" and driver_drops:
                identity.update(uid=1000, gid=1000)
            return output

        def serve(*args, **kwargs):
            observations.append(("http", identity["uid"], identity["gid"],
                                 self.path.with_name(".config.json.lock").exists()))

        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {"LUMIGRID_TOKEN": "k" * 32,
                                                        "LUMIGRID_REQUIRE_HUB75": "1"}, clear=True))
            stack.enter_context(patch("os.geteuid", side_effect=lambda: identity["uid"]))
            stack.enter_context(patch("os.getegid", side_effect=lambda: identity["gid"]))
            stack.enter_context(patch("pwd.getpwnam", return_value=SimpleNamespace(pw_name="lumigrid", pw_uid=1000, pw_gid=1000)))
            stack.enter_context(patch("os.initgroups"))
            stack.enter_context(patch("os.setgid", side_effect=lambda gid: identity.update(gid=gid)))
            stack.enter_context(patch("os.setuid", side_effect=lambda uid: identity.update(uid=uid)))
            # Root startup must use the bounded read, not create its lock via load.
            stack.enter_context(patch.object(ConfigStore, "load", side_effect=AssertionError("root load created a lock")))
            stack.enter_context(patch("lumigrid_matrix.drivers.make_output", side_effect=make_output))
            stack.enter_context(patch("lumigrid_matrix.runtime.MatrixRuntime", return_value=runtime))
            stack.enter_context(patch("lumigrid_matrix.api.create_app", return_value=object()))
            stack.enter_context(patch("lumigrid_matrix.network.NetworkMonitor"))
            stack.enter_context(patch("uvicorn.run", side_effect=serve))
            with self.assertLogs("lumigrid_matrix.__main__", level="INFO"):
                result = main(["--config", str(self.path), "--drop-user", "lumigrid"])
        return result, observations, output, runtime

    def test_root_simulator_drops_before_output_lock_and_http(self):
        result, observations, output, runtime = self._run_main("simulator")
        self.assertEqual(result, 0)
        self.assertEqual(observations, [("output", 1000, 1000, False), ("http", 1000, 1000, True)])
        runtime.close.assert_called_once()
        output.close.assert_not_called()

    def test_hardware_initializes_as_root_then_locks_and_serves_unprivileged(self):
        result, observations, _, runtime = self._run_main("hub75")
        self.assertEqual(result, 0)
        self.assertEqual(observations, [("output", 0, 0, False), ("http", 1000, 1000, True)])
        runtime.close.assert_called_once()

    def test_hardware_that_failed_to_drop_cannot_open_http_or_config_lock(self):
        result, observations, output, runtime = self._run_main("hub75", driver_drops=False)
        self.assertEqual(result, 2)
        self.assertEqual(observations, [("output", 0, 0, False)])
        output.close.assert_called_once()
        runtime.close.assert_not_called()
        self.assertFalse(self.path.with_name(".config.json.lock").exists())


if __name__ == "__main__":
    unittest.main()
