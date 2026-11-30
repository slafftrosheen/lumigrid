"""Command-line entry point, including preflight checks before GPIO or HTTP."""

from __future__ import annotations

import argparse
import ipaddress
import logging
import os
from pathlib import Path
import pwd
import stat
import sys

from .config import AppConfig, ConfigStore, panel_geometry


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _drop_simulator_privileges(user: str | None) -> None:
    if os.geteuid() != 0:
        return
    if not user:
        raise ValueError("Run the simulator without sudo, or configure LUMIGRID_DROP_USER")
    account = pwd.getpwnam(user)
    if account.pw_uid == 0 or account.pw_gid == 0:
        raise ValueError("The runtime user and primary group must both be non-root")
    os.initgroups(account.pw_name, account.pw_gid)
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)
    if os.geteuid() != account.pw_uid or os.getegid() != account.pw_gid:
        raise RuntimeError("Failed to drop simulator privileges")


def _read_existing_config(path: Path) -> AppConfig:
    """Read an atomic config snapshot without creating a lock as root."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Configuration must be a regular file with one link")
        if info.st_size > ConfigStore.MAX_CONFIG_BYTES:
            raise ValueError("Configuration exceeds the size limit")
        raw = stream.read(ConfigStore.MAX_CONFIG_BYTES + 1)
    if len(raw) > ConfigStore.MAX_CONFIG_BYTES:
        raise ValueError("Configuration exceeds the size limit")
    return AppConfig.model_validate_json(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LumiGrid Matrix local LED display controller")
    parser.add_argument("--config", type=Path, default=Path(os.environ.get("LUMIGRID_CONFIG", "config/local.json")))
    parser.add_argument("--host", default=os.environ.get("LUMIGRID_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.environ.get("LUMIGRID_PORT", "8080"))
    parser.add_argument("--drop-user", default=os.environ.get("LUMIGRID_DROP_USER"))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check-config", action="store_true", help="validate an existing file without accessing hardware")
    modes.add_argument("--write-defaults", action="store_true", help="create safe defaults only if no file exists")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    output = runtime = None
    try:
        if args.check_config:
            # Validation never creates files or locks, and never changes ownership.
            config = _read_existing_config(args.config)
            width, height = panel_geometry(config.panels)
            print(f"Configuration valid: {config.panels.backend}, {width} × {height}, sensor {config.sensor.backend}")
            return 0
        store = ConfigStore(args.config)
        if args.write_defaults:
            existed = args.config.exists()
            store.load()
            print(f"{'Preserved' if existed else 'Created'} configuration: {store.path}")
            return 0
        if not 1 <= args.port <= 65535:
            raise ValueError("Port must be between 1 and 65535")
        token = os.environ.get("LUMIGRID_TOKEN") or None
        if token is not None and len(token) < 24:
            raise ValueError("LUMIGRID_TOKEN must contain at least 24 characters")
        if token is None and not _loopback(args.host):
            raise ValueError("Set LUMIGRID_TOKEN before listening beyond loopback (the installer generates one)")
        # Installed services start as root for GPIO initialization in either
        # saved mode. Do not create a root-owned configuration lock here.
        config = _read_existing_config(store.path) if os.geteuid() == 0 else store.load()
        if config.panels.backend == "simulator":
            _drop_simulator_privileges(args.drop_user)
        from .drivers import make_output
        output = make_output(config.panels, config.display.brightness, args.drop_user)
        if os.geteuid() == 0:
            raise RuntimeError("Refusing to start HTTP: process still has root privileges")
        # Reopen the lock as the final identity, before accepting HTTP requests.
        store.snapshot()
        if not os.access(store.path.parent, os.W_OK):
            raise PermissionError("The runtime user cannot write the configuration directory")
        from .runtime import MatrixRuntime
        from .api import create_app
        from .network import NetworkMonitor
        import uvicorn
        runtime = MatrixRuntime(config, output)
        app = create_app(runtime, store, token=token, network_monitor=NetworkMonitor(port=args.port),
                         default_web_password=os.environ.get("LUMIGRID_DEFAULT_WEB_PASSWORD") == "1")
        logging.getLogger(__name__).info("Starting %s output; web interface on %s:%s", config.panels.backend, args.host, args.port)
        uvicorn.run(app, host=args.host, port=args.port, workers=1, lifespan="on",
                    access_log=False, proxy_headers=False)
        return 0
    except (ValueError, OSError, RuntimeError, KeyError) as exc:
        logging.getLogger(__name__).error("Startup failed: %s", exc)
        return 2
    finally:
        if runtime is not None:
            runtime.close()
        elif output is not None:
            output.close()


if __name__ == "__main__":
    sys.exit(main())
