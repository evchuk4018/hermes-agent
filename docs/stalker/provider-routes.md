# Stalker provider routes (backend contract)

The provider picker selects **existing, operator-configured Hermes routes**.
It is not a second credential store. Configure providers with Hermes first,
including named OpenAI-compatible providers, a loopback model server, and
supported account connections. A consumer subscription is not an API key.

Example non-secret Hermes configuration (replace the example IDs with models
actually served by the corresponding provider):

```yaml
platforms:
  api_server:
    extra:
      model_routes:
        desk: {provider: "custom:workstation", model: "served-local-model"}
        direct: {provider: openai-api, model: "served-api-model"}
stalker:
  allowed_routes: [desk, direct]
  route_defaults: {agent: desk, chat: direct, coding: desk}
```

Use a **named** provider for each custom endpoint, with the endpoint and
provider-specific credentials provisioned server-side. Route-level transport
overrides (URL, key, headers), anonymous provider inference, and URLs entered
by a client are not accepted. The alias list is an operator trust boundary:
do not populate it from user messages, tool output or web requests.

## Edge wiring

* Fetch authenticated Hermes `/v1/capabilities`, `/v1/models` and
  `/api/model/options` using the existing fixed-upstream client. Do not
  forward full inventories, raw config or backend errors to the browser.
  The models endpoint can fetch provider metadata; do not perform an
  inference or submit a billed request to check availability.
* On the Hermes host, pass those three snapshots as `capabilities`,
  `advertised`, and `inventory` to `RouteCatalog.from_profile()`. A
  separate sidecar can inject the corresponding approved non-secret config
  into `RouteCatalog` instead. Record explicit upstream rejection/failure
  of a provider separately in `probe_failures`; an edge authentication
  failure is not a provider credential failure.
* Publish only `catalog.public()` to the authenticated owner. "Configured"
  means an explicit alias, live advert, authenticated inventory row, and
  supported model agree. It is not proof of a valid key or successful request.
  Never expose a key-write, URL-probe or generic upstream proxy endpoint.
* For a default update use `catalog.save_default(mode, route_id)` and rebuild
  the snapshot. Resolve the optional per-run override with
  `catalog.select(mode, route_id)`. Omitting an unset default fails; there is
  no first-available or paid fallback. Recheck on submission, not just when
  opening the picker.
* Send only `route.lock_fields()` alongside trusted request fields to the
  **native Hermes session-chat** (streaming or synchronous) endpoint.
  Ordinary OpenAI-compatible completions and `/v1/runs` do not enforce
  this contract. Do not combine lock fields with client-controlled routing,
  service tier, endpoint or provider options. Send the selection on every
  turn: Hermes persists the last confirmed lock on the session.
* On completion use `usage_summary(runtime, usage, cost=...)`. Runtime and
  usage must come from the completed turn, not the request or a subscription
  estimate. Only pass cost fields attributed to that same run; Hermes
  session totals are not run costs. The native session reply currently
  supplies tokens but not a per-run charge, so absent such evidence the
  cost is unknown (or included on an identified subscription route).
  Raw provider error text and usage metadata are never part of this summary.

This module adds no public HTTP endpoint by itself. Bridge/UI wiring, an
end-to-end rollback and verification on the homelab are separate gates.
