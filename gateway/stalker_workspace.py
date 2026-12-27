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
from gateway.stalker_context import ScopedRecall
from gateway.stalker_history import History
from gateway.stalker_provider_routes import ProviderRoutes
from gateway.stalker_providers import RouteError, usage_summary
from gateway.stalker_routes import register as register_sessions
from gateway.stalker_session_remote import SessionRemote
from gateway.stalker_native_approval_routes import register_native_approvals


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

    if sessions is not None and not sessions.read_only:
        raise ValueError("Recall requires an explicitly bound read-only SessionDB")
    recall = ScopedRecall(history, sessions) if sessions is not None else None
    engine = register_sessions(app, history, lambda req: SessionRemote(upstream_for(req)),
                               admit, summarize=usage_summary, recall=recall)
    # A native model proposes/executes only inside the authenticated gateway.
    # The edge never creates synthetic approvals or stores an independent grant.
    register_native_approvals(app, engine, lambda req: SessionRemote(upstream_for(req)))
    register_context(app, history, sessions=sessions, recall=recall)
    register_activity(app, history, activity)
