"""Errors of the simulator API, shared by the server and the client.

Standard library only, so an outside program can copy client.py,
registry.py and this file without the rest of the simulator.
"""
try:
    from ..contracts.simapi import (E_BAD_KEY, E_BUSY, E_NO_DEVICE,
                                    E_NOT_SUPPORTED)
except ImportError:                     # copied without the contracts
    try:
        from contracts.simapi import (E_BAD_KEY, E_BUSY, E_NO_DEVICE,
                                      E_NOT_SUPPORTED)
    except ImportError:
        E_BAD_KEY, E_NO_DEVICE, E_NOT_SUPPORTED, E_BUSY = (
            -32001, -32002, -32003, -32004)

# JSON-RPC 2.0 standard codes
E_PARSE = -32700
E_INVALID_REQUEST = -32600
E_NO_METHOD = -32601
E_INVALID_PARAMS = -32602
E_INTERNAL = -32603
E_FAILED = -32000                       # the method raised an error


class ApiError(Exception):
    """An error of the simulator API. .code is a JSON-RPC error code
    (E_BAD_KEY, E_NO_DEVICE, E_NOT_SUPPORTED, E_BUSY, or a standard one)."""

    def __init__(self, code, message, data=None):
        Exception.__init__(self, '%s (%s)' % (message, code))
        self.code, self.message, self.data = code, message, data


class BadKey(ApiError):
    def __init__(self, message='wrong key'):
        ApiError.__init__(self, E_BAD_KEY, message)


class NoDevice(ApiError):
    def __init__(self, name, wanted=None):
        ApiError.__init__(self, E_NO_DEVICE, 'no %s called %r' % (
            wanted or 'device', name), {'device': name})


class Busy(ApiError):
    def __init__(self, name):
        ApiError.__init__(self, E_BUSY, '%s is running a command (the Mininet '
                          'CLI or a terminal): retry when it is idle' % name,
                          {'device': name})


class NotSupported(ApiError):
    def __init__(self, message):
        ApiError.__init__(self, E_NOT_SUPPORTED, message)
