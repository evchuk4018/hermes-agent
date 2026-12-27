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
