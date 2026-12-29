"""Integration tests for the v2 dispatcher.

Every test drives the real ConnectorClient against an in-process WebSocket
server speaking v2 (or v1 when the subprotocol is refused) and an in-process
HTTP target backed by ThreadingHTTPServer.
"""
import asyncio
import base64
import contextlib
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from websockets.asyncio.server import serve as ws_serve
from websockets.exceptions import WebSocketException

from wkconnector.client import ConnectorClient
from wkconnector.common import BLOCK, SUBPROTOCOL_V2

# ------------------------------------------------------------------ HTTP target


class _TargetHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        body = self.server.body
        self.send_response(200)
        self.send_header("content-type", "application/octet-stream")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        view = memoryview(body)
        for i in range(0, len(body), 65536):
            self.wfile.write(view[i : i + 65536])

    def do_POST(self):
        length = int(self.headers.get("content-length", "0"))
        h = hashlib.sha256()
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 65536))
            h.update(chunk)
            remaining -= len(chunk)
        self.server.last_sha = h.hexdigest()
        self.server.last_len = length
        body = b"ok"
        self.send_response(200)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _start_target(body=b""):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _TargetHandler)
    httpd.body = body
    httpd.last_sha = None
    httpd.last_len = None
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


# ------------------------------------------------------------- WeKnowDB mock


class MockHub:
    """Minimal WS server that sends the appropriate `ready` and hands the
    accepted socket to `handler`. Used with `async with`."""

    def __init__(self, handler, select_v2=True):
        self.handler = handler
        self.select_v2 = select_v2
        self.server = None
        self.port = None
        self.connected = asyncio.Event()
        self.ws = None

    async def __aenter__(self):
        subprotocols = [SUBPROTOCOL_V2] if self.select_v2 else None
        self.server = await ws_serve(self._dispatch, "127.0.0.1", 0, subprotocols=subprotocols)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc):
        if self.ws is not None:
            with contextlib.suppress(WebSocketException):
                await self.ws.close()
        self.server.close()
        await self.server.wait_closed()

    @property
    def url(self):
        return f"ws://127.0.0.1:{self.port}/c"

    async def _dispatch(self, ws):
        self.ws = ws
        if ws.subprotocol == SUBPROTOCOL_V2:
            await ws.send(json.dumps({"type": "ready", "version": 2, "name": "test-team"}))
        else:
            await ws.send(json.dumps({"type": "ready", "version": 1, "name": "test-team"}))
        self.connected.set()
        with contextlib.suppress(Exception):
            await self.handler(ws)


async def _run_client(url, key, target, *, read_only=False):
    client = ConnectorClient(url, key, target, read_only=read_only)
    return asyncio.create_task(client.run())


def _rid(n):
    return f"{n:032x}"


async def _send_request_v2(ws, rid, method="GET", path="/", body=b"", timeout=15):
    await ws.send(json.dumps({
        "type": "request", "id": rid, "method": method, "path": path,
        "headers": [["host", "ignored"]], "timeout": timeout,
    }))


async def _wait_ack(ws, expect_type, rid, seq, timeout=5):
    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout))
    assert msg.get("type") == expect_type, msg
    assert msg.get("id") == rid, msg
    assert msg.get("seq") == seq, msg
    return msg


async def _send_upload(ws, rid, body):
    """Await initial request_ack(0), push chunks, send request_end."""
    await _wait_ack(ws, "request_ack", rid, 0)
    seq = 0
    for i in range(0, len(body), BLOCK):
        part = body[i : i + BLOCK]
        await ws.send(json.dumps({
            "type": "request_chunk", "id": rid, "seq": seq,
            "body": base64.b64encode(part).decode("ascii"),
        }))
        await _wait_ack(ws, "request_ack", rid, seq + 1)
        seq += 1
    await ws.send(json.dumps({
        "type": "request_end", "id": rid, "seq": seq, "size": len(body),
    }))


async def _read_response_v2(ws, rid, timeout=15):
    hdr = json.loads(await asyncio.wait_for(ws.recv(), timeout))
    assert hdr.get("type") == "response", hdr
    assert hdr.get("id") == rid, hdr
    chunks = bytearray()
    expected_seq = 0
    while True:
        m = json.loads(await asyncio.wait_for(ws.recv(), timeout))
        if m.get("type") == "response_end":
            assert m["id"] == rid
            assert m["size"] == len(chunks), (m["size"], len(chunks))
            return hdr["status"], hdr["headers"], bytes(chunks)
        if m.get("type") == "error":
            raise AssertionError(f"client reported error: {m}")
        assert m.get("type") == "response_chunk", m
        assert m.get("id") == rid
        assert m.get("seq") == expected_seq, m
        chunks.extend(base64.b64decode(m["body"], validate=True))
        await ws.send(json.dumps({
            "type": "response_ack", "id": rid, "seq": m["seq"] + 1,
        }))
        expected_seq += 1


async def _cancel_all(*tasks):
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


# ------------------------------------------------------------------ Handshake


