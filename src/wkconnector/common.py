"""Shared helpers and constants for the v1 and v2 dispatchers."""
import json
import re
import ssl
from urllib.parse import urlsplit

import httpx
from websockets.asyncio.client import connect as ws_connect

MAX_BODY = 8 * 1024 * 1024
MAX_MESSAGE_V1 = 12 * 1024 * 1024
MAX_MESSAGE_V2 = 512 * 1024
BLOCK = 256 * 1024
MAX_WS_MESSAGE = MAX_MESSAGE_V1
MAX_CONCURRENT = 8
SUBPROTOCOL_V2 = "wkconnector.v2"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "proxy-connection",
}
BLOCKED = HOP | {
    "host", "content-length", "expect", "accept-encoding", "forwarded",
    "x-real-ip", "x-original-url", "x-rewrite-url", "x-http-method-override",
    "x-method-override", "x-http-method",
}
REQUEST_ID_RE = re.compile(r"[a-f0-9]{32}")
PATH_UNSAFE_RE = re.compile(r"[\x00-\x20\x7f]")


class DirectConnect(ws_connect):
    """Never follow HTTP redirects; the bearer key must not leak to another endpoint."""

    def process_redirect(self, exc):
        return exc


def ssl_context(insecure: bool, ca_bundle: str | None = None) -> ssl.SSLContext:
    """Return a TLS context, optionally trusting roots from a PEM bundle."""
    if insecure and ca_bundle is not None:
        raise ValueError("--insecure and --ca-bundle are mutually exclusive")
    try:
        ctx = ssl.create_default_context(cafile=ca_bundle)
    except (OSError, ValueError) as exc:
        if ca_bundle is None:
            raise
        raise ValueError("Unable to load CA bundle (expected a readable PEM file)") from exc
    if insecure:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def filtered(pairs, extra_block):
    """Filter HTTP header pairs, honouring Connection: X nominations and X-Forwarded-*."""
    lower = [(k.lower(), v) for k, v in pairs]
    nominated = {
        part.strip().lower()
        for k, v in lower
        if k == "connection"
        for part in v.split(",")
    }
    return [
        (k, v)
        for k, v in lower
        if k not in extra_block and k not in nominated and not k.startswith("x-forwarded-")
    ]


def validate_endpoint(url: str) -> None:
    parsed = urlsplit(url)
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
        or not (
            parsed.scheme == "wss"
            or (parsed.scheme == "ws" and parsed.hostname in LOOPBACK)
        )
    ):
        raise ValueError(
            "Use wss:// for WeKnowDB (ws:// only on loopback), without credentials or query"
        )


def validate_target(url: str) -> httpx.URL:
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise ValueError(f"Invalid target URL: {exc}") from exc
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Target must be an http(s) URL")
    if parsed.userinfo:
        raise ValueError("Target must not embed credentials")
    if parsed.fragment:
        raise ValueError("Target must not include a fragment")
    return parsed


def validate_request(method: str, path: str, read_only: bool) -> None:
    allowed = {"GET", "HEAD"} if read_only else {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"}
    if (
        method not in allowed
        or not path.startswith("/")
        or path.startswith("//")
        or "\\" in path
        or "#" in path
        or PATH_UNSAFE_RE.search(path)
    ):
        raise ValueError("Invalid request")


def encode_json(obj, limit: int) -> str:
    payload = json.dumps(obj, separators=(",", ":"))
    if len(payload) > limit:
        raise ValueError("Message too large")
    return payload
