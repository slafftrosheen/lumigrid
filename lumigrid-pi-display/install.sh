#!/usr/bin/env bash
# Deploy a staged release; prepare onboard audio only when requested.
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: sudo bash install.sh [--simulate | --hub75] [--config FILE] [--no-start]
                           [--with-hub75 | --without-hub75] [--prepare-hub75-audio]
                           [--hotspot | --hotspot-on-reboot | --keep-network]
                           [--hotspot-interface wlan0] [--hotspot-ssid NAME]
                           [--hotspot-address 192.168.50.1/24]

Default: preserve the saved backend; a new installation uses simulator output.
Native HUB75 support is built automatically on Raspberry Pi 4 Model B running
Trixie ARM64, including simulator installations, so the UI can enable it later.
--with-hub75 explicitly builds that support on the supported Pi target.
--prepare-hub75-audio blocks and unloads the onboard audio module for HUB75.
--without-hub75 skips it; an active HUB75 configuration always requires it.
--hub75 requires a checked config with backend=hub75 and confirmed=true.
--config supplies the initial configuration only; existing settings are kept.
--no-start leaves the service stopped; an existing boot-enabled state is kept.
  A new installation is not enabled. An already-enabled service returns on reboot.
  Skips default hotspot setup and leaves managed panel apply disabled.
--hotspot creates a persistent protected Wi-Fi access point, starting 60 seconds
  after installation succeeds. It replaces a Wi-Fi client on the same radio.
--hotspot-on-reboot prepares/enables it for the next boot without changing the
  current connection. This is the default for a normal installation.
--keep-network leaves the existing networking choice unchanged.
Hotspot credentials survive updates. Read them locally with the hotspot CLI.
EOF
}

