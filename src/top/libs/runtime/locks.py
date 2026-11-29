"""The one lock every thread takes before running commands on a node's
shell from outside the Mininet CLI (the API worker, the viewer's bridge
thread). Mininet's node.cmd() is not thread-safe."""
import threading

NODE_LOCK = threading.RLock()
