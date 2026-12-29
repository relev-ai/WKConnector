<div align="center">

<img src="docs/assets/banner.svg" alt="WKConnector" width="720" />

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

WKConnector is a self-hosted connector for [WeKnowDB](https://relev.ai/weknowdb). You run it in an environment that already has an HTTP service you want a WeKnowDB graph to reach, and it links the two without exposing a port on your side. WKConnector opens a single outbound WebSocket to WeKnowDB and relays traffic in both directions, so a graph node can call `connector://<id>/...` and reach your service as if it were running beside the graph. Because the connection is opened from your side, nothing listens for inbound traffic and it works behind NAT and restrictive firewalls.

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

WKConnector is a transparent proxy between WeKnowDB and one local HTTP origin. Application headers (authentication, cookies, custom `X-` names) pass through unchanged. Hop-by-hop and forwarding headers (`Connection`, `Transfer-Encoding`, `X-Forwarded-*`, `X-Real-IP`, …) are stripped before forwarding, as in any reverse proxy, so the target sees a clean request. Errors on the connector side are reported to WeKnowDB as a typed envelope (`upstream`, `timeout`, `busy`); an HTTP 4xx or 5xx coming from the target is a normal `response`, not an error.

## Quick start

1. In Studio (the WeKnowDB UI), open the target graph, go to the **Connectors** panel and register a connector slot for the local service. Studio hands you a connector URL (`wss://<your-tenant>/connectors/<graph-id>/<connector-id>`) and a one-time API key.
2. Start WKConnector with those two values plus the URL of your local HTTP service.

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

   **pip** (from source; the package is not on PyPI yet, see [#4](https://github.com/relev-ai/wkconnector/issues/4))

   ```bash
   pip install git+https://github.com/relev-ai/wkconnector.git
   ```

## Configuration

WKConnector accepts configuration through CLI arguments or environment variables. The following table lists each option, its equivalent environment variable, default value and purpose.

| Flag | Env | Required | Default | Purpose |
|------|-----|----------|---------|---------|
| `--url` | `WK_URL` | yes | — | WeKnowDB connector WebSocket URL (`wss://…`) |
| `--key` | `WK_KEY` | yes | — | Connector API key from Studio |
| `--target` | `WK_TARGET` | yes | — | Local HTTP origin to proxy (e.g. `http://127.0.0.1:8080`) |
| `--insecure` | `WK_INSECURE` | no | off | Skip TLS verification (dev / self-signed only) |
| `--read-only` | `WK_READ_ONLY` | no | off | Only relay GET and HEAD requests |
| `--verbose` | `-` | no | off | Enable debug logging |

## Development

WKConnector is maintained by [RELEVAI SL](https://relev.ai). Issues and pull requests are welcome. For security reports see [`SECURITY.md`](SECURITY.md). This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).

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

Apache License 2.0. See [LICENSE](LICENSE).
