"""Compose all first-party routes behind the same owner and session registry.

No component can silently adopt a session, use a default provider, dispatch
remote tools, or attach to a local Hermes account merely because one exists.
"""
import os
import stat
from pathlib import Path

from aiohttp import web

from gateway.stalker_activity_routes import register as register_activity
from gateway.stalker_extensions import register_context
from gateway.stalker_history import History, Missing
from gateway.stalker_provider_routes import ProviderRoutes
from gateway.stalker_providers import RouteError, usage_summary
from gateway.stalker_routes import register as register_sessions
from gateway.stalker_session_remote import SessionRemote
from gateway.stalker_tool_guard import Refused, ToolGuard, register_tool_approval_routes
from hermes_cli.stalker_permissions import ApprovalLedger


def _private_database(directory: Path, filename: str):
    path = directory / filename
    # Directory must already be private. Never follow an existing file symlink,
    # silently change its permissions, or open a non-regular SQLite file.
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    if path.is_symlink():
        raise ValueError("Unsafe Stalker state file")
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (os.name == 'posix' and
                (info.st_uid != os.getuid() or info.st_mode & 0o077)):
            raise ValueError("Private Stalker database ownership/permissions required")
    finally:
        os.close(fd)
    return path


def register_workspace(app, directory, upstream_for, *, sessions=None, activity=None):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or (os.name == 'posix' and
            (info.st_uid != os.getuid() or info.st_mode & 0o077)):
        raise ValueError("Use an owner-only Stalker state directory (0700)")
    history = History(_private_database(directory, 'history.db'))
    ledger = ApprovalLedger(_private_database(directory, 'approvals.db'))
    provider = ProviderRoutes(upstream_for)
    provider.register(app)

    async def admit(req, thread, route_id):
        # Apply the exact #18 health/auth/tools check on *every* run; users
        # cannot bypass the text-only gate by taking a streaming route.
        await upstream_for(req).check()
        try:
            return await provider.admit(req, thread, route_id)
        except RouteError:
            raise web.HTTPConflict(reason="No authorized model route") from None

    engine = register_sessions(app, history, lambda req: SessionRemote(upstream_for(req)),
                               admit, summarize=usage_summary)
    guard = ToolGuard(engine, ledger)
    def cancel_pending(owner, run_id):
        try:
            scope = guard.scope(owner, run_id)
        except (Missing, Refused):
            return  # No eligible running scope; no approval can be consumed.
        guard.cancel(scope)
    engine.on_stop = cancel_pending
    register_tool_approval_routes(app, guard)
    register_context(app, history, sessions=sessions)
    register_activity(app, history, activity)
