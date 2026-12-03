# Patches for dependencies

## wmediumd-netlink-buffer.patch

wmediumd (v0.5, built by `install_deps.sh`) loses wireless frames under load:
libnl leaves its netlink socket with a 32 KiB receive buffer and asks the kernel
to acknowledge every message wmediumd sends. With 7 APs x 3 SSIDs beaconing, the
acknowledgements fill the buffer and the kernel discards frames hwsim hands to
wmediumd (`d_tx_failed` in `ethtool -S`, `Drops` in `/proc/net/netlink`), while
both radios report success. Measured on 2026-12-03: 7-45 % ping loss for parked
stations before, 0 % and no netlink drops after.

The patch turns the acknowledgements off and sets an 8 MiB buffer at the end of
`init_netlink`. Apply it to the wmediumd source before building:

    cd <wmediumd source>
    patch -p1 < docs/patches/wmediumd-netlink-buffer.patch   # path from the repo
    make -C wmediumd
    sudo cp /usr/bin/wmediumd /usr/bin/wmediumd.orig          # keep the original
    sudo install -m 755 wmediumd/wmediumd /usr/bin/wmediumd

Installing replaces a system binary: do it only with the operator's approval.
