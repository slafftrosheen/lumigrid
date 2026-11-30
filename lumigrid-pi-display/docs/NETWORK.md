# Direct Wi-Fi access to LumiGrid

The controller can broadcast a password-protected Wi-Fi network so a phone or
laptop can open the control UI without a router. The default network is
`LumiGrid-<device suffix>` and the default UI address is
**http://192.168.50.1:8080**. Joining Wi-Fi and signing in to the dashboard have separate credentials.

The implementation targets Raspberry Pi OS Trixie with NetworkManager. Its
provisioning logic has automated tests using injected command responses. The
commissioning checks below cover connection and reboot on the target device.

## Internet access and Tailscale SSH

Ethernet can provide internet access for time sync and Tailscale while the
onboard radio serves the hotspot. To use that radio as an internet-connected
Wi-Fi client instead, make the switch from Ethernet or a local console. From
the display repository, use `--keep-network` on future installs to preserve
client mode.

From the Pi, activate a saved Wi-Fi profile or join a new network. The second
command prompts for the Wi-Fi password without placing it in the command line.

```bash
sudo nmcli --ask connection up id 'SAVED_PROFILE' ifname wlan0
# Or join a new network
sudo nmcli --ask device wifi connect 'SSID' ifname wlan0
```

Once the client connection has internet access, disable the LumiGrid hotspot
and its boot service. NetworkManager can then reconnect the client profile at
boot.

While offline, open **Settings → Pi clock** in the dashboard and enter a
date and time in your browser's time zone. **Set Pi time** pauses automatic
sync. Use **Resume automatic sync** once the Pi can reach a time server.

```bash
sudo nmcli connection modify id 'SAVED_PROFILE' connection.autoconnect yes
sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot disable
sudo timedatectl set-ntp true
timedatectl status
```

