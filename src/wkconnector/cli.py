"""CLI entry point."""
import argparse
import asyncio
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
        help="Local HTTP target to proxy. Env: WK_TARGET (default: http://127.0.0.1:8080).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        help="Request timeout in seconds. Env: WK_TIMEOUT (default: 30).",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help=(
            "Skip TLS verification on the WeKnowDB WebSocket and the local HTTPS target. "
            "Intended for development with self-signed certificates. Env: WK_INSECURE=1."
        ),
    )

    args = parser.parse_args()

    url = _env_or(args.url, "WK_URL")
    key = _env_or(args.key, "WK_KEY")
    target = _env_or(args.target, "WK_TARGET", "http://127.0.0.1:8080")
    raw_timeout = args.timeout if args.timeout is not None else os.environ.get("WK_TIMEOUT")
    timeout = float(raw_timeout) if raw_timeout is not None else 30.0
    insecure = args.insecure or _truthy(os.environ.get("WK_INSECURE"))

    missing = [n for n, v in (("--url / WK_URL", url), ("--key / WK_KEY", key)) if not v]
    if missing:
        parser.error("missing required setting(s): " + ", ".join(missing))

    client = ConnectorClient(
        connector_url=url,
        api_key=key,
        target_url=target,
        request_timeout=timeout,
        insecure=insecure,
    )

    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print("Disconnected.", file=sys.stderr)
        sys.exit(0)
