<div align="center">

<img src="docs/assets/banner.png" alt="wkconnector" width="720" />

**Reverse HTTP connector for WeKnowDB.**

Expose a local HTTP service to a WeKnowDB graph over a single outbound WebSocket.

[![GitHub release](https://img.shields.io/github/v/release/relev-ai/wkconnector?color=50F9D4&label=release&style=flat-square)](https://github.com/relev-ai/wkconnector/releases)
[![Test](https://github.com/relev-ai/wkconnector/actions/workflows/test.yml/badge.svg)](https://github.com/relev-ai/wkconnector/actions/workflows/test.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/ghcr.io-relev--ai%2Fwkconnector-2496ED?style=flat-square&logo=docker&logoColor=white)](https://ghcr.io/relev-ai/wkconnector)
[![License](https://img.shields.io/badge/license-Apache%202.0-50F9D4?style=flat-square)](LICENSE)

</div>

---

## Table of contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Wire protocol](#wire-protocol)
- [Development](#development)
- [Contributing](#contributing)
- [License](#license)

## What it does

`wkconnector` runs next to any HTTP-speaking service you want to expose to a WeKnowDB
graph. It opens an outbound WebSocket to your WeKnowDB instance, forwards HTTP requests
that a graph node sends to `connector://<id>/...`, and returns the response. Because the
connection is outbound, it works behind NAT and restrictive firewalls without an
inbound port.

Register a connector in Studio (**Connectors** panel) to obtain the URL and API key.

## Architecture

```mermaid
sequenceDiagram
    participant App as Your HTTP service
    participant C as wkconnector
    participant DB as WeKnowDB
    participant N as Graph node

    C->>DB: WebSocket connect (outbound)
    DB-->>C: ready
    N->>DB: call connector://<id>/health
    DB->>C: {type: request, id, method, path}
    C->>App: HTTP GET /health
    App-->>C: 200 {ok: true}
    C-->>DB: {type: response, id, status, body}
    DB-->>N: response to node
```

The connector is a transparent proxy between WeKnowDB and one local target. It strips
hop-by-hop headers before forwarding and reports local failures as an error envelope
(`upstream`, `timeout`, `busy`, `too_large`, `invalid`).

## Quick start

**Docker**

```bash
docker run -d \
  --name wkconnector \
  --restart unless-stopped \
  ghcr.io/relev-ai/wkconnector:latest \
  --url wss://your-weknowdb.com/connectors/<graph_id>/<connector_id> \
  --key YOUR_CONNECTOR_API_KEY \
  --target http://host.docker.internal:8080
```

**pip** (from source; package is not on PyPI yet — see [#4](https://github.com/relev-ai/wkconnector/issues/4))

```bash
pip install git+https://github.com/relev-ai/wkconnector.git
```

## Configuration

Every flag has an equivalent environment variable. Explicit flags take precedence.

| Flag | Env | Required | Default | Purpose |
|------|-----|----------|---------|---------|
| `--url` | `WK_URL` | yes | — | WeKnowDB connector WebSocket URL (`wss://...`) |
| `--key` | `WK_KEY` | yes | — | Connector API key from Studio |
| `--target` | `WK_TARGET` | yes | — | Local HTTP origin to proxy (e.g. `http://127.0.0.1:8080`) |
| `--insecure` | `WK_INSECURE` | no | off | Skip TLS verification (dev / self-signed only) |
| `--read-only` | `WK_READ_ONLY` | no | off | Only relay GET and HEAD requests |
| `--verbose` | `-` | no | off | Enable debug logging |

## Wire protocol

The connector speaks WeKnowDB Reverse HTTP v1 and v2. The handshake offers the `wkconnector.v2` WebSocket subprotocol: if the server accepts it the chunked dispatcher runs, otherwise the connector falls back to v1 with no operator action. The reference and AsyncAPI live in the WeKnowDB repo (`apps/backend/weknowdb_backend/connectors.py`).

- **Handshake**: WeKnowDB opens with `{"type":"ready","version":N,"name":"..."}`, N being the negotiated version. **Do not send a greeting first**; application-level JSON before `ready` closes the connection with `1007`.
- **Requests** (server to connector): `{"type":"request","id":...,"method":...,"path":...,"timeout":...,"headers":[[k,v],...],"body":"<base64>"}`. `id` is a 32-hex string, echoed back verbatim; `timeout` is seconds, capped at 3600.
- **Responses** (connector to server): `{"type":"response","id":...,"status":200..599,"headers":[[k,v],...],"body":"<base64>"}`. Local failures use `{"type":"error","id":...,"error":"upstream"|"timeout"|"too_large"|"invalid"|"busy"}`; an upstream 4xx or 5xx is a `response`, not an `error`.
- **v1** carries the whole body, Base64, in that single message: 8 MiB per body, 12 MiB per message, `too_large` beyond either.
- **v2** splits bodies into blocks of at most 256 KiB (pre-Base64), each acknowledged by sequence number in both directions: `request_ack`/`response_ack` against `request_chunk`+`request_end` and `response_chunk`+`response_end`. Out-of-sequence blocks are an `invalid` error. Messages stay under 512 KiB (the transport frame limit remains 12 MiB) and there is no cumulative body cap.
- **Cancellation** (v2): `{"type":"cancel","id":...}` stops that transfer and drops its later frames; other requests keep running.
- **Concurrency**: 8 in-flight requests per channel, `busy` beyond that, both versions.
- **Headers**: hop-by-hop, `X-Forwarded-*`, `Forwarded`, `X-Real-IP`, `X-Original-URL` and rewrite overrides are stripped both ways; `Accept-Encoding: identity` is sent and response bodies are decoded (`Content-Encoding` dropped, `Content-Length` recomputed).
- **Redirects**: not followed; the local origin is fixed by `--target`.
- **Reconnect**: exponential backoff 1 to 30 s; stop on close `1007` / `1008` or HTTP 4xx at handshake.

## Development

```bash
git clone https://github.com/relev-ai/wkconnector
cd wkconnector
python -m venv .venv && source .venv/bin/activate
pip install -e .
pip install -e '.[dev]'
python -m pytest tests/ -v
```

Build the image locally:

```bash
docker build -t wkconnector:dev .
docker run --rm wkconnector:dev --help
```

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). For security reports,
[`SECURITY.md`](SECURITY.md). This project follows the [Contributor
Covenant](CODE_OF_CONDUCT.md).

## License

Apache License 2.0 — see [LICENSE](LICENSE).
