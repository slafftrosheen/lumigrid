#!/usr/bin/env bash
# Deploy a staged release; never edit panel wiring or boot/kernel settings.
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: sudo bash install.sh [--simulate | --hub75] [--config FILE] [--no-start]
                           [--hotspot | --hotspot-on-reboot | --keep-network]
                           [--hotspot-interface wlan0] [--hotspot-ssid NAME]
                           [--hotspot-address 192.168.50.1/24]

Default: simulator output. --hub75 requires Raspberry Pi 4, Trixie ARM64,
and an existing config with backend=hub75 and confirmed=true.
--config supplies the initial configuration only; existing settings are kept.
--no-start leaves the service stopped; an existing boot-enabled state is kept.
  A new installation is not enabled. An already-enabled service returns on reboot.
--hotspot creates a persistent protected Wi-Fi access point, starting 60 seconds
  after installation succeeds. It replaces a Wi-Fi client on the same radio.
--hotspot-on-reboot prepares/enables it for the next boot without changing the
  current connection. Recommended when installing over Wi-Fi SSH.
--keep-network (default) leaves the existing networking choice unchanged.
Hotspot credentials survive updates. Read them locally with the hotspot CLI.
EOF
}

TASK_MODE=simulator
TASK_INITIAL_CONFIG=
TASK_START=1
TASK_MODE_SET=0
TASK_NETWORK_MODE=keep
TASK_NETWORK_SET=0
TASK_HOTSPOT_OPTIONS=()
while (($#)); do
  case "$1" in
    --simulate|--hub75)
      ((TASK_MODE_SET == 0)) || { echo 'Choose one output mode.' >&2; exit 2; }
      TASK_MODE_SET=1
      [[ "$1" == --hub75 ]] && TASK_MODE=hub75 || TASK_MODE=simulator
      shift ;;
    --config)
      (($# >= 2)) || { usage >&2; exit 2; }
      TASK_INITIAL_CONFIG=$(realpath -- "$2")
      [[ -f "$TASK_INITIAL_CONFIG" ]] || { echo 'Configuration file not found.' >&2; exit 2; }
      shift 2 ;;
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
if [[ "$TASK_NETWORK_MODE" == keep && ${#TASK_HOTSPOT_OPTIONS[@]} -gt 0 ]]; then
  echo 'Hotspot options require --hotspot or --hotspot-on-reboot.' >&2
  exit 2
fi
if ((TASK_START == 0)) && [[ "$TASK_NETWORK_MODE" != keep ]]; then
  echo 'Use --keep-network with --no-start. Enable the hotspot after checking the application.' >&2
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
TASK_UPSTREAM_SHA=a8dd6854580b7e2b18d0f697cec94415dd8824cd

if [[ "$TASK_MODE" == hub75 ]]; then
  [[ $(uname -m) == aarch64 ]] || { echo 'HUB75 installation requires ARM64/aarch64, not x86-64.' >&2; exit 1; }
  # /etc/os-release is the OS-provided shell-compatible metadata file.
  . /etc/os-release
  [[ ${VERSION_CODENAME:-} == trixie ]] || { echo 'This hardware installer targets Raspberry Pi OS Trixie.' >&2; exit 1; }
  TASK_PI_MODEL=$(tr -d '\000' </proc/device-tree/model 2>/dev/null || true)
  [[ "$TASK_PI_MODEL" == 'Raspberry Pi 4 Model B'* ]] || { echo 'The hardware target is Raspberry Pi 4 Model B.' >&2; exit 1; }
  [[ -f "$TASK_CONFIG" || -n "$TASK_INITIAL_CONFIG" ]] || {
    echo 'Provide a checked HUB75 config with --config FILE; no wiring is assumed.' >&2
    exit 1
  }
fi

for TASK_PATH in "$TASK_ROOT/app" "$TASK_ROOT/venv"; do
  if [[ -e "$TASK_PATH" && ! -L "$TASK_PATH" ]]; then
    echo "Refusing to replace unmanaged directory: $TASK_PATH" >&2
    exit 1
  fi
done

if command -v apt-get >/dev/null; then
  apt-get update
  TASK_PACKAGES=(python3 python3-dev python3-venv git fonts-dejavu-core ca-certificates curl)
  [[ "$TASK_MODE" == hub75 ]] && TASK_PACKAGES+=(build-essential cmake ninja-build cython3)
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
install -d -o root -g root -m 0755 "$TASK_ROOT" "$TASK_ROOT/releases"
install -d -o lumigrid -g lumigrid -m 0750 "$TASK_CONFIG_DIR"
install -d -o root -g lumigrid -m 0750 "$TASK_ENV_DIR"
install -d -o root -g root -m 0755 "$TASK_DROPIN_DIR"

TASK_RELEASE=$TASK_ROOT/releases/$(date -u +%Y%m%dT%H%M%SZ)-$$
install -d -m 0755 "$TASK_RELEASE/app" "$TASK_RELEASE/rollback"
TASK_PREVIOUS_APP=$(readlink "$TASK_ROOT/app" || true)
TASK_PREVIOUS_VENV=$(readlink "$TASK_ROOT/venv" || true)
TASK_WAS_ACTIVE=0
TASK_WAS_ENABLED=0
systemctl is-active --quiet lumigrid-matrix.service && TASK_WAS_ACTIVE=1 || true
systemctl is-enabled --quiet lumigrid-matrix.service && TASK_WAS_ENABLED=1 || true
[[ ! -f "$TASK_UNIT" ]] || cp -a -- "$TASK_UNIT" "$TASK_RELEASE/rollback/unit"
[[ ! -f "$TASK_DROPIN" ]] || cp -a -- "$TASK_DROPIN" "$TASK_RELEASE/rollback/dropin"
TASK_ACTIVATED=0
TASK_COMPLETED=0

restore_link() {
  local link_path=$1 target=$2
  if [[ -n "$target" ]]; then
    ln -s -- "$target" "$link_path.rollback-$$"
    mv -Tf -- "$link_path.rollback-$$" "$link_path"
  elif [[ -L "$link_path" ]]; then
    rm -- "$link_path"
  fi
}

finish() {
  local result=$?
  trap - EXIT
  set +e
  if ((TASK_COMPLETED == 0 && TASK_ACTIVATED == 1)); then
    echo 'Activation failed; restoring the previous release and service definition.' >&2
    systemctl stop lumigrid-matrix.service || true
    ((TASK_WAS_ENABLED == 1)) || systemctl disable lumigrid-matrix.service >/dev/null 2>&1 || true
    restore_link "$TASK_ROOT/app" "$TASK_PREVIOUS_APP"
    restore_link "$TASK_ROOT/venv" "$TASK_PREVIOUS_VENV"
    if [[ -f "$TASK_RELEASE/rollback/unit" ]]; then
      cp -a -- "$TASK_RELEASE/rollback/unit" "$TASK_UNIT"
    else
      rm -f -- "$TASK_UNIT"
    fi
    if [[ -f "$TASK_RELEASE/rollback/dropin" ]]; then
      cp -a -- "$TASK_RELEASE/rollback/dropin" "$TASK_DROPIN"
    else
      rm -f -- "$TASK_DROPIN"
    fi
    systemctl daemon-reload || true
    ((TASK_WAS_ENABLED == 0)) || systemctl enable lumigrid-matrix.service >/dev/null 2>&1 || true
    ((TASK_WAS_ACTIVE == 0)) || systemctl start lumigrid-matrix.service || true
  fi
  if ((TASK_COMPLETED == 0)); then
    echo "Installation did not complete. Settings and token were preserved; inspect $TASK_RELEASE." >&2
  fi
  exit "$result"
}
trap finish EXIT

tar -C "$TASK_SOURCE_DIR" --exclude=.git --exclude=.venv --exclude=__pycache__ \
  --exclude=.pytest_cache --exclude=.ruff_cache --exclude='*.pyc' \
  --exclude='*.egg-info' --exclude=build --exclude=.state --exclude=.data \
  -cf - . | tar -C "$TASK_RELEASE/app" -xf -
chown -R root:root "$TASK_RELEASE/app"
chmod -R go-w "$TASK_RELEASE/app"
python3 -m venv "$TASK_RELEASE/venv"
"$TASK_RELEASE/venv/bin/python" -m pip install --upgrade pip
"$TASK_RELEASE/venv/bin/python" -m pip install "$TASK_RELEASE/app"
if [[ "$TASK_MODE" == hub75 ]]; then
  # Limit build parallelism to avoid memory exhaustion on smaller Pi 4 models.
  CMAKE_BUILD_PARALLEL_LEVEL=2 "$TASK_RELEASE/venv/bin/python" -m pip install \
    "rgbmatrix @ git+https://github.com/hzeller/rpi-rgb-led-matrix.git@$TASK_UPSTREAM_SHA"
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
chown lumigrid:lumigrid "$TASK_CONFIG"
chmod 0640 "$TASK_CONFIG"
if [[ -e "$TASK_CONFIG_DIR/.config.json.lock" ]]; then
  chown lumigrid:lumigrid "$TASK_CONFIG_DIR/.config.json.lock"
  chmod 0600 "$TASK_CONFIG_DIR/.config.json.lock"
fi
(cd "$TASK_RELEASE/app" && runuser -u lumigrid -- \
  "$TASK_RELEASE/venv/bin/python" -m lumigrid_matrix --config "$TASK_CONFIG" --check-config)
# Check deployment mode separately from schema validation. Never silently switch
# a saved hardware installation back to simulator, or enable unconfirmed GPIO.
"$TASK_RELEASE/venv/bin/python" - "$TASK_CONFIG" "$TASK_MODE" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as stream:
    document = json.load(stream)
panel = document.get("panels", {})
if panel.get("backend") != sys.argv[2]:
    raise SystemExit("Saved panel backend does not match the selected installer mode; correct config or select --hub75/--simulate.")
if sys.argv[2] == "hub75" and panel.get("confirmed") is not True:
    raise SystemExit("HUB75 needs panels.confirmed=true after checking physical panel and adapter settings.")
PY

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
host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
port = int(values.get("LUMIGRID_PORT", "8080"))
if not 1 <= port <= 65535:
    raise SystemExit("Invalid LUMIGRID_PORT")
if ":" in host:
    host = "[" + host.strip("[]") + "]"
print(f"http://{host}:{port}/healthz")
PY
)

TASK_ACTIVATED=1
systemctl stop lumigrid-matrix.service 2>/dev/null || true
ln -s -- "$TASK_RELEASE/app" "$TASK_ROOT/app.new-$$"
mv -Tf -- "$TASK_ROOT/app.new-$$" "$TASK_ROOT/app"
ln -s -- "$TASK_RELEASE/venv" "$TASK_ROOT/venv.new-$$"
mv -Tf -- "$TASK_ROOT/venv.new-$$" "$TASK_ROOT/venv"
install -o root -g root -m 0644 "$TASK_RELEASE/app/systemd/lumigrid-matrix.service" "$TASK_UNIT"
if [[ "$TASK_MODE" == hub75 ]]; then
  cat >"$TASK_DROPIN" <<'EOF'
[Service]
User=root
Group=lumigrid
Environment=LUMIGRID_REQUIRE_HUB75=1
EOF
  chmod 0644 "$TASK_DROPIN"
else
  rm -f -- "$TASK_DROPIN"
fi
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
fi
TASK_COMPLETED=1
echo "Installed LumiGrid Matrix ($TASK_MODE): $TASK_RELEASE"
echo 'Read the control token locally with: sudo cat /etc/lumigrid-matrix/environment'
echo 'Configuration: /var/lib/lumigrid-matrix/config.json'
echo 'Logs: sudo journalctl -u lumigrid-matrix -f'
if ((TASK_START == 0)); then
  echo 'Service is stopped. Start when ready: sudo systemctl enable --now lumigrid-matrix'
  if ((TASK_WAS_ENABLED == 1)); then
    echo 'Its existing boot-enabled state was preserved; it will start on the next reboot.'
  fi
else
  echo "Service is ready; local check: $TASK_HEALTH_URL"
fi
if [[ "$TASK_MODE" == hub75 ]]; then
  echo 'Panel refresh, scan pattern, colors and sensor readings still require physical validation.'
fi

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
  echo 'The Wi-Fi password and dashboard access key are separate credentials.'
  if [[ "$TASK_NETWORK_MODE" == now ]]; then
    systemd-run --quiet --collect --unit=lumigrid-hotspot-start --on-active=60s \
      /usr/bin/systemctl restart lumigrid-hotspot.service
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
  echo 'Existing network configuration retained. Add --hotspot to enable direct Wi-Fi access.'
fi
