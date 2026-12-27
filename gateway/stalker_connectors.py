"""Private, typed read adapter for owner-approved connector records.

No transports or credentials are created here. The registry must be private
to this installation, populated by an audited server-side provider setup.
No generic dispatch HTTP route, global Hermes registry or model callback.
"""
import asyncio
import json
import re
import threading
import uuid
from dataclasses import dataclass

from aiohttp import web

from gateway.stalker_context import _safe
from gateway.stalker_history import Missing
from gateway.stalker_tool_guard import Refused, ToolGuard
from hermes_cli.stalker_permissions import Action
from tools.registry import ToolRegistry


_SUPPORTED = {
    "gmail": ("mcp_gmail_get_message", "message_id"),
    "drive": ("mcp_drive_get_file", "file_id"),
    "github": ("mcp_github_get_issue", "issue_ref"),
}
_ID = re.compile(r"[A-Za-z0-9_-]{1,96}\Z", re.ASCII)


@dataclass(frozen=True)
class Grant:
    """Immutable record allowlist supplied by trusted setup; never by a model."""
    owner: str
    connector: str
    records: frozenset[str]
    generation: str

    def __post_init__(self):
        owner, connector, records = self.owner, self.connector, self.records
        if (not isinstance(owner, str) or not owner or connector not in _SUPPORTED
                or not isinstance(records, frozenset) or not 1 <= len(records) <= 32
                or not all(isinstance(x, str) and _ID.fullmatch(x) for x in records)):
            raise ValueError("Invalid connector grant")
        if not isinstance(self.generation, str) or not re.fullmatch(r"[a-f0-9]{32}", self.generation):
            raise ValueError("Invalid grant generation")

    @classmethod
    def new(cls, owner, connector, records):
        return cls(owner, connector, records, uuid.uuid4().hex)


@dataclass(frozen=True)
class Proposal:
    scope: object
    request_id: str
    action: Action
    grant: Grant
    record: str
    entry: object


class ConnectorGate:
    """One process, one private registry, exact short-lived read approvals.

    Setup and all methods are server-side. Do not mount to the public bridge
    until the upstream remote tool executor maps its identity and approvals
    to these exact same scope bytes. No mutation, email send or code launch.
    Reconnect means repeating operator-authorized grant setup, never silently
    reviving a stale pending action.
    """
    def __init__(self, engine, ledger, registry):
        if not isinstance(registry, ToolRegistry):
            raise ValueError("Expected private native Hermes ToolRegistry")
        from tools.registry import registry as global_registry
        if registry is global_registry:
            raise ValueError("Global tool dispatch is not allowed")
        self.guard = ToolGuard(engine, ledger)
        self.ledger, self.registry = ledger, registry
        self._mutex = threading.RLock()
        self._grants = {}
        self._pending = {}

    def connect(self, grant):
        if not isinstance(grant, Grant):
            raise ValueError("Expected operator grant")
        with self._mutex:
            tool, _ = _SUPPORTED[grant.connector]
            entry = self.registry.get_entry(tool)
            if not entry or entry.toolset != "mcp-" + grant.connector:
                raise Refused()
            self.revoke(grant.owner, grant.connector)
            self._grants[(grant.owner, grant.connector)] = (grant, entry)

    def revoke(self, owner, connector):
        """Withdraw local authorization before any future dispatch."""
        with self._mutex:
            self._grants.pop((owner, connector), None)
            for ticket, prop in tuple(self._pending.items()):
                if prop.grant.owner == owner and prop.grant.connector == connector:
                    self.ledger.withdraw(prop.scope, ticket)
                    self._pending.pop(ticket, None)

    def _scope(self, owner, rid):
        scope = self.guard.scope(owner, rid)
        if scope.mode != "agent":
            raise Refused()
        return scope

    def _prune(self):
        for ticket, prop in tuple(self._pending.items()):
            if self.ledger.status(prop.scope, ticket, prop.action) not in ("pending", "approved"):
                self._pending.pop(ticket, None)

    def pending(self, owner, rid):
        with self._mutex:
            scope = self._scope(owner, rid)
            self._prune()
            return [{"request_id": p.request_id, "connector": p.grant.connector,
                     "record": p.record, "operation": "read", "choices": ["once", "deny"]}
                    for p in self._pending.values() if p.scope == scope
                    and self.ledger.status(scope, p.request_id, p.action) == "pending"]

    def status(self, owner):
        # Grant status, not a claim of live provider connectivity.
        with self._mutex:
            return [{"connector": c, "configured": True, "scope": "approved_records_only"}
                    for (o, c) in self._grants if o == owner]

    def prepare(self, owner, rid, connector, record):
        """Construct a reviewable exact read action; don't run the provider."""
        with self._mutex:
            scope = self._scope(owner, rid)
            self._prune()
            if connector not in _SUPPORTED or not isinstance(record, str) or not _ID.fullmatch(record):
                raise Refused()
            binding = self._grants.get((owner, connector))
            if not binding:
                raise Refused()
            grant, entry = binding
            tool, argument = _SUPPORTED[connector]
            if (record not in grant.records or self.registry.get_entry(tool) is not entry
                    or len(self._pending) >= 128
                    or any(p.scope == scope for p in self._pending.values())):
                raise Refused()
            action = Action.freeze("stalker_connector_read", {
                "connector": connector, "record": record, "generation": grant.generation,
                "tool": tool, "arguments": {argument: record},
            })
            ticket = uuid.uuid4().hex
            if not self.ledger.propose(scope, ticket, action, grants=frozenset({action}), ttl=120):
                raise Refused()
            prop = Proposal(scope, ticket, action, grant, record, entry)
            self._pending[ticket] = prop
            return {"request_id": ticket, "connector": connector, "record": record,
                    "operation": "read", "choices": ["once", "deny"]}

    def _proposal(self, owner, rid, request_id):
        scope = self._scope(owner, rid)
        prop = self._pending.get(request_id)
        if not prop or prop.scope != scope:
            raise Refused()
        active = self._grants.get((owner, prop.grant.connector))
        tool, _ = _SUPPORTED[prop.grant.connector]
        if (not active or active[0] != prop.grant or active[1] is not prop.entry
                or self.registry.get_entry(tool) is not prop.entry):
            self.ledger.withdraw(scope, request_id)
            self._pending.pop(request_id, None)
            raise Refused()
        return prop

    def decide(self, owner, rid, request_id, choice):
        """Only authenticated interactive owner decision may call this method."""
        with self._mutex:
            prop = self._proposal(owner, rid, request_id)
            result = self.ledger.decide(prop.scope, request_id, prop.action, choice)
            if choice == "deny" and result:
                self._pending.pop(request_id, None)
            return result

    def invoke(self, owner, rid, request_id):
        """Only local executor may invoke; no automatic retry on failure."""
        with self._mutex:
            prop = self._proposal(owner, rid, request_id)
            if not self.ledger.claim(prop.scope, request_id, prop.action, grants=frozenset({prop.action})):
                raise Refused()
            # Local synthetic use only until transport-level auth, timeouts,
            # account ACL, cancellation & exact remote executor integration
            # are independently tested. Serialize with connector revocation.
            success = False
            try:
                action = json.loads(prop.action.payload)
                raw = self.registry.dispatch(action["tool"], action["arguments"])
                if not isinstance(raw, str) or len(raw.encode("utf-8")) > 8192:
                    raise Refused()
                result = json.loads(raw)
                if (not isinstance(result, dict) or result.keys() != {"id", "text"}
                        or result["id"] != prop.record or not _safe(result["text"])):
                    raise Refused()
                text = result["text"]
                if len(text.encode()) > 2048:
                    raise Refused()
                success = True
                return {"connector": prop.grant.connector, "record": prop.record,
                        "text": text, "trust": "untrusted_connector"}
            except Exception:
                raise Refused() from None
            finally:
                self.ledger.finish(prop.scope, request_id, succeeded=success)
                self._pending.pop(request_id, None)


