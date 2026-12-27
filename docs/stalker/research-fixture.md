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
