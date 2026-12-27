"""Explicit owner-reviewed public research through a server-supplied fixture.

Mount behind the existing origin/owner guard. No model callback, auto-search,
provider selection or credential setup is exposed. A production workspace
without an explicitly provisioned named binding stays unavailable; the
direct synthetic fixture is opt-in by trusted test code.
"""
import asyncio
from dataclasses import dataclass, field
import json
import threading
import uuid

from aiohttp import web

from agent.web_search_provider import WebSearchProvider
from gateway.stalker_history import Missing
from gateway.stalker_sources import PublicSearch, SearchUnavailable, validate_public_query
from gateway.stalker_search_binding import NamedSearchBinding
from hermes_cli.stalker_permissions import Action, Scope


@dataclass(frozen=True)
class Proposal:
    scope: Scope
    action: Action
    query: str
    ticket: str
    provider: WebSearchProvider = field(repr=False)
    destination: str
    fixture: bool


class ResearchReview:
    def __init__(self, history, ledger, *, fixture_provider=None, named_provider=None):
        if fixture_provider is not None and not isinstance(fixture_provider, WebSearchProvider):
            raise ValueError("A server-provisioned test WebSearchProvider is required")
        if named_provider is not None and (fixture_provider is not None or not isinstance(named_provider, NamedSearchBinding)):
            raise ValueError("Exactly one explicit named or fixture provider is required")
        if (named_provider is not None or fixture_provider is not None) and ledger is None:
            raise ValueError("Research approval ledger required")
        self.history, self.ledger = history, ledger
        self.fixture_provider, self.named_provider = fixture_provider, named_provider
        self.destination = named_provider.name if named_provider else "fixture"
        self.fixture = named_provider.fixture if named_provider else True
        self._pending = {}
        self._mutex = threading.RLock()

    def _provider(self):
        if self.named_provider is not None:
            return self.named_provider.current()
        if self.fixture_provider is None:
            raise SearchUnavailable()
        return self.fixture_provider

    def propose(self, owner, sid, query):
        thread = self.history.require(owner, sid)
        query = validate_public_query(query)
        provider = self._provider()  # identity only; no connectivity probe before review
        with self._mutex:
            for ticket, prop in tuple(self._pending.items()):
                if self.ledger.status(prop.scope, ticket, prop.action) not in ("pending", "approved", "claimed"):
                    self._pending.pop(ticket, None)
            if len(self._pending) >= 32 or any(p.scope.owner == owner and p.scope.session_id == sid
                                              for p in self._pending.values()):
                raise ValueError("Research already pending")
            ticket = uuid.uuid4().hex
            # An independent owner-requested research operation, not a model run.
            scope = Scope(owner, sid, "research_" + ticket, thread["mode"])
            action = Action.freeze("web_search", {"query":query, "destination":self.destination, "fixture":self.fixture, "limit":5})
            if not self.ledger.propose(scope, ticket, action, grants=frozenset({action}), ttl=120):
                raise ValueError("Research not authorized")
            self._pending[ticket] = Proposal(scope, action, query, ticket, provider, self.destination, self.fixture)
            return {"requestId":ticket, "query":query, "destination":self.destination, "fixture":self.fixture,
                    "choices":["once","deny"],
                    **({} if self.fixture else {"cost":"unknown"})}

    def decide(self, owner, sid, ticket, choice):
        self.history.require(owner, sid)
        with self._mutex:
            prop = self._pending.get(ticket)
            if not prop or prop.scope.owner != owner or prop.scope.session_id != sid:
                raise Missing()
            if not self.ledger.decide(prop.scope, ticket, prop.action, choice):
                raise ValueError("Research decision unavailable")
            if choice == "deny":
                self._pending.pop(ticket, None)
                return {"status":"denied", "fixture":prop.fixture, "sources":[]}
            claimed = self.ledger.claim(prop.scope, ticket, prop.action, grants=frozenset({prop.action}))
            if claimed is not prop.action:
                raise ValueError("Research decision unavailable")
        # Claim committed before dispatch. No retries following a lost reply.
        success = False
        try:
            # Check the exact scoped provider again at dispatch. Replacement
            # invalidates the consumed review instead of silently rerouting.
            provider = self._provider()
            if provider is not prop.provider or self.destination != prop.destination or self.fixture != prop.fixture:
                raise SearchUnavailable()
            sources = PublicSearch(self.history, provider).search(owner, sid, prop.query, approved_query=prop.query)
            success = True
            return {"status":"completed", "fixture":prop.fixture, "query":prop.query, "sources":sources,
                    **({} if self.named_provider is None else {"provider":prop.destination})}
        finally:
            with self._mutex:
                self.ledger.finish(prop.scope, ticket, succeeded=success)
                self._pending.pop(ticket, None)


def research_routes(review):
    routes = web.RouteTableDef()
    root = "/api/stalker/sessions/{sid}/research"
    headers = {"Cache-Control":"no-store"}

    def principal(req):
        if not req.get("owner"):
            raise web.HTTPUnauthorized()
        return req["owner"], req.match_info["sid"]

    async def fields(req, expected):
        if req.content_type != "application/json" or req.headers.get("Content-Encoding"):
            raise web.HTTPUnsupportedMediaType()
        buf = bytearray()
        async for chunk in req.content.iter_chunked(512):
            if len(buf) + len(chunk) > 2048:
                raise web.HTTPRequestEntityTooLarge(max_size=2048, actual_size=len(buf) + len(chunk))
            buf.extend(chunk)
        try:
            data = json.loads(buf)
            if not isinstance(data, dict) or set(data) != {expected}:
                raise ValueError()
            return data[expected]
        except (ValueError, UnicodeError, RecursionError):
            raise web.HTTPBadRequest() from None

    async def call(func, *args):
        try:
            return await asyncio.to_thread(func, *args)
        except Missing:
            raise web.HTTPNotFound() from None
        except SearchUnavailable:
            # No provider error, snippets, credentials or upstream URL returned.
            raise web.HTTPServiceUnavailable() from None
        except (ValueError, TypeError):
            raise web.HTTPBadRequest() from None

    @routes.post(root + "/proposals")
    async def propose(req):
        owner, sid = principal(req)
        result = await call(review.propose, owner, sid, await fields(req, "query"))
        return web.json_response(result, status=201, headers=headers)

    @routes.post(root + "/proposals/{ticket}/decision")
    async def decide(req):
        owner, sid = principal(req)
        choice = await fields(req, "choice")
        if choice not in ("once", "deny"):
            raise web.HTTPBadRequest()
        result = await call(review.decide, owner, sid, req.match_info["ticket"], choice)
        return web.json_response(result, headers=headers)

    return routes
