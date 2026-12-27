# Session and run contract

Stalker is a single authenticated owner edge bound to **one private Hermes
profile**. The browser never supplies a gateway, credentials, an owner, a mode
on a run, or tool policy. A private registry binds exact, server-minted
session IDs to the owner and immutable Agent/Chat mode. ID prefixes and
Hermes' broad `hermes_browser` source are **not** authorization.

- POST `/api/stalker/agent` resumes the same Agent, including on a second client.
- POST/GET `/api/stalker/chats` creates/lists independent ordinary chats; use
  `q`, `limit` and the opaque `before` cursor. Search covers titles and text
  exchanged through this edge; it never queries all Hermes sessions.
- PATCH/DELETE `/api/stalker/chats/{id}` changes the private display title or
  deletes one chat. DELETE requires the confirmed ID, creates a tombstone
  first, and cannot remove Agent or a thread with an unresolved execution.
- GET `/api/stalker/sessions/{id}/messages` projects saved user/assistant
  text from the Hermes session API. Tool/reasoning details are not emitted in
  normal transcripts. Titles derived from the first prompt and local search
  indexes are not generated summaries.
- POST `/api/stalker/sessions/{id}/runs` accepts text and a client request ID.
  Duplicate receipts return the same run; conflicting reuse is rejected. No
  automatic retry of a network-ambiguous model POST.
- GET `/api/stalker/runs/{id}/events` sends **full numbered snapshots**.
  Last-Event-ID replay of raw deltas is unnecessary: resume with the latest
  snapshot for the same thread/run, discarding older/equal revisions. GET
  status is also available. Stop requests do not declare success; only
  confirmed Hermes cancellation marks a stopped reply.
- The edge attaches exactly one reader to native locked session chat SSE.
  Disconnecting the browser does not disconnect the provider stream. After
  edge restart, read native run status; using a second destructive SSE
  consumer or resending a message could duplicate work. If Hermes no longer
  has the run, mark it interrupted and reload actual transcript. A lost
  receipt before the edge received a Hermes run ID is **uncertain** and
  blocks further execution in that thread until operator reconciliation;
  never guess success from similar assistant text. New chats remain usable.
- Read positions are monotonic and private in the registry. Drafts, selected
  conversation, and scroll offset are tab-local and retained through reload;
  never use demo localStorage or migrate fixture history automatically.
  Uploaded files/artifacts are explicit session resources, not prompt inputs
  or automatic model attachments. Notices are presented only in Agent,
  not replayed into Hermes history.

## Backup and restore

The private bridge database is complementary to Hermes' profile state DB,
not a replacement. Keep the directory private; it contains private prompts,
replies, current partial responses and search indexes. Before a version change,
quiesce the bridge and Hermes, finish/reconcile active runs and take consistent
SQLite backups **of both** via the SQLite backup API (or the `.backup` shell
command). Copy any separate scope/action/cron stores and file artifacts in the
same backup window. Do not copy only a live DB file while WALs contain changes.
Restore the pair to *the same* isolated profile with restrictive permissions.
An absent or mismatched registry must never be reconstructed from IDs in an
unfiltered sessions listing. Check a known Agent and two ordinary Chat IDs
read-only before admitting new turns; mismatching rotation IDs fail closed.
External actions are not rolled back by restoring SQLite. Never replay a
possibly executed turn after a restore.

## Verification

`scripts/run_tests.sh tests/gateway/test_session_api.py tests/gateway/test_stalker_sessions.py`
covers native handlers, two owners, restart/SQLite history, two simultaneous
chats, idempotency, stop, faults and native admission capability. The provider
is deterministic. For the full AIAgent path, build the reviewed live bundle
and run `web/stalker-pwa/session_check.py --chromium /path/to/chromium` in a
local test venv with Playwright and Hermes installed. This uses an isolated,
tool-less profile, authenticated loopback-only services and a synthetic
streaming provider. It is **not** a homelab, real-account, physical-device,
paid-provider or live-watch-delivery test.
