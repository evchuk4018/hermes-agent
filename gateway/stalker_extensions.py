"""Install optional context/file routes behind existing Stalker owner guard.

This is an integration entry point, not a standalone HTTP service. Its caller
must supply the *same* History as the lifecycle engine. A remote-only bridge
must leave sessions unset unless an authenticated scoped transcript API exists.
"""
import asyncio

from aiohttp import web

from gateway.stalker_recall_settings import settings_route
from gateway.stalker_context import ScopedRecall
from gateway.stalker_files import TextFiles, file_routes
from gateway.stalker_recall_routes import recall_routes
from gateway.stalker_history import Missing
from gateway.stalker_worker import IsolatedPythonUnavailable, disabled_worker_routes


def register_context(app, history, *, sessions=None, recall=None):
    """Mount prior to the static SPA catch-all; never infer an upstream profile."""
    # No isolated executor is currently provisioned; never fall back to host Python.
    worker = IsolatedPythonUnavailable(history)
    app.add_routes(disabled_worker_routes(worker))
    files = TextFiles(history)
    app.add_routes(file_routes(files))
    app.add_routes([
        web.get("/api/stalker/sessions/{sid}/context-capabilities",
                _capabilities(history, sessions is not None)),
    ])
    if sessions is not None:
        if not sessions.read_only:
            raise ValueError("Recall requires an explicitly bound read-only SessionDB")
        recall=recall or ScopedRecall(history,sessions)
        app.add_routes(recall_routes(recall))
        app.add_routes([settings_route(recall)])
    return files


def _capabilities(history, recall_enabled):
    async def handler(req):
        if not req.get("owner"):
            raise web.HTTPUnauthorized()
        try:
            thread = await asyncio.to_thread(history.require, req["owner"], req.match_info["sid"])
        except Missing:
            raise web.HTTPNotFound() from None
        return web.json_response({
            "textFiles": True, "fileSummary": True, "pdfSummary": True,
            "recall": recall_enabled and thread["mode"] == "agent",
            "shareWithAgent": recall_enabled and thread["mode"] == "chat",
            "python": False, "webSearch": False, "pdf": False,
        }, headers={"Cache-Control": "no-store"})
    return handler
