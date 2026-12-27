# weknowdb-connector

`wkconnector` (CLI: `wkconnect`) bridges a remote control plane with a local
service. It opens an authenticated WebSocket control channel and proxies HTTP
requests from the remote side to a local target using an httpx client.

## Features

- Authenticated WebSocket control channel
- Asynchronous HTTP proxy built on `httpx`
- Single-command CLI
- Multi-stage Docker image published to GitHub Container Registry

## Installation

```bash
pip install weknowdb-connector
```

## Usage

```bash
wkconnect --url wss://connector.example.com/socket --key "$WKCONNECTOR_KEY" --target http://localhost:8000 --timeout 30
```

| Option | Description |
| --- | --- |
| `--url` | WebSocket endpoint of the connector service |
| `--key` | API key used to authenticate the connection |
| `--target` | Base URL of the local target service (default `http://localhost:8000`) |
| `--timeout` | Proxied request timeout in seconds (default `30`) |

## Development

```bash
pip install -e ".[dev]"
pytest
```

## Docker

```bash
docker build -t ghcr.io/relev-ai/wkconnector:latest .
docker run --rm ghcr.io/relev-ai/wkconnector:latest --help
```

## License

MIT (c) Relev AI
