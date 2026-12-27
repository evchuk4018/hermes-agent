import json

import pytest

from gateway.stalker_providers import RouteCatalog, RouteError, usage_summary


@pytest.fixture
def inputs():
    routes = {
        "local": {"provider": "custom:desk", "model": "small/bench"},
        "remote": {"provider": "openai-api", "model": "example-text"},
    }
    return {
        "allowed": list(routes), "model_routes": routes,
        "capabilities": {"model": "hermes-agent", "features": {"session_chat_streaming": True, "session_model_lock": True}},
        "advertised": {"data": [{"id": a, "root": r["model"], "parent": "hermes-agent"} for a, r in routes.items()]},
        "inventory": {"providers": [
            {"slug": r["provider"], "authenticated": True, "models": [r["model"]],
             "capabilities": {r["model"]: {"reasoning": True, "api_key": "fake-private"}},
             "api_key": "fake-private", "base_url": "https://redact.example"}
            for r in routes.values()
        ]},
        "defaults": {"agent": "local", "chat": "remote"},
    }


def test_selection_independent_modes_and_temporary_override(inputs):
    catalog = RouteCatalog(**inputs)
    assert catalog.select("agent").id == "local"
    assert catalog.select("chat", "local").id == "local"
    assert catalog.select("chat").lock_fields() == {
        "model": "remote", "provider": "openai-api", "require_model_lock": True,
    }
    assert catalog.select("coding", "local").capabilities == ("reasoning",)
    for mode, route in [("coding", None), ("chat", ""), ("agent", ["local"]),
                        ("chat", "small/bench"), ("chat", "https://redact.example"), ("oops", "remote")]:
        with pytest.raises(RouteError):
            catalog.select(mode, route)
    assert "fake-private" not in json.dumps(catalog.public())
    assert "redact.example" not in json.dumps(catalog.public())


@pytest.mark.parametrize("key,val", [("base_url", "http://127.0.0.1"),
                                     ("api_key", "private-test"), ("extra_headers", {}),
                                     ("provider", "auto"), ("provider", "custom"),
                                     ("model", "https://private-test")])
def test_forbids_destination_and_secret_injection(inputs, key, val):
    inputs["model_routes"]["local"][key] = val
    with pytest.raises(RouteError) as exc:
        RouteCatalog(**inputs)
    assert "private-test" not in str(exc.value)


@pytest.mark.parametrize("change,status", [
    ("caps", "route_unavailable"), ("unadvertised", "route_unavailable"),
    ("virtual", "route_unavailable"), ("changed_model", "route_unavailable"),
    ("duplicate", "route_unavailable"), ("no_provider", "provider_unavailable"),
    ("no_key", "credentials_unavailable"), ("bad_model", "unsupported_model"),
])
def test_missing_evidence_disables_route_no_fallback(inputs, change, status):
    rows = inputs["advertised"]["data"]
    providers = inputs["inventory"]["providers"]
    if change == "caps":
        inputs["capabilities"]["features"]["session_model_lock"] = False
    elif change == "unadvertised":
        rows.pop(0)
    elif change == "virtual":
        rows[0]["parent"] = None
    elif change == "changed_model":
        rows[0]["root"] = "changed"
    elif change == "duplicate":
        rows.append(dict(rows[0]))
    elif change == "no_provider":
        providers.pop(0)
    elif change == "no_key":
        providers[0]["authenticated"] = False
    else:
        providers[0]["models"] = []
    catalog = RouteCatalog(**inputs)
    assert catalog.routes["local"].status == status
    with pytest.raises(RouteError, match=status):
        catalog.select("agent")
    with pytest.raises(RouteError, match=status):
        catalog.routes["local"].lock_fields()


