"""Encrypted synthetic-device state only; no network transport or subscriptions."""

import base64
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from cron import jobs, scheduler
from gateway.stalker_activity import Activity, AgentScope
from gateway.stalker_history import History, Missing
from gateway.stalker_push import PushStore


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def fixture_subscription(suffix):
    point = (
        ec
        .generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
    return {
        "endpoint": "https://push.test.invalid/" + suffix,
        "keys": {"p256dh": b64(point), "auth": b64(b"synthetic-key-16")},
    }


@pytest.fixture
def ctx(monkeypatch, tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir(mode=0o700)
    monkeypatch.setenv("HERMES_HOME", str(profile))
    monkeypatch.setenv("HERMES_TIMEZONE", "UTC")
    history = History(tmp_path / "history.db")
    sid = history.allocate("owner", "agent")["id"]
    history.mark_ready("owner", sid)
    scope = AgentScope("owner", "agent", sid)
    key = Fernet.generate_key()
    path = profile / "stalker" / "push-test.db"

    def reopen(encryption_key=key):
        return PushStore(
            path,
            encryption_key=encryption_key,
            allowed_hosts={"push.test.invalid"},
            history=history,
        )

    activity = Activity()
    yield reopen, scope, activity, path


def emit(activity, scope, title):
    key = activity.create(
        scope,
        str(uuid4()),
        title,
        zone="UTC",
        when=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        quiet_start="00:00",
        quiet_end="00:00",
    )
    with activity.db() as db:
        jid = db.execute("SELECT job FROM topic WHERE id=?", (key,)).fetchone()[0]
    with jobs.use_cron_store(activity.home):
        assert jobs.trigger_job(jid)
        assert scheduler.tick(verbose=False, sync=True) == 1
    return activity.inbox(scope)[-1]["id"]


def test_consent_private_storage_scoping_and_delivery_dedupe(ctx):
    reopen, scope, activity, path = ctx
    store = reopen()
    assert not store.ready
    one, two = str(uuid4()), str(uuid4())
    sub = fixture_subscription("device-one-fixture")
    with pytest.raises(PermissionError):
        store.enroll(scope, one, sub)
    with pytest.raises(PermissionError):
        store.enroll(
            AgentScope("owner", "chat", scope.session), one, sub, explicit_opt_in=True
        )
    with pytest.raises(Missing):
        store.enroll(
            AgentScope("stranger", "agent", scope.session),
            one,
            sub,
            explicit_opt_in=True,
        )
    with pytest.raises(ValueError, match="allowlist"):
        store.enroll(
            scope,
            one,
            {**sub, "endpoint": "https://outside.invalid/exfil"},
            explicit_opt_in=True,
        )
    store.enroll(scope, one, sub, explicit_opt_in=True)
    with pytest.raises(ValueError, match="already"):
        store.enroll(scope, two, sub, explicit_opt_in=True)
    store.enroll(
        scope, two, fixture_subscription("device-two-fixture"), explicit_opt_in=True
    )
    assert sub["endpoint"].encode() not in path.read_bytes()
    assert sub["keys"]["auth"].encode() not in path.read_bytes()
    assert all(set(row) == {"device", "active"} for row in store.list_devices(scope))
    assert store.enqueue(scope, activity, 1) == 0
    notice = emit(activity, scope, "Private fixture message never in push payload")
    assert store.enqueue(scope, activity, notice) == 2
    assert store.enqueue(scope, activity, notice) == 0
    store.revoke(scope, two)
    assert store.claim(scope, activity, two, notice) is None
    delivery = store.claim(scope, activity, one, notice)
    assert delivery and delivery.subscription == sub
    assert "device-one" not in repr(delivery)
    assert set(delivery.payload) == {"version", "activity", "notice"}
    # Fixed synthetic transport receipt only; does not invoke a push endpoint.
    synthetic = lambda d: "delivered" if d.payload["notice"] == notice else "failed"
    assert store.finish(scope, delivery, synthetic(delivery))
    assert not store.finish(scope, delivery, "delivered")
    again = reopen()
    assert again.claim(scope, activity, one, notice) is None
    assert again.enqueue(scope, activity, notice) == 0
    store.revoke(scope, one)
    assert not store.list_devices(scope)[0]["active"]


def test_unknown_claim_expiry_remain_fail_closed(ctx):
    reopen, scope, activity, path = ctx
    store = reopen()
    device = str(uuid4())
    store.enroll(scope, device, fixture_subscription("recovery"), explicit_opt_in=True)
    notice = emit(activity, scope, "First")
    assert store.enqueue(scope, activity, notice) == 1
    with pytest.raises(InvalidToken):
        reopen(Fernet.generate_key()).claim(scope, activity, device, notice)
    claimed = store.claim(scope, activity, device, notice)
    assert claimed
    restored = reopen()
    with pytest.raises(ValueError):
        restored.recover()
    assert restored.recover(sender_stopped=True) == 1
    assert restored.claim(scope, activity, device, notice) is None
    assert not restored.finish(scope, claimed, "delivered")
    second = emit(activity, scope, "Second")
    assert restored.enqueue(scope, activity, second) == 1
    item = restored.claim(scope, activity, device, second)
    assert item and restored.finish(scope, item, "expired")
    assert restored.list_devices(scope) == [{"device": device, "active": 0}]
    third = emit(activity, scope, "Third")
    assert restored.enqueue(scope, activity, third) == 0


def test_delivery_rechecks_quiet_hours_and_current_consent(ctx, monkeypatch):
    from gateway import stalker_activity as act, stalker_push as push

    reopen, scope, activity, path = ctx
    store = reopen()
    device = str(uuid4())
    store.enroll(scope, device, fixture_subscription("quiet"), explicit_opt_in=True)
    clock = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(act, "_now", lambda: clock)
    monkeypatch.setattr(push, "_now", lambda: clock)
    key = activity.create(
        scope,
        str(uuid4()),
        "quiet-check",
        zone="UTC",
        when=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    )
    with activity.db() as db:
        job = db.execute("SELECT job FROM topic WHERE id=?", (key,)).fetchone()[0]
    with jobs.use_cron_store(activity.home):
        assert jobs.trigger_job(job)
        assert scheduler.tick(verbose=False, sync=True) == 1
    notice = activity.inbox(scope)[-1]["id"]
    assert store.enqueue(scope, activity, notice) == 1
    clock = clock.replace(hour=23)
    assert store.claim(scope, activity, device, notice) is None
    clock = clock.replace(hour=12)
    store.revoke(scope, device)
    assert store.claim(scope, activity, device, notice) is None


def test_real_bridge_disables_unconfigured_push(tmp_path):
    import asyncio
    from secrets import token_urlsafe
    from aiohttp import BasicAuth
    from aiohttp.test_utils import TestClient, TestServer
    from gateway.stalker_bridge import Config, create_app

    async def run():
        dist = tmp_path / "dist"
        dist.mkdir()
        (dist / "index.html").write_text('<meta name="stalker-mode" content="live">')
        (dist / "push-worker.js").write_text("/* isolated worker static fixture */")
        cfg = Config(
            "http://127.0.0.1:4174",
            "http://127.0.0.1:8642",
            None,
            None,
            token_urlsafe(),
            token_urlsafe(),
            stalker_bridge_token=token_urlsafe(),
        )
        directory = tmp_path / "edge"
        app = create_app(cfg, dist, state_dir=directory)
        h = History(directory / "history.db")
        ids = {}
        for owner, mode in [
            ("owner", "agent"),
            ("owner", "chat"),
            ("foreign", "agent"),
        ]:
            sid = h.allocate(owner, mode)["id"]
            h.mark_ready(owner, sid)
            ids[(owner, mode)] = sid
        auth = BasicAuth("owner", cfg.password)
        headers = {"Host": "127.0.0.1:4174", "Origin": cfg.origin}
        prefix = "/api/stalker/sessions/"
        base = prefix + ids[("owner", "agent")] + "/push"
        async with TestClient(TestServer(app)) as client:
            assert (await client.get(base, headers=headers)).status == 401
            assert (
                await client.get(
                    prefix + ids[("owner", "chat")] + "/push",
                    headers=headers,
                    auth=auth,
                )
            ).status == 404
            assert (
                await client.get(
                    prefix + ids[("foreign", "agent")] + "/push",
                    headers=headers,
                    auth=auth,
                )
            ).status == 404
            res = await client.get(base, headers=headers, auth=auth)
            assert await res.json() == {"ready": False, "devices": []}
            path = base + "/devices/" + str(uuid4())
            payload = {
                "opt_in": True,
                "subscription": fixture_subscription("never-send"),
            }
            assert (
                await client.post(
                    path,
                    headers={**headers, "Origin": "https://elsewhere.invalid"},
                    auth=auth,
                    json=payload,
                )
            ).status == 403
            assert (
                await client.post(path, headers=headers, auth=auth, json=payload)
            ).status == 503
            assert (await client.get("/push-worker.js", headers=headers)).status == 401
            assert (
                await client.get("/push-worker.js", headers=headers, auth=auth)
            ).status == 200

    asyncio.run(run())


def test_synthetic_device_route_explicit_consent_and_offline_revocation(ctx):
    import asyncio
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from gateway.stalker_push_routes import register

    reopen, scope, activity, path = ctx
    store = reopen()

    @web.middleware
    async def fixture_auth(req, handler):
        if req.headers.get("X-Test-Owner") == "owner":
            req["owner"] = "owner"
        return await handler(req)

    async def run():
        readiness = True
        app = web.Application(middlewares=[fixture_auth])
        register(app, store.history, store=store, sender_ready=lambda: readiness)
        prefix = "/api/stalker/sessions/" + scope.session + "/push"
        device = str(uuid4())
        route = prefix + "/devices/" + device
        sub = fixture_subscription("fixture-http")
        h = {"X-Test-Owner": "owner"}
        async with TestClient(TestServer(app)) as client:
            assert (
                await client.post(route, json={"opt_in": True, "subscription": sub})
            ).status == 401
            assert (
                await client.post(
                    route, headers=h, json={"opt_in": False, "subscription": sub}
                )
            ).status == 400
            assert (
                await client.post(
                    route,
                    headers=h,
                    json={"opt_in": True, "subscription": sub, "sender_ready": True},
                )
            ).status == 400
            response = await client.post(
                route, headers=h, json={"opt_in": True, "subscription": sub}
            )
            assert response.status == 201
            status = await (await client.get(prefix, headers=h)).json()
            assert status == {
                "ready": True,
                "devices": [{"device": device, "active": 1}],
            }
            assert sub["endpoint"] not in str(status)
            notice = await asyncio.to_thread(
                emit, activity, scope, "Generic receipt fixture"
            )
            assert store.enqueue(scope, activity, notice) == 1
            readiness = False
            assert (await client.delete(route, headers=h)).status == 200
            assert store.claim(scope, activity, device, notice) is None
            assert not (await (await client.get(prefix, headers=h)).json())["ready"]

    asyncio.run(run())
