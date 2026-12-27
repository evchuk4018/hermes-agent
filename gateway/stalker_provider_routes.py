"""Authenticated provider settings endpoints; register before the shell route."""

import asyncio

from aiohttp import web

from gateway.stalker_providers import RouteCatalog, RouteError


class ProviderRoutes:
    def __init__(self, upstream_for, load=RouteCatalog.from_profile):
        self.upstream_for = upstream_for
        self.load = load
        self.mutation = asyncio.Lock()

    async def catalog(self, request):
        if not request.get("owner"):
            raise web.HTTPUnauthorized()
        upstream = self.upstream_for(request)
        # Only fixed Hermes paths, never a provider URL supplied by the browser.
        capabilities, advertised, inventory = await asyncio.gather(
            upstream.call("GET", "/v1/capabilities"),
            upstream.call("GET", "/v1/models"),
            upstream.call("GET", "/api/model/options"),
        )
        return await asyncio.to_thread(self.load, advertised=advertised,
                                       capabilities=capabilities, inventory=inventory)

    async def admit(self, request, thread, route_id):
        if not request.get("owner") or thread.get("owner") != request["owner"]:
            raise web.HTTPNotFound()
        route = (await self.catalog(request)).select(thread["mode"], route_id)
        return {**route.lock_fields(), "_runtimeModel": route.model, "_runtimeProvider": route.provider}

    async def get(self, request):
        try:
            return web.json_response((await self.catalog(request)).public())
        except RouteError:
            return web.json_response({"error": "provider_routes_unavailable"}, status=503)

    async def save(self, request):
        if not request.get("owner"):
            raise web.HTTPUnauthorized()
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            body = await request.json()
            if not isinstance(body, dict) or set(body) != {"mode", "routeId"}:
                raise ValueError()
            async with self.mutation:
                catalog = await self.catalog(request)
                await asyncio.to_thread(catalog.save_default, body["mode"], body["routeId"])
                return web.json_response((await self.catalog(request)).public())
        except (ValueError, TypeError, UnicodeError):
            return web.json_response({"error": "provider_route_not_saved"}, status=409)

    def register(self, app):
        app.router.add_get("/api/stalker/providers", self.get)
        app.router.add_post("/api/stalker/providers/default", self.save)
