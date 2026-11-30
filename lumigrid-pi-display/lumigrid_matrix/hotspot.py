"""Root-only, explicit provisioning of LumiGrid's NetworkManager access point.

Preparing a profile never changes the current Wi-Fi connection. Credentials
stay in root-owned files; subprocess arguments, public metadata and errors do
not contain the passphrase. The web application does not call this module.
"""
from __future__ import annotations

import argparse
import configparser
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time
from typing import Callable, Iterator
import uuid

from .access import DEFAULT_PASSWORD


CONFIG_DIRECTORY = Path("/etc/lumigrid-matrix")
NM_DIRECTORY = Path("/etc/NetworkManager/system-connections")
PROFILE_NAME = "lumigrid-hotspot"
SERVICE_NAME = "lumigrid-hotspot.service"
MAX_FILE_BYTES = 16384
MAX_COMMAND_BYTES = 1048576
IFACE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}\Z")
SSID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}\Z")
PSK_RE = re.compile(r"[A-Za-z0-9_!.-]{8,63}\Z")
PRIVATE_NETWORKS = tuple(ipaddress.ip_network(value) for value in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
))


class HotspotError(RuntimeError):
    """A sanitized, actionable error that may be displayed to an operator."""


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise HotspotError("Hotspot configuration contains duplicate fields.")
        result[key] = value
    return result


@dataclass(frozen=True)
class HotspotConfig:
    schema_version: int
    uuid: str
    ssid: str
    interface: str
    address: str
    prefix: int
    psk: str

    def __post_init__(self) -> None:
        try:
            valid_uuid = isinstance(self.uuid, str) and str(uuid.UUID(self.uuid)) == self.uuid
            if not isinstance(self.address, str):
                raise ValueError
            address = ipaddress.IPv4Address(self.address)
            network = ipaddress.IPv4Network(f"{address}/{self.prefix}", strict=False)
        except (ValueError, TypeError, AttributeError):
            raise HotspotError("Invalid hotspot identity or IPv4 address.") from None
        if type(self.schema_version) is not int or self.schema_version != 1 or not valid_uuid:
            raise HotspotError("Unsupported hotspot identity or schema version.")
        if not isinstance(self.ssid, str) or not SSID_RE.fullmatch(self.ssid) or self.ssid != self.ssid.rstrip():
            raise HotspotError("SSID must be 1–32 ASCII letters, digits, spaces, dots, underscores or hyphens, starting with a letter or digit.")
        if not isinstance(self.interface, str) or not IFACE_RE.fullmatch(self.interface):
            raise HotspotError("Invalid wireless interface name.")
        if type(self.prefix) is not int or self.prefix != 24:
            raise HotspotError("The hotspot requires a private IPv4 /24 subnet.")
        if not any(network.subnet_of(item) for item in PRIVATE_NETWORKS) or address in (network.network_address, network.broadcast_address):
            raise HotspotError("The hotspot requires a usable host address in a private IPv4 /24 subnet.")
        if not isinstance(self.psk, str) or not PSK_RE.fullmatch(self.psk):
            raise HotspotError("Invalid stored hotspot passphrase; restore the original private configuration.")

    @property
    def cidr(self) -> str:
        return f"{self.address}/{self.prefix}"

    def public(self) -> dict[str, object]:
        result = asdict(self)
        del result["psk"]
        result["security"] = "WPA2-Personal"
        return result


