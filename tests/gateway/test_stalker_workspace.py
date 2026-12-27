"""Validate the actual composed aiohttp edge, not the feature routers in isolation."""
import secrets
from pathlib import Path

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_bridge import Config, create_app
from gateway.stalker_history import History


def setup(tmp):
    dist = tmp / "dist-live"
    dist.mkdir()
    (dist / "index.html").write_text('<meta name="stalker-mode" content="live">')
    cfg = Config('http://127.0.0.1:4174', 'http://127.0.0.1:1', None, None,
                 secrets.token_urlsafe(32), secrets.token_urlsafe(32), stalker_bridge_token=secrets.token_urlsafe(32))
    return cfg, dist


@pytest.mark.asyncio
async def test_one_owner_boundary_shared_across_workspace_routes(tmp_path):
    cfg,dist=setup(tmp_path)
    directory=tmp_path/'private'
    app=create_app(cfg,dist,state_dir=directory)
    state=History(directory/'history.db')
    mine=state.allocate('owner','agent')['id']
    state.mark_ready('owner',mine)
    other=state.allocate('other','agent')['id']
    state.mark_ready('other',other)
    headers={'Host':'127.0.0.1:4174','Origin':cfg.origin}
    auth=aiohttp.BasicAuth('owner',cfg.password)
    async with TestClient(TestServer(app)) as http:
        nav = {'Host':headers['Host'],'Sec-Fetch-Site':'cross-site','Sec-Fetch-Mode':'navigate','Sec-Fetch-Dest':'document'}
        linked = await http.get('/', headers=nav, auth=auth)
        assert linked.status == 200
        anonymous = await http.get('/', headers=nav)
        assert anonymous.status == 401
        private_route = await http.get('/api/stalker/chats', headers=nav, auth=auth)
        assert private_route.status == 403
        for path in ('/chats','/providers',f'/sessions/{mine}/context-capabilities',
                     f'/sessions/{mine}/activities',f'/runs/{mine}/approvals'):
            r=await http.get('/api/stalker'+path,headers=headers)
            assert r.status == 401
        denied=await http.post('/api/stalker/agent',headers={**headers,'Origin':'https://other.invalid'},auth=auth)
        assert denied.status==403
        owned=await http.get(f'/api/stalker/sessions/{mine}/context-capabilities',headers=headers,auth=auth)
        assert owned.status==200 and (await owned.json())['recall'] is False
        foreign=await http.get(f'/api/stalker/sessions/{other}/context-capabilities',headers=headers,auth=auth)
        assert foreign.status==404
        upload = await http.post(f'/api/stalker/sessions/{mine}/files', auth=auth,
            headers={**headers, 'Content-Type':'text/plain', 'X-Stalker-Filename':'sample.txt'},
            data=b'Synthetic test only.')
        assert upload.status == 201
        file = await upload.json()
        download = await http.get(f'/api/stalker/sessions/{mine}/files/'+file['id'], auth=auth, headers=headers)
        assert download.status == 200 and await download.read() == b'Synthetic test only.'
        assert download.headers['Content-Security-Policy'] == "default-src 'none'; sandbox"
        assert download.headers['Cache-Control']=='no-store' and download.headers['Vary']=='Authorization'
        activities=await http.get(f'/api/stalker/sessions/{mine}/activities',headers=headers,auth=auth)
        assert activities.status==503  # No inferred co-location or fabricated activity.
        legacy=await http.post('/api/stalker/messages',json={},headers=headers,auth=auth)
        assert legacy.status in (404,405)
        index=await http.get('/api/stalker/chats',headers=headers,auth=auth)
        assert await index.json()=={'chats':[],'next':None}
    assert (directory/'history.db').stat().st_mode & 0o077 == 0
    assert not (directory/'approvals.db').exists()  # no independent edge decision ledger


def test_explicit_scope_and_private_state_required(tmp_path):
    cfg,dist=setup(tmp_path)
    with pytest.raises(ValueError,match='private'):
        create_app(cfg,dist)
    with pytest.raises(ValueError,match='combined'):
        create_app(cfg,dist,state_dir=tmp_path,development_probe=True)
    directory=tmp_path/'state'
    directory.mkdir()
    directory.chmod(0o755)
    import os
    if os.name=='posix':
        with pytest.raises(ValueError,match='owner-only'):
            create_app(cfg,dist,state_dir=directory)
