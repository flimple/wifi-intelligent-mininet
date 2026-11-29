"""Registry of running simulations (contracts/simapi.py, "Discovery").

One JSON file per running simulation in REGISTRY_DIR. It holds what an
outside module needs to find a simulation (id, name, port, pid...) and a
SHA-256 of its key, never the key itself. The simulation runs as root; the
directory and files are world-readable so normal users can list them.
"""
import hashlib
import json
import os

try:
    from ..contracts.simapi import REGISTRY_DIR
except ImportError:                      # loaded without the package
    try:
        from contracts.simapi import REGISTRY_DIR
    except ImportError:                  # copied next to the caller
        REGISTRY_DIR = '/tmp/wifi-intelligent-mininet/simulations'


def key_hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


def _dir(directory=None):
    return directory or os.environ.get('WIM_SIM_REGISTRY') or REGISTRY_DIR


def register(info, key, directory=None):
    """Write the registry entry of a running simulation."""
    d = _dir(directory)
    os.makedirs(d, exist_ok=True)
    try:
        os.chmod(d, 0o755)
        os.chmod(os.path.dirname(d), 0o755)
    except OSError:
        pass
    entry = dict(info, key_sha256=key_hash(key))
    path = os.path.join(d, '%s.json' % info['id'])
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(entry, fh, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    return path


def unregister(sim_id, directory=None):
    try:
        os.remove(os.path.join(_dir(directory), '%s.json' % sim_id))
    except OSError:
        pass


def update(sim_id, directory=None, **changes):
    """Change fields of an entry (e.g. the clock) without touching the key hash."""
    path = os.path.join(_dir(directory), '%s.json' % sim_id)
    try:
        with open(path) as fh:
            entry = json.load(fh)
    except (OSError, ValueError):
        return
    entry.update(changes)
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(entry, fh, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:              # alive, owned by root
        return True
    except (OSError, TypeError):
        return False
    return True


def entries(directory=None):
    """Registry entries of running simulations (stale ones skipped)."""
    d = _dir(directory)
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for name in names:
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(d, name)) as fh:
                entry = json.load(fh)
        except (OSError, ValueError):
            continue
        if not _alive(entry.get('pid')):
            try:                         # left by a killed simulation
                os.remove(os.path.join(d, name))
            except OSError:
                pass
            continue
        out.append(entry)
    out.sort(key=lambda e: e.get('started', 0))
    return out


def find(sim_id, directory=None):
    for e in entries(directory):
        if e.get('id') == sim_id:
            return e
    return None


def public(entry):
    """The SimulationInfo fields (no key hash)."""
    return dict((k, entry.get(k)) for k in
                ('id', 'name', 'pid', 'port', 'started', 'topology', 'clock'))
