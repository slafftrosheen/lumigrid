#!/usr/bin/env bash
# Remove the managed service; preserve all settings, credentials and releases.
set -euo pipefail
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  echo 'Usage: sudo bash uninstall.sh'
  echo 'Stops and removes the managed systemd service. Configuration, token, releases and service account remain for recovery.'
  exit 0
fi
[[ $# -eq 0 ]] || { echo 'Usage: sudo bash uninstall.sh' >&2; exit 2; }
[[ $EUID -eq 0 ]] || { echo 'Run this uninstaller with sudo.' >&2; exit 1; }
exec 9>/run/lock/lumigrid-matrix-install.lock
flock -n 9 || { echo 'Another LumiGrid Matrix installation is running.' >&2; exit 1; }
systemctl disable --now lumigrid-matrix.service 2>/dev/null || true
rm -f -- /etc/systemd/system/lumigrid-matrix.service
rm -f -- /etc/systemd/system/lumigrid-matrix.service.d/10-hardware.conf
rmdir /etc/systemd/system/lumigrid-matrix.service.d 2>/dev/null || true
systemctl daemon-reload
systemctl reset-failed lumigrid-matrix.service 2>/dev/null || true
echo 'Removed the LumiGrid Matrix service.'
echo 'Preserved /var/lib/lumigrid-matrix, /etc/lumigrid-matrix, /opt/lumigrid-matrix and the lumigrid account.'
