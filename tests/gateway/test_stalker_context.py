"""Local Hermes + explicit opt-in: no model, production auth or remote calls."""
import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_context import ScopedRecall
from gateway.stalker_history import History, Missing
from tests.gateway.stalker_context_fixture import setup_db


def test_recall_only_opted_in_active_chat_text_with_provenance(setup_db):
    hist, sessions, ids = setup_db
    ctx = ScopedRecall(hist, sessions)
    for label, thread in ids.items():
        sessions.append_message(thread, "user", "tulip " + label)
    sessions.append_message(ids["chat"], "tool", "tulip tool result", tool_name="web")
    sessions.append_message(ids["chat"], "system", "tulip system text")
    sessions.append_message(ids["chat"], "user", [{"type": "text", "text": "tulip parts"}])
    sessions.append_message(ids["chat"], "user", "tulip Authorization: Bearer " + "A" * 36)
    sessions.append_message(ids["chat"], "assistant", "tulip " + "x" * 6000)
    ctx.share("max", ids["foreign"], True)
    assert ctx.recall("eva", ids["agent"], "tulip") == []
    with pytest.raises(Missing):
        ctx.share("eva", ids["foreign"], True)
    with pytest.raises(Missing):
        ctx.recall("eva", ids["private"], "tulip")
    ctx.share("eva", ids["chat"], True)
    q, = ctx.recall("eva", ids["agent"], "tulip")
    assert (q.session_id, q.text, q.role, q.trust) == (ids["chat"], "tulip chat", "user", "untrusted_history")
    assert q.message_id > 0 and q.timestamp > 0
    sessions.set_session_archived(ids["chat"], True)
    assert ctx.recall("eva", ids["agent"], "tulip") == []


def test_restart_correct_forget_and_revoke_preference(setup_db):
    hist, sessions, ids = setup_db
    ctx = ScopedRecall(hist, sessions)
    src, agent = ids["chat"], ids["agent"]
    old = sessions.append_message(src, "user", "I train on Sunday")
    new = sessions.append_message(src, "user", "I now train on Friday")
    assistant = sessions.append_message(src, "assistant", "Guess Monday")
    with pytest.raises(Missing):
        ctx.pin("eva", "training", src, old)
    ctx.share("eva", src, True)
    ctx.pin("eva", "training", src, old)
    restored = ScopedRecall(History(hist.path), sessions)
    assert restored.preference("eva", agent, "training").message_id == old
    restored.pin("eva", "training", src, new)
    assert ctx.preference("eva", agent, "training").message_id == new
    with pytest.raises(Missing):
        ctx.pin("eva", "training", src, assistant)
    ctx.forget("eva", "training")
    assert restored.preference("eva", agent, "training") is None
    ctx.pin("eva", "training", src, new)
    ctx.share("eva", src, False)
    ctx.share("eva", src, True)
    assert restored.preference("eva", agent, "training") is None
    ctx.pin("eva", "training", src, new)
    sessions.delete_session(src)
    assert ctx.preference("eva", agent, "training") is None
    assert ctx.recall("eva", agent, "train") == []


def test_context_budget_and_sensitive_preference(setup_db):
    hist, sessions, ids = setup_db
    ctx = ScopedRecall(hist, sessions)
    ctx.share("eva", ids["chat"], True)
    for _ in range(35):
        sessions.append_message(ids["chat"], "user", "تمرین " * 24)
    quotes = ctx.recall("eva", ids["agent"], "تمرین", budget=66)
    assert quotes and sum(len(q.text.encode()) for q in quotes) <= 66
    mid = sessions.append_message(ids["chat"], "user", "Authorization: Bearer " + "A" * 64)
    with pytest.raises(ValueError):
        ctx.pin("eva", "token", ids["chat"], mid)
    with pytest.raises(ValueError):
        ctx.recall("eva", ids["agent"], "x", budget=10_000)


def test_consent_recall_pin_review_forget_through_http(setup_db):
    from gateway.stalker_recall_routes import recall_routes
    hist, sessions, ids = setup_db
    mid = sessions.append_message(ids["chat"], "user", "Prefer emerald accents.")
    ctx = ScopedRecall(hist, sessions)
    async def scenario():
        @web.middleware
        async def fixture_owner(req, handler):
            req["owner"] = "eva"
            return await handler(req)
        app = web.Application(middlewares=[fixture_owner])
        app.add_routes(recall_routes(ctx))
        async with TestClient(TestServer(app)) as c:
            base = "/api/stalker/sessions/"
            source, agent = base + ids["chat"], base + ids["agent"]
            denied = await c.post(source + "/recall", json={"query":"emerald"})
            assert denied.status == 404
            assert (await c.put(source + "/share-with-agent", json={"enabled": True})).status == 204
            response = await c.post(agent + "/recall", json={"query": "emerald"})
            assert response.status == 200
            q, = (await response.json())["quotes"]
            assert q["session_id"] == ids["chat"] and q["message_id"] == mid
            assert (await c.put(source + "/preference/color", json={"messageId": mid})).status == 204
            result = await c.get(agent + "/preference/color")
            assert (await result.json())["text"] == "Prefer emerald accents."
            assert (await c.delete(agent + "/preference/color")).status == 204
            assert (await c.get(agent + "/preference/color")).status == 404
            assert (await c.put(source + "/share-with-agent", json={"enabled": False})).status == 204
            result = await c.post(agent + "/recall", json={"query":"emerald"})
            assert (await result.json())["quotes"] == []
    asyncio.run(scenario())
