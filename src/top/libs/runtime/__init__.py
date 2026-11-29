"""Run-time side of the simulator: what the API (simapi) and the viewer do
to a running Mininet-WiFi network. No Tkinter; Mininet objects are only
used, never imported, so the unit tests run with fakes."""
from .core import Runtime  # noqa: F401
from .locks import NODE_LOCK  # noqa: F401
