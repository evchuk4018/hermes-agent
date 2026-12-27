"""Fail-closed worker admission while an isolated executor is not provisioned.

There is intentionally no subprocess, Docker daemon, remote endpoint, host
filesystem or model call in this module. Do not replace this gate with
Hermes' generic execute_code fallback: its terminal backend may be local.
"""
import asyncio

from aiohttp import web

from gateway.stalker_history import Missing

class WorkerUnavailable(RuntimeError):
    pass


class IsolatedPythonUnavailable:
    """Current deployment adapter; cannot launch code even if requested."""

    def __init__(self, history):
        self.history = history

    @property
    def ready(self):
        return False

    def admit(self, owner, session):
        # Scope first so an unauthorized request learns nothing about the
        # requested session or whether a worker happens to be installed.
        self.history.require(owner, session)
        raise WorkerUnavailable("Isolated Python is not configured")


def disabled_worker_routes(worker):
    """An authenticated unavailable response, never a generic tool endpoint.

    Mounted by register_context before the static catch-all. Reject without
    reading, parsing or forwarding user code or file/capability arguments.
    """
    routes = web.RouteTableDef()

    @routes.post("/api/stalker/sessions/{sid}/python")
    async def unavailable(req):
        owner = req.get("owner")
        if not owner:
            raise web.HTTPUnauthorized()
        try:
            await asyncio.to_thread(worker.admit, owner, req.match_info["sid"])
        except Missing:
            raise web.HTTPNotFound() from None
        except WorkerUnavailable:
            return web.json_response({"error": "isolated_worker_unavailable"},
                                     status=503, headers={"Cache-Control": "no-store"})
        # An incorrect future adapter must not turn admission into execution.
        return web.json_response({"error": "isolated_worker_unavailable"}, status=503)

    return routes
