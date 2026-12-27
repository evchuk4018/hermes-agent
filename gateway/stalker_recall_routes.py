"""Owner controls for consent, preferences and bounded, source-cited lookup.

Install ONLY after #18 authentication and origin protection, before its static
catch-all. No agent-run/tool permissions are conferred by these routes.
"""
import asyncio
import json
from dataclasses import asdict

from aiohttp import web

from gateway.stalker_history import Missing


def recall_routes(context):
    routes = web.RouteTableDef()
    root = "/api/stalker/sessions/{sid}"
    headers = {"Cache-Control": "no-store"}

    def principal(req):
        owner = req.get("owner")
        if not owner:
            raise web.HTTPUnauthorized()
        return owner, req.match_info["sid"]

    async def fields(req, keys):
        if req.content_type != "application/json" or req.headers.get("Content-Encoding"):
            raise web.HTTPUnsupportedMediaType()
        data = bytearray()
        async for chunk in req.content.iter_chunked(1024):
            if len(data) + len(chunk) > 1024:
                raise web.HTTPRequestEntityTooLarge(max_size=1024, actual_size=len(data) + len(chunk))
            data.extend(chunk)
        try:
            obj = json.loads(data)
        except (ValueError, UnicodeError, RecursionError):
            raise web.HTTPBadRequest(text="Invalid JSON") from None
        if not isinstance(obj, dict) or obj.keys() != set(keys):
            raise web.HTTPBadRequest(text="Invalid fields")
        return obj

    async def call(fn, *args):
        try:
            return await asyncio.to_thread(fn, *args)
        except Missing:
            raise web.HTTPNotFound() from None
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from None

    @routes.put(root + "/share-with-agent")
    async def share(req):
        owner, sid = principal(req)
        value = await fields(req, ["enabled"])
        await call(context.share, owner, sid, value["enabled"])
        return web.Response(status=204, headers=headers)

    @routes.put(root + "/files/{fid}/share-with-agent")
    async def share_file(req):
        owner, sid = principal(req)
        value = await fields(req, ["enabled"])
        await call(context.share_file, owner, sid, req.match_info["fid"], value["enabled"])
        return web.Response(status=204, headers=headers)

    @routes.post(root + "/recall")
    async def search(req):
        owner, sid = principal(req)
        value = await fields(req, ["query"])
        hits = await call(context.recall, owner, sid, value["query"])
        return web.json_response({"quotes": [asdict(q) for q in hits]}, headers=headers)

    @routes.put(root + "/preference/{name}")
    async def pin(req):
        owner, sid = principal(req)
        value = await fields(req, ["messageId"])
        await call(context.pin, owner, req.match_info["name"], sid, value["messageId"])
        return web.Response(status=204, headers=headers)

    @routes.get(root + "/preference/{name}")
    async def read(req):
        owner, sid = principal(req)
        pref = await call(context.preference, owner, sid, req.match_info["name"])
        if not pref:
            raise web.HTTPNotFound()
        return web.json_response(asdict(pref), headers=headers)

    @routes.delete(root + "/preference/{name}")
    async def forget(req):
        owner, sid = principal(req)
        await call(context.history.require, owner, sid, "agent")
        await call(context.forget, owner, req.match_info["name"])
        return web.Response(status=204, headers=headers)

    return routes
