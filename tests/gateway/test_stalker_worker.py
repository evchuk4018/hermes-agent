"""Verify no Python execution is admitted without independent worker isolation."""
import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_extensions import register_context
from gateway.stalker_history import Missing
from gateway.stalker_worker import IsolatedPythonUnavailable, WorkerUnavailable
from tests.gateway.stalker_context_fixture import setup_db


def test_worker_deployment_prerequisite_denies_even_with_valid_scope(setup_db):
    history, _, ids = setup_db
    worker = IsolatedPythonUnavailable(history)
    assert worker.ready is False
    for sid in (ids["chat"], ids["agent"]):
        with pytest.raises(WorkerUnavailable, match="not configured"):
            worker.admit("eva", sid)
    with pytest.raises(Missing):
        worker.admit("eva", ids["foreign"])


def test_authenticated_disabled_worker_does_not_parse_code_or_accept_claims(setup_db):
    history, _, ids = setup_db

    async def scenario():
        @web.middleware
        async def authenticated(req, handler):
            if req.headers.get("X-Test-Owner") == "eva":
                req["owner"] = "eva"
            return await handler(req)
        app = web.Application(middlewares=[authenticated])
        register_context(app, history)
        async with TestClient(TestServer(app)) as client:
            session = "/api/stalker/sessions/" + ids["chat"]
            assert (await client.post(session + "/python", data=b"malformed")).status == 401
            headers = {"X-Test-Owner": "eva"}
            cap = await (await client.get(session + "/context-capabilities", headers=headers)).json()
            assert cap["python"] is False
            assert cap["pdf"] is False
            result = await client.post(session + "/python", headers=headers, json={
                "code": "print(42)", "approved": True, "backend": "local",
                "isolationVerified": True})
            assert result.status == 503
            assert await result.json() == {"error": "isolated_worker_unavailable"}
            # Malformed/non-JSON bytes do not get interpreted or dispatched.
            assert (await client.post(session + "/python", headers=headers, data=b"\xff")).status == 503
            other = "/api/stalker/sessions/" + ids["foreign"] + "/python"
            assert (await client.post(other, headers=headers)).status == 404

    asyncio.run(scenario())