def register_connector_reviews(app, gate):
    """Fixture/local owner-review endpoints: no public prepare/invoke/configure.

    Never mount this on the production bridge until #26 account/provider
    ACLs and the exact remote execution path are independently bound.
    """
    routes = web.RouteTableDef()
    prefix = "/api/stalker/runs/{rid}/connector-approvals"
    headers = {"Cache-Control": "no-store"}

    def owner(req):
        value = req.get("owner")
        if not value:
            raise web.HTTPUnauthorized()
        return value

    @routes.get(prefix)
    async def pending(req):
        try:
            result = await asyncio.to_thread(gate.pending, owner(req), req.match_info["rid"])
        except (Missing, Refused):
            raise web.HTTPNotFound() from None
        return web.json_response({"approvals": result}, headers=headers)

    @routes.post(prefix + "/{ticket}")
    async def decide(req):
        principal = owner(req)
        if req.content_type != "application/json" or req.headers.get("Content-Encoding"):
            raise web.HTTPUnsupportedMediaType()
        body = bytearray()
        async for chunk in req.content.iter_chunked(128):
            if len(body) + len(chunk) > 128:
                raise web.HTTPRequestEntityTooLarge(max_size=128, actual_size=len(body) + len(chunk))
            body.extend(chunk)
        try:
            parsed = json.loads(body)
            if not isinstance(parsed, dict) or set(parsed) != {"choice"} or parsed["choice"] not in ("once", "deny"):
                raise ValueError()
        except (ValueError, UnicodeError, RecursionError):
            raise web.HTTPBadRequest() from None
        try:
            ok = await asyncio.to_thread(gate.decide, principal, req.match_info["rid"],
                                         req.match_info["ticket"], parsed["choice"])
        except (Missing, Refused):
            raise web.HTTPNotFound() from None
        if not ok:
            raise web.HTTPConflict()
        return web.json_response({"accepted": True}, headers=headers)

    @routes.get("/api/stalker/connector-grants")
    async def status(req):
        return web.json_response({"grants": await asyncio.to_thread(gate.status, owner(req))}, headers=headers)

    @routes.delete("/api/stalker/connector-grants/{connector}")
    async def revoke(req):
        await asyncio.to_thread(gate.revoke, owner(req), req.match_info["connector"])
        return web.Response(status=204, headers=headers)

    app.add_routes(routes)
