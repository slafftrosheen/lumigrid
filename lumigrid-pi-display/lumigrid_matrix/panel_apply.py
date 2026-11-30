"""Revision-bound panel apply jobs with a narrow root/systemd boundary.

The web process only creates a small request in its own state directory. A
root-owned path unit runs this helper, which can restart one fixed service and
restore panel/sensor connection settings if the replacement does not become
healthy. No request supplies a command, unit, file path, URL or identity.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import platform
import pwd
import re
import shlex
import stat
import subprocess
import tempfile
import threading
import time
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
import uuid

from .access import AccessCredentials, credentials_path
from .config import AppConfig, PanelConfig, SensorConfig
from .drivers import hub75_pulse_error

SERVICE = "lumigrid-matrix.service"
CONNECTION_FIELDS = ("backend", "i2c_bus", "address")
ACTIVE_STATES = {"queued", "applying"}
STATES = {"idle", "queued", "applying", "applied", "rolled_back", "failed"}
LOG = logging.getLogger(__name__)


class ApplyError(RuntimeError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        # The controller key must never leave this one local endpoint.
        return None


@dataclass(frozen=True)
class ApplyPaths:
    config: Path = Path("/var/lib/lumigrid-matrix/config.json")
    request: Path = Path("/var/lib/lumigrid-matrix/panel-apply-request.json")
    control: Path = Path("/var/lib/lumigrid-matrix-control")
    environment: Path = Path("/etc/lumigrid-matrix/environment")

    @property
    def status(self):
        return self.control / "status.json"

    @property
    def capabilities(self):
        return self.control / "capabilities.json"

    @property
    def checkpoint(self):
        return self.control / "last-good-hardware.json"


def _stamp():
    return datetime.now(timezone.utc).isoformat()


def _read(path: Path, limit: int = 262144, owner: int | None = None, *, single_link: bool = True) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or (single_link and info.st_nlink != 1) or info.st_size > limit:
            raise ApplyError("Invalid managed state file")
        if owner is not None and (info.st_uid != owner or info.st_mode & 0o022):
            raise ApplyError("Unsafe managed state file permissions")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ApplyError("Managed state file is too large")
    return data


def _write(path: Path, data: dict, uid: int | None = None, gid: int | None = None):
    if path.is_symlink() or path.parent.is_symlink():
        raise ApplyError("Refusing a symlink in a managed state path")
    fd, temporary = tempfile.mkstemp(prefix=".panel-apply-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o640)
            if uid is not None:
                os.fchown(stream.fileno(), uid, gid if gid is not None else -1)
            stream.write((json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _request(data: dict) -> dict:
    if not isinstance(data, dict) or set(data) != {"operation", "job_id", "revision", "created_at"}:
        raise ApplyError("Invalid panel apply request")
    if data["operation"] != "apply_hardware" or not isinstance(data["job_id"], str):
        raise ApplyError("Invalid panel apply request")
    try:
        if str(uuid.UUID(data["job_id"])) != data["job_id"]:
            raise ValueError
    except (ValueError, AttributeError):
        raise ApplyError("Invalid panel apply identity") from None
    if not isinstance(data["revision"], str) or not re.fullmatch(r"[0-9a-f]{64}", data["revision"]):
        raise ApplyError("Invalid configuration revision")
    if not isinstance(data["created_at"], str) or len(data["created_at"]) > 64:
        raise ApplyError("Invalid request timestamp")
    return data


def _hardware(config: AppConfig) -> dict:
    return {"panels": config.panels.model_dump(mode="json"),
            "sensor_connection": {key: getattr(config.sensor, key) for key in CONNECTION_FIELDS}}


def _validated_hardware(value: dict) -> dict:
    if not isinstance(value, dict) or set(value) != {"panels", "sensor_connection"}:
        raise ApplyError("Invalid active hardware checkpoint")
    panels = PanelConfig.model_validate(value["panels"])
    connection = value["sensor_connection"]
    if not isinstance(connection, dict) or set(connection) != set(CONNECTION_FIELDS):
        raise ApplyError("Invalid sensor connection checkpoint")
    sensor = SensorConfig.model_validate(connection)
    return {"panels": panels.model_dump(mode="json"),
            "sensor_connection": {key: getattr(sensor, key) for key in CONNECTION_FIELDS}}


class PanelApplyCoordinator:
    """Unprivileged request/status interface used by the authenticated API."""

    def __init__(self, store, paths: ApplyPaths | None = None, *, owner_uid: int = 0):
        self.store, self.paths = store, paths or ApplyPaths()
        self.owner_uid = owner_uid
        self._lock = threading.RLock()

    def capabilities(self) -> dict:
        unavailable = {"apply_available": False, "native_available": False, "board_supported": False,
                       "reason": "Install or update the managed Pi service to apply hardware from this page."}
        if self.store.path != self.paths.config.absolute():
            return unavailable
        try:
            data = json.loads(_read(self.paths.capabilities, 16384, self.owner_uid))
            if data.get("schema_version") != 1 or any(type(data.get(key)) is not bool for key in
                                                      ("apply_available", "native_available", "board_supported")):
                return unavailable
            return {key: data[key] for key in ("apply_available", "native_available", "board_supported")} | {
                "reason": None if data["apply_available"] else "Managed hardware apply is disabled until installation and service startup complete."
            }
        except (OSError, ValueError, AttributeError, ApplyError):
            return unavailable

    def status(self) -> dict:
        result = {"available": self.capabilities()["apply_available"], "state": "idle",
                  "job_id": None, "revision": None, "message": "No hardware apply is pending."}
        try:
            data = json.loads(_read(self.paths.status, 16384, self.owner_uid))
            if isinstance(data, dict) and data.get("state") in STATES:
                for key in ("state", "job_id", "revision", "message", "resulting_revision", "started_at", "finished_at"):
                    if key in data and (data[key] is None or isinstance(data[key], str)):
                        result[key] = data[key][:500] if isinstance(data[key], str) else None
                if data.get("state") == "applying" and not _worker_alive(data):
                    result.update(state="failed", message="The hardware apply was interrupted. You can retry the saved setup.")
        except (OSError, ValueError, ApplyError):
            pass
        try:
            request = _request(json.loads(_read(self.paths.request, 4096, single_link=False)))
            if result["state"] not in ACTIVE_STATES or result["job_id"] != request["job_id"]:
                result.update(state="queued", job_id=request["job_id"], revision=request["revision"],
                              message="Hardware apply queued. The controller will briefly reconnect.")
        except (OSError, ValueError, ApplyError):
            pass
        return result

    def busy(self) -> bool:
        return self.status()["state"] in ACTIVE_STATES

    def queue(self, revision: str) -> dict:
        with self._lock:
            caps = self.capabilities()
            if not caps["apply_available"]:
                raise ApplyError(caps["reason"] or "Managed panel apply is unavailable")
            if self.busy():
                raise ApplyError("A hardware apply is already in progress")
            config, actual = self.store.snapshot()
            if revision != actual:
                raise ApplyError("Saved settings changed; reload before applying")
            if config.panels.backend == "hub75" and not (caps["native_available"] and caps["board_supported"]):
                raise ApplyError("HUB75 support is not installed for this Pi. Update the installation with native driver support first.")
            if self.paths.config == ApplyPaths().config and (error := hub75_pulse_error(config.panels)):
                raise ApplyError(error)
            request = {"operation": "apply_hardware", "job_id": str(uuid.uuid4()),
                       "revision": actual, "created_at": _stamp()}
            # Link a fully written temporary file exclusively: the path watcher
            # never observes partial JSON, and simultaneous requests cannot replace it.
            fd, temporary = tempfile.mkstemp(prefix=".panel-request-", dir=self.paths.request.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    os.fchmod(stream.fileno(), 0o640)
                    json.dump(request, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.link(temporary, self.paths.request, follow_symlinks=False)
                directory = os.open(self.paths.request.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            except FileExistsError:
                raise ApplyError("A hardware apply request is already queued") from None
            finally:
                os.unlink(temporary)
            return {"available": True, "state": "queued", "job_id": request["job_id"],
                    "revision": actual, "message": "Hardware apply queued. The controller will briefly reconnect."}


def _process_identity(pid: int | None = None) -> str | None:
    try:
        target = pid or os.getpid()
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        # Fields after the final ')' begin at field3; starttime is field22.
        tail = Path(f"/proc/{target}/stat").read_text().rsplit(")", 1)[1].split()
        return f"{boot}:{target}:{tail[19]}"
    except (OSError, IndexError, ValueError):
        return None


def _worker_alive(state: dict) -> bool:
    pid, expected = state.get("worker_pid"), state.get("worker_identity")
    if type(pid) is not int or pid < 1 or not isinstance(expected, str):
        return False
    actual = _process_identity(pid)
    if actual is not None:
        return actual == expected
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except ProcessLookupError:
        return False


class PanelApplyWorker:
    """Root service implementation. All mutable destinations and actions are fixed."""

    def __init__(self, paths: ApplyPaths | None = None, *, account=None, runner=None, fetcher=None,
                 sleep=time.sleep, monotonic=time.monotonic, owner_uid: int = 0):
        self.paths = paths or ApplyPaths()
        self.account = account or pwd.getpwnam("lumigrid")
        self.runner = runner or self._systemctl
        self.fetcher = fetcher or self._fetch
        self.sleep, self.monotonic, self.owner_uid = sleep, monotonic, owner_uid
        if os.geteuid() != owner_uid or self.account.pw_uid == 0 or self.account.pw_gid == 0:
            raise ApplyError("Panel apply worker requires root and a non-root service account")
        for path in (self.paths.control, self.paths.config.parent):
            if path.is_symlink() or not path.is_dir():
                raise ApplyError("Managed state directory is unavailable")
        info = self.paths.control.stat()
        if info.st_uid != owner_uid or info.st_mode & 0o022:
            raise ApplyError("Unsafe control-directory ownership")

    @contextmanager
    def locked(self):
        fd = os.open(self.paths.control / ".worker.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ApplyError("Another panel apply worker is active") from None
            yield
        finally:
            os.close(fd)

    def _state(self, data):
        _write(self.paths.status, data, self.owner_uid, self.account.pw_gid)

    def _saved(self):
        raw = _read(self.paths.config)
        return AppConfig.model_validate_json(raw), hashlib.sha256(raw).hexdigest()

    def _systemctl(self, operation: str):
        if operation not in {"restart", "reset-failed"}:
            raise ApplyError("Unsupported service operation")
        result = subprocess.run(["/usr/bin/systemctl", operation, SERVICE], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=30, check=False,
                                env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
        if result.returncode:
            raise ApplyError("The display service could not be restarted")

    def _fetch(self, endpoint: str):
        if endpoint not in {"/api/panels/state", "/healthz"}:
            raise ApplyError("Unsupported local endpoint")
        values = {}
        for line in _read(self.paths.environment, 16384, self.owner_uid).decode().splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator:
                raise ApplyError("Invalid service environment")
            values[key.strip()] = " ".join(shlex.split(value))
        host = values.get("LUMIGRID_HOST", "0.0.0.0")
        host = {"0.0.0.0": "127.0.0.1", "::": "::1", "localhost": "127.0.0.1"}.get(host, host)
        address = ipaddress.ip_address(host)
        port = int(values.get("LUMIGRID_PORT", "8080"))
        if not 1 <= port <= 65535 or len(values.get("LUMIGRID_TOKEN", "")) < 24:
            raise ApplyError("Invalid service access settings")
        access = AccessCredentials.load(credentials_path(self.paths.config), values["LUMIGRID_TOKEN"])
        authority = f"[{address}]" if address.version == 6 else str(address)
        request = Request(f"http://{authority}:{port}{endpoint}",
                          headers={"Authorization": "Bearer " + access.token})
        # Never let process HTTP_PROXY settings send the local access key away.
        with build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=1.5) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            raise ApplyError("Invalid local status response")
        return json.loads(raw)

    @staticmethod
    def native_capabilities():
        native = False
        try:
            options = importlib.import_module("rgbmatrix").RGBMatrixOptions()
            native = hasattr(options, "disable_busy_waiting")
        except (ImportError, AttributeError, OSError):
            pass
        try:
            model = Path("/proc/device-tree/model").read_bytes().rstrip(b"\0").decode()
            release = Path("/etc/os-release").read_text()
            board = model.startswith("Raspberry Pi 4 Model B") and platform.machine() == "aarch64" and bool(
                re.search(r'^VERSION_CODENAME=["\']?trixie["\']?$', release, re.MULTILINE))
        except OSError:
            board = False
        return native, board

    def install(self, *, enabled=True):
        native, board = self.native_capabilities()
        if enabled:
            # Seed a verified fallback before the first UI job can be queued.
            # It must survive a power loss before that job begins processing.
            good = self._healthy_active()
            _write(self.paths.checkpoint, good, self.owner_uid, self.account.pw_gid)
        _write(self.paths.capabilities, {"schema_version": 1, "apply_available": enabled,
                                       "native_available": native, "board_supported": board},
               self.owner_uid, self.account.pw_gid)

    def _healthy_active(self):
        # The hardware-state endpoint remains available when rendering fails.
        # Only an explicitly healthy renderer can replace the known fallback.
        # Check again after the snapshot so a failure during the read cannot
        # promote those settings to last-good hardware.
        if self.fetcher("/healthz").get("ok") is not True:
            raise ApplyError("The display must be healthy before its hardware can become a recovery checkpoint")
        active = _validated_hardware(self.fetcher("/api/panels/state")["active"])
        if self.fetcher("/healthz").get("ok") is not True:
            raise ApplyError("The display became unhealthy while its hardware checkpoint was being read")
        return active

    def _wait_healthy(self, expected):
        until = self.monotonic() + 20
        while self.monotonic() < until:
            try:
                if self._healthy_active() == expected:
                    return True
            except (OSError, ValueError, KeyError, TypeError, AttributeError, ApplyError, URLError):
                pass
            self.sleep(0.5)
        return False

    @contextmanager
    def _config_locked(self):
        # Use ConfigStore's lock name, including for a save that started just
        # before the apply job became visible. Never create a root-only lock
        # that would prevent the unprivileged API from saving afterwards.
        path = self.paths.config.with_name(f".{self.paths.config.name}.lock")
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except FileExistsError:
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid not in {self.owner_uid, self.account.pw_uid}:
                raise ApplyError("Invalid configuration lock")
            os.fchown(fd, self.account.pw_uid, self.account.pw_gid)
            os.fchmod(fd, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _restore(self, good, expected_revision, *, accept_restored=False):
        # Respect a newer manual disk edit; ordinary API saves are locked out
        # while a job is in progress. Preserve scene/display edits on rollback.
        with self._config_locked():
            config, revision = self._saved()
            if revision != expected_revision:
                if accept_restored and _hardware(config) == good:
                    # Recovery itself may have changed the revision before a
                    # second interruption. Keep any newer non-hardware edits
                    # intact while completing the checkpoint/status writes.
                    return revision
                raise ApplyError("Settings changed during apply; newer settings were preserved")
            data = config.model_dump(mode="json")
            data["panels"] = good["panels"]
            data["sensor"].update(good["sensor_connection"])
            restored = AppConfig.model_validate(data)
            _write(self.paths.config, restored.model_dump(mode="json"), self.account.pw_uid, self.account.pw_gid)
            return self._saved()[1]

    def _remove_request(self, *, job_id=None, identity=None):
        """Consume this job only; never unlink a later request during cleanup."""
        try:
            info = self.paths.request.lstat()
            if identity is not None and (info.st_dev, info.st_ino) != identity:
                return
            if job_id is not None:
                current = _request(json.loads(_read(self.paths.request, 4096, self.account.pw_uid, single_link=False)))
                if current["job_id"] != job_id:
                    return
            self.paths.request.unlink()
        except FileNotFoundError:
            pass

    def process(self):
        with self.locked():
            try:
                info = self.paths.request.lstat()
                request_identity = (info.st_dev, info.st_ino)
            except FileNotFoundError:
                return
            job = None
            try:
                # The queue uses an exclusive hard link to publish complete
                # JSON; it may briefly retain its temporary second link.
                job = _request(json.loads(_read(self.paths.request, 4096, self.account.pw_uid, single_link=False)))
                state = {**job, "state": "applying", "message": "Applying saved panel settings.",
                         "started_at": _stamp(), "worker_pid": os.getpid(), "worker_identity": _process_identity()}
                config, revision = self._saved()
                if job["revision"] != revision:
                    raise ApplyError("Saved settings changed before apply; reload and try again")
                expected = _hardware(config)
                if self.paths.config == ApplyPaths().config and (error := hub75_pulse_error(config.panels)):
                    raise ApplyError(error)
                if config.panels.backend == "hub75" and not all(self.native_capabilities()):
                    raise ApplyError("Compatible native HUB75 support is not installed for this Pi")
                try:
                    good = self._healthy_active()
                except (OSError, ValueError, KeyError, TypeError, AttributeError, ApplyError, URLError):
                    good = _validated_hardware(json.loads(_read(self.paths.checkpoint, owner=self.owner_uid)))
                _write(self.paths.checkpoint, good, self.owner_uid, self.account.pw_gid)
                if self._saved()[1] != revision:
                    raise ApplyError("Saved settings changed before restart; reload and try again")
                # This transaction's rollback evidence must remain immutable
                # even after a successful restart advances the shared checkpoint.
                # A crash between that advance and terminal-status publication
                # must still restore the actual previous settings.
                state["rollback_hardware"] = good
                self._state(state)
                self._remove_request(job_id=job["job_id"], identity=request_identity)
                already_healthy = False
                if good == expected:
                    try:
                        already_healthy = self._healthy_active() == expected
                    except (OSError, ValueError, KeyError, TypeError, AttributeError, ApplyError, URLError):
                        pass
                if already_healthy:
                    state.update(state="applied", message="These hardware settings are already active.",
                                 resulting_revision=revision, finished_at=_stamp())
                    self._state(state)
                    return
                self.sleep(1)  # Let the accepted HTTP response leave before restart.
                try:
                    self.runner("reset-failed")
                    self.runner("restart")
                    success = self._wait_healthy(expected)
                except (OSError, subprocess.SubprocessError, ApplyError):
                    success = False
                if success:
                    _write(self.paths.checkpoint, expected, self.owner_uid, self.account.pw_gid)
                    state.update(state="applied", message="Saved panel settings are active.",
                                 resulting_revision=revision, finished_at=_stamp())
                else:
                    restored_revision = self._restore(good, revision)
                    self.runner("reset-failed")
                    self.runner("restart")
                    recovered = self._wait_healthy(good)
                    state.update(state="rolled_back" if recovered else "failed", resulting_revision=restored_revision,
                                 message="The new setup did not start. Previous hardware settings were restored." if recovered else
                                         "Previous settings were restored, but the display service still needs attention.",
                                 finished_at=_stamp())
                self._state(state)
            except Exception as exc:
                # No raw driver, HTTP or config errors are written to public status.
                LOG.error("Panel apply failed: %s", str(exc) if isinstance(exc, ApplyError) else type(exc).__name__)
                message = str(exc) if isinstance(exc, ApplyError) else "Panel apply could not complete. Check the local service log."
                failed = {"state": "failed", "job_id": job["job_id"] if job else None,
                          "revision": job["revision"] if job else None, "message": message, "finished_at": _stamp()}
                # Cleanup precedes terminal publication: a new queue after
                # failed status can never be deleted by this older worker.
                self._remove_request(identity=request_identity)
                self._state(failed)

    def recover(self):
        """ExecStartPre restores an interrupted transaction, never a live worker."""
        try:
            state = json.loads(_read(self.paths.status, 16384, self.owner_uid))
        except FileNotFoundError:
            return
        if state.get("state") != "applying":
            return
        if _worker_alive(state):
            return
        with self.locked():
            try:
                if "rollback_hardware" in state:
                    # Never substitute a possibly advanced checkpoint for a
                    # corrupt per-job snapshot. Legacy jobs lack this field.
                    good = _validated_hardware(state["rollback_hardware"])
                else:
                    good = _validated_hardware(json.loads(_read(self.paths.checkpoint, owner=self.owner_uid)))
            except (OSError, ValueError, TypeError, ApplyError):
                state.update(state="failed", finished_at=_stamp(),
                             message="Interrupted apply recovery has no valid previous hardware snapshot. Saved settings were preserved.")
                self._remove_request(job_id=state.get("job_id"))
                self._state(state)
                return
            try:
                restored_revision = self._restore(good, state["revision"], accept_restored=True)
            except ApplyError:
                state.update(state="failed", message="An interrupted apply was found. Newer settings were preserved.")
            else:
                # A crash can leave the shared checkpoint at the new target.
                # Keep future fallback aligned with the hardware just restored.
                _write(self.paths.checkpoint, good, self.owner_uid, self.account.pw_gid)
                state.update(state="rolled_back", resulting_revision=restored_revision,
                             message="An interrupted apply was recovered. Previous hardware settings were restored before startup.")
            self._remove_request(job_id=state.get("job_id"))
            state["finished_at"] = _stamp()
            self._state(state)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("install", "process", "recover"))
    parser.add_argument("--disabled", action="store_true", help="record apply as unavailable until the path service is enabled")
    args = parser.parse_args(argv)
    try:
        worker = PanelApplyWorker()
        if args.action == "install":
            worker.install(enabled=not args.disabled)
        else:
            getattr(worker, args.action)()
        return 0
    except (OSError, ValueError, ApplyError, subprocess.SubprocessError):
        print("Panel apply service failed; inspect managed state and service configuration.", file=__import__("sys").stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
