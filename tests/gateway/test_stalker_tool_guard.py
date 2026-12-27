"""Loopback HTTP + native Hermes approval queue and in-memory tool, no provider."""
import asyncio
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_history import History
from gateway.stalker_lifecycle import Runs
from gateway.stalker_tool_guard import Refused, ToolGuard, register_tool_approval_routes
from hermes_cli.stalker_permissions import ApprovalLedger
from tools.todo_tool import TodoStore


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["once", "deny", "cancel"])
async def test_authenticated_approval_and_native_tool(tmp_path, choice):
    history = History(tmp_path / "history.db")
    runs = Runs(history)
    session = history.allocate("owner", "agent")
    history.mark_ready("owner", session["id"])
    row, new = runs.reserve("owner", session["id"], "req", "read todo", "local")
    assert new
    runs.update("owner", row["id"], status="running")
    guard = ToolGuard(SimpleNamespace(runs=runs, history=history),
                      ApprovalLedger(tmp_path / "approvals.db"))
    scope = guard.scope("owner", row["id"])
    store = TodoStore()
    store.write([{"id":"1", "content":"local test item", "status":"pending"}])

    @web.middleware
    async def test_auth(request, handler):
        if request.headers.get("Authorization") == "Owner test":
            request["owner"] = "owner"
        elif request.headers.get("Authorization") == "Other test":
            request["owner"] = "other"
        return await handler(request)

    app = web.Application(middlewares=[test_auth])
    register_tool_approval_routes(app, guard)
    loop = asyncio.get_running_loop()
    ready = asyncio.Event()
    events = []

    def emit(name, payload):
        events.append(name)
        if name == "approval.request":
            loop.call_soon_threadsafe(ready.set)

    with pytest.raises(Refused):
        guard.read_todo(scope, arguments={"todos": []}, store=store, emit=emit)

    async with TestClient(TestServer(app)) as client:
        root = f"/api/stalker/runs/{row['id']}/approvals"
        own = {"Authorization": "Owner test"}
        other = {"Authorization": "Other test"}
        worker = asyncio.create_task(asyncio.to_thread(
            guard.read_todo, scope, arguments={}, store=store, emit=emit))
        try:
            await asyncio.wait_for(ready.wait(), timeout=5)
            assert (await client.get(root)).status == 401
            assert (await client.get(root, headers=other)).status == 404
            response = await client.get(root, headers=own)
            assert response.status == 200
            pending = (await response.json())["approvals"]
            assert len(pending) == 1
            assert pending[0]["choices"] == ["once", "deny"]
            rid = pending[0]["request_id"]
            assert (await client.post(root + "/" + rid, headers=other,
                                      json={"choice":"once"})).status == 404
            assert (await client.post(root + "/" + rid, headers=own,
                                      json={"choice":"always"})).status == 400
            assert events == ["approval.request"]
            if choice == "cancel":
                guard.cancel(scope)
            else:
                response = await client.post(root + "/" + rid, headers=own,
                                             json={"choice":choice})
                assert response.status == 200
                assert await response.json() == {"accepted":True}
            if choice == "once":
                result = await asyncio.wait_for(worker, timeout=5)
                assert result["summary"]["pending"] == 1
                assert result["todos"][0]["content"] == "local test item"
                assert events == ["approval.request", "tool.started", "tool.completed"]
            else:
                with pytest.raises(Refused):
                    await asyncio.wait_for(worker, timeout=5)
                assert events == ["approval.request"]
            assert (await client.post(root + "/" + rid, headers=own,
                                      json={"choice":"once"})).status == 409
            assert (await (await client.get(root, headers=own)).json()) == {"approvals":[]}
        finally:
            guard.cancel(scope)
            if not worker.done():
                await asyncio.wait_for(asyncio.gather(worker, return_exceptions=True), timeout=5)
