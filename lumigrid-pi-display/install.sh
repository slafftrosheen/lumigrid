#!/bin/bash
set -euo pipefail

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
target=/opt/lumigrid-display
config=/etc/lumigrid-display
driver_ref=a8dd6854580b7e2b18d0f697cec94415dd8824cd

if (( EUID == 0 )); then
    echo "Run as a normal user with sudo access."
    exit 1
fi
if [[ $(dpkg --print-architecture) != arm64 || ! -r /proc/device-tree/model ]] ||
   ! tr -d '\0' < /proc/device-tree/model | grep -q '^Raspberry Pi 4 Model B'; then
    echo "This installer targets a Raspberry Pi 4B running arm64 Raspberry Pi OS."
    exit 1
fi
if ! grep -qx 'VERSION_CODENAME=trixie' /etc/os-release; then
    echo "This installer targets Raspberry Pi OS Trixie."
    exit 1
fi

sudo apt-get update
sudo apt-get install -y build-essential cmake ninja-build git python3-dev python3-venv \
    python3-scikit-build-core cython3 python3-pil python3-smbus2 i2c-tools fonts-dejavu-core

build_dir=$(mktemp -d)
trap 'rm -rf -- "$build_dir"' EXIT
git init -q "$build_dir/driver"
git -C "$build_dir/driver" fetch --depth=1 https://github.com/hzeller/rpi-rgb-led-matrix.git "$driver_ref"
git -C "$build_dir/driver" checkout -q FETCH_HEAD
/usr/bin/python3 -m venv --system-site-packages "$build_dir/venv"
CC=/usr/bin/gcc CXX=/usr/bin/g++ CMAKE_BUILD_PARALLEL_LEVEL=2 "$build_dir/venv/bin/pip" wheel --no-build-isolation --no-deps \
    --wheel-dir "$build_dir" "$build_dir/driver"

for group in lumigrid-display i2c; do
    getent group "$group" >/dev/null || sudo groupadd --system "$group"
done
for account in lumigrid-render lumigrid-web; do
    id "$account" >/dev/null 2>&1 ||
        sudo useradd --system --gid lumigrid-display --home-dir /nonexistent --no-create-home \
            --shell /usr/sbin/nologin "$account"
done

for service in lumigrid-display-render.service lumigrid-display-web.service; do
    if systemctl is-active --quiet "$service"; then
        sudo systemctl stop "$service"
    fi
done
sudo install -d -m 0755 "$target" "$target/web_assets"
sudo install -d -m 0700 "$config"
sudo install -m 0644 "$source_dir"/{common,display,sensor,web}.py "$target/"
sudo install -m 0644 "$source_dir"/web_assets/{index.html,app.js,style.css} "$target/web_assets/"
sudo /usr/bin/python3 -m venv --system-site-packages "$target/venv"
sudo "$target/venv/bin/pip" install --no-deps --force-reinstall "$build_dir"/rgbmatrix-*.whl
sudo "$target/venv/bin/python" -c 'from rgbmatrix import RGBMatrix, RGBMatrixOptions; import smbus2, PIL'

if ! sudo test -e "$config/hardware.env"; then
    printf 'DISPLAY_ARGS="--chain 1 --parallel 1 --show-refresh"\n' |
        sudo install -m 0600 /dev/stdin "$config/hardware.env"
fi
if ! sudo test -e "$config/web.env"; then
    password=$(/usr/bin/python3 -c 'import secrets; print(secrets.token_hex(16))')
    printf 'LUMIGRID_WEB_HOST=0.0.0.0\nLUMIGRID_WEB_PORT=8080\nLUMIGRID_WEB_PASSWORD=%s\n' "$password" |
        sudo install -m 0600 /dev/stdin "$config/web.env"
fi

sudo install -m 0644 "$source_dir"/systemd/*.service /etc/systemd/system/
sudo install -m 0644 "$source_dir/systemd/lumigrid-display.conf" /etc/tmpfiles.d/
sudo systemd-tmpfiles --create /etc/tmpfiles.d/lumigrid-display.conf
sudo systemctl daemon-reload

echo "Installed. Follow the README bench steps to configure the Pi and start the services."
