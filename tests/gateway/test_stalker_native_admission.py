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
