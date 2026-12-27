# wkconnector

Reverse HTTP connector for [WeKnowDB](https://github.com/relev-ai/weknowdb).

Runs on any machine and exposes local HTTP services to a WeKnowDB graph through a single outbound WebSocket connection. No inbound ports required.

## Quick start

### Docker

```bash
docker run -d \
  --name wkconnector \
  --restart unless-stopped \
  ghcr.io/relev-ai/wkconnector:latest \
  --url wss://your-weknowdb.com/connectors/{graph_id}/{connector_id} \
  --key YOUR_API_KEY \
  --target http://host.docker.internal:8080
```

### pip

```bash
pip install weknowdb-connector
wkconnect --url wss://your-weknowdb.com/connectors/GID/CID --key KEY --target http://localhost:8080
```

## Configuration

| Flag | Env | Description |
|------|-----|-------------|
| `--url` | `WK_URL` | WeKnowDB connector WebSocket URL |
| `--key` | `WK_KEY` | Connector API key |
| `--target` | `WK_TARGET` | Local HTTP service to proxy (default: `http://127.0.0.1:8080`) |
| `--timeout` | `WK_TIMEOUT` | Request timeout seconds (default: 30) |

## How it works

1. The connector opens an **outbound** WebSocket to WeKnowDB.
2. When a WeKnowDB node calls `connector://<id>/path`, the request is tunneled through the WebSocket.
3. The connector forwards it to the local HTTP target and returns the response.
4. Auto-reconnects with exponential backoff on disconnection.

## Protocol

Messages are JSON over WebSocket:

**Connector -> Server (ready):**
```json
{"type": "ready"}
```

**Server -> Connector (request):**
```json
{"type": "request", "id": "uuid", "method": "GET", "path": "/api/data", "headers": {}, "body": null}
```

**Connector -> Server (response):**
```json
{"type": "response", "id": "uuid", "status": 200, "headers": {}, "body": "..."}
```

## License

MIT
