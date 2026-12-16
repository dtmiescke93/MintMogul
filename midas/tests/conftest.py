"""Shared test setup: tests never touch the real internet.

Without this, any code path that wasn't mocked tried to reach free AI endpoints, marketplaces, etc. and
sat waiting for 20-30s timeouts, which pushed the suite past CI's 40-minute limit (job "cancelled").
Outside connections now fail instantly; loopback (local test servers) still works.
Set MIDAS_TESTS_ALLOW_NET=1 to run against the real network on purpose.
"""
import os
import socket

import pytest

_LOCAL = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}
_real_connect = socket.socket.connect
_real_getaddrinfo = socket.getaddrinfo


def _host(address):
    if isinstance(address, tuple) and address:
        return str(address[0])
    return ""                                   # unix sockets and the like


@pytest.fixture(autouse=True)
def _no_internet(monkeypatch):
    if os.environ.get("MIDAS_TESTS_ALLOW_NET") == "1":
        yield
        return

    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and _host(address) not in _LOCAL:
            raise OSError(f"network disabled in tests: {address!r}")
        return _real_connect(self, address)

    def getaddrinfo(host, *a, **k):
        if host is not None and str(host) not in _LOCAL:
            raise socket.gaierror(f"network disabled in tests: {host!r}")
        return _real_getaddrinfo(host, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)    # a proxy on loopback would otherwise carry calls out to the internet
    yield


@pytest.fixture(autouse=True)
def _skillmesh_off(monkeypatch):
    """Prompts in tests stay exactly as written and nothing is logged into data/ (test_skills_voice turns it on)."""
    monkeypatch.setenv("SKILLMESH", "off")
    monkeypatch.setenv("TOKENSAVER", "off")
