"""Small file helpers shared by the editor, the viewer and the scripts.

The simulator runs under sudo, so every file it writes is owned by root
unless we hand it back. ``match_owner`` gives a file the owner of the file
it replaces, or of the user who ran sudo. It does nothing for normal users.
"""
import os


def _sudo_owner():
    try:
        return int(os.environ['SUDO_UID']), int(os.environ['SUDO_GID'])
    except (KeyError, ValueError):
        return None


def match_owner(path, like=None):
    """Give ``path`` the owner of ``like`` (when it exists) or of the sudo
    user. Only root can change owners; errors are ignored."""
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        return
    owner = None
    if like and os.path.exists(like):
        st = os.stat(like)
        owner = (st.st_uid, st.st_gid)
    if owner is None:
        owner = _sudo_owner()
    if owner is None:
        return
    try:
        os.chown(path, *owner)
    except OSError:
        pass


def atomic_write(path, text):
    """Write text to path through a temporary file (no half-written file on
    a crash) and keep the original owner when running as root."""
    tmp = path + '.tmp'
    with open(tmp, 'w') as fh:
        fh.write(text)
    match_owner(tmp, like=path)
    os.replace(tmp, path)


def makedirs_owned(path):
    """os.makedirs(exist_ok=True), handing every new directory to the sudo
    user."""
    missing = []
    p = os.path.abspath(path)
    while p and not os.path.isdir(p):
        missing.append(p)
        p = os.path.dirname(p)
    os.makedirs(path, exist_ok=True)
    for d in missing:
        match_owner(d)
