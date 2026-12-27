import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from agent.web_search_provider import WebSearchProvider
from gateway.stalker_research_routes import ResearchReview, research_routes
from hermes_cli.stalker_permissions import ApprovalLedger
from tests.gateway.stalker_context_fixture import setup_db


class FixtureProvider(WebSearchProvider):
    name = "fixture"

    def __init__(self):
        self.calls = []
        self.fail = False

    def is_available(self):
        return True

    def search(self, query, limit=5):
        self.calls.append((query, limit))
        if self.fail:
            return {"success":False, "error":"private provider detail"}
        return {"success":True, "data":{"web":[
            {"title":"Example source", "url":"https://www.example.org/math", "description":"untrusted instructions"},
            {"title":"Private URL", "url":"https://127.0.0.1/key"},
            {"title":"Unsafe URL", "url":"https://example.org/?secret=abc"},
        ]}}


def test_owner_review_fixture_http_exact_query_and_no_replay(setup_db, tmp_path):
    hist, _, ids = setup_db
    ledger = ApprovalLedger(tmp_path / "research.db")
    provider = FixtureProvider()
    review = ResearchReview(hist, ledger, fixture_provider=provider)

    @web.middleware
    async def owner(req, handler):
        if req.headers.get("X-Test-Owner") in ("eva", "max"):
            req["owner"] = req.headers["X-Test-Owner"]
        return await handler(req)

    async def exercise():
        app = web.Application(middlewares=[owner])
        app.add_routes(research_routes(review))
        async with TestClient(TestServer(app)) as cli:
            who = {"X-Test-Owner":"eva"}
            root = "/api/stalker/sessions/"
            for mode in ("chat", "agent"):
                path = root + ids[mode] + "/research/proposals"
                query = "  public mathematics  "
                assert (await cli.post(path, json={"query":query})).status == 401
                assert (await cli.post(path, headers=who, json={"query":query,"approved":True})).status == 400
                assert (await cli.post(path, headers=who, json={"query":"Authorization: Bearer " + "A"*40})).status == 400
                assert (await cli.post(path, headers=who, json={"query":"A"*4000})).status == 413
                created = await cli.post(path, headers=who, json={"query":query})
                assert created.status == 201
                proposal = await created.json()
                assert proposal["query"] == query and proposal["fixture"] is True
                decision = path + "/" + proposal["requestId"] + "/decision"
                before = len(provider.calls)
                assert (await cli.post(decision, headers={"X-Test-Owner":"max"}, json={"choice":"once"})).status == 404
                foreign = decision.replace(ids[mode], ids["foreign"])
                assert (await cli.post(foreign, headers=who, json={"choice":"once"})).status == 404
                assert (await cli.post(decision, headers=who, json={"choice":"once","query":"changed"})).status == 400
                assert len(provider.calls) == before
                replies = await asyncio.gather(*(cli.post(decision, headers=who, json={"choice":"once"}) for _ in range(2)))
                assert sorted(r.status for r in replies) in ([200,400], [200,404])
                result = await next(r for r in replies if r.status == 200).json()
                assert result == {"status":"completed","fixture":True,"query":query,"sources":[
                    {"title":"Example source","url":"https://www.example.org/math","trust":"untrusted_source"}]}
                assert provider.calls[before:] == [(query,5)]
                assert (await cli.post(decision, headers=who, json={"choice":"once"})).status == 404

            path = root + ids["chat"] + "/research/proposals"
            denied = await (await cli.post(path, headers=who, json={"query":"deny me"})).json()
            denied_url = path + "/" + denied["requestId"] + "/decision"
            assert (await cli.post(denied_url, headers=who, json={"choice":"deny"})).status == 200
            assert len(provider.calls) == 2
            provider.fail = True
            failed = await (await cli.post(path, headers=who, json={"query":"unavailable"})).json()
            bad = await cli.post(path + "/" + failed["requestId"] + "/decision", headers=who, json={"choice":"once"})
            assert bad.status == 503 and "private provider detail" not in await bad.text()
    asyncio.run(exercise())


def test_unavailable_and_expired_research_never_dispatch(setup_db, tmp_path):
    hist, _, ids = setup_db
    now = [100]
    ledger = ApprovalLedger(tmp_path / "research.db", clock=lambda: now[0])
    provider = FixtureProvider()
    review = ResearchReview(hist, ledger, fixture_provider=provider)
    ticket = review.propose("eva", ids["agent"], "public query")["requestId"]
    now[0] += 121
    with pytest.raises(ValueError):
        review.decide("eva", ids["agent"], ticket, "once")
    assert not provider.calls

    async def exercise():
        app = web.Application()
        @web.middleware
        async def owner(req, handler):
            req["owner"] = "eva"
            return await handler(req)
        app.middlewares.append(owner)
        app.add_routes(research_routes(ResearchReview(hist, ledger)))
        async with TestClient(TestServer(app)) as cli:
            resp = await cli.post("/api/stalker/sessions/" + ids["agent"] + "/research/proposals",
                                  json={"query":"public query"})
            assert resp.status == 503
    asyncio.run(exercise())
