"""Typed private Hermes session transport; no generic browser-to-upstream proxy."""
import asyncio
import json
import re
from contextlib import asynccontextmanager

import aiohttp

from gateway.stalker_lifecycle import events

SID = re.compile(r'stalker_[0-9a-f]{32}\Z')
RID = re.compile(r'run_[0-9a-f]{32}\Z')
MAX = 2_000_000


class RemoteError(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__('Private gateway operation unavailable')


class NotDispatched(RemoteError):
    """The model POST was not made."""


class SessionRemote:
    def __init__(self, hermes):
        self.http, self.config = hermes.http, hermes.config

    @asynccontextmanager
    async def _request(self, method, path, *, body=None, params=None, stream=False, scope_headers=None):
        # All paths are constructed by typed methods below, IDs are validated.
        timeout = aiohttp.ClientTimeout(total=None if stream else self.config.timeout,
                                       sock_connect=min(self.config.timeout, 15),
                                       sock_read=max(65, self.config.timeout) if stream else self.config.timeout)
        try:
            async with self.http.request(method, self.config.upstream + path, params=params,
                    json=body, timeout=timeout, allow_redirects=False,
                    headers={'Authorization': 'Bearer ' + self.config.key, **(scope_headers or {})}) as res:
                if res.status not in (200, 201):
                    raise RemoteError(res.status)
                if res.content_type != ('text/event-stream' if stream else 'application/json'):
                    raise RemoteError(502)
                yield res
        except (aiohttp.ClientError, OSError, asyncio.TimeoutError, UnicodeError, ValueError) as e:
            raise RemoteError(503) from e

    async def _json(self, method, path, **kwargs):
        async with self._request(method, path, **kwargs) as res:
            raw = bytearray()
            async for chunk in res.content.iter_chunked(16384):
                raw.extend(chunk)
                if len(raw) > MAX:
                    raise RemoteError(502)
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise RemoteError(502)
            return obj

    @staticmethod
    def _session(sid):
        if not SID.fullmatch(sid):
            raise ValueError('Invalid bound session')
        return '/api/sessions/' + sid

    @staticmethod
    def _run(rid):
        if not RID.fullmatch(rid):
            raise ValueError('Invalid bound run')
        return '/v1/runs/' + rid

    async def create(self, sid):
        self._session(sid)
        try:
            response = await self._json('POST', '/api/sessions', body={'id': sid, 'source': 'hermes_browser'})
        except RemoteError as e:
            # An exact previously allocated ID can be recovered after a lost
            # creation receipt, but never adopt an arbitrary existing session.
            if e.status != 409:
                raise
            response = await self._json('GET', self._session(sid))
        found = response.get('session') or {}
        if found.get('id') != sid or found.get('source') != 'hermes_browser':
            raise RemoteError(502)

    async def baseline(self, sid):
        page = await self._json('GET', self._session(sid) + '/messages',
                                params={'order':'latest','limit':'1'})
        if page.get('session_id') != sid or not isinstance(page.get('data'),list):
            raise RemoteError(502)
        return int(page['data'][0]['id']) if page['data'] else 0

    async def messages(self, sid, offset, limit):
        data = await self._json('GET', self._session(sid) + '/messages',
                                params={'order':'oldest', 'offset':str(offset), 'limit':str(limit)})
        rows = data.get('data')
        if data.get('session_id') != sid or not isinstance(rows, list):
            raise RemoteError(502)
        projected = []
        for row in rows:
            if row.get('role') not in ('user', 'assistant') or row.get('display_kind') == 'reasoning':
                continue
            content = row.get('content')
            if isinstance(content, list):
                content = '\n'.join(i['text'] for i in content if isinstance(i,dict)
                                    and i.get('type') in ('text','input_text','output_text') and isinstance(i.get('text'),str))
            if isinstance(content, str) and content:
                projected.append({'id': str(row['id']), 'role': row['role'], 'content': content, 'status': 'completed'})
        return {'messages': projected, 'nextOffset': offset+len(rows) if len(rows)==limit else None}

    async def remove(self, sid):
        try:
            result = await self._json('DELETE', self._session(sid))
        except RemoteError as e:
            if e.status == 404:
                return
            raise
        if result.get('id') != sid or result.get('deleted') is not True:
            raise RemoteError(502)

    async def stream(self, sid, text, lock, *, scope=None):
        if not lock.get('provider') or not lock.get('model') or lock.get('require_model_lock') is not True:
            raise ValueError('Unconfirmed model route')
        private_headers = {}
        token = getattr(self.config, 'stalker_bridge_token', None)
        if token:
            if (not isinstance(scope,dict) or set(scope) != {'owner','run_id','session_id','mode'}
                    or not isinstance(scope['owner'],str) or not scope['owner']
                    or scope['session_id'] != sid or scope['mode'] not in ('agent','chat')
                    or not re.fullmatch(r'[0-9a-f]{32}', scope['run_id'])):
                raise NotDispatched(403)
            try:
                caps = await self._json('GET','/v1/capabilities')
            except RemoteError as e:
                raise NotDispatched(503) from e
            if not isinstance(caps.get('features'),dict) or caps['features'].get('stalker_private_admission') is not True:
                raise NotDispatched(503)
            private_headers = {'X-Stalker-Bridge-Token': token,
                               'X-Stalker-Scope': json.dumps(scope,separators=(',',':'))}
        async with self._request('POST', self._session(sid) + '/chat/stream',
                scope_headers=private_headers, body={'message':text, 'provider':lock['provider'], 'model':lock['model'],
                      'require_model_lock':True}, stream=True) as res:
            async for event in events(res.content):
                yield event

    async def stop(self, rid):
        response = await self._json('POST', self._run(rid) + '/stop', body={})
        if response.get('run_id') != rid or response.get('status') != 'stopping':
            raise RemoteError(502)

    async def status(self, rid):
        return await self._json('GET', self._run(rid))
