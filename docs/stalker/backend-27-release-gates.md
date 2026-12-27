# Private Stalker deployment gate (plan only)

**Do not deploy or reload Caddy yet.** The owner authorized the intended
`https://ai.wowzerbowser.xyz/` root route only **after all implementation
issues are integrated and verified**. No new public exposure. No live account,
payment or external tool authorization follows from this deployment request.

## Gate A: application readiness

- Integrate #18–#26 on a single reviewed commit. Run full relevant Python and
  web suites, build the production (live, not fixture) PWA, test the actual
  session/message stream, approval/denial, context and attachment contracts on
  local loopback. Record exact commit and build hash.
- Confirm the bridge and Hermes ticker use the same **trusted** Hermes profile
  for Activity. Merely reaching an authenticated gateway URL does not imply
  its filesystem/database/ticker is locally accessible. A missing explicit
  binding must fail closed (503), not silently create a private phantom
  scheduler. Check that the displayed Agent session ID is the owner-bound #20
  session. Notifications stay in the read-only feed overlay and never become
  fabricated context turns.
- Test one harmless authorized one-time and bounded recurring reminder, create
  idempotency, disconnect, cancel, restart mid-execution, unknown/failed
  receipts, missed-run coalescing, quiet hours, restored order and duplicate
  suppression. Native audit alone cannot prove an external provider's
  side-effect outcome. Require an explicit owner review of uncertain results.
- Verify each actual #26 integration separately: least scope, current approval,
  safe fixtures or owner-approved test accounts, reconnect/revoke, mode
  denial, verified material-change notification, source-disabled behavior.
  Deterministic policy tests are **not** live connector verification.
- Web push requires opt-in subscriptions, safe preview, authenticated
  per-device revoke, origin-scoped credentials, idempotent notification key,
  quiet hours and a verified tap-to-open in actual iOS/Android. Installed iOS
  PWA behavior requires supported hardware/browser permission testing. Do not
  claim background push from an in-app notification, or service worker
  shell registration alone.

## Gate B: reversible operational preparation (owner's documented homelab)

Read the repo and actual deployment documentation first. Inventory existing
Caddy route/config imports, active container/service, host firewall/Tailscale
boundary, proxy headers, upstream address/ports, secret injection, persistent
volume mounts, image digests, health endpoint and existing backup procedure.
Record these privately; never echo secret values. Preserve the existing root
route and old service/container until successful cutover, no deletion, volume
prune or credential rotation. Stage the new config as a separate candidate,
validate the **complete** Caddy configuration with the installed binary,
validate service config, and verify authenticated access to a non-public test
listener. Ensure Caddy's TLS and exact host/origin agree with bridge guard
without spoofing identity. Keep upstream API local/private; no unauthenticated
gateway, wildcard CORS or dynamic proxy target. Restrict access to authorized
tailnet paths; verify an unauthorized request cannot reach sensitive API or
static private shell. A successful certificate/DNS lookup is not proof of
private access.

## Gate C: backup/restore and performance

Stop writers/ticker while preparing a consistent snapshot across the exact
profile, Stalker history and approval DBs, session/memory/files, artifacts and
Activity ledger/inbox. Preserve service config and previous candidate
separately; verify integrity/manifest/skipped files, permissions and hashes.
Never copy a live SQLite WAL database piecemeal. The quick snapshot path now
includes reminder Activity and sentinel alongside native cron jobs/executions;
the isolated reminder round trip passed, but full-stack restored bindings,
artifacts and approvals still require rehearsal. Treat any incomplete archive
as invalid. Encrypt owner-controlled backup storage as applicable; keep
secrets out of repository/build artifacts. Restore into a disposable private
profile first and verify no repeated external effects or messages.

Measure on representative 4 GiB host: idle and active CPU, startup elapsed,
peak RSS, worker concurrency, disk quota and backup growth. Exercise a normal
chat request and bounded harmless scheduled job, reconnect, graceful shutdown
and cold boot. Use remote model APIs only when authorized; defer heavy workers
until required. Do not infer measured capacity from this development sandbox.
Define bounded retries/backoff, resource caps, readiness and observable errors
before release.

## Gate D: final cutover and verified rollback

Only after Gates A–C succeed, follow the documented deployment workflow with
Codex as the operator if requested. Stage candidate without overwriting old
route until the validated readiness checks pass; then replace only the
specified root route, preserving every unrelated route. Reload Caddy only
after complete configuration validation. Verify private access from the
intended tailnet device, site root and active APIs, denied unauthenticated
requests, no public leak and retained rollback artifacts. Verify the service's
healthy restart and exact deployed revision. If any checks fail, restore
the prior route and service/image configuration, validate and reload using
the documented procedure; verify old route works. Do not run a blind restore
over new production data: coordinate writers and reconcile any new state first.
Record commands/results against the actual host at that point. No homelab
commands or Caddy writes have been performed by this planning slice.

