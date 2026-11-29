#!/bin/bash
# Install everything this project needs on Ubuntu (preferably LTS) or Arch
# Linux (and its derivatives: CachyOS, Manjaro, EndeavourOS).
#
#   ./install_deps.sh                 # latest Mininet-WiFi
#   MININET_WIFI_REF=<commit or tag> ./install_deps.sh
#                                     # a fixed Mininet-WiFi version
#
# Safe to run again: steps that are already done are skipped.
set -euo pipefail

cd "$(dirname "$0")"                  # paths below are relative to the repo
MN_DIR="src/top/libs/mininet-wifi"
MN_URL="https://github.com/intrig-unicamp/mininet-wifi.git"

# ------------------------------------------------------------------ Arch ----
# Mininet-WiFi's own installer only knows apt, so on Arch everything is
# built here: packages from pacman, then Mininet, Mininet-WiFi, wmediumd and
# hwsim_mgmt from source (in src/top/libs/, ignored by Git).
is_arch() {
    [ -r /etc/os-release ] || return 1
    ( . /etc/os-release; echo " $ID $ID_LIKE " ) | grep -q ' arch '
}

install_arch() {
    local PAC="sudo pacman -S --needed --noconfirm"
    local PIP="sudo pip install --break-system-packages --ignore-installed"
    local LIBS="src/top/libs"
    sudo pacman -Sy
    # build tools, Open vSwitch (ships ovs-testcontroller)
    $PAC base-devel gcc-fortran git python python-pip python-setuptools \
        help2man openvswitch
    # viewer / editor, terminals, measurement, enterprise demo, classifier
    $PAC tk python-pillow xterm iperf3 tcpdump hostapd wpa_supplicant \
        freeradius dnsmasq busybox python-scikit-learn python-joblib \
        python-numpy python-requests python-matplotlib python-pexpect \
        python-psutil openssl
    # what Mininet-WiFi drives, and the build dependencies of wmediumd and
    # hwsim_mgmt
    $PAC iw wireless_tools ethtool socat net-tools iproute2 rfkill \
        libnl libconfig libevent pkgconf
    # GPU view (optional), DHCP servers a topology can choose
    $PAC python-opengl mesa mesa-utils kea dhcp
    $PIP 'pyopengltk>=0.0.4' FlightRadarAPI bitstring skyfield

    # the demos start their own RADIUS / DHCP servers; Open vSwitch must run
    for svc in radiusd kea-dhcp4 dhcpd4; do
        sudo systemctl disable --now "$svc" 2>/dev/null || true
    done
    sudo systemctl enable --now ovsdb-server.service ovs-vswitchd.service
    # Mininet's Controller class runs a program called "controller"
    if [ ! -e /usr/bin/controller ]; then
        sudo ln -s /usr/bin/ovs-testcontroller /usr/bin/controller
    fi

    clone() { [ -d "$2/.git" ] || git clone "$1" "$2"; }
    # Mininet (Mininet-WiFi imports it) and its mnexec helper
    clone https://github.com/mininet/mininet.git "$LIBS/mininet"
    make -C "$LIBS/mininet" mnexec
    sudo install -m 755 "$LIBS/mininet/mnexec" /usr/bin/mnexec
    $PIP --no-deps "./$LIBS/mininet"
    # Mininet-WiFi: its setup.py imports its own modules, so it builds
    # against the system packages (no build isolation)
    clone "$MN_URL" "$MN_DIR"
    if [ -n "${MININET_WIFI_REF:-}" ]; then
        git -C "$MN_DIR" fetch --tags origin
        git -C "$MN_DIR" checkout "$MININET_WIFI_REF"
    fi
    echo "Mininet-WiFi version: $(git -C "$MN_DIR" rev-parse --short HEAD)"
    $PIP --no-deps --no-build-isolation "./$MN_DIR"
    # wmediumd (wireless medium) and hwsim_mgmt (creates the radios)
    clone https://github.com/ramonfontes/wmediumd.git "$LIBS/wmediumd"
    make -C "$LIBS/wmediumd"
    sudo make -C "$LIBS/wmediumd" install
    clone https://github.com/ramonfontes/mac80211_hwsim_mgmt.git \
        "$LIBS/mac80211_hwsim_mgmt"
    make -C "$LIBS/mac80211_hwsim_mgmt"
    sudo make -C "$LIBS/mac80211_hwsim_mgmt" install

    sudo python3 -c 'import mininet, mn_wifi; print("Mininet-WiFi OK")'
}

if is_arch; then
    install_arch
    exit 0
fi

# ---------------------------------------------------------------- Ubuntu ----
# sudo drops DEBIAN_FRONTEND, so pass it explicitly: apt never stops to ask.
APT="sudo env DEBIAN_FRONTEND=noninteractive apt-get"

$APT update
# The scripts start their own iperf3 servers inside the simulation: no
# system-wide iperf3 daemon (otherwise the package asks about it).
echo "iperf3 iperf3/start_daemon boolean false" | sudo debconf-set-selections

# Build tools (numpy metadata generation), Git, pip, Open vSwitch and the
# reference OpenFlow controller used by the default topology.
$APT install -y python3-dev gfortran build-essential git python3-pip \
    openvswitch-switch openvswitch-testcontroller

# Viewer / editor (Tkinter, Pillow), terminals, measurement and the
# enterprise demo (802.1X, DHCP), and the poor-service classifier.
$APT install -y python3-tk python3-pil python3-pil.imagetk xterm \
    iperf3 tcpdump hostapd wpasupplicant freeradius dnsmasq-base \
    busybox-static python3-sklearn python3-joblib