@pytest.mark.asyncio
async def test_v2_handshake_and_small_get():
    payload = b"hola mundo"
    httpd, target = _start_target(body=payload)
    try:
        result = {}

        async def handler(ws):
            rid = _rid(1)
            await ws.send(json.dumps({
                "type": "request", "id": rid, "method": "GET", "path": "/hello",
                "headers": [], "timeout": 10,
            }))
            await _send_upload(ws, rid, b"")
            status, _hdr, body = await _read_response_v2(ws, rid)
            result["status"] = status
            result["body"] = body

        async with MockHub(handler, select_v2=True) as hub:
            task = await _run_client(hub.url, "k", target)
            try:
                await asyncio.wait_for(hub.connected.wait(), 3)
                assert hub.ws.subprotocol == SUBPROTOCOL_V2
                for _ in range(200):
                    if "body" in result:
                        break
                    await asyncio.sleep(0.05)
                assert result.get("body") == payload
                assert result.get("status") == 200
            finally:
                await _cancel_all(task)
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.asyncio
async def test_v1_fallback_when_server_rejects_subprotocol():
    payload = b"v1 fallback"
    httpd, target = _start_target(body=payload)
    try:
        result = {}

        async def handler(ws):
            assert ws.subprotocol is None
            rid = _rid(2)
            await ws.send(json.dumps({
                "type": "request", "id": rid, "method": "GET", "path": "/hello",
                "headers": [], "timeout": 10, "body": "",
            }))
            raw = await asyncio.wait_for(ws.recv(), 5)
            result["resp"] = json.loads(raw)

        async with MockHub(handler, select_v2=False) as hub:
            task = await _run_client(hub.url, "k", target)
            try:
                await asyncio.wait_for(hub.connected.wait(), 3)
                for _ in range(200):
                    if "resp" in result:
                        break
                    await asyncio.sleep(0.05)
                resp = result.get("resp", {})
                assert resp.get("type") == "response", resp
                assert resp.get("status") == 200
                assert base64.b64decode(resp["body"]) == payload
            finally:
                await _cancel_all(task)
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---------------------------------------------------------------- Multi-chunk


@pytest.mark.asyncio
async def test_v2_multi_chunk_upload_and_download():
    upload = bytes((i * 7) & 0xFF for i in range(BLOCK * 2 + 5))  # 512 KiB + 5 → 3 chunks
    download = bytes((i * 11) & 0xFF for i in range(BLOCK + 1024))  # ~257 KiB → 2 chunks
    httpd, target = _start_target(body=download)
    try:
        result = {}

        async def handler(ws):
            rid = _rid(3)
            await _send_request_v2(ws, rid, method="POST", path="/upload", body=upload, timeout=30)
            await _send_upload(ws, rid, upload)
            status, _hdr, body = await _read_response_v2(ws, rid, timeout=30)
            result["upload_status"] = status
            result["upload_response"] = body

            rid2 = _rid(4)
            await _send_request_v2(ws, rid2, method="GET", path="/big", timeout=30)
            await _send_upload(ws, rid2, b"")
            status2, _hdr2, body2 = await _read_response_v2(ws, rid2, timeout=30)
            result["download_status"] = status2
            result["download_sha"] = hashlib.sha256(body2).hexdigest()
            result["download_len"] = len(body2)

        async with MockHub(handler, select_v2=True) as hub:
            task = await _run_client(hub.url, "k", target)
            try:
                await asyncio.wait_for(hub.connected.wait(), 3)
                for _ in range(600):
                    if "download_sha" in result:
                        break
                    await asyncio.sleep(0.05)
                # Upload integrity (target actually saw all bytes, correct SHA).
                assert result.get("upload_status") == 200
                assert result.get("upload_response") == b"ok"
                assert httpd.last_len == len(upload)
                assert httpd.last_sha == hashlib.sha256(upload).hexdigest()
                # Download integrity (connector reassembled target bytes exactly).
                assert result.get("download_status") == 200
                assert result.get("download_sha") == hashlib.sha256(download).hexdigest()
                assert result.get("download_len") == len(download)
            finally:
                await _cancel_all(task)
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---------------------------------------------------------- Concurrency + busy


@pytest.mark.asyncio
async def test_v2_busy_at_concurrency_limit():
    httpd, target = _start_target(body=b"x")
    try:
        state = {"acked": set(), "errors": []}

        async def handler(ws):
            rids = [_rid(10 + i) for i in range(9)]
            for rid in rids:
                await ws.send(json.dumps({
                    "type": "request", "id": rid, "method": "GET", "path": "/",
                    "headers": [], "timeout": 10,
                }))
            done = set()
            deadline = time.monotonic() + 15
            while len(done) < len(rids) and time.monotonic() < deadline:
                try:
                    m = json.loads(await asyncio.wait_for(ws.recv(), 5))
                except TimeoutError:
                    break
                t = m.get("type")
                rid = m.get("id")
                if t == "error":
                    state["errors"].append((rid, m.get("error")))
                    done.add(rid)
                elif t == "request_ack":
                    state["acked"].add(rid)
                elif t == "response_chunk":
                    await ws.send(json.dumps({"type": "response_ack", "id": rid, "seq": m["seq"] + 1}))
                elif t == "response_end":
                    done.add(rid)
                elif t == "response":
                    pass
            state["done"] = done

        async with MockHub(handler, select_v2=True) as hub:
            task = await _run_client(hub.url, "k", target)
            try:
                await asyncio.wait_for(hub.connected.wait(), 3)
                for _ in range(600):
                    if "done" in state:
                        break
                    await asyncio.sleep(0.05)
                assert any(e == "busy" for _, e in state["errors"]), state["errors"]
            finally:
                await _cancel_all(task)
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---------------------------------------------------------------- Cancellation


