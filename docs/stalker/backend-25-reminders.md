# Agent reminders and Activity (backend slice, not a deployed feature)

**Runtime boundary.** Run `gateway.stalker_activity.Activity` in the selected
Hermes **profile that actually runs the built-in cron ticker**. A bridge with
a separate empty home is not that process. Use a server-authenticated owner and
the provisioned, owner-verified persistent Agent session from #20. Check #22
permission/approval before calling `create` or `control`; this internal API is
not an HTTP authentication or authorization layer. Do not accept a browser- or
model-provided principal, session mode, job ID, source, shell command, URL,
toolset, script path or arbitrary scheduler parameters.

* `create(scope, request_uuid, text, zone=…, when=…)` adds one reminder; supply
  the ISO instant in the selected IANA timezone with an explicit offset. For a
  daily reminder use `daily="HH:MM", count=N` in the configured Hermes profile
  timezone (up to 90 occurrences). If the profile timezone is changed after
  registration, pause the job and review its intended wall time. Arbitrary cron
  expressions, platform delivery, scripts and model loops are not supported.
* Hermes owns scheduling, persisted jobs, missed-run coalescing, claims and
  execution lifecycle. Each private reminder calls the same fixed silent script
  without an agent. The operator starts the normal Hermes ticker, **not a
  second Stalker scheduler**. Requests are idempotent by owner, Agent session,
  request UUID and specification. A crash between native job registration and
  bridge acknowledgement recovers the existing job by its private tag.
* `detail` and cursor-paged `timeline` report native execution receipts and
  local pause/resume/cancel/retry decisions. Failed or unknown attempts never
  generate success messages. A confirmed failed one-shot allows at most two
  explicit retries; an unknown outcome never automatically retries. The
  per-owner limit of 20 live intents includes paused and failed reminders; at
  most 32 new intents can be accepted in a rolling 24 hours.
* `inbox(scope, after=cursor, limit=N)` returns stable, read-only notifications
  for presentation *alongside* the Agent transcript. Never turn a reminder into
  a new user/assistant turn or send it to a model. Release starts at the end of
  local quiet hours; cursors are assigned on release, not at execution. One-shot
  dedupe is per intent; daily dedupe is per intent and local calendar date,
  including repeated fall-back hours. This is not web push.
* Run `refresh` on private service startup and periodically for active owners
  as well as on app return. The connector to the live listener is outstanding.
  Reconciliation is bounded by Hermes' retained execution ledger; if the
  service is offline until all evidence is pruned, do not fabricate success.
  Before using at higher volume, integrate the authoritative terminal event
  feed and verify retention/compaction against the configured limits.

**Recovery rehearsal for #27.** On a *quiesced*, disposable profile,
`hermes backup --quick` includes `cron/jobs.json`, `cron/executions.db`,
`stalker/activity.db` and the fixed reminder script. Use the printed
`/snapshot restore <snapshot-id>` with the same private profile and keep
ticker/bridge writers stopped while restoring; the per-file SQLite backup is
not a transaction across multiple running services. Check the snapshot manifest
for skipped/failed files and preserve private permissions. Reopen Activity,
read the Agent inbox twice with its cursor, verify identical IDs, and run the
retained pending harmless reminder once. The automatic isolated test exercises
snapshot, record loss, restored pending dispatch and replay suppression. This
is not a full application rollback: the #20 history/binding store, #23/24
artifacts, approval records and remote gateway state must be backed up together
by their owners before a homelab deployment.

**Release gates still open.** Connect the server-side authorization service and
live UI using existing Activity components, exercise the real browser flow, and
prove periodic reconciliation. Verified-change watches need an explicitly
approved scoped source (#26), observable trusted change receipt, dedupe,
stopping condition and revocation; reminders here do not perform research or
claim source verification. External integrations, device push, private HTTPS,
resource measurements, whole-stack restore and actual reboot belong to #26/27.
No accounts, live providers or homelab are required or contacted by this slice.

## Follow-up route and UI integration

`gateway.stalker_activity_routes.register(app, history, activity=None)`
registers same-origin routes on the existing authenticated bridge. The trusted
history registry requires an owned, ready Agent session for every request.
An absent explicit Activity binding returns 503. POST accepts only an exact
user reminder specification: no model-selected script, connector scope, prompt
execution, shell, URL or arbitrary delivery. The existing Activity layer can
use `liveSession={ownedAgentSessionId}`; never fall back to fixtures in live
mode. Its small explicit reminder form reuses the existing Activity view.
`agentNotices` returns stable feed presentation IDs and a release cursor.
The real local aiohttp test uses a **test-only** auth/registry middleware and
executes real native cron; it is not evidence of production bridge binding or
physical browser/device readiness.

`gateway.stalker_watch_policy.observe` specifies verified canonical
material-value comparison, silent first baseline, scope/source revocation,
deduplication and verified stopping conditions using Hermes' existing monitor
hash primitive. Unit fixtures exercise denied, unrelated, unverified,
unchanged, changed and completed observations. The actual connector adapter
must check the permission and verify/normalize material data; only it can
produce the receipt. Persist outcome and outbox together upon approved
connector invocation, using existing native scheduling, not another loop.
No connector invocation, watcher endpoint or claims of live proactive
research are present in this slice.

### Reproducible browser QA

From the integrated repository containing the actual #20 history registry,
install optional Playwright test dependencies and a supported local Chromium.
Run `STALKER_QA_CHROMIUM=/path/to/chromium python docs/stalker/reviews/backend-25-browser-qa.py`
with workspace JS dependencies installed. The harness runs on an ephemeral
loopback listener and disposable Hermes profile, uses the existing Activity
component plus real History registry, and authenticates with a test-only
middleware (not a replacement for #18). It opens a 390×844 Chromium view,
uses the form to schedule, closes the tab, triggers a genuine Hermes cron tick,
advances the quiet-hours *policy* clock to daylight, reopens/reloads and checks
the same notice ID without duplicates. It then creates and cancels another
reminder using browser controls. The local execution passed. No physical device,
provider call, external account, or deployed Stalker was involved.