def test_persisted_default_is_profile_scoped_and_secret_free(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    from hermes_cli.config import read_raw_config_readonly, save_config
    save_config({"example_other_setting": 42})
    catalog = RouteCatalog(**inputs)
    catalog.save_default("agent", "local")
    catalog.save_default("chat", "remote")
    config = read_raw_config_readonly()
    assert config["example_other_setting"] == 42
    assert config["stalker"] == {"route_defaults": {"agent": "local", "chat": "remote"}}
    inputs["defaults"] = config["stalker"]["route_defaults"]
    reopened = RouteCatalog(**inputs)
    assert reopened.select("agent").id == "local"
    assert reopened.select("chat").id == "remote"
    assert "fake-private" not in (tmp_path / "config.yaml").read_text()


def test_actual_usage_only_cost_precedence_and_no_raw_payload():
    runtime = {"provider": "anthropic", "model": "m", "requested": {"provider": "other"}}
    usage = {"input_tokens": 9, "output_tokens": 1, "total_tokens": 10, "api_key": "not-returned"}
    report = usage_summary(runtime, usage, cost={"actual_cost_usd": "0", "estimated_cost_usd": ".12"})
    assert report == {"provider": "anthropic", "model": "m", "input_tokens": 9,
                      "output_tokens": 1, "total_tokens": 10, "cost_status": "actual", "cost_usd": "0"}
    assert usage_summary(runtime, usage, cost={"estimated_cost_usd": "0.02", "cost_status": "estimated"})["cost_usd"] == "0.02"
    # A storage default of zero is not an estimate. Missing measurements are not zeros.
    assert usage_summary(runtime, usage, cost={"estimated_cost_usd": 0})["cost_status"] == "unknown"
    assert usage_summary(runtime, {"input_tokens": True})["input_tokens"] is None
    assert usage_summary({"requested": runtime}, usage)["provider"] is None
    assert usage_summary({"provider": "openai-codex", "model": "m"}, usage)["cost_status"] == "included"
    for value in [float("nan"), "Infinity", -3, True]:
        assert usage_summary(runtime, usage, cost={"actual_cost_usd": value})["cost_usd"] is None


def test_native_gateway_accepts_locked_alias_not_client_transport(inputs):
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    gateway = APIServerAdapter(PlatformConfig(enabled=True, extra={"model_routes": inputs["model_routes"]}))
    route = RouteCatalog(**inputs).select("chat")
    request = gateway._session_runtime_request_from_body(route.lock_fields())
    assert request["route_source"] == "model_routes"
    assert request["require_model_lock"] is True
    assert request["route"] == {"provider": route.provider, "model": route.model}
    assert gateway._runtime_lock_error(request) is None


@pytest.mark.parametrize("failure,status", [(401, "credentials_rejected"), (503, "endpoint_unavailable")])
def test_explicit_rejection_disables_only_affected_endpoint(inputs, failure, status):
    catalog = RouteCatalog(**inputs, probe_failures={"local": failure})
    with pytest.raises(RouteError, match=status):
        catalog.select("agent")
    assert catalog.select("chat").status == "configured"


@pytest.mark.asyncio
async def test_discover_persist_and_submit_over_native_session_http(inputs, tmp_path, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from unittest.mock import AsyncMock

    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from hermes_cli.config import save_config
    from hermes_state import SessionDB

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    save_config({"platforms": {"api_server": {"extra": {"model_routes": inputs["model_routes"]}}},
                 "stalker": {"allowed_routes": inputs["allowed"]}})
    adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={"model_routes": inputs["model_routes"]}))
    db = SessionDB(tmp_path / "test.sqlite3")
    adapter._session_db = db
    # Only inference is replaced. Actual discovery, config, session HTTP dispatch,
    # runtime lock persistence, route resolution and response filtering run.
    infer = AsyncMock(return_value=({"final_response": "done",
                                     "runtime": {"provider": "openai-api", "model": "example-text"}},
                                    {"input_tokens": 12, "output_tokens": 5, "total_tokens": 17}))
    monkeypatch.setattr(adapter, "_run_agent", infer)
    app = web.Application()
    app.router.add_get("/v1/capabilities", adapter._handle_capabilities)
    app.router.add_get("/v1/models", adapter._handle_models)
    app.router.add_post("/api/sessions", adapter._handle_create_session)
    app.router.add_post("/api/sessions/{session_id}/chat", adapter._handle_session_chat)
    try:
        async with TestClient(TestServer(app)) as cli:
            discovery = {"advertised": await (await cli.get("/v1/models")).json(),
                         "capabilities": await (await cli.get("/v1/capabilities")).json(),
                         "inventory": inputs["inventory"]}
            RouteCatalog.from_profile(**discovery).save_default("chat", "remote")
            route = RouteCatalog.from_profile(**discovery).select("chat")
            created = await cli.post("/api/sessions", json={"id": "s"})
            assert created.status == 201
            resp = await cli.post("/api/sessions/s/chat", json={**route.lock_fields(), "message": "hi"})
            assert resp.status == 200
            payload = await resp.json()
            assert infer.await_count == 1
            assert infer.call_args.kwargs["confirmed_runtime_lock"] is True
            assert infer.call_args.kwargs["route"] == inputs["model_routes"]["remote"]
            assert payload["runtime"]["model_lock"] == "confirmed"
            measured = usage_summary(payload["runtime"], payload["usage"])
            assert measured["total_tokens"] == 17
            assert measured["cost_status"] == "unknown"
    finally:
        db.close()