def keyfile(config: HotspotConfig, *, autoconnect: bool = False) -> bytes:
    """Only validated, restricted ASCII values enter this GLib keyfile."""
    return (
        "# Managed by LumiGrid hotspot v1. Contains a private Wi-Fi passphrase.\n"
        "[connection]\n"
        f"id={PROFILE_NAME}\nuuid={config.uuid}\ntype=wifi\n"
        f"interface-name={config.interface}\nautoconnect={'true' if autoconnect else 'false'}\n"
        "autoconnect-priority=-999\nautoconnect-retries=0\n"
        "\n[wifi]\n"
        f"ssid={config.ssid}\nmode=ap\nband=bg\nchannel=6\npowersave=2\nhidden=false\n"
        "\n[wifi-security]\n"
        "key-mgmt=wpa-psk\nproto=rsn;\npairwise=ccmp;\ngroup=ccmp;\n"
        f"psk={config.psk}\npsk-flags=0\n"
        "\n[ipv4]\nmethod=shared\n"
        f"address1={config.cidr}\nnever-default=true\n"
        "\n[ipv6]\nmethod=disabled\n"
    ).encode("ascii")


def _execute(arguments: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    # Absolute, fixed tool paths and a bounded environment avoid shell or PATH
    # expansion. No invocation requests secrets or accepts interactive input.
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "LANG": "C"}
    try:
        result = subprocess.run(
            arguments, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, env=env, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise HotspotError("A network command was unavailable or timed out; check NetworkManager and the required packages.") from None
    if len(result.stdout) > MAX_COMMAND_BYTES or len(result.stderr) > MAX_COMMAND_BYTES:
        raise HotspotError("Unexpectedly large output from a network command.")
    return result


PREFERRED_CLIENT = "wifi-client.json"


def _preferred_client(manager, config):
    """Try the saved client before the boot service falls back to its AP."""
    try:
        saved = manager._read(manager.directory / PREFERRED_CLIENT)
        if saved is None:
            return False
        identifier = str(uuid.UUID(json.loads(saved)["uuid"]))
        if manager._active_uuid(config.interface) != identifier:
            manager._nm("connection", "up", "uuid", identifier, "ifname", config.interface, wait=30)
        return manager._active_uuid(config.interface) == identifier
    except (OSError, ValueError, TypeError, KeyError, HotspotError):
        return False


def _known_client(manager, config):
    """Keep an active client, then try saved infrastructure profiles."""
    active = manager._active_uuid(config.interface)
    if active and active != config.uuid:
        state = manager._nm("--get-values", "GENERAL.STATE", "device", "show", config.interface)
        if state.split()[:1] == ["100"] and re.search(
            r"^\s*type\s+managed\s*$", manager._device_info(config.interface), re.MULTILINE,
        ):
            return True
    if _preferred_client(manager, config):
        return True

    profiles = manager._nm("--get-values", "UUID,TYPE", "connection", "show")
    deadline = manager.monotonic() + 60
    for line in profiles.splitlines():
        identifier, _, kind = line.partition(":")
        if kind not in ("wifi", "802-11-wireless") or identifier == config.uuid:
            continue
        remaining = int(deadline - manager.monotonic())
        if remaining < 1:
            break
        try:
            identifier = str(uuid.UUID(identifier))
            mode, interface = manager._nm(
                "--get-values", "802-11-wireless.mode,connection.interface-name",
                "connection", "show", "uuid", identifier,
            ).splitlines()
            if mode not in ("", "--", "infrastructure") or interface not in ("", "--", config.interface):
                continue
            manager._nm("connection", "up", "uuid", identifier, "ifname", config.interface, wait=min(20, remaining))
            if manager._active_uuid(config.interface) == identifier:
                return True
        except (ValueError, HotspotError):
            continue
    return False


class HotspotManager:
    """Small dependency-injected controller; the production owner is always root."""

    def __init__(
        self,
        directory: Path = CONFIG_DIRECTORY,
        nm_directory: Path = NM_DIRECTORY,
        *,
        runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] = _execute,
        owner_uid: int = 0,
        machine_id_path: Path = Path("/etc/machine-id"),
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.directory = Path(directory)
        self.nm_directory = Path(nm_directory)
        self.private_path = self.directory / "hotspot.json"
        self.public_path = self.directory / "hotspot-public.json"
        self.profile_path = self.nm_directory / "lumigrid-hotspot.nmconnection"
        self.runner = runner
        self.owner_uid = owner_uid
        self.machine_id_path = Path(machine_id_path)
        self.monotonic = monotonic
        self.sleep = sleep

    def _require_owner(self) -> None:
        if os.geteuid() != self.owner_uid:
            raise HotspotError("Hotspot administration requires root; use sudo for this local command.")

    @staticmethod
    def _no_symlinks(path: Path) -> None:
        for item in (path, *path.parents):
            if item.is_symlink():
                raise HotspotError("Refusing a symlink in a hotspot configuration path.")

    def _directory(self, path: Path, *, create: bool = False) -> None:
        self._no_symlinks(path)
        if create:
            path.mkdir(parents=True, exist_ok=True, mode=0o755)
        info = path.stat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != self.owner_uid or info.st_mode & 0o022:
            raise HotspotError("Hotspot directories must be owned by root and not writable by other accounts.")

    def _file_info(self, path: Path, *, private: bool) -> os.stat_result | None:
        self._no_symlinks(path)
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(info.st_mode) or info.st_uid != self.owner_uid or info.st_nlink != 1:
            raise HotspotError("Refusing a hotspot file with unsafe ownership, type or hard links.")
        if info.st_mode & (0o077 if private else 0o022):
            raise HotspotError("Hotspot file permissions are unsafe; private files require mode 0600.")
        return info

    def _read(self, path: Path, *, private: bool = True) -> bytes | None:
        self._directory(path.parent)
        if self._file_info(path, private=private) is None:
            return None
        descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as stream:
            value = stream.read(MAX_FILE_BYTES + 1)
        if len(value) > MAX_FILE_BYTES:
            raise HotspotError("Hotspot configuration exceeds the size limit.")
        return value

    def _write(self, path: Path, data: bytes, *, private: bool = True) -> None:
        self._directory(path.parent, create=True)
        self._file_info(path, private=private)
        mode = 0o600 if private else 0o644
        descriptor, temporary = tempfile.mkstemp(prefix=".lumigrid-hotspot-", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                os.fchmod(stream.fileno(), mode)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass

    @contextmanager
    def _lock(self) -> Iterator[None]:
        self._require_owner()
        self._directory(self.directory, create=True)
        path = self.directory / ".hotspot.lock"
        self._file_info(path, private=True)
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise HotspotError("Another hotspot operation is running; try again after it finishes.") from None
            yield
        finally:
            os.close(descriptor)

    def _run(self, arguments: list[str], *, timeout: int = 5, check: bool = True) -> str:
        result = self.runner(arguments, timeout)
        if check and result.returncode:
            # Never expose a tool's output: it can echo a profile or a secret.
            raise HotspotError("A network operation failed; inspect local NetworkManager/systemd status.")
        return result.stdout.strip() if result.returncode == 0 else ""

    def _nm(self, *arguments: str, wait: int = 5) -> str:
        return self._run(["/usr/bin/nmcli", "--colors", "no", "--wait", str(wait), *arguments], timeout=wait + 2)

    def _config(self, *, required: bool = True) -> HotspotConfig | None:
        raw = self._read(self.private_path)
        if raw is None:
            if required:
                raise HotspotError("No hotspot is prepared. Run the local prepare command first.")
            return None
        try:
            document = json.loads(raw, object_pairs_hook=_unique_keys)
            if not isinstance(document, dict) or set(document) != set(HotspotConfig.__dataclass_fields__):
                raise HotspotError("Invalid private hotspot configuration fields.")
            return HotspotConfig(**document)
        except (ValueError, TypeError, UnicodeError):
            raise HotspotError("Invalid private hotspot configuration; its contents were not printed.") from None

    def _write_public(self, config: HotspotConfig) -> None:
        self._write(self.public_path, (json.dumps(config.public(), indent=2, sort_keys=True) + "\n").encode(), private=False)

    def _active_uuid(self, interface: str) -> str | None:
        value = self._nm("--get-values", "GENERAL.CON-UUID", "device", "show", interface)
        if value in ("", "--"):
            return None
        try:
            return str(uuid.UUID(value))
        except ValueError:
            raise HotspotError("NetworkManager returned an invalid active connection identity.") from None

    def _owned_profile(self, config: HotspotConfig, *, new: bool = False) -> None:
        """Refuse an unrelated saved profile or file using our reserved identity."""
        raw = self._read(self.profile_path) if self.nm_directory.exists() else None
        if raw is not None:
            # NetworkManager may rewrite the keyfile and remove its comments.
            # The private, stable UUID and reserved connection ID establish
            # ownership; a marker comment alone would not establish ownership.
            parsed = configparser.ConfigParser(interpolation=None, strict=True)
            try:
                parsed.read_string(raw.decode("utf-8"))
                owned = (
                    parsed.get("connection", "uuid") == config.uuid
                    and parsed.get("connection", "id") == PROFILE_NAME
                    and parsed.get("connection", "type") in ("wifi", "802-11-wireless")
                )
            except (configparser.Error, UnicodeError):
                owned = False
            if new or not owned:
                raise HotspotError("An unmanaged file occupies the LumiGrid hotspot profile path; it was not changed.")
        for line in self._nm("--terse", "--escape", "no", "--fields", "UUID,NAME", "connection", "show").splitlines():
            identity, separator, name = line.partition(":")
            if separator and (name == PROFILE_NAME or identity == config.uuid):
                if new or identity != config.uuid or name != PROFILE_NAME:
                    raise HotspotError("An unrelated NetworkManager profile conflicts with the LumiGrid hotspot name or UUID.")

    def _device_info(self, interface: str) -> str:
        return self._run(["/usr/sbin/iw", "dev", interface, "info"])

    def _country(self, info: str) -> str:
        phy = re.search(r"^\s*wiphy\s+(\d+)\s*$", info, re.MULTILINE)
        if phy is None:
            raise HotspotError("Cannot identify the wireless PHY; check the Wi-Fi driver.")
        domains: dict[str, str] = {}
        self_managed: set[str] = set()
        section = "global"
        for line in self._run(["/usr/sbin/iw", "reg", "get"]).splitlines():
            label = re.match(r"\s*(global|phy#\d+)\b", line)
            if label:
                section = label.group(1)
                if "(self-managed)" in line:
                    self_managed.add(section)
            country = re.match(r"\s*country ([A-Z0-9]{2}):", line)
            if country:
                domains[section] = country.group(1)
        target = f"phy#{phy.group(1)}"
        global_country = domains.get("global", "00")
        value = domains.get(target, global_country)
        # A kernel-managed PHY can have custom driver rules alongside the
        # configured global country. The kernel still enforces those rules.
        if value == "99" and target not in self_managed:
            value = global_country
        if not re.fullmatch(r"[A-Z]{2}", value):
            raise HotspotError(
                "Wi-Fi country is unset. Set the Pi's actual location with "
                "sudo raspi-config nonint do_wifi_country <ISO-country-code>, then retry."
            )
        return value

    def _addresses(self) -> list[dict[str, object]]:
        try:
            data = json.loads(self._run(["/usr/sbin/ip", "-json", "-4", "address", "show"]))
            if not isinstance(data, list):
                raise ValueError
            return data
        except (ValueError, TypeError):
            raise HotspotError("Cannot inspect local IPv4 addresses.") from None

    def _check_subnet(self, config: HotspotConfig) -> None:
        wanted = ipaddress.IPv4Network(config.cidr, strict=False)
        active_own = self._active_uuid(config.interface) == config.uuid
        try:
            for device in self._addresses():
                if active_own and device.get("ifname") == config.interface:
                    continue
                for item in device.get("addr_info", []):
                    other = ipaddress.IPv4Network(f"{item['local']}/{item['prefixlen']}", strict=False)
                    if wanted.overlaps(other):
                        raise HotspotError("The hotspot subnet overlaps an existing local network; prepare a different private /24 address.")
            routes = json.loads(self._run(["/usr/sbin/ip", "-json", "-4", "route", "show", "table", "all"]))
            if not isinstance(routes, list):
                raise ValueError
            for route in routes:
                if route.get("scope") != "link" or route.get("dst", "default") == "default":
                    continue
                if active_own and route.get("dev") == config.interface:
                    continue
                if wanted.overlaps(ipaddress.IPv4Network(route["dst"], strict=False)):
                    raise HotspotError("The hotspot subnet overlaps a connected route; choose another private /24 address.")
        except (ValueError, TypeError, KeyError, AttributeError):
            raise HotspotError("Cannot validate the hotspot subnet against local interfaces and routes.") from None

    def _preflight(self, config: HotspotConfig) -> None:
        capabilities = self._nm(
            "--get-values", "GENERAL.TYPE,GENERAL.NM-MANAGED,WIFI-PROPERTIES.AP,WIFI-PROPERTIES.WPA2,WIFI-PROPERTIES.CCMP",
            "device", "show", config.interface,
        ).splitlines()
        if capabilities != ["wifi", "yes", "yes", "yes", "yes"]:
            raise HotspotError("The selected device must be managed Wi-Fi with AP, WPA2 and CCMP support.")
        if self._nm("radio", "wifi") != "enabled":
            raise HotspotError("Wi-Fi is disabled or blocked; check rfkill and enable it with sudo nmcli radio wifi on.")
        self._country(self._device_info(config.interface))
        self._check_subnet(config)

    def _wait_for_device(self, interface: str) -> None:
        """Allow boot-time radio enumeration; never retry an AP transaction.

        NetworkManager's service can be running before a built-in or USB radio
        appears. Exit 10 means the selected device does not exist; NM device
        states 0/20 mean unknown/unavailable. Other failures are not retried.
        Client connection states are allowed through: AP activation can replace
        a connecting client and must not wait for its Internet authentication.
        """
        deadline = self.monotonic() + 30.0
        while True:
            remaining = deadline - self.monotonic()
            if remaining <= 0:
                raise HotspotError("The Wi-Fi device did not become available within 30 seconds; check its driver, connection and radio state.")
            result = self.runner([
                "/usr/bin/nmcli", "--colors", "no", "--wait", "1",
                "--get-values", "GENERAL.STATE", "device", "show", interface,
            ], min(2.0, remaining))
            if result.returncode == 0:
                match = re.fullmatch(r"\s*(\d+)(?:\s+\([^\r\n]*\))?\s*", result.stdout)
                if match is None:
                    raise HotspotError("NetworkManager returned an invalid wireless device state.")
                if int(match.group(1)) not in (0, 20):
                    return
            elif result.returncode != 10:
                raise HotspotError("Cannot query the Wi-Fi device; check that NetworkManager is running.")
            remaining = deadline - self.monotonic()
            if remaining > 0:
                self.sleep(min(1.0, remaining))

    def _verify_active(self, config: HotspotConfig) -> None:
        if self._active_uuid(config.interface) != config.uuid:
            raise HotspotError("The hotspot did not become the active connection.")
        if not re.search(r"^\s*type\s+AP\s*$", self._device_info(config.interface), re.MULTILINE):
            raise HotspotError("The wireless interface did not enter AP mode.")
        for device in self._addresses():
            if device.get("ifname") == config.interface:
                for item in device.get("addr_info", []):
                    if item.get("local") == config.address and item.get("prefixlen") == config.prefix:
                        return
        raise HotspotError("The hotspot did not receive its configured IPv4 address.")

    def prepare(self, *, interface: str | None = None, ssid: str | None = None, address: str | None = None,
                password: str | None = None) -> dict[str, object]:
        with self._lock():
            previous = self._config(required=False)
            if previous is None:
                try:
                    machine_id = self.machine_id_path.read_text(encoding="ascii").strip()
                except (OSError, UnicodeError):
                    machine_id = ""
                suffix = hashlib.sha256(("lumigrid-hotspot:" + machine_id).encode()).hexdigest()[-6:] if re.fullmatch(r"[0-9a-fA-F]{32}", machine_id) else secrets.token_hex(3)
                config = HotspotConfig(1, str(uuid.uuid4()), f"LumiGrid-{suffix}", "wlan0", "192.168.50.1", 24, DEFAULT_PASSWORD)
            else:
                config = previous
            changes: dict[str, object] = {}
            if interface is not None:
                changes["interface"] = interface
            if ssid is not None:
                changes["ssid"] = ssid
            if address is not None:
                try:
                    parsed = ipaddress.IPv4Interface(address)
                except ValueError:
                    raise HotspotError("Use a private IPv4 host address with /24, for example 192.168.50.1/24.") from None
                changes.update(address=str(parsed.ip), prefix=parsed.network.prefixlen)
            if password is not None:
                changes["psk"] = password
            config = replace(config, **changes)
            if previous is not None and previous != config and self._active_uuid(previous.interface) == previous.uuid:
                raise HotspotError("Disable the active hotspot before changing its interface, SSID, address or password.")
            self._owned_profile(config, new=previous is None)
            self._preflight(config)
            # Private state is written first so an interrupted prepare can safely
            # retry with exactly the same credentials and profile UUID.
            self._write(self.private_path, (json.dumps(asdict(config), indent=2, sort_keys=True) + "\n").encode())
            self._write(self.profile_path, keyfile(config))
            self._nm("connection", "load", str(self.profile_path))
            self._write_public(config)
            return config.public()

    def _rollback(self, config: HotspotConfig, previous_uuid: str | None) -> bool:
        succeeded = True
        try:
            self._write(self.profile_path, keyfile(config))
            self._nm("connection", "load", str(self.profile_path))
        except (HotspotError, OSError):
            succeeded = False
            try:
                self._nm("connection", "modify", "uuid", config.uuid, "connection.autoconnect", "no")
            except HotspotError:
                pass
        try:
            active = self._active_uuid(config.interface)
            if active == config.uuid:
                self._nm("connection", "down", "uuid", config.uuid, wait=15)
            if previous_uuid:
                self._nm("connection", "up", "uuid", previous_uuid, "ifname", config.interface, wait=30)
                succeeded = self._active_uuid(config.interface) == previous_uuid and succeeded
                if previous_uuid == config.uuid:
                    self._verify_active(config)
                    self._enable_fallback(config)
        except HotspotError:
            succeeded = False
        return succeeded

    def _enable_fallback(self, config: HotspotConfig) -> None:
        self._nm("connection", "modify", "uuid", config.uuid, "connection.autoconnect-priority", "-999",
                 "connection.autoconnect", "yes")

    def activate(self, *, prefer_client: bool = False) -> dict[str, object]:
        with self._lock():
            config = self._config()
            assert config is not None
            self._wait_for_device(config.interface)
            self._owned_profile(config)
            if prefer_client and _known_client(self, config):
                if not self.profile_path.exists():
                    self._preflight(config)
                    self._write(self.profile_path, keyfile(config))
                    self._nm("connection", "load", str(self.profile_path))
                self._enable_fallback(config)
                return {**config.public(), "active": False, "client_active": True}
            self._preflight(config)
            previous_uuid = self._active_uuid(config.interface)
            if previous_uuid == config.uuid:
                try:
                    self._verify_active(config)
                except HotspotError:
                    pass
                else:
                    # An idempotent boot/retry must not reconnect an already
                    # healthy AP and disconnect its SSH/browser clients.
                    self._enable_fallback(config)
                    self._write_public(config)
                    return {**config.public(), "active": True}
            try:
                self._write(self.profile_path, keyfile(config))
                self._nm("connection", "load", str(self.profile_path))
                self._nm("connection", "up", "uuid", config.uuid, "ifname", config.interface, wait=30)
                self._verify_active(config)
                self._enable_fallback(config)
                self._write_public(config)
            except (HotspotError, OSError):
                restored = self._rollback(config, previous_uuid)
                if restored and previous_uuid and previous_uuid != config.uuid:
                    raise HotspotError("Hotspot activation failed; the previous Wi-Fi connection was restored.") from None
                if restored and previous_uuid == config.uuid:
                    raise HotspotError("Hotspot update failed; the previous access point was restored.") from None
                if restored:
                    raise HotspotError("Hotspot activation failed; hotspot autoconnect was disabled.") from None
                raise HotspotError("Hotspot activation failed and network rollback could not be verified. Use Ethernet or a local console to inspect NetworkManager.") from None
            return {**config.public(), "active": True}

    def _stop_unit_if_present(self, name: str, *, disable: bool = False) -> None:
        state = self._run(["/usr/bin/systemctl", "show", "--property=LoadState", "--value", name])
        if state and state != "not-found":
            operation = ["disable", "--now"] if disable else ["stop"]
            self._run(["/usr/bin/systemctl", *operation, name], timeout=45)

    def disable(self) -> dict[str, object]:
        self._require_owner()
        # Stop a possibly running activate process before taking its file lock.
        # The boot service deliberately has no ExecStop that calls this CLI.
        self._stop_unit_if_present("lumigrid-hotspot-start.timer")
        self._stop_unit_if_present("lumigrid-hotspot-start.service")
        self._stop_unit_if_present(SERVICE_NAME, disable=True)
        with self._lock():
            config = self._config()
            assert config is not None
            self._owned_profile(config)
            self._write(self.profile_path, keyfile(config))
            self._nm("connection", "load", str(self.profile_path))
            if self._active_uuid(config.interface) == config.uuid:
                self._nm("connection", "down", "uuid", config.uuid, wait=15)
            self._write_public(config)
            return {**config.public(), "active": False, "boot_enabled": False}

    def credentials(self) -> dict[str, object]:
        with self._lock():
            config = self._config()
            assert config is not None
            return {**config.public(), "password": config.psk}

    def status(self) -> dict[str, object]:
        with self._lock():
            config = self._config(required=False)
            if config is None:
                return {"prepared": False, "active": False}
            result = {**config.public(), "prepared": True, "active": False}
            result["boot_enabled"] = self._run(["/usr/bin/systemctl", "is-enabled", SERVICE_NAME], check=False) == "enabled"
            try:
                self._verify_active(config)
                result["active"] = True
            except HotspotError as exc:
                result["detail"] = str(exc)
            return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare", help="stage the access point without changing the active connection", allow_abbrev=False)
    prepare.add_argument("--interface", help="managed AP-capable interface; default wlan0, or preserve existing")
    prepare.add_argument("--ssid", help="SSID; default LumiGrid-<stable suffix>, or preserve existing")
    prepare.add_argument("--address", help="private IPv4 host /24; default 192.168.50.1/24, or preserve existing")
    subparsers.add_parser("activate", help="activate AP; this disconnects client Wi-Fi on the selected radio")
    subparsers.add_parser("boot", help="restore saved client Wi-Fi or start the AP")
    subparsers.add_parser("disable", help="disable boot/timer activation and stop only the managed AP")
    subparsers.add_parser("credentials", help="explicitly print the private Wi-Fi password to this local terminal")
    subparsers.add_parser("status", help="print observed status without secrets")
    args = parser.parse_args(argv)
    try:
        manager = HotspotManager()
        if args.command == "prepare":
            result = manager.prepare(interface=args.interface, ssid=args.ssid, address=args.address)
        elif args.command == "boot":
            result = manager.activate(prefer_client=True)
        else:
            result = getattr(manager, args.command)()
    except HotspotError as exc:
        print(f"Hotspot: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError):
        print("Hotspot: configuration or system operation failed; no private contents were printed.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
