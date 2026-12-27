"""Integration using actual registry, SessionDB and mounted aiohttp routes.

The owner middleware is synthetic; the deployment imports these routes inside
the existing authenticated bridge. No provider or external service is called.
"""
import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_extensions import register_context
from hermes_state import SessionDB
from tests.gateway.stalker_context_fixture import setup_db


@pytest.mark.parametrize("recall", [False, True])
def test_combined_routes_capabilities_scoped_listing_readonly_recall(setup_db, recall):
    history, sessions, ids = setup_db
    source = ids["chat"]
    messages = sessions.append_message(source, "user", "Meet up at the gym.")
    readonly = SessionDB(sessions.db_path, read_only=True) if recall else None

    async def scenario():
        @web.middleware
        async def session(req, handler):
            if req.headers.get("X-Test-Auth") != "eva":
                raise web.HTTPUnauthorized()
            req["owner"] = "eva"
            return await handler(req)
        app = web.Application(middlewares=[session])
        register_context(app, history, sessions=readonly)
        async with TestClient(TestServer(app), headers={"X-Test-Auth":"eva"}) as client:
            root = "/api/stalker/sessions/"
            cap = await client.get(root+source+"/context-capabilities")
            assert cap.status == 200
            assert await cap.json() == {"textFiles": True, "fileSummary":True, "pdfSummary":True,
                "recall":False, "shareWithAgent":recall, "python":False, "webSearch":False,"pdf":False}
            assert (await client.get(root+ids["foreign"]+"/context-capabilities")).status == 404
            upload = await client.post(root+source+"/files", data=b"Text to analyze",
                headers={"X-Stalker-Filename":"Text.txt", "Content-Type":"text/plain"})
            assert upload.status == 201
            file = await upload.json()
            route = root+source+"/files"
            assert (await (await client.get(route)).json())["files"] == [file]
            assert (await (await client.get(root+ids["private"]+"/files")).json())["files"] == []
            artifact = await client.post(route+"/"+file["id"]+"/summary")
            assert artifact.status == 201
            art = await artifact.json()
            async with client.get(route+"/"+art["id"]) as res:
                assert b"Words: 3\n" in await res.read()
            consent = await client.put(root+source+"/share-with-agent", json={"enabled":True})
            if recall:
                assert consent.status == 204
                result = await client.post(root+ids["agent"]+"/recall",json={"query":"gym"})
                q, = (await result.json())["quotes"]
                assert q["message_id"] == messages
            else:
                assert consent.status == 404
    try:
        asyncio.run(scenario())
    finally:
        if readonly is not None:
            readonly.close()
