"""Real fixture-only watch (no model, network, external account or browser)."""
from datetime import datetime,timezone,timedelta
from uuid import uuid4

import pytest
from cron import jobs,scheduler,executions
from gateway.stalker_activity import Activity, AgentScope
from gateway import stalker_watch_runtime as w
from hermes_time import reset_cache


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setenv("HERMES_TIMEZONE","UTC")
    reset_cache()
    a=Activity()
    s=AgentScope("owner","agent","fixture-agent")
    with jobs.use_cron_store(a.home):
        yield a,s
    reset_cache()


def create(a,s,request=None,**kw):
    return a.create(s,request or str(uuid4()),"Fixture slot",zone="UTC",daily="09:00",
                    count=10,quiet_start="00:00",quiet_end="00:00",
                    watch={"source":w.SOURCE,"query":"roster slot","stop_when":None}|kw)


def native(a,key):
    with a.db() as db:
        return jobs.get_job(db.execute("SELECT job FROM topic WHERE id=?",(key,)).fetchone()[0])


def fire(a,key):
    j=native(a,key)
    assert j["deliver"]=="local" and j["no_agent"] is True
    assert jobs.trigger_job(j["id"])
    assert scheduler.tick(verbose=False,sync=True)==1
    newest=executions.latest_execution(j["id"])
    assert newest["status"]=="completed",newest


def test_native_watch_verified_changes_restart_stop(store):
    a,s=store
    with pytest.raises(PermissionError):
        create(a,s)
    grant=w.fixture_write(a,s,"roster slot","pending")
    with pytest.raises(PermissionError):
        create(a,AgentScope("other","agent",s.session))
    with pytest.raises(ValueError):
        create(a,s,source="email")
    req=str(uuid4())
    k=create(a,s,req,stop_when="available")
    assert create(a,s,req,stop_when="available")==k
    with pytest.raises(ValueError):
        create(a,s,req,stop_when="pending")
    fire(a,k)
    # Change *after* native run but before read; baseline must use actual receipt.
    w.fixture_write(a,s,"roster slot","unavailable",grant=grant)
    a=Activity()
    assert a.inbox(s)==[]
    fire(a,k)
    a=Activity()
    notices=a.inbox(s)
    assert [n["text"] for n in notices]==["Fixture slot: unavailable"]
    fire(a,k)
    assert a.inbox(s)==notices
    w.fixture_write(a,s,"roster slot","available",grant=grant,verified=False)
    fire(a,k)
    assert a.inbox(s)==notices
    w.fixture_write(a,s,"roster slot","available",grant=grant,verified=True)
    fire(a,k)
    a=Activity()
    assert [n["text"] for n in a.inbox(s)]==["Fixture slot: unavailable","Fixture slot: available"]
    assert a.detail(s,k)["status"]=="completed"
    assert not native(a,k)["enabled"]
    assert scheduler.tick(verbose=False,sync=True)==0


def test_revocation_prevents_read_and_stale_notifications(store):
    a,s=store
    grant=w.fixture_write(a,s,"roster slot","pending")
    k=create(a,s)
    fire(a,k); assert a.inbox(s)==[]
    w.fixture_write(a,s,"roster slot","available",grant=grant)
    fire(a,k)
    # Revoke before UI reads the confirmed receipt; no stale pending news.
    w.revoke_fixture(a,s,"roster slot")
    a=Activity()
    assert a.inbox(s)==[]
    assert a.detail(s,k)["status"]=="canceled"
    assert not native(a,k)["enabled"]
    with pytest.raises(PermissionError):
        w.fixture_write(a,s,"roster slot","pending",grant=grant)
    with pytest.raises(ValueError):
        a.control(s,k,"resume")
    # Re-grant cannot revive previous watch; new approved intent only.
    w.fixture_write(a,s,"roster slot","available")
    assert a.inbox(s)==[]
    assert create(a,s)!=k


def test_cancel_blocks_subsequent_dispatch(store):
    a,s=store
    w.fixture_write(a,s,"roster slot","pending")
    k=create(a,s)
    a.control(s,k,"cancel")
    assert scheduler.tick(verbose=False,sync=True)==0
    assert a.inbox(s)==[]
    assert a.detail(s,k)["status"]=="canceled"


@pytest.mark.asyncio
async def test_explicit_owner_http_scope_and_native_watch(store,tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient,TestServer
    from gateway.stalker_activity_routes import register
    from gateway.stalker_history import History

    a,_=store
    h=History(tmp_path/"history.db")
    def ready(owner,mode):
        return h.mark_ready(owner,h.allocate(owner,mode)["id"])["id"]
    agent,chat,foreign=ready("owner","agent"),ready("owner","chat"),ready("foreign","agent")
    scope=AgentScope("owner","agent",agent)
    w.fixture_write(a,scope,"roster slot","available")
    @web.middleware
    async def identity(req,handler):
        if req.headers.get("Authorization")=="Bearer test-owner":
            req["owner"]="owner"
        return await handler(req)
    app=web.Application(middlewares=[identity])
    register(app,h,a)
    async with TestClient(TestServer(app),headers={"Authorization":"Bearer test-owner"}) as cli:
        path=lambda sid:f"/api/stalker/sessions/{sid}/activities"
        body={"request_id":str(uuid4()),"text":"Fixture watch","zone":"UTC","daily":"09:00",
              "count":3,"quiet_start":"00:00","quiet_end":"00:00",
              "watch":{"source":w.SOURCE,"query":"roster slot","stop_when":"available"}}
        assert (await cli.post(path(chat),json=body)).status==404
        assert (await cli.post(path(foreign),json=body)).status==404
        assert (await cli.post(path(agent),json=body|{"watch":body["watch"]|{"query":"unapproved"}})).status==403
        assert (await cli.post(path(agent),json=body|{"watch":body["watch"]|{"source":"mail"}})).status==400
        resp=await cli.post(path(agent),json=body)
        assert resp.status==201
        k=(await resp.json())["id"]
        # No web reads until after native checks. A second scheduled tick
        # materializes a prior terminal receipt and refuses another read.
        fire(a,k)
        fire(a,k)
        assert not native(a,k)["enabled"]
        with a.db() as db:
            assert db.execute("SELECT count(*) FROM watch_receipt WHERE topic=?",(k,)).fetchone()[0]==1
        inbox=await (await cli.get(path(agent).replace("/activities","/inbox"))).json()
        assert [n["text"] for n in inbox["messages"]]==["Fixture watch: available"]
        detail=await (await cli.get(path(agent)+"/"+k)).json()
        assert detail["status"]=="completed"
        assert detail["watch"]=={"source":w.SOURCE,"query":"roster slot","stop_when":"available",
                                 "daily":"09:00","count":3}
