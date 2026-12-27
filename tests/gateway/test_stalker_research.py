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


@pytest.mark.asyncio
@pytest.mark.parametrize("provisioned", [False, True])
async def test_actual_composed_edge_research_is_owner_scoped_and_default_unavailable(tmp_path, provisioned):
    import secrets
    import aiohttp
    from gateway.stalker_bridge import Config, create_app
    from gateway.stalker_history import History

    dist = tmp_path / "dist-live"
    dist.mkdir()
    (dist / "index.html").write_text('<meta name="stalker-mode" content="live">')
    config = Config("http://127.0.0.1:4174", "http://127.0.0.1:1", None, None,
                    secrets.token_urlsafe(32), secrets.token_urlsafe(32), stalker_bridge_token=secrets.token_urlsafe(32))
    directory = tmp_path / "private"
    provider = FixtureProvider()
    app = create_app(config, dist, state_dir=directory,
                     fixture_research_provider=provider if provisioned else None)
    history = History(directory / "history.db")
    mine = history.allocate("owner", "chat")["id"]
    history.mark_ready("owner", mine)
    foreign = history.allocate("other", "agent")["id"]
    history.mark_ready("other", foreign)
    path = f"/api/stalker/sessions/{mine}/research/proposals"
    headers = {"Host":"127.0.0.1:4174", "Origin":config.origin}
    auth = aiohttp.BasicAuth("owner", config.password)
    async with TestClient(TestServer(app)) as client:
        payload = {"query":"exact public search"}
        assert (await client.post(path, headers=headers, json=payload)).status == 401
        assert (await client.post(path, headers={**headers, "Origin":"https://example.org"},
                                  auth=auth, json=payload)).status == 403
        assert (await client.post(path.replace(mine, foreign), headers=headers,
                                  auth=auth, json=payload)).status == 404
        response = await client.post(path, headers=headers, auth=auth, json=payload)
        if not provisioned:
            assert response.status == 503
            assert not (directory / "research-approvals.db").exists()
            assert not provider.calls
            return
        assert response.status == 201
        offer = await response.json()
        assert offer["fixture"] is True and offer["query"] == payload["query"]
        assert not provider.calls
        decision = path + "/" + offer["requestId"] + "/decision"
        assert (await client.post(decision, headers=headers, json={"choice":"once"})).status == 401
        assert not provider.calls
        approved = await client.post(decision, headers=headers, auth=auth, json={"choice":"once"})
        assert approved.status == 200
        body = await approved.json()
        assert body["fixture"] is True and body["sources"][0]["url"] == "https://www.example.org/math"
        assert provider.calls == [(payload["query"], 5)]
        assert (await client.post(decision, headers=headers, auth=auth, json={"choice":"once"})).status == 404
        assert provider.calls == [(payload["query"], 5)]


@pytest.mark.asyncio
async def test_named_registry_binding_exact_scope_no_global_fallback_or_replacement(tmp_path):
    import secrets
    import aiohttp
    from agent.web_search_registry import register_provider, restore_registration, snapshot_registration
    from gateway.stalker_bridge import Config, create_app
    from gateway.stalker_history import History
    from gateway.stalker_search_binding import NamedSearchBinding, workspace_research_scope
    from gateway.stalker_sources import SearchUnavailable

    class NamedFixture(FixtureProvider):
        name = "stalker-named-test"

    directory = tmp_path / "private"
    scope = workspace_research_scope(directory)
    fixture, global_provider, replacement = NamedFixture(), NamedFixture(), NamedFixture()
    old_global = snapshot_registration(fixture.name)
    register_provider(global_provider)
    try:
        # Even the same-named GLOBAL entry cannot satisfy a missing scoped entry.
        with pytest.raises(SearchUnavailable):
            NamedSearchBinding.bind(fixture.name, scope=scope, fixture=True)
        with pytest.raises(ValueError):
            NamedSearchBinding.bind(fixture.name, scope=None, fixture=True)
        register_provider(fixture, scope=scope)
        binding = NamedSearchBinding.bind(fixture.name, scope=scope, fixture=True)

        dist = tmp_path / "dist-live"
        dist.mkdir()
        (dist / "index.html").write_text('<meta name="stalker-mode" content="live">')
        config = Config("http://127.0.0.1:4174", "http://127.0.0.1:1", None, None,
                        secrets.token_urlsafe(32), secrets.token_urlsafe(32), stalker_bridge_token=secrets.token_urlsafe(32))
        with pytest.raises(ValueError, match="not bound to this workspace"):
            create_app(config, dist, state_dir=tmp_path / "wrong-workspace", named_research_provider=binding)
        app = create_app(config, dist, state_dir=directory, named_research_provider=binding)
        history = History(directory / "history.db")
        sid = history.allocate("owner", "agent")["id"]
        history.mark_ready("owner", sid)
        root = f"/api/stalker/sessions/{sid}/research/proposals"
        headers = {"Host":"127.0.0.1:4174", "Origin":config.origin}
        auth = aiohttp.BasicAuth("owner", config.password)
        async with TestClient(TestServer(app)) as client:
            async def propose(query):
                response = await client.post(root, headers=headers, auth=auth, json={"query":query})
                assert response.status == 201
                result = await response.json()
                assert result["destination"] == fixture.name and result["fixture"] is True
                assert result["query"] == query
                return root + "/" + result["requestId"] + "/decision"

            path = await propose("named query")
            assert not fixture.calls and not global_provider.calls
            denied = await client.post(path, headers=headers, auth=auth, json={"choice":"once","provider":"other"})
            assert denied.status == 400
            approved = await client.post(path, headers=headers, auth=auth, json={"choice":"once"})
            assert approved.status == 200
            assert (await approved.json())["provider"] == fixture.name
            assert fixture.calls == [("named query",5)]
            assert not global_provider.calls
            # A new registration under the same name is not the approved object.
            pending = await propose("no replacement")
            register_provider(replacement, scope=scope)
            response = await client.post(pending, headers=headers, auth=auth, json={"choice":"once"})
            assert response.status == 503
            assert not replacement.calls and not global_provider.calls
            assert fixture.calls == [("named query",5)]
            # Revocation denies new proposals rather than using global or default.
            response = await client.post(root, headers=headers, auth=auth, json={"query":"still unavailable"})
            assert response.status == 503
            # Restoring old registration cannot make the consumed ticket replay.
            register_provider(fixture, scope=scope)
            assert (await client.post(pending, headers=headers, auth=auth, json={"choice":"once"})).status == 404
            # Failure from the selected provider never tries another available backend.
            fixture.fail = True
            failed = await propose("provider failed")
            assert (await client.post(failed, headers=headers, auth=auth, json={"choice":"once"})).status == 503
            assert fixture.calls[-1] == ("provider failed",5)
            assert not replacement.calls and not global_provider.calls
    finally:
        scoped = snapshot_registration(fixture.name, scope=scope)
        if scoped is not None:
            restore_registration(fixture.name, scoped, None, scope=scope)
        restore_registration(fixture.name, global_provider, old_global)
