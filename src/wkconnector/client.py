'''Connector client bridging a WebSocket control channel and an HTTP proxy.'''

from __future__ import annotations

import json

import httpx
import websockets


class ConnectorClient:
    def __init__(self, url, key, target, timeout=30.0):
        self.url = url
        self.key = key
        self.target = target.rstrip('/')
        self.timeout = timeout

    async def run(self):
        headers = {'Authorization': 'Bearer ' + self.key}
        async with websockets.connect(self.url, additional_headers=headers) as ws:
            async with httpx.AsyncClient(base_url=self.target, timeout=self.timeout) as http:
                async for raw in ws:
                    response = await self.handle_frame(raw, http)
                    await ws.send(json.dumps(response))

    async def handle_frame(self, raw, http):
        try:
            frame = json.loads(raw)
        except json.JSONDecodeError:
            return {'ok': False, 'error': 'invalid json frame'}

        method = str(frame.get('method', 'GET')).upper()
        path = str(frame.get('path', '/'))
        body = frame.get('body')
        headers = frame.get('headers') or {}

        try:
            resp = await http.request(method, path, content=body, headers=headers)
        except httpx.HTTPError as exc:
            return {'ok': False, 'error': str(exc)}

        return {
            'ok': True,
            'status': resp.status_code,
            'headers': dict(resp.headers),
            'body': resp.text,
        }
