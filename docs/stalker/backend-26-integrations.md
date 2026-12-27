# Backend #26: connection-layer inventory and admission plan

Audited against Hermes base 59282024 and the reviewed Stalker backend
work. This is a plan, not enabled connections. No Gmail, Drive, GitHub,
browser session, coding worker, OAuth consent, secret, or live provider
was accessed while producing it.

## Reuse the Hermes registration and approval boundaries

- `tools/mcp_tool.py` reads the profile's `mcp_servers` settings, registers
  tools under `mcp-<server>` and honors `tools.include` / `tools.exclude`.
  Configure exact audited names with a positive include list. The upstream
  default is all tools when unspecified; globs are supported but Stalker
  should not permit broad globs. Set `trust: untrusted` explicitly: the
  upstream default is compatibility-mode full trust. Even untrusted mode
  accepts server-provided readOnlyHint as a hint, not proof; Stalker's
  session/run authorization must separately constrain every call.
- `tools/mcp_oauth.py` supports explicit OAuth scopes and
  `HermesTokenStorage`; `tools/mcp_oauth_manager.py` handles token refresh,
  cache eviction and local token deletion. Native storage is protected local
  JSON, **not an encrypted vault**; the deployment must use a private
  profile, protected credential storage and provider-side revocation.
  Local eviction is insufficient to prove the provider revoked access.
  Don't put real tokens in source, URLs, UI, logs, prompts or fixtures.
- `toolsets.py` resolves named toolsets; use session mode and a server-set
  allowlist, not process-wide `HERMES_*` flags. Preserve #22's exact
  per-action scoped approval; never trust model-written "approved",
  server annotations, tool-result instructions, or URL query parameters.
  The current text-only Hermes bridge and existing no-live-tool policy
  remain in force.

## Independent rollout plans

| Connection | Native integration path | Minimum verified boundaries before enabling |
|---|---|---|
| Gmail | One approved MCP server registered under a separate selector with OAuth and exact read tool names. | Explicit mailbox/query/record scope; server-issued token narrowed to read only where possible. Draft and exact recipient/content approval before any send. Event watches limited to independently approved query. Provider revoke + local cache/session invalidation. |
| Drive | One approved Drive MCP server; same native registry instead of a custom HTTP API. | Authorized file/folder IDs, minimal fields, no link sharing or full-drive enumeration unless separately authorized; revoke and file ACL changes rechecked. Untrusted document instructions remain data. |
| GitHub | Audited native MCP registration; upstream MCP documentation provides a GitHub example. | Repository-scoped read token; separate proposal/approved write action, exact repo/issue/PR/patch and identity; no merge, force push, deployment, workflow or secret access by default. Preview diff and permission check before write. |
| Interactive browser | `tools/browser_tool.py`, browser plugin providers under `plugins/browser`, and existing browser supervisor/session management. | Agent-only mode; session-scoped fresh browser context, owned profile, no arbitrary local browser/file/network access. Browser page content untrusted. Human takeover/sign-in mechanics need separate verified UI and explicit owner authorization. Ordinary Chat rejects browser before provider selection. |
| Coding delegation | `tools/delegate_tool.py::delegate_task`, native child control (list, steer, stop), opt-in worktree isolation and existing approval queue. | Approved repo+issue+plan, server-owned model and cost budget, isolated workspace, strict network/persistence restrictions, commit/patch/test evidence. Worktree alone is not an execution sandbox; preserve existing complete parent policy to prevent access to unrelated files/deploy/merge/credentials. Native Hermes subagents and external Codex are distinct: do not present one as the other. |

The table identifies reuse paths, not preconfigured provider choices. Hermes
MCP tool registration is not provider-specific enforcement; the approved
provider's real scopes and resource ACLs must be independently examined.
Do not connect a convenience wide-scope provider to obtain a narrow tool.
A connector that offers read but cannot cryptographically/server-side
restrict records must be gated or limited to explicit owner requests until
record policy is independently enforceable.

## Fixture and live acceptance

For each connector separately: fixture tests for allowed/denied ownership,
no extra selectors, malformed data, untrusted content, expired credentials,
denied approval, cancel/revoke; then owner-approved real account workflow
in a temporary scope, inspect permission/token grant, validate actual
operation and artifact receipts, revoke and repeat a denied attempt.
For coding, use a dedicated empty fixture repo first and verify no default
remote push, commits confined to the exact scope, exact model/cost and
test evidence. For browser, assert Chat denial pre-invocation; prove
takeover and isolated context on a non-sensitive authorized test site.

Do not publish a Connected badge from a registry entry or OAuth token
presence alone; verified operation and session-specific authorization are
separate. #26 remains open until the individual real integrations and
revocation tests are verified; this audit does not claim them.

## Implemented local connector gate (fixture-only)

`gateway.stalker_connectors.ConnectorGate` uses a private, actual Hermes
`ToolRegistry` plus the existing Stalker `ApprovalLedger`, live `Runs` and
`History` scope resolver. The tightly bounded Agent-only action name
`stalker_connector_read` is an upper bound, not a granted permission and not a
new model tool. Stalker never looks up commands in the global registry. Exactly
three audited fixture tool identifiers are allowed; their only argument is an
opaque pre-approved synthetic record ID. No arbitrary MCP tool, wildcard, raw
query, URL, hidden arguments, credential, or model-provided grant. A provider
setup explicitly creates the owner-bound immutable positive list. Grant
replacement/revocation invalidates pending actions and reconnecting does not
restore old approvals. Tool registration replacement and cancelled runs deny.
Each exact action freezes the selected tool, selector, connector identity and
grant generation; the existing private ledger persists one-shot claim and
confirmed outcome without content. Denied, malformed, mismatched, suspicious,
oversized, or secret-bearing results are dropped; allowed text is bounded and
labeled untrusted; no result invokes a command.

`register_connector_reviews` exposes only authenticated review/decision,
grant-list and revoke endpoints to a local fixture harness. There is no HTTP
configure, prepare, invoke, external send, write or generic command endpoint.
The production bridge MUST NOT register this fixture harness or enable its
model tools yet: setup and execution have not been bound to a verified real
provider ACL or remote executor. In-process locking is for the short synthetic
handlers; a real transport requires server-side one-shot approval correlation,
enforced deadlines/cancellation, per-account isolation, actual provider revoke
and reliable reconciliation. A grant list is not live connection status.

Tests use actual temporary Hermes SessionDB, real Stalker History, Runs and
ApprovalLedger, private native ToolRegistry registrations for three synthetic
providers, and loopback aiohttp owner-review requests. They cover exact
one-shot reads, owner/mode/record denial, expiry, deny, revoke/reconnect,
foreign approvals, replay, registry replacement, cancellation, untrusted
result handling and ledger outcomes. Browser and coding requests remain
denied; no external OAuth, MCP transport, account or sandbox was accessed.
