"""Observed network state must not confuse saved configuration with an active AP."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from lumigrid_matrix.network import NetworkMonitor, parse_devices, read_public_hotspot

IDENTIFIER = "e1111111-2222-4333-8444-555555555555"
METADATA = {"schema_version": 1, "uuid": IDENTIFIER, "ssid": "LumiGrid-ABC123",
            "interface": "wlan0", "address": "192.168.50.1", "prefix": 24,
            "security": "WPA2-Personal"}
DEVICES = f"""GENERAL.DEVICE:wlan0
GENERAL.TYPE:wifi
GENERAL.STATE:100 (connected)
GENERAL.CONNECTION:LumiGrid\\: AP\\\\local
GENERAL.CON-UUID:{IDENTIFIER}
IP4.ADDRESS[1]:192.168.50.1/24
GENERAL.DEVICE:eth0
GENERAL.TYPE:ethernet
GENERAL.STATE:100 (connected)
GENERAL.CONNECTION:Wired connection
GENERAL.CON-UUID:aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee
IP4.ADDRESS[1]:192.168.1.20/24
GENERAL.DEVICE:lo
GENERAL.TYPE:loopback
GENERAL.STATE:100 (connected)
IP4.ADDRESS[1]:127.0.0.1/8
"""


class FakeNetwork:
    def __init__(self, devices=DEVICES, mode="ap\n", enabled="enabled\n"):
        self.devices, self.mode, self.enabled = devices, mode, enabled
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if args[0] == "systemctl":
            return subprocess.CompletedProcess(args, 0 if self.enabled == "enabled\n" else 1, self.enabled, "")
        if "--get-values" in args:
            return subprocess.CompletedProcess(args, 0, self.mode, "")
        return subprocess.CompletedProcess(args, 0, self.devices, "")


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "hotspot-public.json"
        self.path.write_text(json.dumps(METADATA), encoding="utf-8")

    def monitor(self, runner=None, **kwargs):
        return NetworkMonitor(metadata_path=self.path, runner=runner or FakeNetwork(),
                              hostname=lambda: "lumigrid-pi", **kwargs)

    def test_active_requires_matching_interface_uuid_address_and_ap_mode(self):
        result = self.monitor(port=9090).status()
        self.assertTrue(result["available"])
        self.assertEqual(result["hotspot"]["state"], "active")
        self.assertTrue(result["hotspot"]["boot_enabled"])
        self.assertEqual(result["hotspot"]["url"], "http://192.168.50.1:9090")
        self.assertEqual(result["interfaces"][1]["urls"], ["http://192.168.1.20:9090"])
        self.assertNotIn("_uuid", result["interfaces"][0])
        for output in [DEVICES.replace(IDENTIFIER, "other"), DEVICES.replace("192.168.50.1", "192.168.51.1"),
                       DEVICES.replace("GENERAL.DEVICE:wlan0", "GENERAL.DEVICE:wlan1"),
                       DEVICES.replace("100 (connected)", "30 (disconnected)")]:
            with self.subTest(output=output):
                self.assertEqual(self.monitor(FakeNetwork(devices=output)).status()["hotspot"]["state"], "inactive")
        self.assertEqual(self.monitor(FakeNetwork(mode="infrastructure\n")).status()["hotspot"]["state"], "inactive")

    def test_saved_profile_alone_never_claims_broadcasting(self):
        result = self.monitor(FakeNetwork(devices="")).status()
        self.assertEqual(result["hotspot"]["state"], "inactive")
        self.assertTrue(result["hotspot"]["configured"])

    def test_unavailable_network_is_distinct_from_inactive(self):
        def timeout(args, **_kwargs):
            raise subprocess.TimeoutExpired(args, 1.5, stderr="private-nmcli-detail")
        result = self.monitor(timeout).status()
        self.assertFalse(result["available"])
        self.assertEqual(result["hotspot"]["state"], "unavailable")
        self.assertEqual(result["hotspot"]["ssid"], METADATA["ssid"])
        self.assertNotIn("private-nmcli-detail", json.dumps(result))

    def test_absent_profile_still_reports_wired_access(self):
        self.path.unlink()
        result = self.monitor().status()
        self.assertFalse(result["hotspot"]["configured"])
        self.assertEqual(result["hotspot"]["state"], "not_configured")
        self.assertEqual(len(result["interfaces"]), 2)

    def test_missing_networkmanager_is_supported_on_simulator(self):
        self.path.unlink()
        def missing(*args, **kwargs):
            raise FileNotFoundError("nmcli")
        result = self.monitor(missing).status()
        self.assertFalse(result["available"])
        self.assertFalse(result["hotspot"]["configured"])

    def test_unknown_private_fields_are_never_returned(self):
        self.path.write_text(json.dumps({**METADATA, "password": "must-never-leak", "token": "not-for-api"}))
        result = self.monitor().status()
        self.assertNotIn("must-never-leak", json.dumps(result))
        self.assertNotIn("not-for-api", json.dumps(result))

    def test_invalid_or_symlink_metadata_is_explicitly_unavailable(self):
        for content in ["{broken", "[]", json.dumps({**METADATA, "uuid": "bad"}),
                        json.dumps({**METADATA, "uuid": 123}), json.dumps({**METADATA, "schema_version": True}),
                        json.dumps({**METADATA, "address": 123}), json.dumps({**METADATA, "prefix": True}),
                        json.dumps({**METADATA, "ssid": "line\nbreak"}), " " * 17000]:
            self.path.write_text(content)
            runner = FakeNetwork()
            result = self.monitor(runner).status()
            self.assertFalse(result["available"])
            self.assertEqual(result["hotspot"]["state"], "unavailable")
            self.assertEqual(runner.calls, [])
        self.path.unlink()
        self.path.symlink_to(Path(self.directory.name) / "missing")
        self.assertEqual(self.monitor().status()["hotspot"]["state"], "unavailable")

    def test_cache_limits_subprocesses_and_snapshots_cannot_mutate_cache(self):
        clock = [10.0]
        runner = FakeNetwork()
        monitor = self.monitor(runner, monotonic=lambda: clock[0])
        first = monitor.status()
        count = len(runner.calls)
        first["hotspot"]["ssid"] = "changed"
        self.assertEqual(monitor.status()["hotspot"]["ssid"], METADATA["ssid"])
        self.assertEqual(len(runner.calls), count)
        clock[0] += 9
        monitor.status()
        self.assertEqual(len(runner.calls), count * 2)
        for args, options in runner.calls:
            self.assertNotIn("--show-secrets", args)
            self.assertNotIn("shell", options)
            self.assertLessEqual(options["timeout"], 1.5)
            self.assertEqual(options["env"]["LC_ALL"], "C")

    def test_boot_flag_is_observed_not_assumed_from_metadata(self):
        self.path.write_text(json.dumps({**METADATA, "boot_enabled": True}))
        result = self.monitor(FakeNetwork(enabled="disabled\n")).status()
        self.assertFalse(result["hotspot"]["boot_enabled"])

    def test_failed_boot_status_read_is_unknown_not_disabled(self):
        fake = FakeNetwork()
        def runner(args, **kwargs):
            if args[0] == "systemctl":
                raise subprocess.TimeoutExpired(args, 1)
            return fake(args, **kwargs)
        result = self.monitor(runner).status()
        self.assertIsNone(result["hotspot"]["boot_enabled"])
        self.assertEqual(result["hotspot"]["state"], "active")

    def test_nmcli_parser_handles_escape_sequences_and_invalid_addresses(self):
        devices = parse_devices(DEVICES + "IP4.ADDRESS[2]:not-an-address\n", 8080)
        self.assertEqual(devices[0]["connection"], "LumiGrid: AP\\local")
        self.assertEqual(len(devices), 2)
        for device in devices:
            self.assertNotIn("127.0.0.1", device["ipv4"])

    def test_reader_whitelists_and_validates_metadata(self):
        metadata = read_public_hotspot(self.path)
        self.assertEqual(metadata["uuid"], IDENTIFIER)
        self.assertNotIn("prefix", metadata)
        with self.assertRaises(ValueError):
            NetworkMonitor(port=0)


if __name__ == "__main__":
    unittest.main()
