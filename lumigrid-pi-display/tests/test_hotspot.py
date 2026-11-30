"""NetworkManager provisioning logic with injected tools; no real radio changes."""
import configparser
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lumigrid_matrix.access import DEFAULT_PASSWORD
from lumigrid_matrix.hotspot import HotspotConfig, HotspotError, HotspotManager, _execute, main


CLIENT_UUID = "c6da2482-8181-4c3a-9490-ea08f6310a26"


class NetworkManagerFake:
    """Emulates connection transitions, including partially failed activation."""

    def __init__(self):
        self.calls = []
        self.active = CLIENT_UUID
        self.profiles = {CLIENT_UUID: "Existing home WiFi"}
        self.profile = None
        self.hotspot_uuid = None
        self.capabilities = "wifi\nyes\nyes\nyes\nyes\n"
        self.radio = "enabled"
        self.regulatory = "global\ncountry LV: DFS-ETSI\n"
        self.mode = "managed"
        self.country_phy = 0
        self.extra_addresses = []
        self.routes = []
        self.fail_activate = False
        self.fail_restore = False
        self.wrong_mode = False
        self.wrong_address = False
        self.units = {
            "lumigrid-hotspot.service",
            "lumigrid-hotspot-start.timer",
            "lumigrid-hotspot-start.service",
        }
        self.boot_enabled = True
        self.device_state = (0, "30 (disconnected)")
        self.readiness_results = []

    def __call__(self, arguments, timeout):
        self.calls.append((list(arguments), timeout))
        result, code = "", 0
        tool = Path(arguments[0]).name
        if tool == "nmcli":
            args = arguments[5:]
            if args[:1] == ["--get-values"]:
                if args[1] == "GENERAL.STATE":
                    code, result = self.readiness_results.pop(0) if self.readiness_results else self.device_state
                elif args[1] == "UUID,TYPE":
                    result = "\n".join(f"{identity}:802-11-wireless" for identity in self.profiles)
                elif args[1] == "802-11-wireless.mode,connection.interface-name":
                    result = "infrastructure\nwlan0"
                else:
                    result = self.active or "--" if args[1] == "GENERAL.CON-UUID" else self.capabilities
            elif args[:2] == ["radio", "wifi"]:
                result = self.radio
            elif args[:2] == ["--terse", "--escape"]:
                result = "\n".join(f"{identity}:{name}" for identity, name in self.profiles.items())
            elif args[:2] == ["connection", "load"]:
                self.profile = Path(args[2])
                saved = self.read_profile()
                self.hotspot_uuid = saved["connection"]["uuid"]
                self.profiles[self.hotspot_uuid] = saved["connection"]["id"]
            elif args[:2] == ["connection", "up"]:
                self.active = args[3]
                if self.active == self.hotspot_uuid:
                    self.mode = "managed" if self.wrong_mode else "AP"
                    code = 10 if self.fail_activate else 0
                else:
                    self.mode = "managed"
                    if self.fail_restore:
                        self.active, code = None, 10
            elif args[:2] == ["connection", "down"]:
                if self.active == args[3]:
                    self.active, self.mode = None, "managed"
            elif args[:2] == ["connection", "modify"]:
                saved = self.read_profile()
                saved["connection"]["autoconnect"] = args[-1]
                # Real NetworkManager can rewrite the file without comments.
                with self.profile.open("w", encoding="utf-8") as stream:
                    saved.write(stream, space_around_delimiters=False)
            else:
                raise AssertionError(f"Unexpected nmcli arguments: {args}")
        elif tool == "iw":
            if arguments[1:3] == ["reg", "get"]:
                result = self.regulatory
            else:
                result = f"Interface {arguments[2]}\n\ttype {self.mode}\n\twiphy {self.country_phy}\n"
        elif tool == "ip":
            if "route" in arguments:
                result = json.dumps(self.routes)
            else:
                address = "192.168.1.7"
                interface = "wlan0"
                if self.active == self.hotspot_uuid and self.profile:
                    saved = self.read_profile()
                    interface = saved["connection"]["interface-name"]
                    address = saved["ipv4"]["address1"].split("/")[0]
                    if self.wrong_address:
                        address = "10.99.0.1"
                result = json.dumps([{"ifname": interface, "addr_info": [{"local": address, "prefixlen": 24}]}] + self.extra_addresses)
        elif tool == "systemctl":
            if arguments[1] == "show":
                result = "loaded" if arguments[-1] in self.units else "not-found"
            elif arguments[1] == "is-enabled":
                result, code = ("enabled", 0) if self.boot_enabled else ("disabled", 1)
            elif arguments[1] == "disable":
                self.boot_enabled = False
            elif arguments[1] != "stop":
                raise AssertionError(f"Unexpected systemctl arguments: {arguments}")
        else:
            raise AssertionError(f"Unexpected tool: {tool}")
        return subprocess.CompletedProcess(arguments, code, result, "Tool errors are deliberately not propagated; private-profile-data")

    def read_profile(self):
        document = configparser.ConfigParser(interpolation=None)
        document.read(self.profile, encoding="utf-8")
        return document


class HotspotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.network = NetworkManagerFake()
        self.elapsed = 0.0
        self.sleeps = []
        machine_id = self.folder / "machine-id"
        machine_id.write_text("1234567890abcdef1234567890abcdef\n")
        self.manager = HotspotManager(
            self.folder / "config", self.folder / "connections", runner=self.network,
            owner_uid=os.geteuid(), machine_id_path=machine_id,
            monotonic=lambda: self.elapsed, sleep=self.sleep,
        )

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.elapsed += seconds

    def private(self):
        return json.loads(self.manager.private_path.read_text())

    def test_boot_keeps_active_wifi_and_enables_hotspot_fallback(self):
        self.manager.prepare()
        self.network.device_state = (0, "100 (connected)")

        result = self.manager.activate(prefer_client=True)

        self.assertTrue(result["client_active"])
        self.assertEqual(self.network.active, CLIENT_UUID)
        profile = self.network.read_profile()["connection"]
        self.assertEqual(profile["autoconnect"], "yes")
        self.assertEqual(profile["autoconnect-priority"], "-999")

    def test_switch_to_known_wifi_from_hotspot(self):
        self.manager.prepare()
        self.manager.activate()

        result = self.manager.activate(prefer_client=True)

        self.assertTrue(result["client_active"])
        self.assertEqual(self.network.active, CLIENT_UUID)

    def test_unreachable_saved_wifi_falls_back_to_hotspot(self):
        self.manager.prepare()
        self.network.active = None
        self.network.fail_restore = True

        result = self.manager.activate(prefer_client=True)

        self.assertTrue(result["active"])
        self.assertEqual(self.network.active, self.network.hotspot_uuid)

    def test_prepare_stages_secure_wpa2_profile_without_switching_wifi(self):
        result = self.manager.prepare()
        secret = self.private()["psk"]
        profile = self.network.read_profile()
        self.assertEqual(self.network.active, CLIENT_UUID)
        self.assertTrue(result["ssid"].startswith("LumiGrid-"))
        self.assertEqual(secret, DEFAULT_PASSWORD)
        self.assertEqual(profile["wifi-security"]["psk"], DEFAULT_PASSWORD)
        self.assertEqual(result["address"], "192.168.50.1")
        self.assertEqual(result["security"], "WPA2-Personal")
        self.assertEqual(profile["connection"]["autoconnect"], "false")
        self.assertEqual(profile["wifi"]["mode"], "ap")
        self.assertEqual(profile["wifi-security"]["proto"], "rsn;")
        self.assertEqual(profile["wifi-security"]["pairwise"], "ccmp;")
        self.assertEqual(profile["ipv4"]["method"], "shared")
        self.assertEqual(profile["ipv4"]["address1"], "192.168.50.1/24")
        self.assertEqual(profile["ipv6"]["method"], "disabled")
        for path, expected in ((self.manager.private_path, 0o600), (self.manager.profile_path, 0o600), (self.manager.public_path, 0o644)):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), expected)
        self.assertNotIn(secret, self.manager.public_path.read_text())
        self.assertNotIn(secret, json.dumps(result))
        self.assertNotIn(secret, repr(self.network.calls))
        self.assertFalse(any(args[5:7] in (["connection", "up"], ["connection", "down"]) for args, _ in self.network.calls))

    def test_prepare_preserves_uuid_secret_and_optional_settings_on_updates(self):
        self.manager.prepare(ssid="LumiGrid Workshop", address="10.42.7.1/24")
        before = self.private()
        self.manager.prepare()
        self.assertEqual(self.private(), before)
        self.assertEqual(self.manager.credentials()["password"], before["psk"])
        self.assertEqual(self.manager.status()["ssid"], "LumiGrid Workshop")

    def test_activation_verifies_mode_address_and_allows_networkmanager_rewritten_keyfile(self):
        self.manager.prepare()
        result = self.manager.activate()
        self.assertTrue(result["active"])
        self.assertEqual(self.network.active, self.private()["uuid"])
        self.assertEqual(self.network.read_profile()["connection"]["autoconnect"], "yes")
        self.assertTrue(self.manager.status()["active"])
        self.assertNotIn(self.private()["psk"], json.dumps(self.manager.status()))
        self.manager.prepare()  # NetworkManager stripped the original marker.
        self.assertEqual(self.network.active, self.private()["uuid"])

    def test_failed_activation_restores_previous_uuid_and_disables_ap_autoconnect(self):
        self.manager.prepare()
        self.network.fail_activate = True
        with self.assertRaisesRegex(HotspotError, "previous Wi-Fi connection was restored"):
            self.manager.activate()
        self.assertEqual(self.network.active, CLIENT_UUID)
        self.assertEqual(self.network.read_profile()["connection"]["autoconnect"], "false")
        self.assertIn(CLIENT_UUID, self.network.profiles)

    def test_repeated_activation_preserves_an_already_healthy_ap_without_reconnecting(self):
        self.manager.prepare()
        self.manager.activate()
        self.network.calls.clear()
        self.network.fail_activate = True
        self.assertTrue(self.manager.activate()["active"])
        self.assertEqual(self.network.active, self.private()["uuid"])
        self.assertFalse(any(args[5:7] in (["connection", "up"], ["connection", "down"]) for args, _ in self.network.calls))

    def test_wrong_mode_or_address_triggers_verified_rollback(self):
        self.manager.prepare()
        for field in ("wrong_mode", "wrong_address"):
            with self.subTest(field=field):
                setattr(self.network, field, True)
                with self.assertRaisesRegex(HotspotError, "previous Wi-Fi connection was restored"):
                    self.manager.activate()
                self.assertEqual(self.network.active, CLIENT_UUID)
                setattr(self.network, field, False)

    def test_rollback_failure_is_reported_without_tool_error_or_secret(self):
        self.manager.prepare()
        self.network.fail_activate = self.network.fail_restore = True
        with self.assertRaisesRegex(HotspotError, "rollback could not be verified") as caught:
            self.manager.activate()
        self.assertNotIn(self.private()["psk"], str(caught.exception))
        self.assertNotIn("private-profile-data", str(caught.exception))

    def test_failed_activation_without_previous_client_leaves_ap_disconnected(self):
        self.manager.prepare()
        self.network.active = None
        self.network.fail_activate = True
        with self.assertRaisesRegex(HotspotError, "autoconnect was disabled"):
            self.manager.activate()
        self.assertIsNone(self.network.active)

    def test_regulatory_country_required_and_target_phy_overrides_global_domain(self):
        for regulatory in ("global\ncountry 00: DFS-UNSET\n", "global\ncountry LV: DFS-ETSI\nphy#0 (self-managed)\ncountry 00: DFS-UNSET\n"):
            with self.subTest(regulatory=regulatory):
                self.network.regulatory = regulatory
                with self.assertRaisesRegex(HotspotError, "actual location"):
                    self.manager.prepare()
                self.assertFalse(self.manager.private_path.exists())
        self.network.regulatory = "global\ncountry 00: DFS-UNSET\nphy#0 (self-managed)\ncountry LV: DFS-ETSI\n"
        self.manager.prepare()

    def test_kernel_managed_custom_domain_uses_configured_global_country(self):
        for phy in ("phy#0 (self-managed)", "phy#0"):
            with self.subTest(phy=phy):
                global_code = "LV" if "(self-managed)" in phy else "00"
                self.network.regulatory = f"global\ncountry {global_code}: DFS-UNSET\n{phy}\ncountry 99: DFS-UNSET\n"
                with self.assertRaisesRegex(HotspotError, "actual location"):
                    self.manager.prepare()
        self.network.regulatory = "global\ncountry LV: DFS-ETSI\nphy#0\ncountry 99: DFS-UNSET\n"
        self.manager.prepare()

    def test_unmanaged_incapable_and_blocked_devices_are_rejected_before_writes(self):
        for capabilities in ("wifi\nno\nyes\nyes\nyes", "wifi\nyes\nno\nyes\nyes", "wifi\nyes\nyes\nno\nyes"):
            self.network.capabilities = capabilities
            with self.assertRaisesRegex(HotspotError, "AP, WPA2 and CCMP"):
                self.manager.prepare()
            self.assertFalse(self.manager.private_path.exists())
        self.network.capabilities = "wifi\nyes\nyes\nyes\nyes"
        self.network.radio = "disabled"
        with self.assertRaisesRegex(HotspotError, "disabled or blocked"):
            self.manager.prepare()

    def test_subnet_collision_with_another_interface_or_connected_route_is_rejected(self):
        self.network.extra_addresses = [{"ifname": "eth0", "addr_info": [{"local": "192.168.50.8", "prefixlen": 24}]}]
        with self.assertRaisesRegex(HotspotError, "overlaps"):
            self.manager.prepare()
        self.network.extra_addresses = []
        self.network.routes = [{"dev": "tun0", "scope": "link", "dst": "192.168.50.0/24"}]
        with self.assertRaisesRegex(HotspotError, "overlaps"):
            self.manager.prepare()
        self.assertFalse(self.manager.private_path.exists())

    def test_invalid_or_injectable_settings_are_rejected(self):
        for values in ({"ssid": "evil\n[connection]"}, {"ssid": "bad;name"}, {"interface": "wlan0;id"}, {"address": "127.0.0.1/24"}, {"address": "192.168.50.0/24"}, {"address": "192.168.50.1/16"}):
            with self.subTest(values=values):
                with self.assertRaises(HotspotError):
                    self.manager.prepare(**values)
                self.assertFalse(self.manager.private_path.exists())
        valid = HotspotConfig(1, CLIENT_UUID, "Valid", "wlan0", "192.168.50.1", 24, "A" * 24)
        for values in ({"schema_version": True}, {"prefix": True}, {"address": 1234}, {"psk": "private\nfield"}):
            with self.assertRaises(HotspotError):
                replace(valid, **values)

    def test_symlinks_unsafe_permissions_and_hardlinks_are_refused(self):
        self.manager.prepare()
        original = self.manager.private_path.read_bytes()
        target = self.folder / "untouched"
        target.write_bytes(b"operator data")
        self.manager.private_path.unlink()
        self.manager.private_path.symlink_to(target)
        with self.assertRaisesRegex(HotspotError, "symlink"):
            self.manager.prepare()
        self.assertEqual(target.read_bytes(), b"operator data")
        self.manager.private_path.unlink()
        self.manager.private_path.write_bytes(original)
        self.manager.private_path.chmod(0o644)
        with self.assertRaisesRegex(HotspotError, "permissions"):
            self.manager.credentials()
        self.manager.private_path.chmod(0o600)
        os.link(self.manager.private_path, self.folder / "second-link")
        with self.assertRaisesRegex(HotspotError, "hard links"):
            self.manager.credentials()

    def test_unrelated_profile_and_unowned_profile_file_are_not_replaced(self):
        self.network.profiles["2f95a124-0b40-4a9c-8019-e4732d5cd707"] = "lumigrid-hotspot"
        with self.assertRaisesRegex(HotspotError, "unrelated NetworkManager"):
            self.manager.prepare()
        self.assertFalse(self.manager.private_path.exists())
        self.network.profiles = {CLIENT_UUID: "Existing home WiFi"}
        self.manager.nm_directory.mkdir(mode=0o700)
        self.manager.profile_path.write_text("[connection]\nid=existing\n")
        self.manager.profile_path.chmod(0o600)
        with self.assertRaisesRegex(HotspotError, "unmanaged file"):
            self.manager.prepare()
        self.assertEqual(self.manager.profile_path.read_text(), "[connection]\nid=existing\n")

    def test_active_profile_settings_cannot_be_changed_until_disabled(self):
        self.manager.prepare()
        self.manager.activate()
        before = self.private()
        with self.assertRaisesRegex(HotspotError, "Disable the active hotspot"):
            self.manager.prepare(ssid="Changed")
        self.assertEqual(self.private(), before)

    def test_disable_cancels_start_timer_and_boot_service_preserves_credentials_and_other_profiles(self):
        self.manager.prepare()
        self.manager.activate()
        before = self.private()
        self.network.calls.clear()
        result = self.manager.disable()
        self.assertFalse(result["active"])
        self.assertFalse(self.network.boot_enabled)
        self.assertIsNone(self.network.active)
        self.assertEqual(self.private(), before)
        self.assertIn(CLIENT_UUID, self.network.profiles)
        self.assertEqual(self.network.read_profile()["connection"]["autoconnect"], "false")
        first_nm = next(i for i, (args, _) in enumerate(self.network.calls) if Path(args[0]).name == "nmcli")
        service_calls = [args for args, _ in self.network.calls[:first_nm]]
        self.assertIn(["/usr/bin/systemctl", "stop", "lumigrid-hotspot-start.timer"], service_calls)
        self.assertIn(["/usr/bin/systemctl", "disable", "--now", "lumigrid-hotspot.service"], service_calls)

    def test_disable_does_not_deactivate_an_unrelated_current_client(self):
        self.manager.prepare()
        self.manager.disable()
        self.assertEqual(self.network.active, CLIENT_UUID)
        self.assertFalse(any(args[5:7] == ["connection", "down"] for args, _ in self.network.calls))

    def test_non_owner_is_refused_without_commands_or_files(self):
        self.manager.owner_uid = os.geteuid() + 1
        for operation in (self.manager.prepare, self.manager.activate, self.manager.disable, self.manager.credentials, self.manager.status):
            with self.assertRaisesRegex(HotspotError, "requires root"):
                operation()
        self.assertEqual(self.network.calls, [])
        self.assertFalse(self.manager.directory.exists())

    def test_subprocess_is_shell_free_bounded_and_error_text_is_sanitized(self):
        with patch("lumigrid_matrix.hotspot.subprocess.run", side_effect=subprocess.TimeoutExpired(["secret"], 3)) as run:
            with self.assertRaisesRegex(HotspotError, "timed out") as caught:
                _execute(["/usr/bin/nmcli", "general", "status"], 3)
        self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(run.call_args.kwargs["timeout"], 3)
        self.assertNotIn("shell", run.call_args.kwargs)
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_cli_status_never_prints_private_configuration_and_generic_errors(self):
        self.manager.prepare()
        with patch("lumigrid_matrix.hotspot.HotspotManager", return_value=self.manager):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["status"]), 0)
            self.assertNotIn(self.private()["psk"], output.getvalue())
            with patch.object(self.manager, "status", side_effect=OSError("private-secret")):
                output = io.StringIO()
                with redirect_stderr(output):
                    self.assertEqual(main(["status"]), 2)
                self.assertNotIn("private-secret", output.getvalue())

    def test_runtime_only_service_enable_is_not_reported_as_boot_persistence(self):
        self.manager.prepare()
        def runtime_enable(arguments, timeout):
            if arguments[1] == "is-enabled":
                return subprocess.CompletedProcess(arguments, 0, "enabled-runtime\n", "")
            return self.network(arguments, timeout)
        self.manager.runner = runtime_enable
        self.assertFalse(self.manager.status()["boot_enabled"])

    def test_late_boot_device_is_waited_for_before_any_network_mutation(self):
        self.manager.prepare()
        self.network.calls.clear()
        self.network.readiness_results = [(10, ""), (0, "20 (unavailable)"), (0, "30 (disconnected)")]
        self.assertTrue(self.manager.activate()["active"])
        self.assertEqual(self.sleeps, [1.0, 1.0])
        readiness = [i for i, (args, _) in enumerate(self.network.calls) if "GENERAL.STATE" in args]
        first_write = next(i for i, (args, _) in enumerate(self.network.calls) if args[5:7] == ["connection", "load"])
        self.assertEqual(len(readiness), 3)
        self.assertLess(max(readiness), first_write)
        self.assertTrue(all(timeout <= 2 for args, timeout in self.network.calls if "GENERAL.STATE" in args))

    def test_missing_boot_device_expires_at_deadline_without_mutating_network_or_profile(self):
        self.manager.prepare()
        before = [path.read_bytes() for path in (self.manager.private_path, self.manager.profile_path, self.manager.public_path)]
        self.network.calls.clear()
        self.network.device_state = (10, "")
        with self.assertRaisesRegex(HotspotError, "within 30 seconds"):
            self.manager.activate()
        self.assertEqual(self.elapsed, 30.0)
        self.assertEqual(self.network.active, CLIENT_UUID)
        self.assertEqual(before, [path.read_bytes() for path in (self.manager.private_path, self.manager.profile_path, self.manager.public_path)])
        self.assertTrue(all("GENERAL.STATE" in args for args, _ in self.network.calls))

    def test_device_readiness_other_errors_fail_immediately_without_retry(self):
        self.manager.prepare()
        for state in ((8, "private tool diagnostic"), (0, "invalid-state")):
            with self.subTest(state=state):
                self.network.calls.clear()
                self.network.device_state = state
                with self.assertRaises(HotspotError) as caught:
                    self.manager.activate()
                self.assertNotIn("private tool diagnostic", str(caught.exception))
                self.assertEqual(len(self.network.calls), 1)
                self.assertEqual(self.elapsed, 0.0)
                self.assertEqual(self.sleeps, [])
                self.assertEqual(self.network.active, CLIENT_UUID)


if __name__ == "__main__":
    unittest.main()
