<div align="center">

<img src="docs/assets/banner.png" alt="wkconnector" width="720" />

**Reverse HTTP connector for WeKnowDB.**

Expose any local HTTP service to a WeKnowDB graph over a single outbound WebSocket.
No inbound ports, no VPN, no public endpoint required.

[![GitHub release](https://img.shields.io/github/v/release/relev-ai/wkconnector?color=50F9D4&label=release&style=flat-square)](https://github.com/relev-ai/wkconnector/releases)
[![Test](https://img.shields.io/github/actions/workflow/status/relev-ai/wkconnector/test.yml?label=test&style=flat-square)](https://github.com/relev-ai/wkconnector/actions/workflows/test.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/ghcr.io-relev--ai%2Fwkconnector-2496ED?style=flat-square&logo=docker&logoColor=white)](https://ghcr.io/relev-ai/wkconnector)
[![License](https://img.shields.io/badge/license-MIT-50F9D4?style=flat-square)](LICENSE)

</div>

---

## Table of contents

- [What is this?](#what-is-this)
- [Features](#features)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Protocol](#protocol)
- [Development](#development)
- [Contributing](#contributing)
- [License](#license)

## What is this?

`wkconnector` runs on your laptop, a Kubernetes pod, a Raspberry Pi, or a locked-down
on-prem server. It opens a single **outbound** WebSocket to your WeKnowDB instance and
forwards HTTP requests arriving from that graph to any local HTTP service you point it
at \u2014 then streams the response back.

Nothing else on your network has to change. No firewall holes. No reverse proxy. No
DynDNS. Just one long-lived connection and you get full bidirectional HTTP.

It is the recommended way to plug an internal REST API, a localhost LLM server, a
PostgREST instance, a Prometheus endpoint, or any other HTTP-speaking service into a
WeKnowDB graph without exposing it to the Internet.

## Features

- **Zero inbound connectivity.** Connects exclusively via outbound WebSocket \u2014 works
  behind NAT, corporate firewalls, and IPv6-only networks.
- **Any HTTP service.** Works with any REST, GraphQL, gRPC-Web, or SSE endpoint.
- **Single binary / tiny Docker image.** ~30 MB image, non-root, Python 3.12-slim base.
- **Auto-reconnect.** Exponential backoff up to 60s \u2014 resilient to network blips
  and WeKnowDB restarts.
- **Config via flags or env vars.** Same behaviour in `docker run`, `systemd`, and K8s.
- **Batteries included.** Bearer-auth, hop-by-hop header sanitisation, and JSON
  message protocol documented here for third-party reimplementations.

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

Everything flows through that single WebSocket. From WeKnowDB's perspective, a
connector is just a base URL `connector://<id>`; from your service's perspective,
`wkconnector` is a plain local HTTP client.

## Quick start

### Docker

```bash
docker run -d \
  --name wkconnector \
  --restart unless-stopped \
  ghcr.io/relev-ai/wkconnector:latest \
  --url wss://your-weknowdb.com/connectors/<graph_id>/<connector_id> \
  --key YOUR_CONNECTOR_API_KEY \
  --target http://host.docker.internal:8080
```

### pip

```bash
pip install weknowdb-connector

wkconnect \
  --url wss://your-weknowdb.com/connectors/<graph_id>/<connector_id> \
  --key YOUR_CONNECTOR_API_KEY \
  --target http://localhost:8080
```

Register a connector in Studio (\u2192 **Connectors** panel) to obtain the URL and API key.

## Configuration

Every flag has an equivalent environment variable (recommended in Docker / K8s).

| Flag          | Env var       | Required | Default                        | Description                                    |
|---------------|---------------|----------|--------------------------------|------------------------------------------------|
| `--url`       | `WK_URL`      | yes      | \u2014                           | WeKnowDB connector WebSocket URL (`wss://…`)   |
| `--key`       | `WK_KEY`      | yes      | \u2014                           | Connector API key (from Studio)                |
| `--target`    | `WK_TARGET`   | no       | `http://127.0.0.1:8080`        | Local HTTP base URL to proxy to                |
| `--timeout`   | `WK_TIMEOUT`  | no       | `30`                           | Per-request timeout, in seconds                |

## Protocol

The wire format is JSON over WebSocket and is intentionally simple, so a connector
can be reimplemented in any language.

**Connector \u2192 Server (on connect)**

```json
{ "type": "ready" }
```

**Server \u2192 Connector (a request to forward)**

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

**Connector \u2192 Server (the reply)**

```json
{
  "type": "response",
  "id": "<uuid>",
  "status": 200,
  "headers": { "content-type": "application/json" },
  "body": "{...}"
}
```

Hop-by-hop headers (`host`, `connection`, `transfer-encoding`, `keep-alive`) are
stripped by the connector before forwarding. Errors from the local service produce a
`502` with the exception text in `body`.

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

Bug reports, feature requests and pull requests are welcome. Please read
[`CONTRIBUTING.md`](CONTRIBUTING.md) for the workflow and
[`SECURITY.md`](SECURITY.md) before reporting anything sensitive.

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).

## License

Released under the [MIT License](LICENSE) by [RELEVAI](https://relev.ai).
