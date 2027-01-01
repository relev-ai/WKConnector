"""WeKnowDB Reverse HTTP v2 dispatcher (chunked, per-chunk ACK)."""
import asyncio
import base64
import json
import logging
import tempfile

import httpx
from websockets.exceptions import ConnectionClosed

from wkconnector.common import (
    BLOCK,
    BLOCKED,
    HOP,
    MAX_CONCURRENT,
    MAX_MESSAGE_V2,
    REQUEST_ID_RE,
    filtered,
    validate_request,
)

logger = logging.getLogger("wkconnector")


async def serve(ws, target, insecure: bool, read_only: bool, *, tls_context=None) -> None:
    """Run the v2 dispatch loop. Assumes `ready` was already consumed and validated."""
    jobs = {}

    async def run(req, inbox):
        try:
            await _serve_one(ws, target, insecure, read_only, req, inbox, tls_context=tls_context)
        except asyncio.CancelledError:
            pass
        finally:
            jobs.pop(req["id"], None)

    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                logger.warning("Non-JSON v2 message; ignoring")
                continue
            rid = msg.get("id")
            kind = msg.get("type")
            if not rid or not REQUEST_ID_RE.fullmatch(rid):
                logger.warning("v2 message with invalid id (type=%s); ignoring", kind)
                continue
            if kind == "request":
                if rid in jobs:
                    logger.warning("Duplicate v2 request id %s; ignoring", rid)
                    continue
                if len(jobs) >= MAX_CONCURRENT:
                    await _send(ws, rid, "error", error="busy")
                    continue
                inbox = asyncio.Queue(maxsize=2)
                jobs[rid] = (asyncio.create_task(run(msg, inbox)), inbox)
            elif rid in jobs:
                task, inbox = jobs[rid]
                if kind == "cancel":
                    task.cancel()
                    jobs.pop(rid, None)
                else:
                    try:
                        inbox.put_nowait(msg)
                    except asyncio.QueueFull:
                        logger.warning("v2 inbox overflow id=%s type=%s; dropping", rid, kind)
            # else: message for an id that finished or was cancelled; drop silently.
    finally:
        active = list(jobs.values())
        for task, _ in active:
            task.cancel()
        await asyncio.gather(*(t for t, _ in active), return_exceptions=True)


async def _send(ws, rid: str, kind: str, **fields):
    payload = json.dumps({"type": kind, "id": rid, **fields}, separators=(",", ":"))
    if len(payload) > MAX_MESSAGE_V2:
        raise ValueError("Message too large")
    await ws.send(payload)


async def _receive_upload(ws, rid: str, inbox, file) -> int:
    """Receive request_chunk messages until request_end. Return total bytes written."""
    seq = size = 0
    while True:
        await _send(ws, rid, "request_ack", seq=seq)
        msg = await inbox.get()
        if msg.get("seq") != seq:
            raise ValueError("Upload out of sequence")
        kind = msg.get("type")
        if kind == "request_end":
            if msg.get("size") != size:
                raise ValueError("Incomplete upload")
            await asyncio.to_thread(file.seek, 0)
            return size
        if kind != "request_chunk":
            raise ValueError(f"Expected request_chunk, got {kind}")
        part = base64.b64decode(msg.get("body", ""), validate=True)
        if not 0 < len(part) <= BLOCK:
            raise ValueError("Invalid chunk size")
        await asyncio.to_thread(file.write, part)
        size += len(part)
        seq += 1


async def _serve_one(ws, target, insecure, read_only, req, inbox, *, tls_context=None):
    rid = req.get("id", "?")
    method = str(req.get("method", "?")).upper()
    path = str(req.get("path", "?"))
    reason = None
    try:
        validate_request(method, path, read_only)

        headers = filtered(req.get("headers", []), BLOCKED)
        headers.append(("accept-encoding", "identity"))
        url = target.copy_with(raw_path=path.encode("ascii"))
        timeout = min(float(req.get("timeout", 120.0)), 3600.0)

        async with asyncio.timeout(timeout), httpx.AsyncClient(
            timeout=timeout, trust_env=False, follow_redirects=False, verify=tls_context if tls_context is not None else not insecure
        ) as client:
            with tempfile.SpooledTemporaryFile(max_size=1024 * 1024) as upload:
                size = await _receive_upload(ws, rid, inbox, upload)

                async def parts():
                    while True:
                        data = await asyncio.to_thread(upload.read, BLOCK)
                        if not data:
                            break
                        yield data

                if size:
                    headers.append(("content-length", str(size)))
                async with client.stream(
                    method, url, headers=headers, content=parts() if size else b""
                ) as response:
                    strip = set(HOP) | {"content-encoding"}
                    if "content-encoding" in response.headers:
                        strip.add("content-length")
                    await _send(
                        ws, rid, "response",
                        status=response.status_code,
                        headers=filtered(response.headers.multi_items(), strip),
                    )
                    seq = total = 0
                    async for part in response.aiter_bytes(chunk_size=BLOCK):
                        if not part:
                            continue
                        await _send(
                            ws, rid, "response_chunk",
                            seq=seq, body=base64.b64encode(part).decode("ascii"),
                        )
                        seq += 1
                        total += len(part)
                        ack = await inbox.get()
                        if ack.get("type") != "response_ack" or ack.get("seq") != seq:
                            raise ValueError("Wrong response ACK")
                    await _send(ws, rid, "response_end", seq=seq, size=total)
                    return
    except asyncio.CancelledError:
        raise
    except (TimeoutError, httpx.TimeoutException) as exc:
        logger.warning(
            "v2 %s %s (id=%s) timed out: %s", method, path, rid, exc or "deadline exceeded"
        )
        reason = "timeout"
    except (httpx.HTTPError, OSError) as exc:
        logger.warning(
            "v2 %s %s (id=%s) upstream failed: %s: %s",
            method, path, rid, type(exc).__name__, exc,
        )
        reason = "upstream"
    except (TypeError, KeyError, ValueError, AttributeError, httpx.InvalidURL) as exc:
        logger.warning(
            "v2 %s %s (id=%s) rejected: %s: %s",
            method, path, rid, type(exc).__name__, exc,
        )
        reason = "invalid"
    except ConnectionClosed:
        return
    try:
        await _send(ws, rid, "error", error=reason)
    except ConnectionClosed:
        pass