@pytest.mark.asyncio
async def test_v2_cancel_mid_download():
    big = b"A" * (BLOCK * 4)
    httpd, target = _start_target(body=big)
    try:
        state = {"got": 0, "cancelled": False, "chunks_seen": 0}

        async def handler(ws):
            rid = _rid(20)
            await _send_request_v2(ws, rid, method="GET", path="/big")
            await _send_upload(ws, rid, b"")
            hdr = json.loads(await asyncio.wait_for(ws.recv(), 10))
            assert hdr["type"] == "response", hdr
            m = json.loads(await asyncio.wait_for(ws.recv(), 10))
            state["chunks_seen"] = 1
            state["got"] = len(base64.b64decode(m["body"], validate=True))
            await ws.send(json.dumps({"type": "cancel", "id": rid}))
            await asyncio.sleep(0.5)
            state["cancelled"] = True

        async with MockHub(handler, select_v2=True) as hub:
            task = await _run_client(hub.url, "k", target)
            try:
                await asyncio.wait_for(hub.connected.wait(), 3)
                for _ in range(400):
                    if state["cancelled"]:
                        break
                    await asyncio.sleep(0.05)
                assert state["cancelled"] is True
                assert state["chunks_seen"] >= 1
            finally:
                await _cancel_all(task)
    finally:
        httpd.shutdown()
        httpd.server_close()


# ------------------------------------------------------------------ Disconnect


@pytest.mark.asyncio
async def test_v2_disconnect_mid_transfer_does_not_hang():
    big = b"B" * (BLOCK * 4)
    httpd, target = _start_target(body=big)
    try:
        state = {"server_closed": False}

        async def handler(ws):
            rid = _rid(30)
            await _send_request_v2(ws, rid, method="GET", path="/big")
            await _send_upload(ws, rid, b"")
            hdr = json.loads(await asyncio.wait_for(ws.recv(), 10))
            assert hdr["type"] == "response", hdr
            await asyncio.wait_for(ws.recv(), 10)
            await ws.close(code=1011, reason="mid-transfer test")
            state["server_closed"] = True

        async with MockHub(handler, select_v2=True) as hub:
            task = await _run_client(hub.url, "k", target)
            try:
                await asyncio.wait_for(hub.connected.wait(), 3)
                for _ in range(400):
                    if state["server_closed"]:
                        break
                    await asyncio.sleep(0.05)
                await asyncio.sleep(0.3)
                assert not task.done() or task.exception() is None
            finally:
                await _cancel_all(task)
    finally:
        httpd.shutdown()
        httpd.server_close()


# -------------------------------------------------------- Big transfer (slow)


MIB = 1024 * 1024


@pytest.mark.slow
@pytest.mark.asyncio
async def test_v2_100_mib_roundtrip():
    """100 MiB in both directions with SHA-256 integrity. Skipped by default."""
    seed = bytes((i * 31) & 0xFF for i in range(4 * MIB))
    big = seed * 25  # 100 MiB
    del seed
    expected = hashlib.sha256(big).hexdigest()
    httpd, target = _start_target(body=big)
    try:
        state = {}

        async def handler(ws):
            rid = _rid(40)
            await _send_request_v2(ws, rid, method="POST", path="/upload", body=big, timeout=180)
            await _send_upload(ws, rid, big)
            status, _hdr, body = await _read_response_v2(ws, rid, timeout=60)
            state["post_status"] = status
            state["post_response"] = body

            rid2 = _rid(41)
            await _send_request_v2(ws, rid2, method="GET", path="/big", timeout=180)
            await _send_upload(ws, rid2, b"")
            status2, _hdr2, body2 = await _read_response_v2(ws, rid2, timeout=180)
            state["get_status"] = status2
            state["get_sha"] = hashlib.sha256(body2).hexdigest()
            state["get_len"] = len(body2)

        async with MockHub(handler, select_v2=True) as hub:
            task = await _run_client(hub.url, "k", target)
            try:
                await asyncio.wait_for(hub.connected.wait(), 3)
                deadline = time.monotonic() + 240
                while "get_sha" not in state and time.monotonic() < deadline:
                    await asyncio.sleep(0.5)
                assert state.get("post_status") == 200
                assert state.get("post_response") == b"ok"
                assert httpd.last_sha == expected
                assert httpd.last_len == len(big)
                assert state.get("get_status") == 200
                assert state.get("get_len") == len(big)
                assert state.get("get_sha") == expected
            finally:
                await _cancel_all(task)
    finally:
        httpd.shutdown()
        httpd.server_close()
