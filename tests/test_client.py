"""Unit tests for the wkconnector client (protocol v1)."""
import ssl

import pytest

from wkconnector.client import (
    BLOCKED,
    ConnectorClient,
    _filtered,
    _ssl_context,
    _validate_endpoint,
    _validate_target,
)


def test_ssl_context_verify_by_default():
    ctx = _ssl_context(insecure=False)
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True


def test_ssl_context_insecure_disables_verification():
    ctx = _ssl_context(insecure=True)
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_NONE
    assert ctx.check_hostname is False


def test_validate_endpoint_rejects_credentials_and_query():
    with pytest.raises(ValueError):
        _validate_endpoint("wss://user:pass@example.com/c")
    with pytest.raises(ValueError):
        _validate_endpoint("wss://example.com/c?x=1")


def test_validate_endpoint_rejects_nonloopback_ws():
    with pytest.raises(ValueError):
        _validate_endpoint("ws://example.com/c")


def test_validate_endpoint_accepts_wss_and_loopback_ws():
    _validate_endpoint("wss://example.com/connectors/a/b")
    _validate_endpoint("ws://127.0.0.1:9000/c")


def test_validate_target_rejects_non_http():
    with pytest.raises(ValueError):
        _validate_target("ftp://x/")
    with pytest.raises(ValueError):
        _validate_target("http://user:pass@host/")


def test_validate_target_accepts_plain_origin():
    url = _validate_target("http://api:8000")
    assert url.host == "api"
    assert url.port == 8000


def test_filtered_strips_hop_and_xforwarded():
    pairs = [
        ("connection", "keep-alive, x-foo"),
        ("host", "example.com"),
        ("x-forwarded-for", "1.2.3.4"),
        ("accept-encoding", "gzip"),
        ("x-real-ip", "1.2.3.4"),
        ("x-custom", "keep"),
    ]
    result = _filtered(pairs, BLOCKED)
    assert result == [("x-custom", "keep")]


def test_filtered_preserves_order_and_duplicates():
    pairs = [("set-cookie", "a=1"), ("set-cookie", "b=2"), ("x-keep", "y")]
    assert _filtered(pairs, BLOCKED) == pairs


def test_client_read_only_flag():
    c = ConnectorClient(
        connector_url="wss://example.com/connectors/g/c",
        api_key="k",
        target_url="http://api:8000",
        read_only=True,
    )
    assert c.read_only is True
    assert c.insecure is False


@pytest.mark.asyncio
async def test_forward_rejects_unsafe_paths():
    c = ConnectorClient(
        connector_url="wss://example.com/g/c",
        api_key="k",
        target_url="http://127.0.0.1:1",
    )
    for bad_path in ("//etc/passwd", "/a\\b", "/a#b", "/a\x00b"):
        result = await c._forward({
            "id": "a" * 32,
            "method": "GET",
            "path": bad_path,
            "body": "",
            "headers": [],
            "timeout": 5,
        })
        assert result == {"type": "error", "error": "invalid"}, bad_path


@pytest.mark.asyncio
async def test_forward_read_only_blocks_post():
    c = ConnectorClient(
        connector_url="wss://example.com/g/c",
        api_key="k",
        target_url="http://127.0.0.1:1",
        read_only=True,
    )
    result = await c._forward({
        "id": "a" * 32,
        "method": "POST",
        "path": "/x",
        "body": "",
        "headers": [],
        "timeout": 5,
    })
    assert result == {"type": "error", "error": "invalid"}
