'''Command line entry point for the WeKnow DB connector.'''

from __future__ import annotations

import argparse
import asyncio
import sys

from wkconnector.client import ConnectorClient


def build_parser():
    parser = argparse.ArgumentParser(
        prog='wkconnect',
        description='Connect WeKnow DB to an external service.',
    )
    parser.add_argument('--url', required=True, help='WebSocket endpoint of the connector service.')
    parser.add_argument('--key', required=True, help='API key used to authenticate the connection.')
    parser.add_argument(
        '--target',
        default='http://localhost:8000',
        help='Base URL of the local target service the connector proxies to.',
    )
    parser.add_argument(
        '--timeout',
        type=float,
        default=30.0,
        help='Request timeout in seconds for proxied HTTP calls.',
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    client = ConnectorClient(
        url=args.url,
        key=args.key,
        target=args.target,
        timeout=args.timeout,
    )
    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print('interrupted', file=sys.stderr)
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
