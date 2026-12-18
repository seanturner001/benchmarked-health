"""Run a Python adapter script with socket creation and name resolution disabled.

Usage: python3 -I offline_guard.py ADAPTER.py [ARGS...]

This is a tripwire for honest adapters (fixtures and local models), not a security
boundary: code that loads native modules or spawns other processes can bypass it. Run
untrusted submissions in an operating-system sandbox with networking removed.
"""
import runpy
import socket
import sys


def _deny(*_args, **_kwargs):
    raise OSError("network access is disabled by the benchmark harness")


class _NoSocket(socket.socket):
    def __init__(self, *_args, **_kwargs):
        _deny()


socket.socket = _NoSocket
for _name in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex",
              "gethostbyaddr", "socketpair", "fromfd", "create_server"):
    setattr(socket, _name, _deny)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: offline_guard.py ADAPTER.py [ARGS...]")
    sys.argv = sys.argv[1:]
    runpy.run_path(sys.argv[0], run_name="__main__")
