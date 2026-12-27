# Backend 24: scoped text files, artifacts and source projection

Development component, not deployed. To integrate, register
`file_routes(TextFiles(history))` on #18's authenticated, origin-checked app,
before its static catch-all. The caller must never accept an owner supplied
by the request body, and an agent tool additionally needs the session/run
authorization from #22. Neither service opens a path supplied by a user.

- POST `/api/stalker/sessions/{sid}/files` with raw UTF-8 `text/plain` and
  `X-Stalker-Filename` (one plain ASCII .txt filename). Unsupported or encoded
  content is rejected. Byte limit enforced while reading. GET or DELETE
  `/api/stalker/sessions/{sid}/files/{id}` on the same owned, ready session;
  owner auth and session match are required even with a valid file ID.
  Responses download as attachments, not rendered HTML. No HTML/SVG/PDF preview.
- POST `/api/stalker/sessions/{sid}/files/{id}/summary` computes real line,
  word, character and byte counts locally and returns a downloadable .txt artifact.
  The operation is fixed, deterministic, and does not interpret the content.
- `TextFiles.save(..., kind="artifact")` stores actual output bytes and returns
  an opaque ID, size, type and expiry. Max 256 KiB per file, 2 MiB and 32 files
  per owner, including artifacts. Same-registry FK cleanup on thread deletion.
  Files are unreadable after seven days. Call `expire()` from maintenance for
  physical row cleanup even when idle; uploads also sweep expired rows. SQLite
  row deletion isn't a promise of forensic erasure or backup deletion.
- `citations()` projects the existing Hermes WebSearchProvider success/result
  shape into at most five title/HTTPS-link pairs labeled untrusted. No result
  descriptions, commands, credential-bearing query strings, provider error
  details or fetched contents are forwarded. It does not make a network request
  and isn't an SSRF guard for a future fetcher.

**Not supported yet:** PDF parsing/generation, cross-session file grants,
provisioned isolated Python with CPU, time, memory, disk and network policy,
cancellation, provider-backed search, explicit-query approval and UI streaming
cards. Never substitute host Python, host shell, an unconfined Docker mount or
an implicit search provider. Local tests verify real bytes with aiohttp and a
real temporary registry. Search output is an explicitly synthetic provider
fixture; no external requests, code execution worker, keys or paid calls.

## Combined owner-route integration

`register_context(app, history)` mounts the file routes and per-session
capability endpoint. GET the session's `/files` route to restore current valid
file references after reload. The frontend transport converts validated
metadata to the existing card shape and generates download paths only from
strictly validated session/file IDs. File persistence and the deterministic
summary action are intentionally separate from message-send/model attachment
handling. No uploaded text is added to a model prompt.

`PublicSearch` wraps an explicitly chosen existing Hermes
`WebSearchProvider` and verifies ownership and an exact approved public-query
string before dispatch. It rejects known-secret patterns, accepts no ambient
history, and returns only sanitized citations. The fixture subclass is tested
without any network. No live route or provider configuration is enabled.

The upstream `execute_code` dispatch can fall back to a local child process
depending on terminal environment, and Docker cgroup enforcement is
conditional on host support; neither is a sufficient guarantee of the
required complete resource/network/file isolation contract. Stalker exposes
no Python or PDF route, and its explicit capability response remains false
for both until a provisioned worker verifies isolation independently of
process-global terminal config and enforces cancellation and result scoping.

## Deployment prerequisite: isolated Python (still disabled)

The local Dot development environment does not expose Docker or Podman. The
installed bubblewrap 0.12.0 could not run even an isolated no-op with full
namespace isolation and only read-only runtime mounts; the sandbox rejected
its NETLINK_ROUTE loopback setup. No privileges were escalated or network
isolation weakened. An ordinary Hermes local Python child, a process
timeout, or a worktree is not a substitute for a jailed worker.

The current `IsolatedPythonUnavailable` adapter never parses, launches,
executes or forwards submitted code. The combined bridge returns 503
`isolated_worker_unavailable` for authenticated, owned-session Python
requests, 404 for foreign/missing sessions, 401 for unauthenticated clients;
`python` and `pdf` capabilities remain false. Deployment prerequisite
tests run through this actual route and prove a client-supplied alleged
approval/config/isolation flag does not confer runtime availability.

A future deployment must independently verify an operator-approved,
immutable allowlisted worker image and actual non-privileged sandbox
configuration, not trust request or config flags as proof. Per-job owner,
session and run binding plus one-shot exact-action approval; no host
mounts/socket/credentials; network disabled by default; read-only runtime,
isolated bounded job input and output; enforced CPU, memory, disk, process,
wall-time and output limits; cancel kills the entire job; verified safe
artifact delivery and cleanup. No unjailed fallback, daemon access from the
model, arbitrary filesystem paths, or unchecked provider process.

Only then conduct a real benign Python/PDF integration test (known input,
actual output separately downloaded, negative cross-session access,
timeout, cancellation, no host/network visibility). The present tests
prove disabled behavior only; nothing was executed inside a container.

### Fixed PDF summary artifact

The existing explicit text-summary action now requests a PDF report. The
authenticated summary endpoint accepts `?format=pdf`; the default text
artifact remains compatible with older callers. Generated PDF uses a bounded
one-page structure containing only computed counts and the opaque source ID.
Uploaded bytes are never interpreted as PDF, and no user text is interpolated
into PDF commands. It uses the same owner/session quota, retention and
download authorization; responses are attachments with no-store headers.
Arbitrary PDF input, arbitrary code, and isolated Python remain unavailable.