## Implemented offline state transfer (not production rollback)

The current assembled edge keeps its owner/session/run index, file blobs and
recall references in `--state-dir/history.db`. The native gateway keeps
`HERMES_HOME/state.db`, `stalker/native-admission.db` and
`stalker/native-approvals.db`. Older edge-owned approval stores may also have
`--state-dir/approvals.db`. Activity owns `stalker/activity.db`, with its cron
jobs/executions and fixed script in the same Hermes profile. Memory snapshots
include the known `memories/MEMORY.md`, `memories/USER.md` and optional
`memory_store.db`.

A local-only state backup command explicitly copies only these known files.
It reuses Hermes' SQLite backup API, checksum-validates staged files, and
creates private 0700 directories/0600 files. It does **not** copy `.env`,
`auth.json`, `config.yaml`, connection/provider credentials, arbitrary
scripts, browser profiles, external worker checkouts, live cache files or
unrelated account data. Session and memory records can themselves contain
personal information: treat the archive as private; use an owner-approved
encrypted backup medium and do not upload its contents. Checksums detect
corruption, not authentication; only restore a trusted archive.

After manually draining/stopping **both** the bridge and Hermes gateway/ticker
and all other database writers, use paths from the actual service definition
and a pre-existing private scratch parent. These commands are examples, not
commands already executed on the homelab:

```sh
python -m hermes_cli.stalker_recovery capture \
  --profile "$PROFILE" --edge "$STALKER_STATE" \
  --destination "$PRIVATE_BACKUPS/new-snapshot" --writers-stopped

python -m hermes_cli.stalker_recovery stage \
  --snapshot "$PRIVATE_BACKUPS/new-snapshot" \
  --destination "$PRIVATE_REHEARSAL/new-restore"
```

The --writers-stopped option is an explicit operator attestation, not a magic
service lock. The destination must not exist and its parent must be owner-only.
Stage creates separate `profile/` and `edge/` roots; no live directory or
existing snapshot is replaced. The restore deliberately disables scheduled
native jobs, preserves their dispatch counts, cancels pending/approved native
and legacy decisions, retains claimed/consumed tombstones, and marks unfinished
UI runs uncertain. Old recalled-chat sharing grants/pins are revoked, not
silently restored. Hidden/deferred notices are suppressed with dedupe markers;
already-published inbox IDs and terminal history are retained. Verify a
*known current* checkpoint before explicitly releasing a harmless paused job.
Never auto-resume a stale recurring job or replay uncertain external effects.
Any events after the snapshot require operator reconciliation; a backup cannot
prove what occurred after its capture.

Re-provision the authorized non-secret route config/defaults, time zone and
secret references using the existing private operator configuration; do not
infer them from the backup or expose values. Native provider keys are never
part of this archive. Client drafts that live only in the browser's local
storage are not server-side backup state: leave the existing browser/profile
intact, and explicitly save/export a draft before device migration if its
preservation matters. An empty profile with no initialized databases cannot
be claimed as a verified recoverable workspace.

Local two-test rehearsal creates actual native sessions, message/chat
bindings, owned file artifact/recall reference, memory file, native admission,
one unconsumed and one consumed approval, and a pending plus delivered
reminder. It verifies a copied staged tree, no credentials, no overwrite,
old consent revoked, interrupted run uncertain, approval replay rejected,
same prior inbox ID, and one explicitly resumed harmless reminder through the
real cron tick. A separate test injects an unexpected manifest member and
corrupt database and verifies no restore target is published. These tests
use synthetic private state and never access the homelab.

## Reproducible live-build and supervisor candidate

Prepare a pinned checkout of the reviewed commit on the intended private
Linux host only after all gates are approved. Reuse the documented pinned
Hermes/Node installation; do not upgrade the existing live service as a
side effect. Build the live PWA in the candidate checkout:

```sh
cd web
npm run build:stalker -- --live
```

Use the existing private Hermes profile, native API bound to numeric loopback
(e.g. 127.0.0.1:8642), and its normal `hermes gateway run` supervisor. The
server must be explicitly configured for private Stalker admission (see
`tool-approval-integration.md` and `provider-routes.md`), with a least-scope
approved alias and no fixture-only todo flag on production. Supply three
distinct secret values via the service manager, **not** a shell command line
or repository: owner password `STALKER_OWNER_PASSWORD`, native bearer
`API_SERVER_KEY`, and private bridge token (same value supplied to the two
separate names `STALKER_PRIVATE_BRIDGE_TOKEN` for the gateway,
`STALKER_BRIDGE_TOKEN` for the edge). Remote provider keys belong on the
gateway only. Maintain native API and secret boundary; do not forward the
native bearer endpoint publicly.

