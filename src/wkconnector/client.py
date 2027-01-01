"""Reconnect loop and v1/v2 protocol negotiation.

The WebSocket handshake offers the `wkconnector.v2` subprotocol. If the server
selects it (echoes the header), the connector validates `ready.version == 2` and
runs the chunked dispatcher. Otherwise it falls back transparently to v1 with
`ready.version == 1`.
"""
import asyncio
import contextlib
import json
import logging
import signal

from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from wkconnector import v1, v2
from wkconnector.common import (
    BLOCKED,
    MAX_WS_MESSAGE,
    SUBPROTOCOL_V2,
    DirectConnect,
    filtered,
    ssl_context,
    validate_endpoint,
    validate_target,
)

# Backwards-compat aliases (referenced by existing tests and downstream users).
_BLOCKED = BLOCKED
_filtered = filtered
_ssl_context = ssl_context
_validate_endpoint = validate_endpoint
_validate_target = validate_target

logger = logging.getLogger("wkconnector")


class ConnectorClient:
    """Reconnect loop and protocol dispatcher (v1 or v2 per negotiation)."""

    def __init__(
        self,
        connector_url: str,
        api_key: str,
        target_url: str,
        insecure: bool = False,
        read_only: bool = False,
        ca_bundle: str | None = None,
    ):
        validate_endpoint(connector_url)
        self.connector_url = connector_url
        self.api_key = api_key
        self.target = validate_target(target_url)
        self.insecure = insecure
        self.read_only = read_only
        # Validate once, before entering the reconnect loop. Reuse the same
        # verified context for the WebSocket and HTTPS forwarding.
        self.tls_context = ssl_context(insecure, ca_bundle) if ca_bundle is not None else None

    async def _forward(self, *args, **kwargs):
        """Backwards-compat shim: pre-split tests call this as an instance
        method. The logic now lives in wkconnector.v1._forward as a module
        function. Bridge both call shapes here."""
        try:
            if len(args) == 1 and not kwargs:
                return await v1._forward(
                    self.target, self.insecure, self.read_only, args[0],
                    tls_context=self.tls_context,
                )
            return await v1._forward(*args, **kwargs)
        except ValueError:
            return {"type": "error", "error": "invalid"}

    @staticmethod
    async def _close_on_stop(ws, stop) -> None:
        """Close the connection cleanly once a shutdown has been requested."""
        try:
            await stop.wait()
        except asyncio.CancelledError:
            return
        with contextlib.suppress(Exception):
            await ws.close(code=1001, reason="connector shutdown")

    async def run(self) -> None:
        """Reconnect with exponential backoff. Stop on fatal errors or on signal."""
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(NotImplementedError, RuntimeError):
                loop.add_signal_handler(sig, stop.set)

        delay = 1
        while not stop.is_set():
            try:
                await self._session(stop)
                delay = 1
            except InvalidStatus as exc:
                if exc.response.status_code < 500:
                    logger.error(
                        "Connection refused with HTTP %d. Check URL, key, connector state and duplicate sessions.",
                        exc.response.status_code,
                    )
                    return
            except ConnectionClosed as exc:
                if exc.rcvd and exc.rcvd.code in (1007, 1008, 1009):
                    logger.error(
                        "WeKnowDB closed the channel with code %d. Check connector status and key.",
                        exc.rcvd.code,
                    )
                    return
            except (OSError, WebSocketException, TimeoutError) as exc:
                if stop.is_set():
                    break
                logger.warning("Connection lost: %s. Reconnecting in %ds...", exc, delay)
            if stop.is_set():
                break
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=delay)
            delay = min(delay * 2, 30)
        logger.info("Shutting down.")

    async def _session(self, stop=None) -> None:
        if stop is None:
            stop = asyncio.Event()
        if stop.is_set():
            return
        logger.info("Connecting to %s...", self.connector_url)
        kwargs = {
            "additional_headers": {"Authorization": f"Bearer {self.api_key}"},
            "proxy": None,
            "max_size": MAX_WS_MESSAGE,
            "compression": None,
            "subprotocols": [SUBPROTOCOL_V2],
            "close_timeout": 2,
        }
        if self.connector_url.startswith("wss://"):
            kwargs["ssl"] = self.tls_context or ssl_context(self.insecure)
        async with DirectConnect(self.connector_url, **kwargs) as ws:
            stopper = asyncio.create_task(self._close_on_stop(ws, stop))
            try:
                negotiated = ws.subprotocol
                hello = await _await_ready(ws, negotiated)
                name = hello.get("name")
                if negotiated == SUBPROTOCOL_V2:
                    logger.info("Connected to %r using %s (chunked).", name, SUBPROTOCOL_V2)
                    await v2.serve(ws, self.target, self.insecure, self.read_only,
                                   tls_context=self.tls_context)
                else:
                    logger.info("Connected to %r using Reverse HTTP v1.", name)
                    await v1.serve(ws, self.target, self.insecure, self.read_only,
                                   tls_context=self.tls_context)
            finally:
                stopper.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await stopper

async def _await_ready(ws, negotiated):
    try:
        async with asyncio.timeout(10):
            hello = json.loads(await ws.recv())
    except (TimeoutError, json.JSONDecodeError) as exc:
        raise ValueError("Did not receive a valid `ready` greeting from WeKnowDB") from exc
    expected_version = 2 if negotiated == SUBPROTOCOL_V2 else 1
    if hello.get("type") != "ready" or hello.get("version") != expected_version:
        raise ValueError(
            f"Unexpected handshake: subprotocol={negotiated!r}, hello={hello!r}"
        )
    return hello
