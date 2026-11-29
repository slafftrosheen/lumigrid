"""Read-only connection diagnostics; this module never changes a network profile.

The separate root-only hotspot command provisions Wi-Fi. The HTTP process reads
only non-secret metadata and observed NetworkManager state, and keeps working
when NetworkManager is unavailable (for example in the desktop simulator).
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import threading
import time
from typing import Callable
import uuid

PUBLIC_HOTSPOT = Path("/etc/lumigrid-matrix/hotspot-public.json")
MAX_METADATA_BYTES = 16 * 1024
MAX_NETWORK_OUTPUT = 256 * 1024
DEVICE_FIELDS = "GENERAL.DEVICE,GENERAL.TYPE,GENERAL.STATE,GENERAL.CONNECTION,GENERAL.CON-UUID,IP4.ADDRESS"


def _unescape(value: str) -> str:
    """Decode nmcli's escaped colons/backslashes, retaining unknown escapes."""
    return re.sub(r"\\([:\\])", lambda match: match.group(1), value)


def parse_devices(output: str, port: int) -> list[dict]:
    """Parse nmcli multiline fields without splitting escaped names or IPs."""
    devices: list[dict] = []
    current: dict | None = None
    for line in output.splitlines():
        key, separator, raw = line.partition(":")
        if not separator:
            continue
        value = _unescape(raw)
        if key == "GENERAL.DEVICE":
            if len(devices) >= 64:
                break
            current = {"name": value[:64], "type": "unknown", "state": "unknown",
                       "connection": None, "ipv4": [], "urls": [], "_uuid": None}
            devices.append(current)
        elif current is not None:
            if key == "GENERAL.TYPE":
                current["type"] = value[:48]
            elif key == "GENERAL.STATE":
                match = re.match(r"^(\d+)(?:\s|$)", value)
                number = int(match.group(1)) if match else -1
                current["state"] = ("connected" if number == 100 else "connecting" if 40 <= number <= 90
                                    else "disconnected" if number == 30 else "unavailable" if number == 20
                                    else "unmanaged" if number == 10 else "failed" if number == 120 else "unknown")
            elif key == "GENERAL.CONNECTION":
                current["connection"] = None if value in {"", "--"} else value[:256]
            elif key == "GENERAL.CON-UUID":
                current["_uuid"] = value
            elif key.startswith("IP4.ADDRESS"):
                try:
                    address = ipaddress.IPv4Interface(value).ip
                except ValueError:
                    continue
                if address.is_loopback or address.is_unspecified or address.is_multicast or address.is_link_local:
                    continue
                if str(address) not in current["ipv4"] and len(current["ipv4"]) < 16:
                    current["ipv4"].append(str(address))
                    current["urls"].append(f"http://{address}:{port}")
    # Ignore loopback, container bridges and tunnel devices. Their addresses are
    # not a useful invitation to connect to this controller from another device.
    return [device for device in devices if device["type"] in {"wifi", "ethernet"}]


