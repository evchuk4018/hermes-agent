# Stalker tool approval boundary (#22)

**Status: standalone policy/ledger; no live tool, browser endpoint or paid fallback is enabled here.** The #18 development bridge must remain tool-disabled until enforcement is on the actual Hermes dispatch path. Hiding controls or restricting the model's schemas isn't authorization.

## Wiring checklist for #18–#20

1. Authenticate the owner at the same-origin edge. Use the #20 registry to look up owner, local session ID, local run ID and immutable Agent/Chat mode. Map the upstream run separately. Never accept owner/mode/grants/decision text from model output or a client payload. Only an authenticated browser decision can call `decide`; separately enforce Origin/CSRF and rate limits.
2. Take the candidate tool name, final arguments and nonempty request ID from the exact Hermes pending call. Use `Action.freeze` **after** normalizing through the typed adapter. Generate an exact-action grant from current server policy, owner intent and connector scope, not just a tool name. Do not grant raw cron payloads, unrestricted navigation, credentials, untrusted instructions, purchases, external communications or arbitrary Python/files. If the adapter cannot render a truthful review or cannot limit the effect, do not grant it. Restricted file/history reads are separate session-scoped capabilities implementing their own server checks.
3. Use `ApprovalLedger` in a private owner-only profile directory on local, durable storage. Propose before dispatch. The existing Stalker card should show exact non-sensitive arguments, destination/account, consequence and “once” scope as text, not model-supplied HTML. Bind that view to the same frozen action and upstream request. No token, credential or raw tool output belongs in a review, audit record or log. Authenticate replay consumers. The journal persists state and an argument digest, **not** the original arguments: if the trusted pending proposal cannot be restored unchanged after restart, cancel rather than reconstruct it from browser state.
4. Hermes exposes `tools.approval.list_gateway_approvals` and `resolve_gateway_approval(session_key, choice, request_id=...)`. Only resolve the **exact** wait (never missing ID, FIFO, resolve-all, session or permanent grants). Requested, approved, claimed and confirmed-complete are distinct. Integrate `claim` immediately before execution with a freshly computed exact-action grant; forward only its returned immutable argument snapshot to the approved handler. Never dispatch via both a legacy auto-executor and this adapter. A retained native approval wait is not proof of an executed action.
5. On run cancellation call `cancel` before allowing any more dispatch; a completed dispatch claim cannot be undone. Record a confirmed result with `finish`. A lost worker after claim is an uncertain outcome: reconcile rather than replay. Apply this same guard to direct API calls, model tool callbacks and delegated paths; any uncovered path must stay unavailable. Complete integration tests on those actual routes and the existing card before enabling anything in production.

The ledger upper bound recognizes the existing Hermes names `web_search`, `browser_navigate`, and `cronjob`. Chat cannot use the latter two even with an exact grant. All recognized actions still require an explicit server grant **and** a one-time owner decision. No raw payload/result/error is stored in its audit; scope metadata and proposal digests are sensitive local state. Set retention, private filesystem permissions, and a request quota at integration.

## Local integration and verified scope

`gateway.stalker_tool_guard.ToolGuard` now binds an existing native Hermes
`todo` read to the authoritative #19/#20 `engine.runs.get(owner, run_id)`
and `engine.history.require(owner, thread)` registry. On the authenticated edge
before its static catch-all, instantiate `ToolGuard(engine, ledger)` and call
`register_tool_approval_routes(app, guard)`; wire the engine's stop hook to
`guard.cancel(scope)` before marking a run stopping. The only available action
adapter accepts an empty argument object and a trusted run-local TodoStore;
never expose a client route to invoke it or supply arbitrary arguments.
The existing QuestionCard is reused by `LiveApprovalCard`, marking selection
only after actual server acknowledgement, not implying execution completion.

The tests exercise actual HTTP routes using fixture auth, native Hermes
approval queue and native in-memory todo execution, with approve/reject/cancel
and duplicate-decisions rejected. No model provider is invoked. This adapter
is not connected to the remote model executor or mounted in the production
bridge on this commit. Its pending map is ephemeral: absence after a restart
is fail-closed, and the durable journal prevents replay of an already claimed
action. No generalized tool handler is admitted.

**Do not expose the current native HTTP run-approval endpoint directly.** In
the reviewed base, `_handle_run_approval` does not forward a request ID to
`resolve_gateway_approval`; it can resolve the oldest call or all calls and
allows session/always choices. The new local route does forward the exact
request ID and admits once/deny only. Remote integration requires explicit
exact-action validation and an equivalent guard before native dispatch, not
just filtering events after execution. Native remote tools remain disabled.

### Explicitly opted-in native todo read

An isolated native listener can opt in with profile setting
`stalker_private_profile: default`, its separate private server secret
`STALKER_PRIVATE_BRIDGE_TOKEN`, and **only for a reviewed native todo fixture**
`stalker_native_todo_enabled: true`. The listener must bind a numeric loopback
address. The ordinary native bearer does not authorize the new private routes.
The verified edge-owned scope is locked in `stalker/native-admission.db`; each
local request maps once to a native run. The optional task-list adapter
exposes only its empty-object read schema, and the actual native model batch
dispatcher blocks every other call before the usual parallel/sequential
executors. Provider tool IDs are consumed durably (replay denied). For each
approved task-list read, the exact native queue ID plus full bound scope must
match before claim; the approval journal is `stalker/native-approvals.db`.
The native approval routes accept only once/deny and never route through FIFO or
resolve-all. Closing/stopping a run revokes unresolved local requests.

Native endpoints, available only to the authenticated typed bridge:
GET /api/stalker-private/sessions/{session_id}/runs/{upstream_run_id}/approvals;
POST the same plus /{request_id}. The private run-scope header contains owner,
session_id, local run_id and mode; the native run ID is separately in the path
and must match the durable mapping. Use the existing approval card and surface
selection only after the server acknowledges the exact decision. Real
network/provider/account access and broad browser, recurring task, file,
purchase, code and connector execution remain disabled. The deployment must
not enable the fixture flag merely because this code exists.