Install [Tailscale for Linux](https://tailscale.com/docs/install/linux), then
authenticate the Pi to your tailnet and enable Tailscale SSH. On an already
connected Pi, run only the second command.

```bash
sudo tailscale up
sudo tailscale set --ssh
tailscale ip -4
```

From another device on that tailnet, run `ssh pi@TAILSCALE_IP`, replacing
`pi` with the Pi's login user if needed. The tailnet policy must permit both
network access on port 22 and SSH to that user.
[Tailscale SSH setup and policy](https://tailscale.com/docs/features/tailscale-ssh)

To switch back to a previously configured hotspot, run
`sudo systemctl enable --now lumigrid-hotspot.service` from Ethernet or the
local console.

## Install without losing the setup connection

Set the Pi's Wi-Fi country to its **actual physical location** using
`sudo raspi-config` → Localisation → WLAN country. The noninteractive equivalent
is `sudo raspi-config nonint do_wifi_country XX`, replacing `XX` with the correct
two-letter country code. The helper checks the current regulatory domain and
refuses an unset world domain. It never guesses a country. The Trixie
[raspi-config implementation](https://github.com/RPi-Distro/raspi-config/blob/trixie/raspi-config)
updates the persistent boot setting and the live radio domain.

From the repository's `lumigrid-pi-display` directory, the recommended command
when connected through Wi-Fi SSH is:

```bash
sudo bash install.sh --simulate
```

Reboot when ready:

```bash
sudo reboot
```

Join the `LumiGrid-<device suffix>` network and open http://192.168.50.1:8080. For a new hotspot,
the Wi-Fi password is `lumigrid1234!`. The initial dashboard web password is
also `lumigrid1234!`. You can sign in with the access token instead. Use
**Dashboard access** in the dashboard header to change the web password or
access token.

For an installation that should start broadcasting immediately after setup:

```bash
sudo bash install.sh --simulate --hotspot
```

`--hotspot` schedules activation **60 seconds after successful installation**.
Package downloads, application validation and the application health check run
before that schedule is created.
Activation will disconnect a Wi-Fi client connection on the selected radio,
including an SSH session using that connection. An Ethernet connection is the
most convenient way to commission and recover the device.

By default, the installer loads the profile with autoconnect disabled and enables a
separate boot service. The profile starts on the next boot.
`--hotspot-on-reboot` explicitly selects this default. Use `--keep-network`
to preserve the existing networking choice. These options also work with `--hub75` after the panel profile has been
confirmed; output mode and networking are independent choices.

Hotspot setup requires NetworkManager to be active before package installation;
it will not replace another network stack. It also requires
`LUMIGRID_HOST=0.0.0.0` in `/etc/lumigrid-matrix/environment`, so the UI listens
on the new IPv4 interface. This is the installer's default. An existing
loopback-only or former-LAN-address binding is rejected with a correction
instruction before hotspot preparation.

The installer accepts these optional overrides:

```bash
sudo bash install.sh --simulate \
  --hotspot-interface wlan0 \
  --hotspot-ssid 'LumiGrid Workshop' \
  --hotspot-address 192.168.60.1/24
```

The address must be a usable host address in a private `/24` network. The helper
checks existing interface addresses and directly connected routes for subnet
overlap. If it rejects `192.168.50.0/24`, select an unused private subnet.
Overrides preserve the existing password and profile UUID. Changing the
interface, SSID or address of an active LumiGrid AP requires disabling it first.

## Radio and Internet behaviour

The selected interface is dedicated to the AP while it is active. This software
does not attempt simultaneous client and AP operation on one radio. Use
Ethernet or a second USB Wi-Fi adapter for an upstream Internet connection;
Raspberry Pi's [official hotspot tutorial](https://www.raspberrypi.com/tutorials/host-a-hotel-wifi-hotspot/)
uses separate Wi-Fi devices for those roles.

The local UI works without Internet. A phone may report that the network has no
Internet; choose to remain connected and open the explicit address. This is an
ordinary secured Wi-Fi network, without a captive portal or an automatic browser
launch. If Internet is absent, the clock relies on the Pi's current system time;
check its accuracy after a cold start.

The generated profile uses:

| Setting | Value |
| --- | --- |
| Default interface | `wlan0` |
| Radio mode | AP, 2.4 GHz, channel 6 |
| Authentication | WPA2-Personal, RSN, CCMP |
| Password | Generated 32-character secret; preserved across updates |
| IPv4 | `192.168.50.1/24` by default |
| IPv4 method | NetworkManager `shared` |
| IPv6 | Disabled for this AP profile |
| Autoconnect | Disabled during prepare; enabled after successful activation |

NetworkManager's `shared` mode provides DHCP and DNS forwarding and can share an
available upstream route through NAT. The Pi's AP profile uses `never-default`
so it does not become the Pi's default outbound route. The DHCP pool is chosen
by NetworkManager for the configured subnet. The autoconnect priority is 999;
its retries setting is 0, meaning indefinite retries. See the Trixie
[profile settings reference](https://manpages.debian.org/trixie/network-manager/nm-settings-nmcli.5.en.html).

The installer uses `dnsmasq-base`, the executable used by NetworkManager, rather
than provisioning a second standalone DHCP service. NetworkManager remains in
charge of the shared connection. Custom firewalls, an existing standalone
dnsmasq/hostapd setup, or another network manager may require operator changes;
LumiGrid does not remove those configurations. The dependency is documented by
the [Trixie NetworkManager package](https://packages.debian.org/trixie/network-manager).

The helper checks that the radio is managed and advertises AP, WPA2 and CCMP
capability. The inspected fields are documented in NetworkManager's
[nmcli examples](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nmcli-examples.html).
It rejects an unsupported radio rather than selecting weaker encryption.

## Service and privilege boundaries

`lumigrid-hotspot.service` is a separate root oneshot service. At boot it runs the
activation helper after NetworkManager is available. The helper explicitly
activates the managed UUID, so an existing saved Wi-Fi client profile does not
win the initial boot race. After success, NetworkManager also has the AP's
autoconnect setting enabled for subsequent reconnects. The display/web service
starts independently of the hotspot and does not need Internet connectivity.
Before changing networking, activation allows up to 30 seconds for a missing or
temporarily unavailable radio to enumerate. Other query failures stop
immediately; a failed activation transaction is not blindly retried.

The application still runs as the unprivileged `lumigrid` account. It can show
network status and the direct UI address, but cannot change Wi-Fi settings or
read the private passphrase. No broad NetworkManager polkit rule, arbitrary
sudo command, or privileged web server is installed.

| Path | Purpose and permissions |
| --- | --- |
| `/etc/lumigrid-matrix/hotspot.json` | Private configuration and password; root-owned `0600` |
| `/etc/NetworkManager/system-connections/lumigrid-hotspot.nmconnection` | Managed AP profile and password; root-owned `0600` |
| `/etc/lumigrid-matrix/hotspot-public.json` | Nonsecret identity, SSID, address and interface; root-owned `0644` |

NetworkManager requires private keyfile permissions and an explicit reload after
manual writes; see its
[keyfile reference](https://manpages.debian.org/trixie/network-manager/nm-settings-keyfile.5.en.html).
The helper writes atomically, refuses symlinks, hard links, unsafe ownership and
unrelated profile collisions, and loads only its own file. It never puts the
password in a command argument or a normal status response. Private credentials
are printed only by the explicit local `credentials` command.

The helper deliberately avoids `nmcli device wifi hotspot`: that convenience
command creates **and activates** a profile immediately and its documented
fallback can use WEP. See the
[Trixie nmcli manual](https://manpages.debian.org/trixie/network-manager/nmcli.1.en.html).

## Administration and recovery

Inspect observed AP status and service logs:

```bash
sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot status
sudo systemctl status lumigrid-hotspot.service
sudo journalctl -u lumigrid-hotspot.service -u NetworkManager --since today
```

`status` distinguishes a prepared profile from an active AP. Active status
requires the expected UUID, actual wireless AP mode and configured IPv4 address.
An Internet connectivity probe is not a test of the local UI.

Explicitly activate a previously prepared hotspot from Ethernet or a local
console:

```bash
sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot activate
```

Activation has bounded command timeouts. If it fails after switching the radio,
the helper disables failed AP autoconnect and attempts to reconnect the previous
active UUID. It verifies the result and reports if recovery could not be
confirmed. A repeated activation of a healthy AP does not reconnect it or
disconnect its clients. Recovery is best effort if the Wi-Fi hardware, driver or
NetworkManager itself is unavailable.

To stop the AP and cancel both boot and pending delayed activation:

```bash
sudo /opt/lumigrid-matrix/venv/bin/python -m lumigrid_matrix.hotspot disable
```

This command preserves the password, private configuration, and unrelated saved
connections. It stops the pending `lumigrid-hotspot-start` timer/service,
disables `lumigrid-hotspot.service`, and disables/deactivates only the managed
AP profile. A command issued over the AP can disconnect its own SSH session.
After disabling, use NetworkManager to select the desired saved client profile,
for example `sudo nmcli connection up uuid YOUR-SAVED-CONNECTION-UUID`.

`systemctl stop lumigrid-hotspot.service` alone is not the disable operation:
NetworkManager owns the live connection after the oneshot exits. Use the helper
above for a complete disable. To re-enable persistent AP mode later, rerun the
installer with `--hotspot-on-reboot` or `--hotspot`.

The public status metadata contains the actual interface and IPv4 address; the
UI combines these with its configured listener port. The default direct URL is
http://192.168.50.1:8080. If Avahi is already running, the Pi's existing
`hostname.local` may also resolve. LumiGrid does not rename the host or require
mDNS: client support and network filtering vary. Optional DNS-SD advertisement
can use Avahi's documented
[`_http._tcp` service format](https://manpages.debian.org/trixie/avahi-daemon/avahi.service.5.en.html);
the fixed address remains the commissioning path.

## Real-device commissioning

Complete these checks on the actual Pi before relying on a headless installation:

1. Keep Ethernet or a local console available. Confirm the radio country,
   interface, AP capability and selected subnet.
2. Prepare the AP. Confirm the current Wi-Fi SSH session survives preparation
   and the configured password remains the same on a repeat prepare.
3. Activate it. Join from a second device and confirm a DHCP address in the
   selected `/24`, access to the UI, token sign-in and a successful settings save.
4. Disconnect Internet uplinks and confirm the local UI still works. Do not use
   Internet reachability as an AP readiness requirement.
5. Reboot with Ethernet disconnected and confirm the SSID reappears, the same
   password works, the device receives DHCP, and the UI is reachable again.
6. Verify `disable` cancels a pending delayed start and that the AP stays disabled
   after reboot. Select a saved client profile to test recovery.

Automated tests cover staged preparation without link switching, secret
preservation/redaction, file protections, capability/regulatory/subnet checks,
owned-profile collision handling, successful activation, failed activation and
rollback, idempotent healthy activation, and complete disable. Those tests use
injected tools and are not evidence of physical radio or DHCP performance.