def read_public_hotspot(path: Path) -> dict | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_METADATA_BYTES:
            raise ValueError("Invalid hotspot metadata")
        payload = stream.read(MAX_METADATA_BYTES + 1)
    if len(payload) > MAX_METADATA_BYTES:
        raise ValueError("Invalid hotspot metadata")
    data = json.loads(payload)
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data.get("schema_version") != 1:
        raise ValueError("Unsupported hotspot metadata")
    if not isinstance(data.get("uuid"), str):
        raise ValueError("Invalid hotspot identity")
    identifier = str(uuid.UUID(data["uuid"]))
    ssid = data["ssid"]
    interface = data["interface"]
    if not isinstance(data.get("address"), str) or type(data.get("prefix")) is not int or data["prefix"] != 24:
        raise ValueError("Invalid hotspot address")
    address = ipaddress.IPv4Address(data["address"])
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode("utf-8")) <= 32 or any(ord(c) < 32 for c in ssid):
        raise ValueError("Invalid hotspot name")
    if not isinstance(interface, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", interface):
        raise ValueError("Invalid wireless interface")
    if address.is_unspecified or address.is_multicast or address.is_loopback or address.is_link_local:
        raise ValueError("Invalid hotspot address")
    if data.get("security") != "WPA2-Personal":
        raise ValueError("Unsupported hotspot security")
    # Whitelist fields; private config accidentally placed here cannot expose its
    # password, and unknown metadata is never copied into the response.
    return {"uuid": identifier, "ssid": ssid, "interface": interface,
            "address": str(address), "security": "WPA2-Personal"}


class NetworkMonitor:
    def __init__(self, *, port: int = 8080, metadata_path: Path = PUBLIC_HOTSPOT,
                 runner: Callable = subprocess.run, monotonic: Callable = time.monotonic,
                 hostname: Callable = socket.gethostname, cache_seconds: float = 8):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid control port")
        self.port, self.metadata_path = port, Path(metadata_path)
        self._runner, self._monotonic, self._hostname = runner, monotonic, hostname
        self._cache_seconds = cache_seconds
        self._lock = threading.Lock()
        self._cached: dict | None = None
        self._cached_at = float("-inf")

    def _run(self, args: list[str], timeout: float = 1.5):
        result = self._runner(args, capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "LC_ALL": "C"}, check=False)
        if len(result.stdout) > MAX_NETWORK_OUTPUT:
            raise ValueError("Network status response is too large")
        return result

    def status(self) -> dict:
        with self._lock:
            now = self._monotonic()
            if self._cached is None or now - self._cached_at >= self._cache_seconds:
                self._cached = self._observe()
                self._cached_at = self._monotonic()
            return copy.deepcopy(self._cached)

    def _observe(self) -> dict:
        hotspot = {"configured": False, "boot_enabled": False, "state": "not_configured",
                   "ssid": None, "interface": None, "address": None, "url": None, "security": None}
        result = {"available": False, "error": None, "checked_at": datetime.now(timezone.utc).isoformat(),
                  "hostname": self._hostname()[:253], "hotspot": hotspot, "interfaces": []}
        try:
            metadata = read_public_hotspot(self.metadata_path)
        except (OSError, ValueError, KeyError, TypeError, UnicodeError):
            result["error"] = "Saved hotspot details cannot be read. Check the controller's network setup."
            hotspot["state"] = "unavailable"
            return result
        if metadata:
            hotspot.update({key: metadata[key] for key in ("ssid", "interface", "address", "security")})
            hotspot.update(configured=True, boot_enabled=None, state="unavailable", url=f"http://{metadata['address']}:{self.port}")
        try:
            observed = self._run(["nmcli", "--terse", "--escape", "yes", "--mode", "multiline",
                                  "--fields", DEVICE_FIELDS, "device", "show"])
            if observed.returncode != 0:
                raise RuntimeError("NetworkManager unavailable")
            devices = parse_devices(observed.stdout, self.port)
            result["available"] = True
            if metadata:
                try:
                    enabled = self._run(["systemctl", "is-enabled", "lumigrid-hotspot.service"], timeout=1)
                    unit_state = enabled.stdout.strip()
                    if unit_state == "enabled" and enabled.returncode == 0:
                        hotspot["boot_enabled"] = True
                    elif unit_state in {"disabled", "masked", "masked-runtime", "enabled-runtime", "static", "not-found"}:
                        hotspot["boot_enabled"] = False
                except (OSError, subprocess.SubprocessError, ValueError):
                    pass
                hotspot["state"] = "inactive"
                active = next((device for device in devices
                               if device["name"] == metadata["interface"] and device["type"] == "wifi"
                               and device["state"] == "connected" and device["_uuid"] == metadata["uuid"]
                               and metadata["address"] in device["ipv4"]), None)
                if active:
                    mode = self._run(["nmcli", "--get-values", "802-11-wireless.mode",
                                      "connection", "show", "uuid", metadata["uuid"]])
                    if mode.returncode == 0:
                        hotspot["state"] = "active" if mode.stdout.strip() == "ap" else "inactive"
                    else:
                        hotspot["state"] = "unavailable"
                        result["error"] = "The hotspot's current operating mode could not be verified."
            result["interfaces"] = [{key: value for key, value in device.items() if not key.startswith("_")}
                                     for device in devices]
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError):
            result["available"] = False
            result["error"] = "Network details are unavailable. Display controls remain usable."
            if metadata:
                hotspot["state"] = "unavailable"
        return result
