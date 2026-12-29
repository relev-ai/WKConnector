"""Tests for wkconnector."""
import json
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from wkconnector.client import ConnectorClient


@pytest.fixture
def client():
    return ConnectorClient(
        connector_url="wss://test.example/connectors/g1/c1",
        api_key="test-key",
        target_url="http://localhost:9999",
    )


def test_init(client):
    assert client.connector_url == "wss://test.example/connectors/g1/c1"
    assert client.target_url == "http://localhost:9999"
    assert client.request_timeout == 30.0


def test_strips_trailing_slash():
    c = ConnectorClient(connector_url="wss://x", api_key="k", target_url="http://localhost:8080/")
    assert c.target_url == "http://localhost:8080"


@pytest.mark.asyncio
async def test_handle_request_success(client):
    ws = AsyncMock()
    msg = {"id": "abc12345", "type": "request", "method": "GET", "path": "/health", "headers": {}}
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.headers = {"content-type": "application/json"}
    mock_resp.text = "ok"
    with patch.object(client._http, "request", return_value=mock_resp):
        await client._handle_request(ws, msg)
        sent = json.loads(ws.send.call_args[0][0])
        assert sent["status"] == 200
        assert sent["id"] == "abc12345"


@pytest.mark.asyncio
async def test_handle_request_error(client):
    ws = AsyncMock()
    msg = {"id": "err12345", "type": "request", "method": "GET", "path": "/fail", "headers": {}}
    with patch.object(client._http, "request", side_effect=ConnectionError("refused")):
        await client._handle_request(ws, msg)
        sent = json.loads(ws.send.call_args[0][0])
        assert sent["status"] == 502
        assert "Connector error" in sent["body"]


def test_ssl_context_insecure_skips_verification():
    import ssl as _ssl
    from wkconnector.client import _ssl_context
    ctx = _ssl_context(insecure=True)
    assert ctx.check_hostname is False
    assert ctx.verify_mode == _ssl.CERT_NONE


def test_ssl_context_default_returns_none():
    from wkconnector.client import _ssl_context
    assert _ssl_context(insecure=False) is None


def test_insecure_flag_propagates():
    c = ConnectorClient(
        connector_url="wss://x",
        api_key="k",
        target_url="http://x",
        insecure=True,
    )
    assert c.insecure is True
