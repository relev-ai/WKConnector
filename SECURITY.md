# Security policy

## Supported versions

| Version | Supported          |
|---------|--------------------|
| 0.1.x   | :white_check_mark: |
| < 0.1   | :x:                |

Because the connector is intentionally minimal, we treat every published version as
"supported" until a new one ships. Bump the table when we introduce a stable 1.0.

## Reporting a vulnerability

**Do not open a public issue for security problems.** Use one of:

- GitHub private advisory: <https://github.com/relev-ai/wkconnector/security/advisories/new>
- Email: **security@relev.ai** (PGP available on request)

We aim to acknowledge within 72h and provide a fix or advisory within 14 days for
confirmed issues.

## What wkconnector does (and does not) protect

**In scope**

- The API key you pass via `--key` / `WK_KEY` is only ever used as a `Bearer` token
  against the URL you pass via `--url` / `WK_URL`. It is never logged or written to
  disk by wkconnector.
- We strip hop-by-hop headers before forwarding requests.

**Out of scope**

- The connector is a **transparent proxy**. It forwards whatever WeKnowDB sends and
  returns whatever your local service replies. Trust boundaries between WeKnowDB
  and your local service are yours to define.
- Requests are not signed end-to-end. Anyone who can obtain your connector API key
  and reach your WeKnowDB instance can send requests through your connector. Treat
  the key like a password.
- Do not run wkconnector with `--target` pointing at a service that has ambient
  credentials (cloud metadata, IAM role endpoints, etc.).

## Good faith expectations

We welcome research. Please refrain from:

- Automated scanning against `api.github.com` / `ghcr.io` / third-party endpoints.
- Social engineering of maintainers or users.
- Public disclosure before a coordinated patch is available.
