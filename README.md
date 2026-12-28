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
hop-by-hop headers before forwarding and turns any local failure into a `502`.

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
| `--target` | `WK_TARGET` | no | `http://127.0.0.1:8080` | Local HTTP base URL to proxy to |
| `--timeout` | `WK_TIMEOUT` | no | `30` | Per-request timeout, seconds |

> Environment variables are the documented interface but the CLI does not read them
> yet — see issue [#2](https://github.com/relev-ai/wkconnector/issues/2).

## Wire protocol

The connector speaks a small JSON-over-WebSocket protocol, intentionally simple so a
reimplementation in another language is a weekend project.

**Connector → Server, on connect**

```json
{ "type": "ready" }
```

**Server → Connector**

```json
{
  "type": "request",
  "id": "<uuid>",
  "method": "POST",
  "path": "/v1/embeddings",
  "headers": { "content-type": "application/json" },
  "body": "{...}"
}
```

**Connector → Server**

```json
{
  "type": "response",
  "id": "<uuid>",
  "status": 200,
  "headers": { "content-type": "application/json" },
  "body": "{...}"
}
```

The connector strips `host`, `connection`, `transfer-encoding` and `keep-alive` before
forwarding. If the local call raises, the reply is `502` with the exception text in
`body`.

## Development

```bash
git clone https://github.com/relev-ai/wkconnector
cd wkconnector
python -m venv .venv && source .venv/bin/activate
pip install -e .
pip install pytest pytest-asyncio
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
