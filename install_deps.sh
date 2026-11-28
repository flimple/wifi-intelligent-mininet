#!/bin/bash
# Install everything this project needs on Ubuntu (preferably LTS).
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
export DEBIAN_FRONTEND=noninteractive

sudo apt-get update

# Build tools (numpy metadata generation), Git, pip, Open vSwitch and the
# reference OpenFlow controller used by the default topology.
sudo apt-get install -y python3-dev gfortran build-essential git python3-pip \
    openvswitch-switch openvswitch-testcontroller

# Viewer / editor (Tkinter, Pillow), terminals, measurement and the
# enterprise demo (802.1X, DHCP), and the poor-service classifier.
sudo apt-get install -y python3-tk python3-pil python3-pil.imagetk xterm \
    iperf3 tcpdump hostapd wpasupplicant freeradius dnsmasq-base \
    busybox-static python3-sklearn python3-joblib

# The demos start their own FreeRADIUS inside the simulation; the system
# service is not needed and would hold UDP 1812 on the host.
sudo systemctl disable --now freeradius 2>/dev/null || true

# Mininet's Controller class runs a program called "controller".
if [ ! -e /usr/bin/controller ]; then
    sudo ln -s /usr/bin/ovs-testcontroller /usr/bin/controller
fi

# Mininet-WiFi itself, in src/top/libs/mininet-wifi (ignored by Git).
if [ ! -d "$MN_DIR/.git" ]; then
    git clone "$MN_URL" "$MN_DIR"
fi
if [ -n "${MININET_WIFI_REF:-}" ]; then
    git -C "$MN_DIR" fetch --tags origin
    git -C "$MN_DIR" checkout "$MININET_WIFI_REF"
fi
echo "Mininet-WiFi version: $(git -C "$MN_DIR" rev-parse --short HEAD)"

# -W Mininet-WiFi dependencies, -l wmediumd, -n Mininet-WiFi core
sudo "$MN_DIR/util/install.sh" -Wln
