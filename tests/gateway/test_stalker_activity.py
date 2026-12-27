"""Real, private Hermes jobs and execution ledger; never run a model or adapter."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from cron import executions, jobs, scheduler
from gateway import stalker_activity as mod
from hermes_time import reset_cache


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setenv("HERMES_TIMEZONE", "America/New_York")
    reset_cache()
    a = mod.Activity()
    with jobs.use_cron_store(a.home):
        yield a, mod.AgentScope("owner", "agent", "agent-session")
    reset_cache()


def once(a, scope, k=None, **kwargs):
    options = dict(
        zone="UTC",
        when=(datetime.now(timezone.utc) + timedelta(minutes=10))
        .replace(microsecond=0)
        .isoformat(),
        quiet_start="00:00",
        quiet_end="00:00",
    )
    return a.create(scope, k or str(uuid4()), "Check the towels", **(options | kwargs))


def job_for(a, key):
    with a.db() as db:
        return jobs.get_job(
            db.execute("SELECT job FROM topic WHERE id=?", (key,)).fetchone()[0]
        )


def fire(a, key):
    job = job_for(a, key)
    assert job["no_agent"] and job["deliver"] == "local"
    assert jobs.trigger_job(job["id"])
    assert scheduler.tick(verbose=False, sync=True) == 1


def test_one_shot_survives_disconnect_and_concurrent_replay(ctx):
    a, s = ctx
    key = once(a, s)
    fire(a, key)

    # New reader (new sqlite connections); native cron tick ran with no frontend.
    def inspect(_):
        other = mod.Activity()
        assert other.detail(s, key)["status"] == "completed"
        return other.inbox(s)

    with ThreadPoolExecutor(4) as pool:
        all_reads = list(pool.map(inspect, range(6)))
    assert all(len(r) == 1 and r == all_reads[0] for r in all_reads)
    assert all_reads[0][0]["text"] == "Check the towels"
    assert not a.inbox(s, after=all_reads[0][0]["id"])
    assert len(a.detail(s, key)["events"]) == 1


def test_crash_between_native_registration_and_projection(ctx, monkeypatch):
    a, s = ctx
    create = jobs.create_job

    def crash(*args, **kw):
        create(*args, **kw)
        raise RuntimeError("killed after jobs.json committed")

    when = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    req = str(uuid4())
    with monkeypatch.context() as m:
        m.setattr(jobs, "create_job", crash)
        with pytest.raises(RuntimeError, match="killed"):
            once(a, s, req, when=when)
    a = mod.Activity()
    a.refresh(s)
    key = once(a, s, req, when=when)
    assert job_for(a, key)
    assert len(jobs.list_jobs(include_disabled=True)) == 1
    with pytest.raises(ValueError, match="different"):
        a.create(s, req, "A different message", zone="UTC", when=when)


def test_denials_controls_and_caps(ctx, monkeypatch):
    a, s = ctx
    for who in [
        mod.AgentScope("owner", "chat", s.session),
        mod.AgentScope("", "agent", s.session),
    ]:
        with pytest.raises(PermissionError):
            once(a, who)
    key = once(a, s)
    other = mod.AgentScope("someone", "agent", s.session)
    with pytest.raises(KeyError):
        a.control(other, key, "cancel")
    assert a.inbox(other) == []
    monkeypatch.setattr(mod, "MAX_ACTIVE", 1)
    with pytest.raises(ValueError, match="limit"):
        once(a, s)
    a.control(s, key, "pause")
    assert job_for(a, key)["state"] == "paused"
    a.control(s, key, "resume")
    assert job_for(a, key)["enabled"]
    a.control(s, key, "cancel")
    assert job_for(a, key)["state"] == "paused"
    assert a.detail(s, key)["status"] == "canceled"
    assert once(a, s) != key
    with pytest.raises(ValueError):
        a.control(s, key, "resume")


def test_daily_jobs_and_dst_contract(ctx):
    a, s = ctx
    key = a.create(
        s,
        str(uuid4()),
        "Daily check",
        zone="America/New_York",
        daily="09:30",
        count=2,
        quiet_start="00:00",
        quiet_end="00:00",
    )
    native = job_for(a, key)
    assert native["schedule"]["expr"] == "30 9 * * *"
    fire(a, key)
    assert a.detail(s, key)["status"] == "queued"
    assert len(a.inbox(s)) == 1
    # Forced native replay on same local date still delivers once.
    fire(a, key)
    assert len(a.inbox(s)) == 1
    assert len(a.detail(s, key)["events"]) == 2
    assert a.detail(s, key)["status"] == "completed"
    with pytest.raises(ValueError, match="timezone"):
        mod._schedule(None, "09:30", "Europe/Paris", 7)
    with pytest.raises(ValueError, match="disagree"):
        mod._schedule("2027-03-14T02:30:00-05:00", None, "America/New_York", 1)
    for end in ["-05:00", "-04:00"]:
        assert mod._schedule(
            "2027-11-07T01:30:00" + end, None, "America/New_York", 1
        ).endswith(end)


def test_quiet_release_cursor(ctx, monkeypatch):
    a, s = ctx
    clock = datetime(2027, 1, 1, 23, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(mod, "_now", lambda: clock)
    first = once(a, s, quiet_start="22:00", quiet_end="07:00")
    fire(a, first)
    assert not a.inbox(s)
    second = once(a, s)
    fire(a, second)
    immediate = a.inbox(s)
    assert [r["activity"] for r in immediate] == [second]
    clock += timedelta(hours=9)
    after = a.inbox(s, after=immediate[0]["id"])
    assert [r["activity"] for r in after] == [first]
    assert len(a.inbox(s)) == 2


def test_unknown_or_failed_never_appear_as_success(ctx):
    a, s = ctx
    key = once(a, s)
    job = job_for(a, key)
    attempt = executions.create_execution(job["id"], source="builtin")
    executions.mark_execution_running(attempt["id"])
    assert a.detail(s, key)["status"] == "running" and not a.inbox(s)
    executions.finish_execution(
        attempt["id"], success=False, error="Execution interrupted"
    )
    assert a.detail(s, key)["status"] == "failed" and not a.inbox(s)
    a.control(s, key, "retry")
    assert job_for(a, key)["id"] != job["id"]


def test_dead_worker_is_unknown_never_retried(ctx):
    import os
    import subprocess
    import sys

    a, scope = ctx
    key = once(a, scope)
    job = job_for(a, key)
    # Child dies after Hermes durably consumed a one-shot dispatch, before
    # completing the execution. There is no safe evidence of an outcome.
    code = """
