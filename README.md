<div align="center">

<img src="docs/assets/banner.svg" alt="wkconnector" width="720" />

[![GitHub release](https://img.shields.io/github/v/release/relev-ai/wkconnector?color=50F9D4&label=release&style=flat-square)](https://github.com/relev-ai/wkconnector/releases)
[![Test](https://github.com/relev-ai/wkconnector/actions/workflows/test.yml/badge.svg)](https://github.com/relev-ai/wkconnector/actions/workflows/test.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/ghcr.io-relev--ai%2Fwkconnector-2496ED?style=flat-square&logo=docker&logoColor=white)](https://ghcr.io/relev-ai/wkconnector)
[![License](https://img.shields.io/badge/license-Apache%202.0-50F9D4?style=flat-square)](LICENSE)

</div>

---

## Table of contents

- [Introduction](#introduction)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Development](#development)
- [License](#license)

## Introduction

WKConnector is an extension of [WeKnowDB](https://relev.ai/weknowdb). It bridges a local HTTP service into a WeKnowDB graph as a connector node, without opening a single inbound port: WKConnector dials out to the WeKnowDB instance over one WebSocket, forwards the HTTP requests the graph sends to `connector://<id>/...` into the local service, and ships the responses back. It works behind NAT and restrictive firewalls.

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

WKConnector is a transparent proxy between WeKnowDB and one local HTTP origin. It strips the headers a proxy must not forward — hop-by-hop (`Connection`, `Keep-Alive`, `Transfer-Encoding`, `Upgrade`, `TE`, `Trailer`, …), forwarding and rewrite overrides (`Forwarded`, `X-Forwarded-*`, `X-Real-IP`, `X-Original-URL`, `X-Rewrite-URL`, `X-HTTP-Method-Override`, …), and the per-request headers it recomputes itself (`Host`, `Content-Length`, `Expect`, `Accept-Encoding`) — and sends `Accept-Encoding: identity` to the target so response bodies can be streamed verbatim. Application headers (authentication, cookies, custom `X-` names, …) pass through unchanged. Local failures are reported to WeKnowDB as a typed error envelope (`upstream`, `timeout`, `busy`, `too_large`, `invalid`); an upstream 4xx or 5xx is a normal `response`, not an error.

## Quick start

1. In [WeKnowDB Studio](https://relev.ai/weknowdb) (the WeKnowDB UI), open the target graph, go to the **Connectors** panel and register a connector slot for the local service. Studio hands you a connector URL (`wss://<your-tenant>/connectors/<graph-id>/<connector-id>`) and a one-time API key. These two values authenticate WKConnector against the graph; they do not authenticate anything WKConnector sends to your local service.
2. Run WKConnector against that pair and your local HTTP origin:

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
| `--url` | `WK_URL` | yes | — | WeKnowDB connector WebSocket URL (`wss://…`) |
| `--key` | `WK_KEY` | yes | — | Connector API key from Studio |
| `--target` | `WK_TARGET` | yes | — | Local HTTP origin to proxy (e.g. `http://127.0.0.1:8080`) |
| `--insecure` | `WK_INSECURE` | no | off | Skip TLS verification (dev / self-signed only) |
| `--read-only` | `WK_READ_ONLY` | no | off | Only relay GET and HEAD requests |
| `--verbose` | `-` | no | off | Enable debug logging |

## Development

WKConnector is actively maintained by [RELEVAI SL](https://relev.ai). Contributions are welcome — open an issue for design discussion, then a pull request. For security reports see [`SECURITY.md`](SECURITY.md); this project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).

```bash
git clone https://github.com/relev-ai/wkconnector
cd wkconnector
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
pytest tests/ -v
docker build -t wkconnector:dev .
docker run --rm wkconnector:dev --help
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