# GPU view (optional, Settings > Window & GPU): OpenGL through GLX on the
# Mesa drivers (Intel / AMD / nouveau; NVIDIA's own driver works too) and
# PyOpenGL from apt; pyopengltk (the Tk OpenGL frame) is not packaged by
# Ubuntu, so pip puts it next to the apt packages. glxinfo (mesa-utils)
# shows which GPU renders: glxinfo -B
$APT install -y python3-opengl libgl1-mesa-dri libglx-mesa0 mesa-utils
sudo pip3 install --ignore-installed --break-system-packages \
    'pyopengltk>=0.0.4' 2>/dev/null || \
    sudo pip3 install 'pyopengltk>=0.0.4'

# DHCP servers a topology can choose (pre-simulation DHCP; Mininet cannot use
# a router's built-in DHCP): dnsmasq (default, dnsmasq-base above), BusyBox
# udhcpd (busybox-static above), Kea and ISC dhcpd.
$APT install -y kea-dhcp4-server isc-dhcp-server

# The demos start their own FreeRADIUS and DHCP servers inside the
# simulation; the system services are not needed and would hold UDP 1812 / 67
# on the host.
for svc in freeradius kea-dhcp4-server isc-dhcp-server; do
    sudo systemctl disable --now "$svc" 2>/dev/null || true
done

# AppArmor confines Kea and ISC dhcpd to their distribution paths (/etc/kea,
# /var/lib/kea, /etc/dhcp, /var/lib/dhcp): started by a simulation on its own
# files they stop at once. The simulator keeps those files in
# /tmp/wim-config-* (one root-owned folder per simulation); allow that folder
# only, through the profiles' local includes, and reload the profiles.
for prof in usr.sbin.dhcpd usr.sbin.kea-dhcp4 usr.sbin.kea-lfc; do
    [ -f "/etc/apparmor.d/$prof" ] || continue
    local_file="/etc/apparmor.d/local/$prof"
    if ! sudo grep -qs 'wifi-intelligent-mininet' "$local_file"; then
        printf '%s\n' '# wifi-intelligent-mininet: simulation work folders' \
            '/tmp/wim-config-*/ r,' '/tmp/wim-config-*/** rwk,' \
            '/dev/null rw,' | sudo tee -a "$local_file" >/dev/null
    fi
    sudo apparmor_parser -r "/etc/apparmor.d/$prof" 2>/dev/null || true
done

# Mininet's Controller class runs a program called "controller".
if [ ! -e /usr/bin/controller ]; then
    sudo ln -s /usr/bin/ovs-testcontroller /usr/bin/controller
fi

# Mininet-WiFi itself, in src/top/libs/mininet-wifi (ignored by Git).
if [ ! -d "$MN_DIR/.git" ]; then
    git clone "$MN_URL" "$MN_DIR"
fi
if [ -n "${MININET_WIFI_REF:-}" ]; then
    git -C "$MN_DIR" checkout -- util/install.sh
    git -C "$MN_DIR" fetch --tags origin
    git -C "$MN_DIR" checkout "$MININET_WIFI_REF"
fi
echo "Mininet-WiFi version: $(git -C "$MN_DIR" rev-parse --short HEAD)"

# Mininet-WiFi's installer pip-installs "numpy<2" FlightRadarAPI pillow
# bitstring skyfield requests. On Ubuntu releases where some of those (or
# their dependencies: numpy 2, certifi, cffi...) are apt packages, pip tries
# to replace them, cannot ("no RECORD file") and the install stops. So:
#  - drop the numpy<2 pin (Mininet-WiFi works with numpy 2),
#  - drop pillow and requests (apt provides them, installed below),
#  - --ignore-installed: pip installs next to the apt packages instead of
#    trying to remove them.
$APT install -y python3-requests
git -C "$MN_DIR" checkout -- util/install.sh
sed -i -e 's/"numpy<2" //' \
       -e '/pip install.*FlightRadarAPI/s/ pillow / /' \
       -e '/pip install.*FlightRadarAPI/s/ requests / /' \
       -e '/pip install.*FlightRadarAPI/s/--break-system-packages/--ignore-installed --break-system-packages/' \
       "$MN_DIR/util/install.sh"
grep -n "pip install.*FlightRadarAPI" "$MN_DIR/util/install.sh"

# -W Mininet-WiFi dependencies, -l wmediumd, -n Mininet-WiFi core.
# The installer patches and builds hostapd, and a second run fails on its
# own patches: run it once per Mininet-WiFi version (recorded in a stamp
# file inside the ignored checkout). MININET_WIFI_REINSTALL=1 forces it.
STAMP="$MN_DIR/.wim-installed"
MN_HEAD="$(git -C "$MN_DIR" rev-parse HEAD)"
if [ "${MININET_WIFI_REINSTALL:-}" != 1 ] && \
        [ "$(cat "$STAMP" 2>/dev/null)" = "$MN_HEAD" ] && \
        python3 -c 'import mn_wifi' 2>/dev/null; then
    echo "Mininet-WiFi $MN_HEAD is installed: skipped" \
         "(MININET_WIFI_REINSTALL=1 ./install_deps.sh to redo it)"
else
    sudo "$MN_DIR/util/install.sh" -Wln
    echo "$MN_HEAD" > "$STAMP"
fi