TASK_MODE=simulator
TASK_INITIAL_CONFIG=
TASK_START=1
TASK_MODE_SET=0
TASK_NATIVE_CHOICE=auto
TASK_NATIVE_SET=0
TASK_PREPARE_AUDIO=0
TASK_NETWORK_MODE=boot
TASK_NETWORK_SET=0
TASK_HOTSPOT_OPTIONS=()
while (($#)); do
  case "$1" in
    --simulate|--hub75)
      ((TASK_MODE_SET == 0)) || { echo 'Choose one output mode.' >&2; exit 2; }
      TASK_MODE_SET=1
      [[ "$1" == --hub75 ]] && TASK_MODE=hub75 || TASK_MODE=simulator
      shift ;;
    --with-hub75|--without-hub75)
      ((TASK_NATIVE_SET == 0)) || { echo 'Choose one native driver option.' >&2; exit 2; }
      TASK_NATIVE_SET=1
      [[ "$1" == --with-hub75 ]] && TASK_NATIVE_CHOICE=yes || TASK_NATIVE_CHOICE=no
      shift ;;
    --config)
      (($# >= 2)) || { usage >&2; exit 2; }
      TASK_INITIAL_CONFIG=$(realpath -- "$2")
      [[ -f "$TASK_INITIAL_CONFIG" ]] || { echo 'Configuration file not found.' >&2; exit 2; }
      shift 2 ;;
    --prepare-hub75-audio) TASK_PREPARE_AUDIO=1; shift ;;
    --no-start) TASK_START=0; shift ;;
    --hotspot|--hotspot-on-reboot|--keep-network)
      ((TASK_NETWORK_SET == 0)) || { echo 'Choose one networking mode.' >&2; exit 2; }
      TASK_NETWORK_SET=1
      case "$1" in
        --hotspot) TASK_NETWORK_MODE=now ;;
        --hotspot-on-reboot) TASK_NETWORK_MODE=boot ;;
        --keep-network) TASK_NETWORK_MODE=keep ;;
      esac
      shift ;;
    --hotspot-interface|--hotspot-ssid|--hotspot-address)
      (($# >= 2)) || { usage >&2; exit 2; }
      TASK_HOTSPOT_OPTIONS+=("--${1#--hotspot-}" "$2")
      shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
if ((TASK_START == 0 && TASK_NETWORK_SET == 0)); then
  TASK_NETWORK_MODE=keep
fi
if [[ "$TASK_NETWORK_MODE" == keep && ${#TASK_HOTSPOT_OPTIONS[@]} -gt 0 ]]; then
  echo 'Hotspot options cannot be used with --keep-network or --no-start.' >&2
  exit 2
fi
if ((TASK_START == 0)) && [[ "$TASK_NETWORK_MODE" != keep ]]; then
  echo 'Explicit hotspot setup cannot be combined with --no-start.' >&2
  exit 2
fi

[[ $EUID -eq 0 ]] || { echo 'Run this installer with sudo.' >&2; exit 1; }
[[ $(uname -s) == Linux ]] || { echo 'This installer requires Linux and systemd.' >&2; exit 1; }
for TASK_COMMAND in systemctl runuser tar flock; do
  command -v "$TASK_COMMAND" >/dev/null || { echo "Missing command: $TASK_COMMAND" >&2; exit 1; }
done
[[ -d /run/systemd/system ]] || { echo 'Start systemd before installing the service.' >&2; exit 1; }
if [[ "$TASK_NETWORK_MODE" != keep ]]; then
  # Check before apt: installing another network manager can itself change an
  # existing networking stack. Raspberry Pi OS Trixie already uses this service.
  systemctl is-active --quiet NetworkManager.service || {
    echo 'Hotspot setup requires an already running NetworkManager. This installer does not replace a different network manager.' >&2
    exit 1
  }
fi
exec 9>/run/lock/lumigrid-matrix-install.lock
flock -n 9 || { echo 'Another LumiGrid Matrix installation is running.' >&2; exit 1; }

# The original two-process implementation uses the same GPIO and HTTP port.
# Refuse even an enabled-but-stopped old unit, which could return on reboot.
for TASK_OLD_SERVICE in lumigrid-display-render.service lumigrid-display-web.service; do
  if systemctl is-active --quiet "$TASK_OLD_SERVICE" || \
     systemctl is-enabled --quiet "$TASK_OLD_SERVICE"; then
    echo "Existing $TASK_OLD_SERVICE is active or enabled. Follow docs/MIGRATION.md first." >&2
    echo 'After importing/reviewing settings, stop the old installation explicitly:' >&2
    echo 'sudo systemctl disable --now lumigrid-display-render lumigrid-display-web' >&2
    echo 'Old settings, credentials, installation files and accounts will be preserved.' >&2
    exit 1
  fi
done

TASK_SOURCE_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
TASK_ROOT=/opt/lumigrid-matrix
TASK_CONFIG_DIR=/var/lib/lumigrid-matrix
TASK_CONFIG=$TASK_CONFIG_DIR/config.json
TASK_ENV_DIR=/etc/lumigrid-matrix
TASK_ENV=$TASK_ENV_DIR/environment
TASK_UNIT=/etc/systemd/system/lumigrid-matrix.service
TASK_DROPIN_DIR=/etc/systemd/system/lumigrid-matrix.service.d
TASK_DROPIN=$TASK_DROPIN_DIR/10-hardware.conf
TASK_APPLY_UNIT=/etc/systemd/system/lumigrid-matrix-apply.service
TASK_APPLY_PATH_UNIT=/etc/systemd/system/lumigrid-matrix-apply.path
TASK_APPLY_REQUEST=$TASK_CONFIG_DIR/panel-apply-request.json
TASK_CONTROL_DIR=/var/lib/lumigrid-matrix-control
TASK_UPSTREAM_SHA=a8dd6854580b7e2b18d0f697cec94415dd8824cd

apply_worker_running() {
  # Type=oneshot stays "activating" for the entire transaction, so is-active
  # alone would miss a running worker and allow an update to interrupt it.
  case "$(systemctl show --property=ActiveState --value lumigrid-matrix-apply.service 2>/dev/null || true)" in
    active|activating|deactivating|reloading) return 0 ;;
    *) return 1 ;;
  esac
}
if apply_worker_running; then
  echo 'A panel apply is in progress. Wait for its result before updating; it has not been interrupted.' >&2
  exit 1
fi

for TASK_PATH in "$TASK_ROOT" "$TASK_ROOT/releases" "$TASK_CONFIG_DIR" "$TASK_ENV_DIR" "$TASK_DROPIN_DIR" "$TASK_CONTROL_DIR"; do
  if [[ -L "$TASK_PATH" || ( -e "$TASK_PATH" && ! -d "$TASK_PATH" ) ]]; then
    echo "Managed directory is not a plain directory: $TASK_PATH" >&2
    exit 1
  fi
done
for TASK_PATH in "$TASK_CONFIG" "$TASK_ENV" "$TASK_CONTROL_DIR/capabilities.json" \
                 "$TASK_CONTROL_DIR/status.json" "$TASK_CONTROL_DIR/last-good-hardware.json"; do
  if [[ -L "$TASK_PATH" || ( -e "$TASK_PATH" && ! -f "$TASK_PATH" ) ]]; then
    echo "Managed file is not a regular file: $TASK_PATH" >&2
    exit 1
  fi
done

# Read only the backend before choosing native dependencies. Schema validation
# still happens with the staged application before any service is replaced.
TASK_MODE_CONFIG=
[[ ! -f "$TASK_CONFIG" ]] || TASK_MODE_CONFIG=$TASK_CONFIG
[[ -n "$TASK_MODE_CONFIG" || -z "$TASK_INITIAL_CONFIG" ]] || TASK_MODE_CONFIG=$TASK_INITIAL_CONFIG
if ((TASK_MODE_SET == 0)) && [[ -n "$TASK_MODE_CONFIG" ]]; then
  command -v python3 >/dev/null || { echo 'Python 3 is required to inspect existing settings before updating.' >&2; exit 1; }
  TASK_MODE=$(python3 - "$TASK_MODE_CONFIG" <<'PY'
import json
import os
import stat
import sys
fd = os.open(sys.argv[1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
with os.fdopen(fd, "rb") as stream:
    info = os.fstat(stream.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 262144:
        raise SystemExit("Invalid configuration file")
    raw = stream.read(262145)
if len(raw) > 262144:
    raise SystemExit("Configuration exceeds the size limit")
document = json.loads(raw)
backend = document.get("panels", {}).get("backend", "simulator")
if backend not in ("simulator", "hub75"):
    raise SystemExit("Invalid saved panel backend")
print(backend)
PY
)
fi
TASK_TARGET_PI=0
TASK_PI_MODEL=
[[ ! -r /proc/device-tree/model ]] || TASK_PI_MODEL=$(tr -d '\000' </proc/device-tree/model)
# /etc/os-release is the OS-provided shell-compatible metadata file.
. /etc/os-release
if [[ $(uname -m) == aarch64 && ${VERSION_CODENAME:-} == trixie && "$TASK_PI_MODEL" == 'Raspberry Pi 4 Model B'* ]]; then
  TASK_TARGET_PI=1
fi
TASK_NATIVE=0
if [[ "$TASK_NATIVE_CHOICE" == yes || "$TASK_MODE" == hub75 ]]; then
  ((TASK_TARGET_PI == 1)) || { echo 'Native HUB75 support requires Raspberry Pi 4 Model B, Trixie, and ARM64/aarch64.' >&2; exit 1; }
  [[ "$TASK_NATIVE_CHOICE" != no ]] || { echo 'A saved HUB75 backend cannot be installed with --without-hub75.' >&2; exit 1; }
  TASK_NATIVE=1
elif [[ "$TASK_NATIVE_CHOICE" == auto ]] && ((TASK_TARGET_PI == 1)); then
  TASK_NATIVE=1
fi
if [[ "$TASK_MODE" == hub75 && -z "$TASK_MODE_CONFIG" ]]; then
  echo 'Provide a checked HUB75 config with --config FILE; no wiring is assumed.' >&2
  exit 1
fi

for TASK_PATH in "$TASK_ROOT/app" "$TASK_ROOT/venv"; do
  if [[ -e "$TASK_PATH" && ! -L "$TASK_PATH" ]]; then
    echo "Refusing to replace unmanaged directory: $TASK_PATH" >&2
    exit 1
  fi
done

install -d -o root -g root -m 0755 "$TASK_ROOT" "$TASK_ROOT/releases"

TASK_RELEASE=$TASK_ROOT/releases/$(date -u +%Y%m%dT%H%M%SZ)-$$
install -d -m 0755 "$TASK_RELEASE/app"
install -d -m 0700 "$TASK_RELEASE/rollback"
TASK_PREVIOUS_APP=$(readlink "$TASK_ROOT/app" || true)
TASK_PREVIOUS_VENV=$(readlink "$TASK_ROOT/venv" || true)
TASK_WAS_ACTIVE=0
TASK_WAS_ENABLED=0
TASK_APPLY_WAS_ACTIVE=0
TASK_APPLY_WAS_ENABLED=0
systemctl is-active --quiet lumigrid-matrix.service && TASK_WAS_ACTIVE=1 || true
systemctl is-enabled --quiet lumigrid-matrix.service && TASK_WAS_ENABLED=1 || true
systemctl is-active --quiet lumigrid-matrix-apply.path && TASK_APPLY_WAS_ACTIVE=1 || true
systemctl is-enabled --quiet lumigrid-matrix-apply.path && TASK_APPLY_WAS_ENABLED=1 || true
[[ ! -f "$TASK_UNIT" ]] || cp -a -- "$TASK_UNIT" "$TASK_RELEASE/rollback/unit"
[[ ! -f "$TASK_DROPIN" ]] || cp -a -- "$TASK_DROPIN" "$TASK_RELEASE/rollback/dropin"
[[ ! -f "$TASK_APPLY_UNIT" ]] || cp -a -- "$TASK_APPLY_UNIT" "$TASK_RELEASE/rollback/apply-unit"
[[ ! -f "$TASK_APPLY_PATH_UNIT" ]] || cp -a -- "$TASK_APPLY_PATH_UNIT" "$TASK_RELEASE/rollback/apply-path-unit"
TASK_ACTIVATED=0
TASK_COMPLETED=0
TASK_APPLY_PAUSED=0
TASK_APPLY_UNITS_CHANGED=0
TASK_CONTROL_CHANGED=0

restore_link() {
  local link_path=$1 target=$2
  if [[ -n "$target" ]]; then
    ln -s -- "$target" "$link_path.rollback-$$"
    mv -Tf -- "$link_path.rollback-$$" "$link_path"
  elif [[ -L "$link_path" ]]; then
    rm -- "$link_path"
  fi
}

restore_file() {
  local backup_path=$1 destination=$2
  if [[ -f "$backup_path" ]]; then
    cp -a -- "$backup_path" "$destination.rollback-$$"
    mv -Tf -- "$destination.rollback-$$" "$destination"
  else
    rm -f -- "$destination"
  fi
}

finish() {
  local result=$?
  trap - EXIT
  set +e
  if ((TASK_COMPLETED == 0 && TASK_CONTROL_CHANGED == 1)) && {
    apply_worker_running || {
      ((TASK_ACTIVATED == 1)) && [[ -e "$TASK_APPLY_REQUEST" || -L "$TASK_APPLY_REQUEST" ]]
    }
  }; then
    # A failure at the final capabilities-publication boundary must not kill
    # a request the now-healthy controller has already accepted.
    rm -f -- "$TASK_CONTROL_DIR/capabilities.json"
    echo 'A panel apply was accepted. The current release was retained to avoid interrupting it; new apply requests are disabled.' >&2
    if systemctl start lumigrid-matrix-apply.path; then
      echo 'The watcher is running so the accepted job can finish.' >&2
    else
      echo 'Could not resume the watcher. Inspect journalctl -u lumigrid-matrix-apply before retrying.' >&2
    fi
    echo "Wait for the apply result, then rerun installation to enable new requests. Previous definitions remain in $TASK_RELEASE/rollback." >&2
    exit "$result"
  fi
  if ((TASK_COMPLETED == 0 && TASK_ACTIVATED == 1)); then
    echo 'Activation failed; restoring the previous release and service definition.' >&2
    systemctl stop lumigrid-matrix.service || true
    ((TASK_WAS_ENABLED == 1)) || systemctl disable lumigrid-matrix.service >/dev/null 2>&1 || true
    restore_link "$TASK_ROOT/app" "$TASK_PREVIOUS_APP"
    restore_link "$TASK_ROOT/venv" "$TASK_PREVIOUS_VENV"
    restore_file "$TASK_RELEASE/rollback/unit" "$TASK_UNIT"
    restore_file "$TASK_RELEASE/rollback/dropin" "$TASK_DROPIN"
  fi
  if ((TASK_COMPLETED == 0 && TASK_APPLY_PAUSED == 1)); then
    systemctl stop lumigrid-matrix-apply.path >/dev/null 2>&1 || true
    if ((TASK_APPLY_WAS_ENABLED == 0)); then
      systemctl disable lumigrid-matrix-apply.path >/dev/null 2>&1 || true
    fi
    if ((TASK_APPLY_UNITS_CHANGED == 1)); then
      restore_file "$TASK_RELEASE/rollback/apply-unit" "$TASK_APPLY_UNIT"
      restore_file "$TASK_RELEASE/rollback/apply-path-unit" "$TASK_APPLY_PATH_UNIT"
    fi
    if ((TASK_CONTROL_CHANGED == 1)); then
      for TASK_CONTROL_FILE in capabilities.json status.json last-good-hardware.json; do
        restore_file "$TASK_RELEASE/rollback/$TASK_CONTROL_FILE" "$TASK_CONTROL_DIR/$TASK_CONTROL_FILE"
      done
    fi
    systemctl daemon-reload || true
    if ((TASK_ACTIVATED == 1)); then
      ((TASK_WAS_ENABLED == 0)) || systemctl enable lumigrid-matrix.service >/dev/null 2>&1 || true
      ((TASK_WAS_ACTIVE == 0)) || systemctl start lumigrid-matrix.service || true
    fi
    ((TASK_APPLY_WAS_ENABLED == 0)) || systemctl enable lumigrid-matrix-apply.path >/dev/null 2>&1 || true
    ((TASK_APPLY_WAS_ACTIVE == 0)) || systemctl start lumigrid-matrix-apply.path || true
  fi
  if ((TASK_COMPLETED == 0)); then
    echo "Installation did not complete. Settings and token were preserved; inspect $TASK_RELEASE." >&2
  fi
  exit "$result"
}
trap finish EXIT

TASK_APPLY_PAUSED=1
systemctl stop lumigrid-matrix-apply.path 2>/dev/null || true
if systemctl is-active --quiet lumigrid-matrix-apply.path; then
  echo 'Could not pause the panel apply watcher; installation was stopped.' >&2
  exit 1
fi
# A request can race with the first state check. Stopping the watcher never
# stops its worker; recheck and leave any live transaction untouched.
if apply_worker_running || [[ -e "$TASK_APPLY_REQUEST" || -L "$TASK_APPLY_REQUEST" ]]; then
  echo 'A panel apply is active or queued. Let it finish before updating; the worker has not been stopped.' >&2
  exit 1
fi
for TASK_CONTROL_FILE in capabilities.json status.json last-good-hardware.json; do
  [[ ! -f "$TASK_CONTROL_DIR/$TASK_CONTROL_FILE" ]] || \
    cp -a -- "$TASK_CONTROL_DIR/$TASK_CONTROL_FILE" "$TASK_RELEASE/rollback/$TASK_CONTROL_FILE"
done
TASK_CONTROL_CHANGED=1
rm -f -- "$TASK_CONTROL_DIR/capabilities.json"

if command -v apt-get >/dev/null; then
  apt-get update
  TASK_PACKAGES=(python3 python3-venv fonts-dejavu-core ca-certificates curl polkitd)
  ((TASK_NATIVE == 0)) || TASK_PACKAGES+=(python3-dev git build-essential cmake ninja-build cython3)
  [[ "$TASK_NETWORK_MODE" == keep ]] || TASK_PACKAGES+=(network-manager dnsmasq-base iw)
  apt-get install -y "${TASK_PACKAGES[@]}"
else
  echo 'No apt-get found; using already installed Python, venv, pip, curl, and fonts.'
fi
if [[ "$TASK_NETWORK_MODE" != keep ]]; then
  for TASK_COMMAND in nmcli iw ip systemd-run; do
    command -v "$TASK_COMMAND" >/dev/null || { echo "Hotspot setup requires $TASK_COMMAND." >&2; exit 1; }
  done
fi
command -v curl >/dev/null || { echo 'Install curl and retry.' >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11 or newer is required")'

getent group lumigrid >/dev/null || groupadd --system lumigrid
getent passwd lumigrid >/dev/null || useradd --system --gid lumigrid --no-create-home --shell /usr/sbin/nologin lumigrid
[[ $(id -u lumigrid) -ne 0 && $(id -g lumigrid) -ne 0 ]] || { echo 'Service account must be non-root.' >&2; exit 1; }
getent group i2c >/dev/null || groupadd --system i2c
usermod -a -G i2c,lumigrid lumigrid
install -d -o lumigrid -g lumigrid -m 0750 "$TASK_CONFIG_DIR"
install -d -o root -g lumigrid -m 0750 "$TASK_ENV_DIR" "$TASK_CONTROL_DIR"
install -d -o root -g root -m 0755 "$TASK_DROPIN_DIR"

tar -C "$TASK_SOURCE_DIR" --exclude=.git --exclude=.venv --exclude=__pycache__ \
  --exclude=.pytest_cache --exclude=.ruff_cache --exclude='*.pyc' \
  --exclude='*.egg-info' --exclude=build --exclude=.state --exclude=.data \
  -cf - . | tar -C "$TASK_RELEASE/app" -xf -
chown -R root:root "$TASK_RELEASE/app"
chmod -R go-w "$TASK_RELEASE/app"
python3 -m venv "$TASK_RELEASE/venv"
"$TASK_RELEASE/venv/bin/python" -m pip install --upgrade pip
"$TASK_RELEASE/venv/bin/python" -m pip install "$TASK_RELEASE/app"
if ((TASK_NATIVE == 1)); then
  TASK_DRIVER_SOURCE=$TASK_RELEASE/native/rpi-rgb-led-matrix
  install -d -m 0755 "$TASK_DRIVER_SOURCE"
  git -C "$TASK_DRIVER_SOURCE" init --quiet
  git -C "$TASK_DRIVER_SOURCE" remote add origin https://github.com/hzeller/rpi-rgb-led-matrix.git
  git -C "$TASK_DRIVER_SOURCE" fetch --depth=1 origin "$TASK_UPSTREAM_SHA"
  git -C "$TASK_DRIVER_SOURCE" checkout --quiet --detach FETCH_HEAD
  [[ $(git -C "$TASK_DRIVER_SOURCE" rev-parse HEAD) == "$TASK_UPSTREAM_SHA" ]] || {
    echo 'Native source revision verification failed.' >&2
    exit 1
  }
  "$TASK_RELEASE/venv/bin/python" "$TASK_RELEASE/app/scripts/patch_rgbmatrix.py" "$TASK_DRIVER_SOURCE"
  # Limit build parallelism to avoid memory exhaustion on smaller Pi 4 models.
  CMAKE_BUILD_PARALLEL_LEVEL=2 "$TASK_RELEASE/venv/bin/python" -m pip install \
    "$TASK_DRIVER_SOURCE"
fi
"$TASK_RELEASE/venv/bin/python" -m pip check

if [[ ! -f "$TASK_CONFIG" ]]; then
  if [[ -n "$TASK_INITIAL_CONFIG" ]]; then
    install -o lumigrid -g lumigrid -m 0640 "$TASK_INITIAL_CONFIG" "$TASK_CONFIG"
  else
    (cd "$TASK_RELEASE/app" && runuser -u lumigrid -- \
      "$TASK_RELEASE/venv/bin/python" -m lumigrid_matrix --config "$TASK_CONFIG" --write-defaults)
  fi
elif [[ -n "$TASK_INITIAL_CONFIG" && "$TASK_INITIAL_CONFIG" != "$TASK_CONFIG" ]]; then
  echo "Existing $TASK_CONFIG was preserved; --config is only used for a first install."
fi
# Never follow a service-writable link while changing ownership as root.
# Create the lock for --config first installs as well as generated defaults.
"$TASK_RELEASE/venv/bin/python" - "$TASK_CONFIG" "$TASK_CONFIG_DIR/.config.json.lock" <<'PY'
import os
import pwd
import stat
import sys
account = pwd.getpwnam("lumigrid")
for index, path in enumerate(sys.argv[1:]):
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if index == 1:
        flags |= os.O_CREAT
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SystemExit("Managed configuration and lock must be regular files with one link")
        os.fchown(fd, account.pw_uid, account.pw_gid)
        os.fchmod(fd, 0o640 if index == 0 else 0o600)
    finally:
        os.close(fd)
PY
(cd "$TASK_RELEASE/app" && runuser -u lumigrid -- \
  "$TASK_RELEASE/venv/bin/python" -m lumigrid_matrix --config "$TASK_CONFIG" --check-config)
# Check deployment mode separately from schema validation. Never silently switch
# a saved hardware installation back to simulator, or enable unconfirmed GPIO.
(cd "$TASK_RELEASE/app" && "$TASK_RELEASE/venv/bin/python" - "$TASK_CONFIG" "$TASK_MODE" <<'PY'
from pathlib import Path
import sys
from lumigrid_matrix.__main__ import _read_existing_config
panel = _read_existing_config(Path(sys.argv[1])).panels
if panel.backend != sys.argv[2]:
    raise SystemExit("Saved panel backend does not match the selected installer mode; correct config or select --hub75/--simulate.")
if sys.argv[2] == "hub75" and panel.confirmed is not True:
    raise SystemExit("HUB75 needs panels.confirmed=true after checking physical panel and adapter settings.")
PY
)

if [[ ! -f "$TASK_ENV" ]]; then
  "$TASK_RELEASE/venv/bin/python" - "$TASK_ENV" <<'PY'
import os
import secrets
import sys
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
with os.fdopen(fd, "w", encoding="utf-8") as stream:
    stream.write("LUMIGRID_CONFIG=/var/lib/lumigrid-matrix/config.json\n")
    stream.write("LUMIGRID_HOST=0.0.0.0\nLUMIGRID_PORT=8080\n")
    stream.write("LUMIGRID_DROP_USER=lumigrid\n")
    stream.write("LUMIGRID_TOKEN=" + secrets.token_urlsafe(32) + "\n")
PY
fi
chown root:lumigrid "$TASK_ENV"
chmod 0640 "$TASK_ENV"
# Parse only the ordinary key=value data format accepted by this installer.
# The file is never sourced as shell code and no credential is printed.
TASK_HEALTH_URL=$("$TASK_RELEASE/venv/bin/python" - "$TASK_ENV" "$TASK_NETWORK_MODE" <<'PY'
import ipaddress
import shlex
import sys
values = {}
with open(sys.argv[1], encoding="utf-8") as stream:
    for raw in stream:
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        key, separator, value = text.partition("=")
        if not separator:
            raise SystemExit("Invalid environment file line")
        pieces = shlex.split(value, comments=False)
        values[key.strip()] = " ".join(pieces)
if len(values.get("LUMIGRID_TOKEN", "")) < 32:
    raise SystemExit("Set a LUMIGRID_TOKEN with at least 32 characters in /etc/lumigrid-matrix/environment.")
if values.get("LUMIGRID_DROP_USER") != "lumigrid":
    raise SystemExit("This service requires LUMIGRID_DROP_USER=lumigrid.")
if values.get("LUMIGRID_CONFIG") != "/var/lib/lumigrid-matrix/config.json":
    raise SystemExit("This service requires LUMIGRID_CONFIG=/var/lib/lumigrid-matrix/config.json.")
host = values.get("LUMIGRID_HOST", "0.0.0.0")
if sys.argv[2] != "keep" and host != "0.0.0.0":
    raise SystemExit("Hotspot access requires LUMIGRID_HOST=0.0.0.0 in /etc/lumigrid-matrix/environment. Update that value and rerun the installer; the current network has not been switched.")
host = {"0.0.0.0": "127.0.0.1", "::": "::1", "localhost": "127.0.0.1"}.get(host, host)
try:
    host = str(ipaddress.ip_address(host))
except ValueError:
    raise SystemExit("LUMIGRID_HOST must be an IP address or localhost for managed local health checks.") from None
port = int(values.get("LUMIGRID_PORT", "8080"))
if not 1 <= port <= 65535:
    raise SystemExit("Invalid LUMIGRID_PORT")
if ":" in host:
    host = "[" + host.strip("[]") + "]"
print(f"http://{host}:{port}/healthz")
PY
)

if apply_worker_running || [[ -e "$TASK_APPLY_REQUEST" || -L "$TASK_APPLY_REQUEST" ]]; then
  echo 'A panel apply appeared during staging. Installation stopped before replacing the running release.' >&2
  exit 1
fi
(cd "$TASK_RELEASE/app" && "$TASK_RELEASE/venv/bin/python" -m lumigrid_matrix.panel_apply install --disabled)
TASK_ACTIVATED=1
systemctl stop lumigrid-matrix.service 2>/dev/null || true
if systemctl is-active --quiet lumigrid-matrix.service; then
  echo 'Could not stop the existing display service; release links were not changed.' >&2
  exit 1
fi
ln -s -- "$TASK_RELEASE/app" "$TASK_ROOT/app.new-$$"
mv -Tf -- "$TASK_ROOT/app.new-$$" "$TASK_ROOT/app"
ln -s -- "$TASK_RELEASE/venv" "$TASK_ROOT/venv.new-$$"
mv -Tf -- "$TASK_ROOT/venv.new-$$" "$TASK_ROOT/venv"
if ((TASK_PREPARE_AUDIO == 1)); then
  ((TASK_NATIVE == 1)) || { echo 'Audio preparation requires native HUB75 support.' >&2; exit 1; }
  printf '%s\n' 'blacklist snd_bcm2835' 'install snd_bcm2835 /bin/false' > /etc/modprobe.d/lumigrid-hub75.conf
  if [[ -d /sys/module/snd_bcm2835 ]]; then
    modprobe -r snd_bcm2835 || { echo 'Stop any onboard audio users and retry the installer.' >&2; exit 1; }
  fi
  if command -v update-initramfs >/dev/null; then
    update-initramfs -u
  fi
fi
install -o root -g root -m 0644 "$TASK_RELEASE/app/systemd/lumigrid-matrix.service" "$TASK_UNIT"
rm -f -- "$TASK_DROPIN"
TASK_APPLY_UNITS_CHANGED=1
install -o root -g root -m 0644 "$TASK_RELEASE/app/systemd/lumigrid-matrix-apply.service" "$TASK_APPLY_UNIT"
install -o root -g root -m 0644 "$TASK_RELEASE/app/systemd/lumigrid-matrix-apply.path" "$TASK_APPLY_PATH_UNIT"
systemctl daemon-reload
if ((TASK_START == 1)); then
  systemctl enable lumigrid-matrix.service
  systemctl restart lumigrid-matrix.service
  TASK_HEALTHY=0
  for TASK_ATTEMPT in {1..15}; do
    if systemctl is-active --quiet lumigrid-matrix.service && \
       curl --noproxy '*' --fail --silent --connect-timeout 1 --max-time 2 "$TASK_HEALTH_URL" >/dev/null; then
      TASK_HEALTHY=1
      break
    fi
    sleep 1
  done
  ((TASK_HEALTHY == 1)) || { echo 'Service readiness failed. Inspect journalctl -u lumigrid-matrix.' >&2; exit 1; }
  systemctl reset-failed lumigrid-matrix-apply.service lumigrid-matrix-apply.path >/dev/null 2>&1 || true
  systemctl enable --now lumigrid-matrix-apply.path
  # This also checks authenticated panel state and seeds the last-good hardware
  # checkpoint before publishing apply_available=true.
  (cd "$TASK_ROOT/app" && "$TASK_ROOT/venv/bin/python" -m lumigrid_matrix.panel_apply install)
else
  systemctl disable lumigrid-matrix-apply.path
fi
TASK_COMPLETED=1
echo "Installed LumiGrid Matrix ($TASK_MODE): $TASK_RELEASE"
echo 'Use Dashboard access in the web UI to change the web password or access token.'
echo 'Configuration: /var/lib/lumigrid-matrix/config.json'
echo 'Logs: sudo journalctl -u lumigrid-matrix -f'
if ((TASK_START == 0)); then
  echo 'Service is stopped. Start when ready: sudo systemctl enable --now lumigrid-matrix'
  echo 'Managed panel apply is disabled. Rerun this installer without --no-start to enable it after health checks.'
  if ((TASK_WAS_ENABLED == 1)); then
    echo 'Its existing boot-enabled state was preserved; it will start on the next reboot.'
  fi
else
  echo "Service is ready; local check: $TASK_HEALTH_URL"
  echo 'Managed panel apply is available from the authenticated setup page.'
fi
if ((TASK_NATIVE == 1)); then
  echo 'Pinned native HUB75 support is installed; simulator/hardware mode can be changed through managed setup.'
else
  echo 'Native HUB75 support was skipped; this release supports simulator output.'
fi
if [[ "$TASK_MODE" == hub75 ]]; then
  echo 'Panel refresh, scan pattern, colors and sensor readings still require physical validation.'
fi

if ((TASK_START == 1)); then
  install -o root -g root -m 0644 "$TASK_ROOT/app/systemd/lumigrid-wifi-join.service" \
    /etc/systemd/system/lumigrid-wifi-join.service
  install -o root -g root -m 0644 "$TASK_ROOT/app/systemd/lumigrid-wifi-join.path" \
    /etc/systemd/system/lumigrid-wifi-join.path
  systemctl daemon-reload
  systemctl enable --now lumigrid-wifi-join.path
fi

install -D -o root -g root -m 0644 "$TASK_ROOT/app/polkit/49-lumigrid-clock.rules" \
  /etc/polkit-1/rules.d/49-lumigrid-clock.rules

# Provision network access only after the app's downloads, build, activation and
# health gate have succeeded. A network setup error must not roll back a healthy
# display. No profile activation is performed inside the SSH process itself.
if [[ "$TASK_NETWORK_MODE" != keep ]]; then
  echo 'Preparing the LumiGrid Wi-Fi hotspot. The current connection is still active.'
  if ! "$TASK_ROOT/venv/bin/python" -m lumigrid_matrix.hotspot prepare "${TASK_HOTSPOT_OPTIONS[@]}"; then
    echo 'The display application is installed, but hotspot preparation failed; the current network was not intentionally switched.' >&2
    echo 'Correct the reported network issue and rerun the installer with --hotspot-on-reboot.' >&2
    exit 1
  fi
  install -o root -g root -m 0644 "$TASK_ROOT/app/systemd/lumigrid-hotspot.service" \
    /etc/systemd/system/lumigrid-hotspot.service
  systemctl daemon-reload
  systemctl enable lumigrid-hotspot.service
  # Cancel our own prior delayed activation, never another application's timer.
  systemctl stop lumigrid-hotspot-start.timer lumigrid-hotspot-start.service 2>/dev/null || true
  systemctl reset-failed lumigrid-hotspot-start.timer lumigrid-hotspot-start.service 2>/dev/null || true
  echo 'Hotspot credentials: sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot credentials'
  echo 'New hotspots and the initial web password use lumigrid1234! by default.'
  if [[ "$TASK_NETWORK_MODE" == now ]]; then
    systemd-run --quiet --collect --unit=lumigrid-hotspot-start --on-active=60s \
      "$TASK_ROOT/venv/bin/python" -m lumigrid_matrix.hotspot activate
    echo 'Hotspot activation is scheduled in 60 seconds. Save the credentials now.'
    echo 'A Wi-Fi SSH connection on this radio will disconnect. Join the LumiGrid Wi-Fi network to reconnect.'
  else
    echo 'Hotspot enabled for the next boot. The current Wi-Fi connection is retained until reboot.'
    echo 'Read the credentials now, then reboot when ready: sudo reboot'
  fi
else
  # Keep the launch definition current when updating an already configured AP,
  # without enabling, disabling, stopping or starting the user's network.
  if [[ -f /etc/systemd/system/lumigrid-hotspot.service ]]; then
    install -o root -g root -m 0644 "$TASK_ROOT/app/systemd/lumigrid-hotspot.service" \
      /etc/systemd/system/lumigrid-hotspot.service
    systemctl daemon-reload
  fi
  echo 'Existing network configuration retained.'
fi
