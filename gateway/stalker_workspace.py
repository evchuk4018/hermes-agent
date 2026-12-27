"""Compose all first-party routes behind the same owner and session registry.

No component can silently adopt a session, use a default provider, dispatch
remote tools, or attach to a local Hermes account merely because one exists.
"""
import os
import stat
from pathlib import Path

from aiohttp import web
from hermes_cli.stalker_private_storage import private_sqlite_path

from gateway.stalker_activity_routes import register as register_activity
from gateway.stalker_extensions import register_context
from gateway.stalker_context import ScopedRecall
from gateway.stalker_history import History
from gateway.stalker_push_routes import register as register_push
from gateway.stalker_provider_routes import ProviderRoutes
from gateway.stalker_providers import RouteError, usage_summary
from gateway.stalker_routes import register as register_sessions
from gateway.stalker_session_remote import SessionRemote
from gateway.stalker_native_approval_routes import register_native_approvals
from gateway.stalker_research_routes import ResearchReview, research_routes
from gateway.stalker_search_binding import NamedSearchBinding, workspace_research_scope
from hermes_cli.stalker_permissions import ApprovalLedger


def register_workspace(app, directory, upstream_for, *, sessions=None, activity=None,
                       fixture_research_provider=None, named_research_provider=None):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or (os.name == 'posix' and
            (info.st_uid != os.getuid() or info.st_mode & 0o077)):
        raise ValueError("Use an owner-only Stalker state directory (0700)")
    if named_research_provider is not None and (
            not isinstance(named_research_provider, NamedSearchBinding)
            or named_research_provider.scope != workspace_research_scope(directory)):
        raise ValueError("Named search provider is not bound to this workspace")
    history = History(private_sqlite_path(directory / 'history.db'))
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
    # No default registry discovery or account/key lookup. Only trusted local
    # operator construction may inject an independently reviewed named binding
    # (or deterministic local test fixture).
    research_ledger = (ApprovalLedger(private_sqlite_path(directory / "research-approvals.db"))
                       if fixture_research_provider is not None or named_research_provider is not None else None)
    app.add_routes(research_routes(ResearchReview(history, research_ledger,
                   fixture_provider=fixture_research_provider, named_provider=named_research_provider)))
    register_activity(app, history, activity)
    register_push(app, history)  # No verified sender/device enrollment configured.
