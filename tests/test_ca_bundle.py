"""Synthetic private CA exercises for both connector protocols."""
import asyncio
import base64
import json
import shutil
import ssl
import subprocess
import sys

import pytest
from websockets.asyncio.server import serve

from wkconnector import cli
from wkconnector.client import ConnectorClient, _ssl_context
from wkconnector.common import SUBPROTOCOL_V2
from tests.test_v2 import _start_target, _send_upload, _read_response_v2


@pytest.fixture(scope="module")
def private_ca(tmp_path_factory):
    if not shutil.which("openssl"):
        pytest.skip("openssl is required to generate temporary TLS certificates")
    path = tmp_path_factory.mktemp("private-ca")
    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=path, check=True, capture_output=True)
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
            "-subj", "/CN=WKConnector temporary test CA", "-keyout", "ca.key",
            "-out", "ca.pem", "-addext", "basicConstraints=critical,CA:TRUE")
    openssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
            "-keyout", "server.key", "-out", "server.csr")
    (path / "extensions.cnf").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n"
    )
    openssl("x509", "-req", "-in", "server.csr", "-CA", "ca.pem", "-CAkey",
            "ca.key", "-CAcreateserial", "-days", "2", "-out", "server.pem",
            "-extfile", "extensions.cnf")
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(path / "server.pem", path / "server.key")
    return path / "ca.pem", server


def test_ca_loaded_and_hostname_verification_kept(private_ca):
    ca, _ = private_ca
    context = _ssl_context(False, str(ca))
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    assert ssl.PEM_cert_to_DER_cert(ca.read_text()) in context.get_ca_certs(binary_form=True)


@pytest.mark.parametrize("bundle", ["missing", "invalid"])
def test_invalid_bundle_fails_before_connect(tmp_path, bundle):
    path = tmp_path / "ca.pem"
    if bundle == "invalid":
        path.write_text("not a PEM certificate")
    with pytest.raises(ValueError, match="CA bundle"):
        ConnectorClient("wss://localhost/c", "test", "https://localhost", ca_bundle=str(path))


def test_client_rejects_insecure_with_bundle(private_ca):
    ca, _ = private_ca
    with pytest.raises(ValueError, match="mutually exclusive"):
        ConnectorClient("wss://localhost/c", "test", "https://localhost",
                        insecure=True, ca_bundle=str(ca))


@pytest.mark.parametrize("use_flag", [False, True])
def test_cli_reads_ca_bundle(monkeypatch, private_ca, use_flag):
    ca, _ = private_ca
    seen = {}
    class FakeClient:
        def __init__(self, **kwargs):
            seen.update(kwargs)
        async def run(self):
            pass
    monkeypatch.setattr(cli, "ConnectorClient", FakeClient)
    monkeypatch.delenv("WK_INSECURE", raising=False)
    monkeypatch.setenv("WK_CA_BUNDLE", "overridden" if use_flag else str(ca))
    args = ["wkconnect", "--url", "wss://localhost/c", "--key", "synthetic",
            "--target", "https://localhost"]
    if use_flag:
        args += ["--ca-bundle", str(ca)]
    monkeypatch.setattr(sys, "argv", args)
    cli.main()
    assert seen["ca_bundle"] == str(ca)
    assert not seen["insecure"]


@pytest.mark.parametrize("insecure_env", [False, True])
def test_cli_rejects_combined_flags_and_env(monkeypatch, private_ca, capsys, insecure_env):
    ca, _ = private_ca
    async def must_not_run(self):
        pytest.fail("conflicting TLS configuration reached run")
    monkeypatch.setattr(ConnectorClient, "run", must_not_run)
    monkeypatch.setenv("WK_CA_BUNDLE", str(ca))
    monkeypatch.setenv("WK_INSECURE", "1" if insecure_env else "0")
    args = ["wkconnect", "--url", "wss://localhost/c", "--key", "synthetic",
            "--target", "https://localhost"]
    if not insecure_env:
        args.append("--insecure")
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 2
    assert "mutually exclusive" in capsys.readouterr().err


@pytest.mark.asyncio
@pytest.mark.parametrize("v2", [False, True])
async def test_real_private_ca_websocket_and_https(private_ca, v2):
    ca, server_context = private_ca
    payload = b"verified private CA"
    httpd, target = _start_target(body=payload)
    # Restart the listener with TLS before using it.
    httpd.shutdown()
    httpd.socket = server_context.wrap_socket(httpd.socket, server_side=True)
    import threading
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    done = asyncio.get_running_loop().create_future()
    async def handler(ws):
        try:
            assert ws.request.headers["Authorization"] == "Bearer synthetic"
            await ws.send(json.dumps({"type": "ready", "version": 2 if v2 else 1}))
            rid = "e" * 32
            await ws.send(json.dumps({"type": "request", "id": rid, "method": "GET",
                                      "path": "/health", "headers": [], "body": ""}))
            if v2:
                await _send_upload(ws, rid, b"")
                status, _, body = await _read_response_v2(ws, rid)
            else:
                response = json.loads(await asyncio.wait_for(ws.recv(), 5))
                assert response["type"] == "response"
                status, body = response["status"], base64.b64decode(response["body"])
            assert (status, body) == (200, payload)
            done.set_result(None)
        except Exception as exc:
            if not done.done():
                done.set_exception(exc)
            raise
    try:
        async with serve(handler, "127.0.0.1", 0, ssl=server_context,
                         subprotocols=[SUBPROTOCOL_V2] if v2 else None) as hub:
            url = f"wss://127.0.0.1:{hub.sockets[0].getsockname()[1]}/c"
            target = target.replace("http://", "https://")
            # No CA must fail verification on the WebSocket, not silently trust it.
            default = ConnectorClient(url, "synthetic", target)
            with pytest.raises(ssl.SSLCertVerificationError):
                await asyncio.wait_for(default._session(), 5)
            client = ConnectorClient(url, "synthetic", target, ca_bundle=str(ca))
            session = asyncio.create_task(client._session())
            try:
                await asyncio.wait_for(done, 10)
            finally:
                session.cancel()
                await asyncio.gather(session, return_exceptions=True)
    finally:
        httpd.shutdown()
        httpd.server_close()
