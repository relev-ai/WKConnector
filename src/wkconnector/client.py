"""Core connector: WebSocket tunnel + HTTP reverse proxy."""
import asyncio
import json
import logging
import os

import httpx
import websockets

logger = logging.getLogger("wkconnector")


def _env_or(flag_val, env_name, default=None):
    """Prefer explicit flag, then env var, then default."""
    if flag_val is not None and flag_val != "":
        return flag_val
    return os.environ.get(env_name, default)


class ConnectorClient:
    """Maintains a WebSocket connection to WeKnowDB and forwards HTTP requests locally."""

    def __init__(self, connector_url: str, api_key: str, target_url: str, request_timeout: float = 30.0):
        self.connector_url = connector_url
        self.api_key = api_key
        self.target_url = target_url.rstrip("/")
        self.request_timeout = request_timeout
        self._http = httpx.AsyncClient(timeout=request_timeout, follow_redirects=True)

    async def run(self):
        """Connect and loop with exponential backoff reconnect."""
        backoff = 1
        while True:
            try:
                await self._session()
                backoff = 1
            except (websockets.ConnectionClosed, OSError) as e:
                logger.warning("Connection lost: %s. Reconnecting in %ds...", e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)

    async def _session(self):
        logger.info("Connecting to %s...", self.connector_url)
        headers = {"Authorization": f"Bearer {self.api_key}"}

        async with websockets.connect(self.connector_url, additional_headers=headers) as ws:
            logger.info("Connected. Waiting for requests.")
            await ws.send(json.dumps({"type": "ready"}))

            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    logger.warning("Received non-JSON message")
                    continue

                if msg.get("type") == "request":
                    asyncio.create_task(self._handle_request(ws, msg))
                elif msg.get("type") == "ping":
                    await ws.send(json.dumps({"type": "pong"}))

    async def _handle_request(self, ws, msg: dict):
        request_id = msg["id"]
        method = msg.get("method", "GET").upper()
        path = msg.get("path", "/")
        headers = msg.get("headers", {})
        body = msg.get("body")

        # Strip hop-by-hop headers
        for h in ("host", "connection", "transfer-encoding", "keep-alive"):
            headers.pop(h, None)
            headers.pop(h.title(), None)

        url = f"{self.target_url}{path}"
        logger.info("%s -> %s %s", request_id[:8], method, url)

        try:
            response = await self._http.request(
                method=method,
                url=url,
                headers=headers,
                content=body.encode() if body else None,
            )
            resp_msg = {
                "type": "response",
                "id": request_id,
                "status": response.status_code,
                "headers": dict(response.headers),
                "body": response.text,
            }
        except Exception as e:
            logger.error("%s -> Error: %s", request_id[:8], e)
            resp_msg = {
                "type": "response",
                "id": request_id,
                "status": 502,
                "headers": {"content-type": "text/plain"},
                "body": f"Connector error: {e}",
            }

        try:
            await ws.send(json.dumps(resp_msg))
            logger.info("%s <- %d", request_id[:8], resp_msg["status"])
        except websockets.ConnectionClosed:
            logger.warning("%s -> Could not send response (closed)", request_id[:8])

    async def close(self):
        await self._http.aclose()
