"""First-party device consent routes. No endpoint is ever contacted here.

The actual assembled app registers with no store or transport and remains
unavailable. A future verified sender must be explicitly supplied by the
operator; the browser/request cannot pretend to configure one. Fixture tests
can supply an in-memory readiness predicate without invoking a push service.
"""

import asyncio
from aiohttp import web

from gateway.stalker_activity import AgentScope
from gateway.stalker_history import Missing


def register(app, history, *, store=None, sender_ready=None):
    def route(method, path):
        def wrap(fn):
            async def handle(req):
                owner = req.get("owner")
                if not owner:
                    raise web.HTTPUnauthorized()
                sid = req.match_info["sid"]
                try:
                    await asyncio.to_thread(history.require, owner, sid, "agent")
                    return await fn(req, AgentScope(owner, "agent", sid))
                except Missing:
                    raise web.HTTPNotFound() from None
                except (ValueError, TypeError, KeyError):
                    return web.json_response({"error": "invalid_request"}, status=400)
                except PermissionError:
                    raise web.HTTPForbidden() from None

            app.router.add_route(
                method, "/api/stalker/sessions/{sid}/push" + path, handle
            )
            return fn

        return wrap

    def ready():
        # Request bodies/headers cannot grant runtime acceptance. False by
        # default, even if a subscription DB happens to exist.
        return store is not None and sender_ready is not None and sender_ready() is True

    @route("GET", "")
    async def status(req, scope):
        devices = (
            [] if store is None else await asyncio.to_thread(store.list_devices, scope)
        )
        return web.json_response(
            {"ready": ready(), "devices": devices},
            headers={"Cache-Control": "no-store"},
        )

    @route("POST", "/devices/{device}")
    async def enroll(req, scope):
        if not ready():
            return web.json_response({"error": "push_unavailable"}, status=503)
        if (
            req.content_type != "application/json"
            or req.content_length is None
            or req.content_length > 8192
        ):
            raise ValueError("Invalid enrollment body")
        data = await req.json()
        if (
            not isinstance(data, dict)
            or set(data) != {"opt_in", "subscription"}
            or data["opt_in"] is not True
        ):
            raise ValueError("Explicit opt-in required")
        await asyncio.to_thread(
            store.enroll,
            scope,
            req.match_info["device"],
            data["subscription"],
            explicit_opt_in=True,
        )
        return web.json_response({"enrolled": True}, status=201)

    @route("DELETE", "/devices/{device}")
    async def revoke(req, scope):
        # Revocation remains possible while a provisioned sender is offline.
        if store is None:
            return web.json_response({"error": "push_unavailable"}, status=503)
        await asyncio.to_thread(store.revoke, scope, req.match_info["device"])
        return web.json_response({"revoked": True})
