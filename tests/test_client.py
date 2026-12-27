'''Unit tests for the connector client.'''

from __future__ import annotations

import json

import pytest

from wkconnector.client import ConnectorClient


def test_init_normalizes_target():
    client = ConnectorClient(
        url='wss://example.invalid/socket',
        key='secret',
        target='http://localhost:8000/',
        timeout=10,
    )
    assert client.target == 'http://localhost:8000'
    assert client.timeout == 10


@pytest.mark.asyncio
async def test_handle_frame_invalid_json():
    client = ConnectorClient('wss://x', 'k', 'http://t')
    result = await client.handle_frame('not-json', http=None)
    assert result['ok'] is False
    assert 'invalid json' in result['error']


@pytest.mark.asyncio
async def test_handle_frame_proxies_request():
    class _Resp:
        status_code = 204
        headers = {'x-test': '1'}
        text = ''

    class _Http:
        async def request(self, method, path, content=None, headers=None):
            assert method == 'GET'
            assert path == '/health'
            return _Resp()

    client = ConnectorClient('wss://x', 'k', 'http://t')
    frame = json.dumps({'method': 'GET', 'path': '/health'})
    result = await client.handle_frame(frame, _Http())
    assert result['ok'] is True
    assert result['status'] == 204
