"""WeKnowDB Reverse HTTP v1 dispatcher (single-shot body)."""
import asyncio
import base64
import json
import logging

import httpx
from websockets.exceptions import ConnectionClosed

from wkconnector.common import (
    BLOCKED,
    HOP,
    MAX_BODY,
    MAX_CONCURRENT,
    MAX_MESSAGE_V1,
    REQUEST_ID_RE,
    filtered,
    validate_request,
)

logger = logging.getLogger("wkconnector")


async def serve(ws, target, insecure: bool, read_only: bool, *, tls_context=None) -> None:
    """Consume messages until close. Each request runs in its own task."""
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
                logger.warning("Invalid v1 request envelope; closing channel")
                await ws.close(code=1007, reason="invalid request envelope")
                return
            if len(tasks) >= MAX_CONCURRENT:
                await ws.send(json.dumps({"id": request["id"], "type": "error", "error": "busy"}))
                continue
            task = asyncio.create_task(_respond(ws, target, insecure, read_only, request, tls_context=tls_context))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _respond(ws, target, insecure, read_only, request, *, tls_context=None):
    rid = request.get("id", "?")
    method = str(request.get("method", "?")).upper()
    path = str(request.get("path", "?"))
    try:
        result = await _forward(target, insecure, read_only, request, tls_context=tls_context)
    except (TimeoutError, httpx.TimeoutException) as exc:
        logger.warning(
            "v1 %s %s (id=%s) timed out: %s", method, path, rid, exc or "deadline exceeded"
        )
        result = {"type": "error", "error": "timeout"}
    except (httpx.HTTPError, OSError) as exc:
        logger.warning(
            "v1 %s %s (id=%s) upstream failed: %s: %s",
            method, path, rid, type(exc).__name__, exc,
        )
        result = {"type": "error", "error": "upstream"}
    except (KeyError, ValueError, TypeError, AttributeError, httpx.InvalidURL) as exc:
        logger.warning(
            "v1 %s %s (id=%s) rejected: %s: %s",
            method, path, rid, type(exc).__name__, exc,
        )
        result = {"type": "error", "error": "invalid"}
    payload = json.dumps({"id": rid, **result})
    if len(payload) > MAX_MESSAGE_V1:
        payload = json.dumps({"id": rid, "type": "error", "error": "too_large"})
    try:
        await ws.send(payload)
    except ConnectionClosed:
        pass


async def _forward(target, insecure, read_only, request, *, tls_context=None):
    method = request["method"].upper()
    path = request["path"]
    validate_request(method, path, read_only)

    content = base64.b64decode(request.get("body", ""), validate=True)
    if len(content) > MAX_BODY:
        return {"type": "error", "error": "too_large"}

    headers = filtered(request.get("headers", []), BLOCKED)
    headers.append(("accept-encoding", "identity"))
    timeout = min(float(request.get("timeout", 120.0)), 3600.0)
    url = target.copy_with(raw_path=path.encode("ascii"))

    async with (
        asyncio.timeout(timeout),
        httpx.AsyncClient(
            timeout=timeout, trust_env=False, follow_redirects=False, verify=tls_context if tls_context is not None else not insecure
        ) as client,
        client.stream(method, url, headers=headers, content=content) as response,
    ):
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
            "headers": filtered(response.headers.multi_items(), strip),
            "body": base64.b64encode(bytes(data)).decode("ascii"),
        }
