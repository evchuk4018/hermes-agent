# Explicit public research boundary

The composed Stalker edge mounts the research review route behind the same
owner authentication, origin check, and local session registry as history.
Neither model tool dispatch nor regular Agent/Chat messages invoke it.

* `POST /api/stalker/sessions/{sid}/research/proposals` accepts only
  `{"query":"exact public query"}`. The owner receives the exact reviewable
  query and a single-use request ID. No search takes place.
* `POST /api/stalker/sessions/{sid}/research/proposals/{ticket}/decision`
  accepts only `{"choice":"once"}` or `{"choice":"deny"}`.
  The server claims a private approval ledger entry before dispatch; it
  rechecks ownership and never retries after a lost reply. Approval expires
  after two minutes. The response returns only safe HTTPS source titles and
  links, marked untrusted. It never follows these links or executes source text.
* The live deployment has **no search provider** and returns unavailable.
  There is deliberately no provider selector, credential discovery, key entry
  or remote search configuration here. A trusted test harness may supply
  `create_app(..., fixture_research_provider=fixture)` for a numeric loopback
  owner workspace. Results explicitly carry `fixture: true`. Browser-originated
  requests cannot configure this parameter. There is no fixture injection CLI.

Public-query validation detects recognizable credential patterns, not private
information in general. Owners must review the exact intentionally public text.
No other messages, files, tools or memory are passed to the search adapter.
Real provider setup, outbound query review UX, and cost controls remain separate
authorization/configuration gates; do not claim live web search on the basis
of the fixture. A future provider must implement bounded timeouts.

## Explicit operator binding

Trusted embedding code can provision a named, reviewed fixed-transport
`WebSearchProvider` in a **dedicated** native registry namespace and hand a
`NamedSearchBinding` to `create_app(..., named_research_provider=binding)`.
Nothing in the production CLI/config enables this automatically. For a
deterministic local fixture only:

```python
# 'fixture' is the trusted harness's locally constructed WebSearchProvider.
scope = workspace_research_scope(private_state_directory)
register_provider(fixture, scope=scope)
binding = NamedSearchBinding.bind(fixture.name, scope=scope, fixture=True)
# Pass binding to a loopback-only create_app owner workspace.
```

The binding is pinned to the canonical private workspace path, and checks
`snapshot_registration(name, scope=scope)` directly; it
does not call the normal active-provider selector, plugin discovery, global
registration fallback or keyless tier. Every review exposes the exact named
destination. A missing, replaced, or failing provider gives an unavailable
result, never a different provider. Claim and dispatch use the original
provider object.

A real operator-provisioned adapter requires prior review and its own fixed
credential/destination/timeout boundary; ordinary Hermes web plugins may read
ambient environment keys, configurable endpoints or internally choose account
fallbacks. Do not register such a plugin into this namespace without separately
validating and isolating those behaviors. The registry pin cannot audit the
provider implementation. No actual provider or credentials have been
configured or invoked. Non-fixture proposals identify unknown cost explicitly,
and require exact one-shot owner approval. Never infer approval from chat text
or select a provider from other connected accounts.
