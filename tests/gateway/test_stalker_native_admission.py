import json
from dataclasses import replace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_native_admission import AdmissionDenied, NativeAdmission, configured, parse_scope
from gateway.config import PlatformConfig
from gateway.platforms.api_server import APIServerAdapter
from hermes_cli.stalker_permissions import Scope
from hermes_state import SessionDB
from tests.gateway.test_session_api import _create_session_app


TOKEN = "private-test-bridge-credential-123456789"
API = "ordinary-test-api-token"
S = Scope("owner", "stalker_" + "a" * 32, "b" * 32, "chat")
UPSTREAM = "run_" + "c" * 32


def headers(scope=S, token=TOKEN):
    return {"Authorization": "Bearer " + API, "X-Stalker-Bridge-Token": token,
            "X-Stalker-Scope": json.dumps(scope.__dict__)}


def test_admission_identity_is_durable_and_unique(tmp_path):
    assert configured(TOKEN, API, "127.0.0.1")
    assert not configured(TOKEN, TOKEN, "127.0.0.1")
    assert not configured(TOKEN, API, "0.0.0.0")
    with pytest.raises(AdmissionDenied):
        parse_scope(headers(token=API), TOKEN, S.session_id)
    with pytest.raises(AdmissionDenied):
        parse_scope(headers(), TOKEN, "stalker_" + "d" * 32)
    assert parse_scope(headers(), TOKEN, S.session_id) == S
    path = tmp_path / "private.db"
    NativeAdmission(path).reserve(S, UPSTREAM)
    reopened = NativeAdmission(path)
    assert reopened.resolve(S, UPSTREAM)
    assert not reopened.resolve(replace(S, mode="agent"), UPSTREAM)
    with pytest.raises(AdmissionDenied):
        reopened.reserve(S, "run_" + "d" * 32)
    with pytest.raises(AdmissionDenied):
        reopened.reserve(replace(S, run_id="e" * 32, mode="agent"), "run_" + "d" * 32)


@pytest.mark.asyncio
async def test_native_session_stream_rejects_wrong_admission_before_model(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    db = SessionDB(tmp_path / "native.db")
    db.create_session(S.session_id, "hermes_browser")
    adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={
        "key": API, "host": "127.0.0.1", "stalker_private_profile": "default",
    }))
    # Inject a synthetic server-side secret, never a real config or credential.
    adapter._stalker_bridge_token = TOKEN
    adapter._session_db = db
    calls = []

    async def fake_run(**kwargs):
        assert kwargs["stalker_private_scope"] == S
        calls.append(kwargs["active_run_id"])
        return {"final_response": "local fixture", "session_id": S.session_id,
                "messages": []}, {}

    adapter._run_agent = fake_run
    try:
        async with TestClient(TestServer(_create_session_app(adapter))) as client:
            base = "/api/sessions/" + S.session_id + "/chat/stream"
            body = {"message": "fixture"}
            for invalid in ({"Authorization": "Bearer " + API},
                            headers(token=API),
                            headers(replace(S, session_id="stalker_" + "d" * 32)),
                            headers(replace(S, owner="other"))):
                response = await client.post(base, json=body, headers=invalid)
                assert response.status == 403
                await response.read()
            assert calls == []
            response = await client.post(base, json=body, headers=headers())
            assert response.status == 200
            await response.read()
            assert len(calls) == 1
            for invalid in (headers(), headers(replace(S, run_id="f" * 32, mode="agent"))):
                response = await client.post(base, json=body, headers=invalid)
                assert response.status == 403
                await response.read()
            assert len(calls) == 1
    finally:
        db.close()


