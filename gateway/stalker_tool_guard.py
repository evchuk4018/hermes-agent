"""Server-side action gateway for a typed, session-local Hermes tool.

Mount only for an authenticated Stalker edge with server-owned run identities.
Never expose a general dispatch endpoint. The external Hermes runtime remains
tool-disabled: a remote model's tool callback must be intercepted at its
actual executor before additional tool capabilities can be enabled.
"""
from dataclasses import dataclass
import json
import threading

from aiohttp import web

from hermes_cli.stalker_permissions import Action, ApprovalLedger, Scope


class Refused(Exception):
    pass


@dataclass(frozen=True)
class Pending:
    scope: Scope
    action: Action
    request_id: str
    gateway_key: str


class ToolGuard:
    """A synchronous worker gate; invoke from an isolated run worker thread."""

    def __init__(self, engine, ledger: ApprovalLedger):
        self.engine = engine
        self.ledger = ledger
        self._mutex = threading.RLock()
        self._pending = {}

    def scope(self, owner, run_id):
        row = self.engine.runs.get(owner, run_id)
        thread = self.engine.history.require(owner, row["thread"])
        if (row["owner"] != owner or row["id"] != run_id or
                thread["owner"] != owner or thread["id"] != row["thread"] or
                thread["state"] != "ready" or row["status"] != "running"):
            raise Refused()
        return Scope(owner, thread["id"], row["id"], thread["mode"])

    def pending(self, scope):
        with self._mutex:
            return [{
                "request_id": p.request_id,
                "tool": p.action.tool,
                "description": "Read this run's in-memory Hermes task list.",
                "destination": "This conversation",
                "choices": ["once", "deny"],
            } for p in self._pending.values() if p.scope == scope and
                self.ledger.status(scope, p.request_id, p.action) == "pending"]

    def decide(self, scope, request_id, choice):
        from tools.approval import resolve_gateway_approval

        with self._mutex:
            p = self._pending.get((scope, request_id))
            if not p or self.scope(scope.owner, scope.run_id) != scope:
                return False
            if not self.ledger.decide(scope, request_id, p.action, choice):
                return False
            if resolve_gateway_approval(p.gateway_key, choice, request_id=request_id) != 1:
                self.ledger.withdraw(scope, request_id)
                return False
            return True

    def cancel(self, scope):
        from tools.approval import resolve_gateway_approval

        with self._mutex:
            self.ledger.cancel(scope)
            for p in tuple(self._pending.values()):
                if p.scope == scope:
                    resolve_gateway_approval(p.gateway_key, "deny", request_id=p.request_id)

    def read_todo(self, scope, *, arguments, store, emit, model_call_id=None):
        """Execute the native Hermes todo read only; reject mutation and all other tools.

        Trusted server code supplies the current run's TodoStore and event sink.
        No dynamic tool names, external destination, API key or user-supplied
        store path enters this adapter. It is deliberately unavailable to the
        remote model until the executor can use this exact pre-dispatch gate.
        """
        from tools.approval import _await_gateway_decision
        from tools.todo_tool import TodoStore, todo_tool

        if (type(arguments) is not dict or arguments or not isinstance(store, TodoStore)
                or self.scope(scope.owner, scope.run_id) != scope):
            raise Refused()
        if model_call_id is not None and not self.ledger.reserve_model_call(scope, model_call_id):
            raise Refused()
        action = Action.freeze("todo", arguments)
        grant = frozenset({action})
        # Separate from upstream run IDs and session/permanent authorization.
        key = "stalker-local-" + scope.run_id
        current = []

        def notify(event):
            request_id = event["request_id"]
            p = Pending(scope, action, request_id, key)
            with self._mutex:
                if self.scope(scope.owner, scope.run_id) != scope:
                    raise Refused()
                if any(existing.scope == scope for existing in self._pending.values()):
                    raise Refused()
                if not self.ledger.propose(scope, request_id, action, grants=grant):
                    raise Refused()
                current.append(p)
                self._pending[(scope, request_id)] = p
            emit("approval.request", {"request_id": request_id, "tool": "todo"})

        try:
            outcome = _await_gateway_decision(key, notify, {
                "command": "Read this conversation's task list",
                "description": "Read only; no external destination",
                "allow_permanent": False,
                "pattern_keys": ["stalker-local-todo-read"],
            })
            if not current or not outcome.get("resolved") or outcome.get("choice") != "once":
                raise Refused()
            p = current[0]
            with self._mutex:
                if self.scope(scope.owner, scope.run_id) != scope:
                    self.ledger.withdraw(scope, p.request_id)
                    raise Refused()
                if not self.ledger.claim(scope, p.request_id, action, grants=grant):
                    raise Refused()
                # Claim and dispatch are contiguous under the local cancellation
                # lock. The only adapter is a short in-memory read.
                try:
                    emit("tool.started", {"request_id": p.request_id, "tool": "todo"})
                    result = json.loads(todo_tool(store=store))
                    if "error" in result:
                        raise Refused()
                except Exception:
                    self.ledger.finish(scope, p.request_id, succeeded=False)
                    emit("tool.failed", {"request_id": p.request_id, "tool": "todo"})
                    raise
                self.ledger.finish(scope, p.request_id, succeeded=True)
                emit("tool.completed", {"request_id": p.request_id, "tool": "todo"})
                return result
        finally:
            with self._mutex:
                for p in current:
                    self.ledger.withdraw(scope, p.request_id)
                    self._pending.pop((scope, p.request_id), None)


def register_tool_approval_routes(app, guard: ToolGuard):
    """Add only owner-authenticated read/decision routes, not dispatch."""
    from gateway.stalker_history import Missing

    async def scope(req):
        if not req.get("owner"):
            raise web.HTTPUnauthorized()
        try:
            return guard.scope(req["owner"], req.match_info["run_id"])
        except (Missing, Refused):
            raise web.HTTPNotFound() from None

    async def pending(req):
        return web.json_response({"approvals": guard.pending(await scope(req))})

    async def decision(req):
        owned_scope = await scope(req)
        if req.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            body = await req.json()
            if (not isinstance(body, dict) or set(body) != {"choice"} or
                    body["choice"] not in ("once", "deny")):
                raise ValueError()
        except (ValueError, UnicodeError, RecursionError):
            raise web.HTTPBadRequest() from None
        try:
            accepted = guard.decide(owned_scope, req.match_info["request_id"], body["choice"])
        except (Missing, Refused):
            accepted = False
        if not accepted:
            raise web.HTTPConflict()
        return web.json_response({"accepted": True})

    app.router.add_get("/api/stalker/runs/{run_id}/approvals", pending)
    app.router.add_post("/api/stalker/runs/{run_id}/approvals/{request_id}", decision)
