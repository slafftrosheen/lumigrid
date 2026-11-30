"""Set the host clock through systemd-timedated's narrow polkit permissions."""

from datetime import datetime, timezone
import subprocess
from threading import Lock

_clock_lock = Lock()


def _timedatectl(*args: str) -> str:
    return subprocess.run(
        ["/usr/bin/timedatectl", "--no-ask-password", *args],
        check=True, capture_output=True, text=True, timeout=2,
    ).stdout.strip()


def set_clock(unix_seconds: int | None) -> None:
    """Set an explicit UTC instant, or resume automatic time synchronization."""
    with _clock_lock:
        if unix_seconds is None:
            _timedatectl("set-ntp", "true")
            return
        instant = datetime.fromtimestamp(unix_seconds, timezone.utc)
        was_automatic = _timedatectl("show", "--property=NTP", "--value") == "yes"
        if was_automatic:
            _timedatectl("set-ntp", "false")
        try:
            _timedatectl("set-time", instant.strftime("%Y-%m-%d %H:%M:%S UTC"))
        except (OSError, subprocess.SubprocessError):
            if was_automatic:
                _timedatectl("set-ntp", "true")
            raise
