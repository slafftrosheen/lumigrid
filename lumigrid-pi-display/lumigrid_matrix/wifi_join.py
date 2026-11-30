"""Queue a Wi-Fi switch from the web service and run it in a fixed root unit."""
from __future__ import annotations

import hashlib
import json
import os
import pwd
import re
import subprocess
import tempfile
import time
import uuid

from .hotspot import PREFERRED_CLIENT, HotspotError, HotspotManager
from .panel_apply import ApplyError, ApplyPaths, _read, _write

PATHS = ApplyPaths()
REQUEST = PATHS.request.with_name("wifi-join-request.json")
STATUS = PATHS.control / "wifi-join-status.json"
UNIT = "lumigrid-wifi-join"


def available():
    try:
        return subprocess.run(
            ["/usr/bin/systemctl", "is-active", "--quiet", f"{UNIT}.path"],
            timeout=2, check=False,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def status():
    try:
        data = json.loads(_read(STATUS, 4096, 0))
    except (OSError, ValueError, ApplyError):
        data = {"state": "idle"}
    try:
        pending = REQUEST.is_file()
    except OSError:
        pending = False
    if pending and data["state"] != "joining":
        data = {"state": "queued", "message": "Wi-Fi switch queued."}
    return data


def queue(ssid: str, password: str, hidden: bool):
    name = ssid.encode("utf-8")
    if not 1 <= len(name) <= 32 or any(ord(char) < 32 or ord(char) == 127 for char in ssid):
        raise ValueError("Enter a Wi-Fi network name of 1–32 bytes.")
    if not 8 <= len(password) <= 63 or not all(" " <= char <= "~" for char in password):
        raise ValueError("Enter a WPA2 password of 8–63 printable characters.")
    secret = hashlib.pbkdf2_hmac("sha1", password.encode(), name, 4096, dklen=32).hex()
    _queue({"ssid": name.hex(), "psk": secret, "hidden": hidden})


def queue_mode(mode: str):
    if mode not in ("hotspot", "wifi"):
        raise ValueError("Choose Hotspot or Wi-Fi.")
    _queue({"mode": mode})


def _queue(job: dict):
    if not available():
        raise ApplyError("Switching networks requires the managed Wi-Fi service.")
    fd, temporary = tempfile.mkstemp(prefix=".wifi-request-", dir=REQUEST.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(job, stream)
        os.link(temporary, REQUEST, follow_symlinks=False)
    except FileExistsError:
        raise ApplyError("A Wi-Fi switch is already in progress.") from None
    finally:
        os.unlink(temporary)


def _switch_mode(manager, service, mode):
    _write(STATUS, {"state": "joining", "mode": mode, "message": "Switching network mode…"}, 0, service.pw_gid)
    time.sleep(2)  # Allow the HTTP response to reach the browser.
    result = manager.activate(prefer_client=mode == "wifi")
    if result.get("client_active"):
        return {"state": "joined", "message": "Connected to saved Wi-Fi."}
    message = ("Could not connect to a saved Wi-Fi network. The hotspot is active."
               if mode == "wifi" else "The hotspot is active.")
    return {"state": "hotspot", "message": message}


def process():
    manager = HotspotManager()
    service = pwd.getpwnam("lumigrid")
    result = {"state": "failed", "message": "The Wi-Fi switch could not start."}
    try:
        job = json.loads(_read(REQUEST, 1024, service.pw_uid, single_link=False))
        if job in ({"mode": "wifi"}, {"mode": "hotspot"}):
            result = {"state": "failed", "message": "The network mode could not be switched. Check the current connection below."}
            result = _switch_mode(manager, service, job["mode"])
            return
        if (not re.fullmatch(r"(?:[a-f0-9]{2}){1,32}", job["ssid"])
                or not re.fullmatch(r"[a-f0-9]{64}", job["psk"]) or type(job["hidden"]) is not bool):
            raise ValueError("Invalid Wi-Fi request")
        with manager._lock():
            config = manager._config()
            previous = manager._active_uuid(config.interface)
            identifier = str(uuid.uuid4())
            profile = manager.nm_directory / f"lumigrid-client-{identifier}.nmconnection"
            ssid = "".join(f"{byte};" for byte in bytes.fromhex(job["ssid"]))
            hidden = str(job["hidden"]).lower()
            keyfile = (
                f"[connection]\nid=LumiGrid Wi-Fi {identifier[:8]}\nuuid={identifier}\n"
                f"type=wifi\ninterface-name={config.interface}\nautoconnect=false\n"
                f"[wifi]\nmode=infrastructure\nssid={ssid}\nhidden={hidden}\n"
                f"[wifi-security]\nkey-mgmt=wpa-psk\npsk={job['psk']}\n"
                "[ipv4]\nmethod=auto\nmay-fail=false\n[ipv6]\nmethod=auto\n"
            )
            _write(STATUS, {"state": "joining", "message": "Joining Wi-Fi. The hotspot may disconnect."}, 0, service.pw_gid)
            time.sleep(2)  # Allow the HTTP response to reach hotspot clients.
            try:
                old = manager._read(manager.directory / PREFERRED_CLIENT)
                old_uuid = str(uuid.UUID(json.loads(old)["uuid"])) if old else None
                manager._write(profile, keyfile.encode())
                manager._nm("connection", "load", str(profile))
                manager._nm("connection", "up", "uuid", identifier, "ifname", config.interface, wait=35)
                if manager._active_uuid(config.interface) != identifier:
                    raise HotspotError("Client profile did not become active")
                manager._nm("connection", "modify", "uuid", identifier, "connection.autoconnect", "yes",
                            "connection.autoconnect-priority", "100")
                manager._write(manager.directory / PREFERRED_CLIENT, json.dumps({"uuid": identifier}).encode())
                # The boot helper explicitly tries the preferred client even
                # when an older NetworkManager AP profile has higher priority.
                try:
                    manager._nm("connection", "modify", "uuid", config.uuid, "connection.autoconnect-priority", "-999")
                except HotspotError:
                    pass
            except (OSError, ValueError, KeyError, TypeError, HotspotError):
                restored = False
                for candidate in dict.fromkeys(filter(None, (previous, config.uuid))):
                    try:
                        manager._nm("connection", "up", "uuid", candidate, "ifname", config.interface, wait=25)
                        restored = manager._active_uuid(config.interface) == candidate
                    except HotspotError:
                        continue
                    if restored:
                        break
                try:
                    manager._nm("connection", "delete", "uuid", identifier)
                except HotspotError:
                    profile.unlink(missing_ok=True)
                result = {"state": "failed", "message": (
                    "Could not join Wi-Fi. The previous connection or hotspot is back."
                    if restored else "Could not join Wi-Fi or restore access. Use Ethernet to check the controller."
                )}
            else:
                result = {"state": "joined", "message": "Wi-Fi connected. Open the client address shown below."}
                if old_uuid and old_uuid != identifier:
                    try:
                        manager._nm("connection", "delete", "uuid", old_uuid)
                    except HotspotError:
                        pass
    except (OSError, ValueError, TypeError, KeyError, ApplyError, HotspotError):
        pass
    finally:
        try:
            _write(STATUS, result, 0, service.pw_gid)
        finally:
            REQUEST.unlink(missing_ok=True)


if __name__ == "__main__":
    process()
