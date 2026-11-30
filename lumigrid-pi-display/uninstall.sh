#!/usr/bin/env bash
# Remove the managed service; preserve all settings, credentials and releases.
set -euo pipefail
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  echo 'Usage: sudo bash uninstall.sh'
  echo 'Stops and removes the managed display and panel-apply units. Configuration, token, checkpoints, releases and service account remain for recovery.'
  echo 'Wi-Fi is preserved so this command does not disconnect remote recovery access.'
  echo 'To disable the hotspot separately: sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot disable'
  exit 0
fi
[[ $# -eq 0 ]] || { echo 'Usage: sudo bash uninstall.sh' >&2; exit 2; }
[[ $EUID -eq 0 ]] || { echo 'Run this uninstaller with sudo.' >&2; exit 1; }
exec 9>/run/lock/lumigrid-matrix-install.lock
flock -n 9 || { echo 'Another LumiGrid Matrix installation is running.' >&2; exit 1; }
if [[ -L /var/lib/lumigrid-matrix-control || -L /var/lib/lumigrid-matrix ]]; then
  echo 'Managed state directory is a symlink; it was not modified.' >&2
  exit 1
fi
apply_worker_running() {
  case "$(systemctl show --property=ActiveState --value lumigrid-matrix-apply.service 2>/dev/null || true)" in
    active|activating|deactivating|reloading) return 0 ;;
    *) return 1 ;;
  esac
}
if apply_worker_running; then
  echo 'A panel apply is running. Wait for its result before uninstalling; it has not been interrupted.' >&2
  exit 1
fi
TASK_APPLY_WAS_ACTIVE=0
systemctl is-active --quiet lumigrid-matrix-apply.path && TASK_APPLY_WAS_ACTIVE=1 || true
systemctl stop lumigrid-matrix-apply.path 2>/dev/null || true
if apply_worker_running || systemctl is-active --quiet lumigrid-matrix-apply.path; then
  ((TASK_APPLY_WAS_ACTIVE == 0)) || systemctl start lumigrid-matrix-apply.path
  echo 'Panel apply could not be paused safely. The display service was retained.' >&2
  exit 1
fi
systemctl disable --now lumigrid-wifi-join.path 2>/dev/null || true
case "$(systemctl show --property=ActiveState --value lumigrid-wifi-join.service 2>/dev/null || true)" in
active|activating|deactivating|reloading)
  systemctl enable --now lumigrid-wifi-join.path
  ((TASK_APPLY_WAS_ACTIVE == 0)) || systemctl start lumigrid-matrix-apply.path
  echo 'A Wi-Fi switch is running. Wait for it to finish before uninstalling.' >&2
  exit 1 ;;
esac
rm -f -- /etc/systemd/system/lumigrid-wifi-join.path /etc/systemd/system/lumigrid-wifi-join.service
rm -f -- /var/lib/lumigrid-matrix/wifi-join-request.json
systemctl disable lumigrid-matrix-apply.path lumigrid-matrix-apply.service 2>/dev/null || true
rm -f -- /etc/systemd/system/lumigrid-matrix-apply.path /etc/systemd/system/lumigrid-matrix-apply.service
# An unstarted request is cancelled by uninstalling. Recovery checkpoints and
# transaction results remain available; no running worker is stopped.
rm -f -- /var/lib/lumigrid-matrix-control/capabilities.json
rm -f -- /var/lib/lumigrid-matrix/panel-apply-request.json
systemctl disable --now lumigrid-matrix.service 2>/dev/null || true
rm -f -- /etc/systemd/system/lumigrid-matrix.service
rm -f -- /etc/polkit-1/rules.d/49-lumigrid-clock.rules
rm -f -- /etc/systemd/system/lumigrid-matrix.service.d/10-hardware.conf
rmdir /etc/systemd/system/lumigrid-matrix.service.d 2>/dev/null || true
systemctl daemon-reload
systemctl reset-failed lumigrid-matrix.service lumigrid-matrix-apply.service lumigrid-matrix-apply.path 2>/dev/null || true
echo 'Removed the LumiGrid Matrix display and panel-apply services.'
echo 'Preserved configuration, credentials, hardware checkpoints, installed releases and the lumigrid account.'
if [[ -f /etc/lumigrid-matrix/hotspot.json ]]; then
  echo 'The hotspot remains available for remote recovery; the display UI is stopped.'
  echo 'Disable Wi-Fi separately when ready: sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot disable'
fi