The edge's exact CLI on the provisioned host, as its restricted service user:

```sh
python -m gateway.stalker_bridge \
  --origin https://ai.wowzerbowser.xyz \
  --upstream http://127.0.0.1:8642 \
  --port 4174 \
  --state-dir "$STALKER_STATE" \
  --profile-dir "$PROFILE" \
  --dist "$CHECKOUT/web/stalker-pwa/dist-live"
```

Only add `--shared-profile-services` if the operator verifies the same
trusted profile/ticker really is co-located, including the exact session DB
and profile permissions. The edge listens on loopback; do not change its
binding to 0.0.0.0. Caddy's root reverse proxy would target this loopback
edge (never the native API), **only** after the verified stack and private
tailnet/firewall conditions are satisfied. Preserve original Host and Origin
for the edge guard. Validate the complete existing Caddy config before any
reload; do not create a second public listener or assume the actual home
network, DNS/certificate setup or old container name. Use the documented
supervisor with bounded memory/concurrency, restart backoff, private logs and
persistent volumes; leave the old service and route as rollback candidates.
The local build/test checkout does not establish host limits or routing.

## Push prerequisites verified offline only

`web/src/stalker/push-policy.ts` tests the exact privacy and deep-link policy:
requires a secure supported client, standalone installed iOS where needed,
configured backend and deliberate user gesture; rejects denied permission;
accepts only a bounded receipt (version, stable Activity ID and inbox
sequence); renders fixed generic lock-screen text and stable notification
tag; clicks target only the registered same-origin Activity URL and never
navigate away from another unsent draft. Tests use a fake notification surface;
browser tags help replace duplicate display, but are not a durable
server-side delivery ledger.

The production live build intentionally does **not** register a service
worker or pre-cache private UI/session data. Do not use the offline demo's
cache worker as a live push worker. Before enabling push, integrate this
policy into a separate non-caching live worker, implement authenticated
per-device subscription registration and revoke, private storage of
subscription secrets/key material, VAPID management, allowlisted validated
push endpoints, expiration/retry/backoff, and durable dedupe of delivery
receipts per device. Recheck opt-in, quiet hours and revocation at send time.
Ensure the live Activity sheet resolves the validated deep-link ID only after
owner-session authentication. Device push requires a real owner-authorized
browser subscription, secure origin and actual delivery/permission/expiry
checks on supported iOS/Android devices. None of these external or
physical-platform actions have been performed.

### Local resource receipt (not the 4 GiB host)

On the isolated development executor, the canonical runner limited to two
workers completed the recovery, Activity, assembled workspace, native
approval/admission, session, file and context suites: **37 passed, 0 failed**.
The wrapper measured 16.38 s elapsed (including setup), 23.58 s aggregated
child CPU and 129.3 MiB maximum child RSS. This is *per-test-runner child*
RSS, not total resident memory for the simultaneous production gateway, edge,
browser, database caches and other homelab services. Disk/idle CPU, startup,
working peak RSS and reboot recovery on the actual shared 4 GiB machine
remain release gates. The 3 privacy-policy JS tests passed and web TypeScript
typechecking passed. Neither fixture performance nor a mocked notification
surface demonstrates production Web Push or resource headroom.

### Private device state and synthetic outbox verification

`gateway.stalker_push.PushStore` is an offline-tested, **unregistered** local
storage primitive for the future live Web Push adapter. It explicitly reports
`ready=False`; it has no HTTP route, permission prompt, account integration,
worker, external endpoint call or network transport. It uses the already
pinned project dependency `cryptography` (Fernet authenticated encryption;
the library validates the P-256 public point); the operator would supply an
independent secret through an approved key-management mechanism. No invented
cryptography, hard-coded encryption secret or plaintext subscription values.
The per-device database is 0600 in an owner-only directory, and the public
device summary contains only ID and active state. The existing snapshot
allowlist deliberately does not copy future push subscription secrets or
revoked-device state: after a recovery, perform explicit re-enrollment from
each intended device, using separate provisioned key material, rather than
risk resurrecting historical opt-in.