@pytest.mark.asyncio
async def test_provider_settings_api_requires_owner_and_never_accepts_raw_transport(inputs, tmp_path, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from gateway.stalker_provider_routes import ProviderRoutes
    from hermes_cli.config import read_raw_config_readonly

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    paths = {
        "/v1/capabilities": inputs["capabilities"],
        "/v1/models": inputs["advertised"],
        "/api/model/options": inputs["inventory"],
    }

    class Remote:
        async def call(self, method, path):
            assert method == "GET"
            return paths[path]

    def load(**snapshot):
        config = read_raw_config_readonly()
        return RouteCatalog(**(inputs | snapshot | {"defaults": config.get("stalker", {}).get("route_defaults", inputs["defaults"])}))

    @web.middleware
    async def auth(req, handler):
        if req.headers.get("Authorization") == "test-owner":
            req["owner"] = "owner"
        return await handler(req)

    app = web.Application(middlewares=[auth])
    routes = ProviderRoutes(lambda _: Remote(), load=load)
    routes.register(app)
    async with TestClient(TestServer(app)) as cli:
        assert (await cli.get("/api/stalker/providers")).status == 401
        assert (await cli.post("/api/stalker/providers/default", json={"mode": "agent", "routeId": "remote"})).status == 401
        owner = {"Authorization": "test-owner"}
        resp = await cli.get("/api/stalker/providers", headers=owner)
        assert resp.status == 200
        assert "fake-private" not in await resp.text()
        for payload in ({"mode":"chat","routeId":"https://example.net"},
                        {"mode":"chat","routeId":"remote","api_key":"not-accepted"}):
            bad = await cli.post("/api/stalker/providers/default", headers=owner, json=payload)
            assert bad.status == 409
        ok = await cli.post("/api/stalker/providers/default", headers=owner,
                            json={"mode": "coding", "routeId": "remote"})
        assert ok.status == 200
        assert (await ok.json())["defaults"]["coding"] == "remote"
        assert (await routes.admit({"owner": "owner"}, {"owner":"owner","mode":"coding"}, None))["model"] == "remote"
        assert (await routes.admit({"owner": "owner"}, {"owner":"owner","mode":"coding"}, "local"))["model"] == "local"
        pin = await routes.admit({"owner": "owner"}, {"owner":"owner", "mode":"coding"}, "local")
        assert pin["_runtimeModel"] == "small/bench" and pin["_runtimeProvider"] == "custom:desk"
        with pytest.raises(web.HTTPNotFound):
            await routes.admit({"owner":"owner"}, {"owner":"foreign","mode":"coding"}, "remote")


def test_native_usage_estimate_is_not_actual_charge():
    runtime = {"provider": "openai-api", "model": "m"}
    usage = {"total_tokens": 9, "cost_status": "estimated", "estimated_cost_usd": 0.003}
    assert usage_summary(runtime, usage)["cost_usd"] == "0.003"
    assert usage_summary(runtime, usage)["cost_status"] == "estimated"


def test_named_custom_identity_requires_exact_configured_endpoint(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from hermes_cli.config import save_config

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    save_config({"providers": {"desk": {"api":"http://127.0.0.1:9090/v1", "models":["small"]}}})
    adapter = APIServerAdapter(PlatformConfig(enabled=True))
    route = {"provider":"custom:desk", "model":"small"}
    agent = SimpleNamespace(provider="custom", model="small", base_url="http://127.0.0.1:9090/v1")
    assert adapter._confirmed_runtime_identity(agent, route, {}) == ("custom:desk", "small")
    agent.base_url = "http://127.0.0.1:9091/v1"
    with pytest.raises(RuntimeError, match="runtime mismatch"):
        adapter._confirmed_runtime_identity(agent, route, {})
