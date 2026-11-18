# Projet wifi intelligent 

An intelligent Wi-Fi project in a startup model environment that will use multiple protocols and measurement emulation to calculate and determine the optimized locations for each device during their routine.

## Features :

* A simulation of devices and routines + daynight cycle
* A database to include the sign in informations of each device
* Multi-program intercommunication API
* AI models trained to predict bad service and traffic times.

## Requirements :

* Ubuntu (Preferably LTS) with a valid `mac80211_hwsim ` module.
* Python 3.8+

## Installation :

1. Open your terminal and type ; `git clone https://github.com/flimple/wifi-intelligent-mininet`
2. Then use `./install_deps.sh` inside your installed folder to check the installation of requirements and dependencies.

## Live network smoke test

From the repository root on an idle Mininet-WiFi host with Open vSwitch running, run:

```sh
sudo python3 tests/live_network_smoke.py
sudo python3 tests/live_network_smoke.py --interference
```

The test builds a small topology through the application's shared builder. A Wi-Fi station connects to a standalone OVS access point, which has a wired link to a host. The test checks interface state, wired carrier, IPv4 addresses, Wi-Fi association, OVS bridge ports, routes, ARP, and pings in both directions. It then verifies the startup validator's core connectivity results against the running topology. The second command uses wmediumd interference mode. A failed check exits with a nonzero status.

## Built with :

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![Mininet](https://img.shields.io/badge/Mininet-Emulator-orange?style=flat)
![SQL](https://img.shields.io/badge/SQL-Database-blue?style=flat)
![Pandas](https://img.shields.io/badge/Pandas-Data%20Analysis-150458?style=flat)
![AI](https://img.shields.io/badge/AI-Machine%20Learning-orange?style=flat)
![License](https://img.shields.io/badge/License-MIT-green)
