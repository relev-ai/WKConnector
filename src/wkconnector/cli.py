"""CLI entry point."""
import argparse
import asyncio
import sys

from wkconnector.client import ConnectorClient


def main():
    parser = argparse.ArgumentParser(
        prog="wkconnect",
        description="Connect a local HTTP service to a WeKnowDB graph.",
    )
    parser.add_argument("--url", required=True, help="WeKnowDB connector WebSocket URL (wss://...)")
    parser.add_argument("--key", required=True, help="Connector API key")
    parser.add_argument("--target", default="http://127.0.0.1:8080", help="Local HTTP target to proxy")
    parser.add_argument("--timeout", type=float, default=30.0, help="Request timeout in seconds")

    args = parser.parse_args()

    client = ConnectorClient(
        connector_url=args.url,
        api_key=args.key,
        target_url=args.target,
        request_timeout=args.timeout,
    )

    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print("Disconnected.", file=sys.stderr)
        sys.exit(0)
