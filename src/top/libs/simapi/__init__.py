"""The simulator as a library (contracts/simapi.py).

Outside modules use only the client:

    from src.top.libs.simapi import client
    client.list_simulations()
    sim = client.connect(sim_id, key)      # both shown in the viewer
    sim.devices()

The simulation side starts the server with serve(net, gui, data, topology).
Importing this package needs neither Mininet nor root.
"""
import os


def serve(net, gui=None, data=None, topology='', name=None, directory=None,
          quiet=False):
    """Start the API of a running simulation; returns the SimServer.
    The id and key are printed and shown in the viewer (gui)."""
    try:
        from ..runtime import Runtime
        from .server import SimServer
    except ImportError:
        from runtime import Runtime
        from simapi.server import SimServer
    runtime = Runtime(net, gui=gui, data=data)
    if not name:
        base = os.path.splitext(os.path.basename(str(topology or '')))[0]
        name = base or 'default'
    server = SimServer(runtime, name=name, topology=topology,
                       directory=directory).start()
    runtime.server = server
    runtime.start()                     # routines, clock
    if gui is not None and hasattr(gui, 'set_api'):
        gui.runtime = runtime           # clock and routine paths
        gui.set_api({'id': server.id, 'key': server.key, 'port': server.port,
                     'name': name})
    if not quiet:
        print(server.banner(), flush=True)
    return server
