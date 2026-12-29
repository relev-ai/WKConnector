"""Core connector: WebSocket tunnel + HTTP reverse proxy (WeKnowDB Reverse HTTP v1)."""
import asyncio
import base64
import json
import logging
import re
import ssl
from urllib.parse import urlsplit

import httpx
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

logger = logging.getLogger("wkconnector")

MAX_BODY = 8 * 1024 * 1024
MAX_MESSAGE = 12 * 1024 * 1024
MAX_CONCURRENT = 8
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


class _DirectConnect(ws_connect):
    """Never follow HTTP redirects; the bearer key must not leak to another endpoint."""

    def process_redirect(self, exc):
        return exc


def _ssl_context(insecure: bool) -> ssl.SSLContext:
    """Return an SSLContext for wss:// connections.

    Default behaviour verifies certificates. When ``insecure`` is truthy the context
    disables hostname check and certificate verification. Never returns ``None``;
    for ``ws://`` (plaintext) URLs the caller must omit the ``ssl`` argument.
    """
    ctx = ssl.create_default_context()
    if insecure:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _filtered(pairs, extra_block):
    """Filter HTTP headers, honouring ``Connection: X`` nominations and X-Forwarded-*."""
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


def _validate_endpoint(url: str) -> None:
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


def _validate_target(url: str) -> httpx.URL:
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


class ConnectorClient:
    """Maintains a WebSocket connection to WeKnowDB and forwards HTTP requests locally."""

    def __init__(
        self,
        connector_url: str,
        api_key: str,
        target_url: str,
        insecure: bool = False,
        read_only: bool = False,
    ):
        _validate_endpoint(connector_url)
        self.connector_url = connector_url
        self.api_key = api_key
        self.target = _validate_target(target_url)
        self.insecure = insecure
        self.read_only = read_only

    async def run(self) -> None:
        """Reconnect with exponential backoff. Stop on fatal protocol/auth errors."""
        delay = 1
        while True:
            try:
                await self._session()
                delay = 1
            except InvalidStatus as exc:
                if exc.response.status_code < 500:
                    logger.error(
                        "Connection refused with HTTP %d. Check URL, key, connector state and duplicate sessions.",
                        exc.response.status_code,
                    )
                    return
            except ConnectionClosed as exc:
                if exc.rcvd and exc.rcvd.code in (1007, 1008):
                    logger.error(
                        "WeKnowDB closed the channel with code %d. Check connector status and key.",
                        exc.rcvd.code,
                    )
                    return
            except (OSError, WebSocketException, TimeoutError) as exc:
                logger.warning("Connection lost: %s. Reconnecting in %ds...", exc, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def _session(self) -> None:
        logger.info("Connecting to %s...", self.connector_url)
        kwargs = {
            "additional_headers": {"Authorization": f"Bearer {self.api_key}"},
            "proxy": None,
            "max_size": MAX_MESSAGE,
            "compression": None,
        }
        if self.connector_url.startswith("wss://"):
            kwargs["ssl"] = _ssl_context(self.insecure)
        async with _DirectConnect(self.connector_url, **kwargs) as ws:
            try:
                async with asyncio.timeout(10):
                    hello = json.loads(await ws.recv())
            except (asyncio.TimeoutError, json.JSONDecodeError) as exc:
                raise ValueError("Did not receive a valid `ready` greeting from WeKnowDB") from exc
            if hello.get("type") != "ready" or hello.get("version") != 1:
                raise ValueError(f"Unsupported connector protocol: {hello}")
            logger.info("Connected to %r. Waiting for requests.", hello.get("name"))

            tasks: set = set()
            try:
                async for raw in ws:
                    try:
                        request = json.loads(raw)
                    except json.JSONDecodeError:
                        logger.warning("Received non-JSON message; ignoring")
                        continue
                    if (
                        request.get("type") != "request"
                        or not REQUEST_ID_RE.fullmatch(request.get("id", ""))
                    ):
                        logger.warning("Invalid request envelope; closing channel")
                        await ws.close(code=1007, reason="invalid request envelope")
                        return
                    if len(tasks) >= MAX_CONCURRENT:
                        await ws.send(json.dumps({"id": request["id"], "type": "error", "error": "busy"}))
                        continue
                    task = asyncio.create_task(self._respond(ws, request))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
            finally:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    async def _respond(self, ws, request: dict) -> None:
        request_id = request["id"]
        try:
            result = await self._forward(request)
        except (TimeoutError, asyncio.TimeoutError, httpx.TimeoutException):
            result = {"type": "error", "error": "timeout"}
        except (httpx.HTTPError, OSError):
            result = {"type": "error", "error": "upstream"}
        except (KeyError, ValueError, TypeError, AttributeError, httpx.InvalidURL):
            result = {"type": "error", "error": "invalid"}
        payload = json.dumps({"id": request_id, **result})
        if len(payload) > MAX_MESSAGE:
            payload = json.dumps({"id": request_id, "type": "error", "error": "too_large"})
        try:
            await ws.send(payload)
        except ConnectionClosed:
            pass

    async def _forward(self, request: dict) -> dict:
        method = request["method"].upper()
        path = request["path"]
        allowed = {"GET", "HEAD"} if self.read_only else {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"}
        if (
            method not in allowed
            or not path.startswith("/")
            or path.startswith("//")
            or "\\" in path
            or "#" in path
            or PATH_UNSAFE_RE.search(path)
        ):
            return {"type": "error", "error": "invalid"}

        content = base64.b64decode(request.get("body", ""), validate=True)
        if len(content) > MAX_BODY:
            return {"type": "error", "error": "too_large"}

        headers = _filtered(request.get("headers", []), BLOCKED)
        headers.append(("accept-encoding", "identity"))
        timeout = min(float(request.get("timeout", 120.0)), 3600.0)
        url = self.target.copy_with(raw_path=path.encode("ascii"))

        async with asyncio.timeout(timeout), httpx.AsyncClient(
            timeout=timeout, trust_env=False, follow_redirects=False, verify=not self.insecure
        ) as client:
            async with client.stream(method, url, headers=headers, content=content) as response:
                data = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    if len(data) + len(chunk) > MAX_BODY:
                        return {"type": "error", "error": "too_large"}
                    data.extend(chunk)
                strip = set(HOP) | {"content-encoding"}
                if "content-encoding" in response.headers:
                    strip.add("content-length")
                return {
                    "type": "response",
                    "status": response.status_code,
                    "headers": _filtered(response.headers.multi_items(), strip),
                    "body": base64.b64encode(bytes(data)).decode("ascii"),
                }