def test_private_runtime_tool_dispatch_fails_closed_before_handlers():
    from types import SimpleNamespace
    from run_agent import AIAgent

    def must_not_execute(*args, **kwargs):
        pytest.fail("Private run reached an unguarded tool handler")

    agent = SimpleNamespace(_stalker_private_scope=S,
                            _execute_tool_calls_sequential=must_not_execute,
                            _execute_tool_calls_concurrent=must_not_execute)
    calls = [SimpleNamespace(id="call-1", function=SimpleNamespace(name="todo", arguments="{}")),
             SimpleNamespace(id="call-2", function=SimpleNamespace(name="terminal", arguments="{}"))]
    messages = []
    AIAgent._execute_tool_calls(agent, SimpleNamespace(tool_calls=calls), messages, "fixture")
    assert [message["tool_call_id"] for message in messages] == ["call-1", "call-2"]
    assert all("private Stalker tool policy" in message["content"] for message in messages)


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["once", "deny", "stop"])
async def test_exact_native_todo_run_with_real_http_approval(tmp_path, monkeypatch, choice):
    import asyncio
    from types import SimpleNamespace
    from run_agent import AIAgent
    from tools.todo_tool import TodoStore

    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    db = SessionDB(tmp_path / "native.db")
    db.create_session(S.session_id, "hermes_browser")
    adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={
        "key": API, "host": "127.0.0.1", "stalker_private_profile": "default",
        "stalker_native_todo_enabled": True,
    }))
    adapter._stalker_bridge_token = TOKEN
    adapter._session_db = db
    results = []

    async def fake_run(**kwargs):
        native = kwargs["stalker_native_todo"]
        assert native.bound_scope == S
        store = TodoStore()
        store.write([{"id": "1", "content": "private fixture", "status": "pending"}])
        agent = SimpleNamespace(_stalker_private_scope=S, _stalker_native_todo=native,
                                _todo_store=store)
        adapter._active_run_agents[kwargs["active_run_id"]] = agent
        calls = [SimpleNamespace(id="call-one", function=SimpleNamespace(
            name="todo", arguments="{}")),
            SimpleNamespace(id="call-one", function=SimpleNamespace(
                name="todo", arguments="{}")),
            SimpleNamespace(id="mutation", function=SimpleNamespace(
                name="todo", arguments='{"todos":[]}'))]
        await asyncio.to_thread(AIAgent._execute_tool_calls, agent,
                                SimpleNamespace(tool_calls=calls), results, "fixture")
        assert len(store.read()) == 1
        return {"final_response": "fixture", "session_id": S.session_id,
                "messages": []}, {}

    adapter._run_agent = fake_run
    app = _create_session_app(adapter)
    private = "/api/stalker-private/sessions/{session_id}/runs/{run_id}/approvals"
    app.router.add_get(private, adapter._handle_stalker_native_pending)
    app.router.add_post(private + "/{request_id}", adapter._handle_stalker_native_decision)
    app.router.add_post("/v1/runs/{run_id}/approval", adapter._handle_run_approval)
    app.router.add_post("/v1/runs/{run_id}/stop", adapter._handle_stop_run)
    try:
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/api/sessions/" + S.session_id + "/chat/stream",
                                         json={"message":"fixture"}, headers=headers())
            assert response.status == 200
            upstream = None
            request_id = None
            async with asyncio.timeout(10):
                event = ""
                while request_id is None:
                    line = (await response.content.readline()).decode().strip()
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    if line.startswith("data:"):
                        data = json.loads(line[5:].strip())
                        upstream = data["run_id"]
                        if event == "approval.request":
                            request_id = data["request_id"]
            endpoint = "/api/stalker-private/sessions/" + S.session_id + "/runs/" + upstream + "/approvals"
            pending = await client.get(endpoint, headers=headers())
            assert pending.status == 200
            assert (await pending.json())["approvals"][0]["request_id"] == request_id
            assert (await client.get(endpoint, headers=headers(replace(S, mode="agent")))).status == 403
            assert (await client.post(endpoint + "/" + request_id, headers=headers(),
                                      json={"choice":"always"})).status == 400
            assert (await client.post(endpoint + "/" + "a"*32, headers=headers(),
                                      json={"choice":"once"})).status == 409
            assert (await client.post("/v1/runs/"+upstream+"/approval", headers=headers(),
                                      json={"choice":"once"})).status == 403
            if choice == "stop":
                # Exercise native stop-side cancellation of the registered fixture agent.
                stopped = await client.post("/v1/runs/"+upstream+"/stop", headers=headers(), json={})
                assert stopped.status == 200
            else:
                decision = await client.post(endpoint + "/" + request_id, headers=headers(),
                                             json={"choice":choice})
                assert decision.status == 200
                assert await decision.json() == {"accepted": True}
            final_events = (await asyncio.wait_for(response.read(), timeout=10)).decode()
            if choice == "once":
                assert "event: tool.started" in final_events and "event: tool.completed" in final_events
            else:
                assert "event: tool.started" not in final_events
            assert (await client.post(endpoint + "/" + request_id, headers=headers(),
                                      json={"choice":"once"})).status in (403, 409)
            assert len(results) == 3
            if choice == "once":
                assert json.loads(results[0]["content"])["todos"][0]["content"] == "private fixture"
            else:
                assert "private Stalker tool policy" in results[0]["content"]
            assert all("private Stalker tool policy" in row["content"] for row in results[1:])
    finally:
        db.close()


@pytest.mark.asyncio
async def test_unsafe_native_approval_store_denies_before_generation(tmp_path, monkeypatch):
    import os
    if os.name != "posix":
        pytest.skip("POSIX mode guard")
    home = tmp_path / "hermes"
    monkeypatch.setenv("HERMES_HOME", str(home))
    private = home / "stalker"
    private.mkdir(parents=True, mode=0o700)
    unsafe = private / "native-approvals.db"
    unsafe.write_bytes(b"fixture")
    unsafe.chmod(0o644)
    db = SessionDB(tmp_path / "native.db")
    db.create_session(S.session_id, "hermes_browser")
    adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={
        "key": API, "host": "127.0.0.1", "stalker_private_profile": "default",
        "stalker_native_todo_enabled": True,
    }))
    adapter._stalker_bridge_token = TOKEN
    adapter._session_db = db

    async def denied_generation(**kwargs):
        pytest.fail("insecure approval database reached native generation")

    adapter._run_agent = denied_generation
    try:
        async with TestClient(TestServer(_create_session_app(adapter))) as client:
            response = await client.post("/api/sessions/" + S.session_id + "/chat/stream",
                                         json={"message":"fixture"}, headers=headers())
            assert response.status == 403
            assert unsafe.read_bytes() == b"fixture"
    finally:
        db.close()