import os,sys
from cron import executions,jobs
from hermes_constants import get_hermes_home
with jobs.use_cron_store(get_hermes_home()):
    assert jobs.claim_dispatch(sys.argv[1])
    e = executions.create_execution(sys.argv[1],source='builtin')
    executions.mark_execution_running(e['id'])
os._exit(31)
"""
    result = subprocess.run(
        [sys.executable, "-c", code, job["id"]], env=os.environ.copy(), timeout=25
    )
    assert result.returncode == 31
    assert executions.recover_interrupted_executions() >= 1
    reopened = mod.Activity()
    detail = reopened.detail(scope, key)
    assert detail["status"] == "failed" and detail["events"][-1]["status"] == "unknown"
    assert reopened.inbox(scope) == []
    with pytest.raises(ValueError, match="confirmed"):
        reopened.control(scope, key, "retry")


def test_missed_recurring_runs_do_not_burst(ctx):
    a, scope = ctx
    key = a.create(
        scope,
        str(uuid4()),
        "Check once daily",
        zone="America/New_York",
        daily="09:00",
        count=5,
        quiet_start="00:00",
        quiet_end="00:00",
    )
    j = job_for(a, key)
    stale = mod.hermes_now() - timedelta(days=4)
    jobs.update_job(j["id"], {"next_run_at": stale.isoformat()})
    assert scheduler.tick(verbose=False, sync=True) == 1
    assert scheduler.tick(verbose=False, sync=True) == 0
    assert len(a.inbox(scope)) == 1
    assert a.timeline(scope)[0]["id"] == key


def test_retry_budget_and_terminal_retention(ctx):
    a, scope = ctx
    key = once(a, scope)
    for n in range(3):
        j = job_for(a, key)
        e = executions.create_execution(j["id"], source="builtin")
        executions.mark_execution_running(e["id"])
        executions.finish_execution(
            e["id"], success=False, error="test-only failed execution"
        )
        if n < 2:
            a.control(scope, key, "retry")
        else:
            with pytest.raises(ValueError, match="limit"):
                a.control(scope, key, "retry")
    assert not a.inbox(scope)
    done = once(a, scope)
    fire(a, done)
    assert a.detail(scope, done)["status"] == "completed"
    # Hermes normally prunes completed native jobs later. Previously observed
    # successful reminders must not silently turn into failures after cleanup.
    jobs.remove_job(job_for(a, done)["id"])
    assert a.detail(scope, done)["status"] == "completed"
    assert len(a.inbox(scope)) == 1


def test_missed_registration_fails_without_poisoning_other_topics(ctx):
    a, scope = ctx
    key = once(
        a, scope, when=(datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    )
    assert a.detail(scope, key)["status"] == "failed"
    a.control(scope, key, "cancel")
    assert a.detail(scope, key)["status"] == "canceled"
    current = once(a, scope)
    assert [r["id"] for r in a.timeline(scope, limit=1)] == [current]


def test_quiesced_native_snapshot_restores_pending_and_delivered(ctx):
    from hermes_cli.backup import create_quick_snapshot, restore_quick_snapshot

    a, scope = ctx
    done = once(a, scope)
    pending = once(a, scope)
    fire(a, done)
    before = a.inbox(scope)
    pending_job = job_for(a, pending)["id"]
    snap = create_quick_snapshot(label="test-activity", hermes_home=a.home)
    assert snap
    # Simulate data loss in this isolated test profile with services quiesced.
    with a.db() as db:
        db.execute("DELETE FROM inbox")
        db.execute("DELETE FROM notice")
        db.execute("DELETE FROM topic")
    (a.home / "scripts" / mod._SCRIPT).unlink()
    jobs.remove_job(pending_job)
    assert not jobs.get_job(pending_job)
    assert restore_quick_snapshot(snap, hermes_home=a.home)
    restored = mod.Activity()
    assert restored.inbox(scope) == before
    assert restored.detail(scope, pending)["status"] == "queued"
    fire(restored, pending)
    assert [r["activity"] for r in restored.inbox(scope)] == [done, pending]


def test_daily_budget_and_cancel_quiet_notification(ctx, monkeypatch):
    a, scope = ctx
    clock = datetime(2027, 1, 1, 23, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(mod, "_now", lambda: clock)
    monkeypatch.setattr(mod, "MAX_NEW_PER_DAY", 1)
    key = once(a, scope, quiet_start="22:00", quiet_end="07:00")
    fire(a, key)
    assert a.detail(scope, key)["status"] == "completed"
    a.control(scope, key, "cancel")
    with pytest.raises(ValueError, match="Daily"):
        once(a, scope)
    clock += timedelta(days=1, hours=10)
    assert not a.inbox(scope)
    assert once(a, scope) != key


def test_authenticated_http_roundtrip_and_mode_denial(ctx):
    import asyncio
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from gateway.stalker_activity_routes import register

    activity, scope = ctx

    class Registry:
        def require(self, owner, sid, mode):
            if owner != scope.owner or sid != scope.session or mode != "agent":
                raise KeyError()

    @web.middleware
    async def trusted_test_auth(req, handler):
        owner = req.headers.get("X-Test-Principal")
        if owner:
            req["owner"] = owner
        return await handler(req)

    app = web.Application(middlewares=[trusted_test_auth])
    register(app, Registry(), activity)

    async def run():
        path = "/api/stalker/sessions/" + scope.session
        headers = {"X-Test-Principal": scope.owner}
        async with TestClient(TestServer(app)) as client:
            payload = dict(
                request_id=str(uuid4()),
                text="HTTP round trip",
                zone="UTC",
                when=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
                quiet_start="00:00",
                quiet_end="00:00",
            )
            assert (await client.post(path + "/activities", json=payload)).status == 401
            assert (
                await client.post(
                    "/api/stalker/sessions/chat/activities",
                    headers=headers,
                    json=payload,
                )
            ).status == 404
            assert (
                await client.post(
                    path + "/activities",
                    headers=headers,
                    json={**payload, "script": "unsafe.py"},
                )
            ).status == 400
            response = await client.post(
                path + "/activities", headers=headers, json=payload
            )
            assert response.status == 201, await response.text()
            key = (await response.json())["id"]
            again = await client.post(
                path + "/activities", headers=headers, json=payload
            )
            assert (await again.json())["id"] == key
            async with client.get(
                path + "/activities", headers={"X-Test-Principal": "stranger"}
            ) as denied:
                assert denied.status == 404
            # Closing the requesting client has no effect on Hermes job execution.
        await asyncio.to_thread(fire, activity, key)
        app2 = web.Application(middlewares=[trusted_test_auth])
        register(app2, Registry(), mod.Activity())
        async with TestClient(TestServer(app2)) as client:
            got = await (await client.get(path + "/inbox", headers=headers)).json()
            assert len(got["messages"]) == 1
            assert got["messages"][0]["text"] == "HTTP round trip"
            detail = await (
                await client.get(path + "/activities/" + key, headers=headers)
            ).json()
            assert detail["status"] == "completed"
            response = await client.post(
                path + "/activities",
                headers=headers,
                json={**payload, "request_id": str(uuid4())},
            )
            fresh = (await response.json())["id"]
            result = await client.post(
                path + "/activities/" + fresh + "/control",
                headers=headers,
                json={"action": "cancel"},
            )
            assert (await result.json())["status"] == "canceled"

    asyncio.run(run())
