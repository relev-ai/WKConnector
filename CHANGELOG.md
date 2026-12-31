# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Pinned the Docker image name to lowercase in CI. (#23)

## [0.4.1] - 2026-12-30

### Added

- Graceful shutdown on `SIGTERM` and `SIGINT`: closes the WebSocket cleanly (close code `1001`) and stops the reconnect loop so `docker stop` and `docker compose down` exit promptly. (#22)

### Changed

- Improved logging for upstream errors on the request dispatch path. (#21)
- Simplified and rewrote `README.md` for first-time readers, and redrew the banner wordmark as vector outlines. (#21)

## [0.4.0] - 2026-12-29

### Added

- WeKnowDB Reverse HTTP v2 protocol with `wkconnector.v2` subprotocol negotiation and transparent fallback to v1.
- Bidirectional chunked transfers with per-chunk ACKs (up to 256 KiB raw per block, no cumulative body limit), streaming uploads via `SpooledTemporaryFile`, and streaming downloads via `httpx.aiter_bytes`.
- Per-request `cancel` support (keeping the 8 concurrent request limit from v1).
- Tests covering v2 handshake, v1 fallback, multi-chunk upload/download with SHA-256 verification, busy responses at concurrency limit, cancel mid-transfer, mid-stream disconnect, and 100 MiB roundtrip (marked `slow`).

### Changed

- Split protocol implementation into `common.py`, `v1.py`, and `v2.py`, keeping `client.py` focused on reconnect, subprotocol negotiation, and dispatch (`ConnectorClient._forward` retained as a backwards-compatibility shim).

## [0.3.0] - 2026-12-29

### Added

- `--read-only` / `WK_READ_ONLY=1` flag to relay only `GET` and `HEAD` requests.
- `--verbose` flag for debug logging on stderr.
- Per-request timeout handling supplied by WeKnowDB (capped at 3600 s).
- Limit of 8 concurrent in-flight requests per channel, returning `{"type":"error","error":"busy"}` when exceeded.
- 8 MiB body / 12 MiB message size limits.

### Changed

- Rewrote the protocol implementation to align with the WeKnowDB Reverse HTTP v1 specification:
  - Wait for WeKnowDB's `ready` message before expecting requests.
  - Represent headers as `[[k, v], ...]` arrays preserving order and duplicates.
  - Encode bodies as Base64 in both directions.
  - Filter hop-by-hop, `X-Forwarded-*`, `Forwarded`, `X-Real-IP`, and rewrite headers in both directions; send `Accept-Encoding: identity` upstream and strip `Content-Encoding` and `Content-Length` after decoding.
  - Use a fresh `httpx.AsyncClient` per request and never follow HTTP redirects.
  - Stop reconnecting on WebSocket close codes `1007`/`1008` or HTTP 4xx handshake errors; otherwise back off from 1 s to 30 s.
- **Breaking:** Removed `--timeout` / `WK_TIMEOUT` (timeouts are now provided per-request by WeKnowDB).
- **Breaking:** `--target` is now required (no longer defaults to `http://127.0.0.1:8080`).

## [0.2.2] - 2026-12-29

### Fixed

- Pass an explicit `ssl.SSLContext` for `wss://` URIs (avoiding `ValueError: ssl=None is incompatible with a wss:// URI` with `websockets>=15`), while disabling verification only when `--insecure` is set and omitting `ssl=` for `ws://` URIs.

## [0.2.1] - 2026-12-29

### Fixed

- Fixed a `v0.2.0` regression where `docker run` printed `wkconnect --help` and exited due to `CMD ["--help"]` in the `Dockerfile`; the container now starts cleanly from environment variables (`WK_URL`, `WK_KEY`, `WK_TARGET`).

## [0.2.0] - 2026-12-29

### Added

- Comprehensive branding and project polish. (#1)
- Multi-arch Docker image, environment variable configuration, and `--insecure` flag. (#15)

### Changed

- Switched license to Apache-2.0, rewrote `README.md`, and refreshed the banner. (#13)
- Updated Apache-2.0 license metadata. (#15)

### Fixed

- Restored `src/`, `tests/`, `Dockerfile`, `pyproject.toml`, and GitHub workflows. (#14)

## [0.1.0] - 2026-12-27

### Added

- Initial scaffold of the reverse HTTP connector for WeKnowDB:
  - Outbound WebSocket tunnel to WeKnowDB (no inbound ports required).
  - HTTP proxy to local services.
  - Auto-reconnect with exponential backoff.
  - Docker image published to `ghcr.io/relev-ai/wkconnector`.

[Unreleased]: https://github.com/relev-ai/WKConnector/compare/v0.4.1...HEAD
[0.4.1]: https://github.com/relev-ai/WKConnector/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/relev-ai/WKConnector/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/relev-ai/WKConnector/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/relev-ai/WKConnector/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/relev-ai/WKConnector/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/relev-ai/WKConnector/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/relev-ai/WKConnector/releases/tag/v0.1.0
