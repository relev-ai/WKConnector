"""Graceful shutdown on SIGTERM/SIGINT."""
import asyncio

import pytest

from wkconnector.client import ConnectorClient


@pytest.mark.asyncio
async def test_close_on_stop_closes_socket():
    stop = asyncio.Event()
    stop.set()
    closed = {}

    class _FakeWS:
        async def close(self, code=None, reason=None):
            closed["code"] = code
            closed["reason"] = reason

    await ConnectorClient._close_on_stop(_FakeWS(), stop)
    assert closed["code"] == 1001


@pytest.mark.asyncio
async def test_session_skips_connect_when_stopped():
    client = ConnectorClient("wss://example.test/connectors/g/c", "key", "http://127.0.0.1:8080")
    stop = asyncio.Event()
    stop.set()
    await client._session(stop)
