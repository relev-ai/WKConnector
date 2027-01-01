"""CLI entry point."""
import argparse
import asyncio
import logging
import os
import sys

from wkconnector.client import ConnectorClient


def _env_or(flag_val, env_name, default=None):
    """Prefer explicit flag, then env var, then default."""
    if flag_val is not None and flag_val != "":
        return flag_val
    return os.environ.get(env_name, default)


def _truthy(v):
    return bool(v) and str(v).lower() in ("1", "true", "yes", "on")


def main():
    parser = argparse.ArgumentParser(
        prog="wkconnect",
        description="Connect a local HTTP service to a WeKnowDB graph.",
    )
    parser.add_argument(
        "--url",
        help="WeKnowDB connector WebSocket URL (wss://...). Env: WK_URL.",
    )
    parser.add_argument(
        "--key",
        help="Connector API key. Env: WK_KEY.",
    )
    parser.add_argument(
        "--target",
        help="Local HTTP origin to proxy (e.g. http://127.0.0.1:8080). Env: WK_TARGET.",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help=(
            "Skip TLS verification on the WeKnowDB WebSocket and the local HTTPS target. "
            "Intended for development with self-signed certificates. Env: WK_INSECURE=1."
        ),
    )
    parser.add_argument(
        "--ca-bundle",
        help="Path to a trusted PEM CA bundle for both TLS connections. Env: WK_CA_BUNDLE.",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Only relay GET and HEAD requests. Env: WK_READ_ONLY=1.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    url = _env_or(args.url, "WK_URL")
    key = _env_or(args.key, "WK_KEY")
    target = _env_or(args.target, "WK_TARGET")
    insecure = args.insecure or _truthy(os.environ.get("WK_INSECURE"))
    read_only = args.read_only or _truthy(os.environ.get("WK_READ_ONLY"))
    ca_bundle = _env_or(args.ca_bundle, "WK_CA_BUNDLE") or None

    missing = []
    if not url:
        missing.append("--url / WK_URL")
    if not key:
        missing.append("--key / WK_KEY")
    if not target:
        missing.append("--target / WK_TARGET")
    if missing:
        parser.error("missing required setting(s): " + ", ".join(missing))

    try:
        client = ConnectorClient(
            connector_url=url,
            api_key=key,
            target_url=target,
            insecure=insecure,
            read_only=read_only,
            ca_bundle=ca_bundle,
        )
    except ValueError as exc:
        parser.error(str(exc))

    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print("Disconnected.", file=sys.stderr)
        sys.exit(0)
