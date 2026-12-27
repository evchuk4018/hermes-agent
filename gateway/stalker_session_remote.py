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
        private_headers = (await self._scope_headers(sid,scope)
                           if getattr(self.config,'stalker_bridge_token',None) else {})
        async with self._request('POST', self._session(sid) + '/chat/stream',
                scope_headers=private_headers, body={'message':text, 'provider':lock['provider'], 'model':lock['model'],
                      'require_model_lock':True}, stream=True) as res:
            async for event in events(res.content):
                yield event

    async def _scope_headers(self, sid, scope, *, approval=False):
        token = getattr(self.config, 'stalker_bridge_token', None)
        if (not token or not isinstance(scope,dict) or set(scope)!={'owner','run_id','session_id','mode'}
                or not isinstance(scope['owner'],str) or not scope['owner']
                or scope['session_id']!=sid or scope['mode'] not in ('agent','chat')
                or not isinstance(scope['run_id'],str) or not re.fullmatch(r'[0-9a-f]{32}',scope['run_id'])):
            raise NotDispatched(403)
        try:
            caps = await self._json('GET','/v1/capabilities')
        except RemoteError as e:
            raise NotDispatched(503) from e
        features = caps.get('features')
        if (not isinstance(features,dict) or features.get('stalker_private_admission') is not True or
                (approval and features.get('stalker_native_todo') is not True)):
            raise NotDispatched(503)
        return {'X-Stalker-Bridge-Token':token,'X-Stalker-Scope':json.dumps(scope,separators=(',',':'))}

    @staticmethod
    def _approval_path(scope, upstream, request_id=None):
        sid=scope['session_id']
        if not SID.fullmatch(sid) or not RID.fullmatch(upstream):
            raise ValueError('Invalid native identifiers')
        path='/api/stalker-private/sessions/'+sid+'/runs/'+upstream+'/approvals'
        if request_id is not None:
            if not isinstance(request_id,str) or not re.fullmatch(r'[0-9a-f]{32}',request_id):
                raise ValueError('Invalid proposal identifier')
            path+='/'+request_id
        return path

    async def pending_approvals(self,scope,upstream):
        path=self._approval_path(scope,upstream)
        headers=await self._scope_headers(scope['session_id'],scope,approval=True)
        result=await self._json('GET',path,scope_headers=headers)
        rows=result.get('approvals')
        if not isinstance(rows,list) or len(rows)>128:
            raise RemoteError(502)
        allowed=[]
        for row in rows:
            if (not isinstance(row,dict) or row.get('tool')!='todo' or row.get('choices')!=['once','deny']
                or not isinstance(row.get('request_id'),str) or not re.fullmatch(r'[0-9a-f]{32}',row['request_id'])
                or row.get('description')!="Read this run's in-memory Hermes task list."
                or row.get('destination')!='This conversation'):
                raise RemoteError(502)
            allowed.append({k:row[k] for k in ('request_id','tool','choices','description','destination')})
        return allowed

    async def decide_approval(self,scope,upstream,request_id,choice):
        path=self._approval_path(scope,upstream,request_id)
        if choice not in ('once','deny'):
            raise ValueError('Unsupported approval decision')
        headers=await self._scope_headers(scope['session_id'],scope,approval=True)
        receipt=await self._json('POST',path,body={'choice':choice},scope_headers=headers)
        if receipt.get('accepted') is not True:
            raise RemoteError(502)

    async def stop(self, rid):
        response = await self._json('POST', self._run(rid) + '/stop', body={})
        if response.get('run_id') != rid or response.get('status') != 'stopping':
            raise RemoteError(502)

    async def status(self, rid):
        return await self._json('GET', self._run(rid))