An internal caller must resolve an owned, ready Agent session through the
real History registry, and supply trusted direct first-party consent. The
exact approved HTTPS endpoint hostname list is configured by the operator,
never by browser/model content; this validation alone is not an actual
sender network/SSRF guard. No VAPID implementation exists in the checkout.
Before transport integration, select a reviewed established Web Push
dependency and verify DNS/address/redirect handling, subscription ownership,
persistent opt-in and revocation. The sender must enforce the final current
device consent immediately before dispatch, synchronize revoked-device races,
and never retry an uncertain already-claimed effect. There is no transport
in this module; its reservation is not proof a notification was delivered.

The outbox admits only an existing released, owner/session-bound Activity
inbox receipt. It queues each active device once per stable inbox sequence,
checks current quiet hours and active consent again at claim, commits the
claim before any potential effect, records a fixture-confirmed terminal
receipt, and marks abandoned claims unknown only after explicit sender-stop
attestation. An expired subscription revokes that device, and revocation
removes stored ciphertext and cancels unclaimed delivery. Retain delivery
tombstones; per-user device/history/notification quotas bound state. SQLite
row updates are not forensic erasure. A future verified sender must manage
private storage retention and key rotation without restoring stale device
authorization.

Three local tests exercise two synthetic devices, exact opt-in, foreign/Chat
denial, wrong key fail-closed, plaintext absence, duplicate and revoked
delivery denial, generic receipt with no private content, expired-device
cleanup, interrupted claim not retried, and quiet-hours/current-consent
recheck against actual native reminder/inbox execution. No subscription
endpoint or device was contacted. Combined final #27/worker regression
run: **8 passed, 0 failed**, and the earlier 3 UI policy tests/typecheck
passed. The actual live worker, subscription handshake, VAPID sender,
deep-link integration and real iOS/Android delivery remain required release
gates.

### Authenticated enrollment contract and isolated live worker

The existing assembled edge now mounts the owner/session-scoped
`GET /api/stalker/sessions/{sid}/push` status and
`POST/DELETE /api/stalker/sessions/{sid}/push/devices/{device}` routes. The
request body is a bounded exact subscription and explicit first-party
`opt_in: true` only. Existing edge authentication and Origin checks apply,
and the history registry rejects Chat or foreign sessions. The server
registers these routes with **no configured sender or store**, so live status
reports `ready:false`, enrollment returns 503, and no browser enrollment
occurs. An independently reviewed operator sender would explicitly provide
the trusted readiness check and encrypted store. Request input cannot
enable enrollment. Revocation works when an already-provisioned store's
sender is unavailable.

The live build now creates a small separate `push-worker.js` (not the
demo cache worker). It contains only push/click handlers, never stores
private shell/chat data and does not issue fetch/permission/subscription
requests. The existing authenticated static allowlist serves that file; live
UI still does not register it automatically. Handler tests inject synthetic
push data at the service-worker event boundary and observe only a generic
notification plus the same-origin Activity URL; malformed or content-bearing
input and unrelated notification tags are ignored. The reviewed existing
Activity sheet consumes a valid link after the owned Agent session is ready,
uses the authenticated detail endpoint even for an older task outside the
first list page, removes the one-shot query and never injects anything into
model context.

Actual production-guard HTTP tests confirm anonymous/foreign/Chat denial,
cross-origin denial, unconfigured 503 and authenticated-only worker static
delivery. With a **test-only** ready predicate and encrypted fixture store,
HTTP tests verify exact explicit consent, redacted status and revocation
while offline. The new combined backend scope/routes suite passed 7/7;
the service-worker event/policy/Activity DOM suite passed 8/8; TypeScript
and live build passed (separate 1.46 kB worker before gzip). No browser push
permission, registration, subscription, VAPID signing, device, real sender,
external endpoint or homelab was touched. Do not enable real enrollment until
an approved established transport/runtime, actual consent, authenticated
device lifecycle, sender revocation race checks and physical-device delivery
tests are verified.

### Functional low-resource smoke (synthetic, not the shared homelab)

At the verified f0fb588 source tree, the fully composed, authenticated
`web/stalker-pwa/bridge_check.py --workspace --http-only` ran with process
affinity restricted to two CPUs and a 4 GiB virtual-address-space limit.
A fresh temporary profile started the native Hermes HTTP adapter, Stalker
edge and deterministic local provider in one Python process, returned a
verified first response through AIAgent, fetched the saved transcript, and
proved an idempotent retry did not make a second model call. One measured
run: 4.88 s including initialization and shutdown, 4.04 s user CPU, 0.71 s
system CPU, 149.7 MiB peak child RSS (Linux getrusage). This is one smoke
sample, not typical latency or an appliance capacity guarantee: no browser,
paid model, physical phone, production history, other resident services,
real reboot, cgroup memory limit or real provider latency was included.
