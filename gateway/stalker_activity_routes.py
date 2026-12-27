"""Authenticated, same-origin Activity routes for the single-owner bridge.

Register only behind the bridge's existing authentication/CSRF middleware.
The history registry must resolve the browser's session before dispatch.
An unbound local Hermes cron service advertises no data or capability.
"""

import asyncio
import json

from aiohttp import web
from zoneinfo import ZoneInfoNotFoundError

from gateway.stalker_activity import AgentScope


def register(app, history, activity=None):
    """Expose owner-explicit reminder management. Register before static routes.

    These routes are for the authenticated first-party UI, NOT model tools;
    explicit POST creates an exact reminder, never a text-to-action interpreter.
    Tool-originated requests must instead pass #22's approval machinery.
    `activity` is deliberately not defaulted from the local filesystem.
    """

    def route(method, suffix):
        def wrap(fn):
            async def handle(req):
                owner = req.get("owner")
                if not owner:
                    raise web.HTTPUnauthorized()
                if activity is None:
                    return web.json_response({"error": "unavailable"}, status=503)
                sid = req.match_info["sid"]
                try:
                    await asyncio.to_thread(history.require, owner, sid, "agent")
                except LookupError:
                    raise web.HTTPNotFound()
                try:
                    return await fn(req, AgentScope(owner, "agent", sid))
                except (ValueError, TypeError, ZoneInfoNotFoundError, OverflowError):
                    return web.json_response({"error": "invalid_request"}, status=400)
                except PermissionError:
                    raise web.HTTPForbidden()
                except KeyError:
                    raise web.HTTPNotFound()
                except RuntimeError:
                    return web.json_response({"error": "unavailable"}, status=503)

            app.router.add_route(method, "/api/stalker/sessions/{sid}" + suffix, handle)
            return fn

        return wrap

    async def body(req, required, optional=()):
        if req.content_type != "application/json":
            raise ValueError("Expected JSON")
        value = await req.json()
        if (
            not isinstance(value, dict)
            or not set(required) <= value.keys()
            or value.keys() - set(required) - set(optional)
        ):
            raise ValueError("Invalid fields")
        return value

    @route("GET", "/activities")
    async def timeline(req, scope):
        cursor = json.loads(req.query["before"]) if "before" in req.query else None
        rows = await asyncio.to_thread(
            activity.timeline,
            scope,
            limit=int(req.query.get("limit", "30")),
            before=cursor,
        )
        return web.json_response({"tasks": rows})

    @route("GET", "/activities/{key}")
    async def detail(req, scope):
        row = await asyncio.to_thread(activity.detail, scope, req.match_info["key"])
        return web.json_response(row)

    @route("POST", "/activities")
    async def create(req, scope):
        data = await body(
            req,
            ("request_id", "text", "zone"),
            ("when", "daily", "count", "quiet_start", "quiet_end", "watch"),
        )
        if not all(isinstance(data[k], str) for k in ("request_id", "text", "zone")):
            raise ValueError("Invalid strings")
        for name in ("when", "daily", "quiet_start", "quiet_end"):
            if name in data and not isinstance(data[name], str):
                raise ValueError("Invalid time")
        key = await asyncio.to_thread(activity.create, scope, **data)
        return web.json_response(
            await asyncio.to_thread(activity.detail, scope, key), status=201
        )

    @route("POST", "/activities/{key}/control")
    async def control(req, scope):
        data = await body(req, ("action",))
        if data["action"] not in ("pause", "cancel", "resume", "retry"):
            raise ValueError("Invalid control")
        key = req.match_info["key"]
        await asyncio.to_thread(activity.control, scope, key, data["action"])
        return web.json_response(await asyncio.to_thread(activity.detail, scope, key))

    @route("GET", "/inbox")
    async def inbox(req, scope):
        page = await asyncio.to_thread(
            activity.inbox,
            scope,
            after=int(req.query.get("after", "0")),
            limit=int(req.query.get("limit", "50")),
        )
        return web.json_response({"messages": page})
