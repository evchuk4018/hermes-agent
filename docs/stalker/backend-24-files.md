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
### Operator-side rehearsal candidate (not an enabled executor)

`docs/stalker/worker/Dockerfile` is a minimal read-only-runtime candidate,
with a mandatory externally reviewed Python base digest already loaded by the
operator. No package installation, host-file copy, arbitrary entrypoint or
daemon socket is included. Build in the small Dockerfile directory using
the reviewed digest and no build-time network; inspect the resulting image ID.
The operator, not the Stalker process, may use the local Docker daemon:

```sh
# Example only: BASE must be a reviewed, locally available repo@sha256 reference.
docker build --network=none --pull=false \
    --build-arg "PYTHON_BASE=$BASE" --file docs/stalker/worker/Dockerfile \
    --tag stalker-python-review docs/stalker/worker
docker image inspect --format '{{.Id}}' stalker-python-review
python docs/stalker/worker/plan.py "$REVIEWED_LOCAL_IMAGE_ID" --fixture normal
```

The planner emits JSON argv, a fixed benign fixture and exact random-name
cancellation argv. It **does not run Docker**. It accepts only local immutable
image IDs and fixed fixtures, not user/model code. The local tests prove
candidate command boundaries, no host/network/mount/privileged options, no
tag/pull and the current 503 disabled endpoint. Do not shell-evaluate the
generated JSON. Before admitting a real job, the operator must install a
separate least-privilege trusted supervisor and prove every configured limit
on the actual Linux runtime. Under no circumstances should the web service,
model tool, worker container or Hermes agent receive a Docker socket, Docker
group membership, remote daemon URL, arbitrary host command channel or host
mount.

The candidate Docker invocation explicitly uses the **local** daemon, a
unique container name, immutable image and `--pull=never`; disables all
external network/IPC, drops capabilities, runs non-root with no-new-privileges,
read-only root, bounded 16 MiB isolated tmpfs, 128 MiB memory and swap ceiling,
0.5 CPU, 16 processes, bounded file sizes/descriptors/core, no logs to a
persistent daemon log, and gives only stdin/stdio. An actual supervisor must
verify Docker cgroup, seccomp, user-namespace/daemon and kernel enforcement
rather than assume command flags prove it. If rootless runtime cannot enforce
limits, refuse rather than widen privileges. The planner is not a supervisor.

Before production enablement, run only operator-approved fixtures through that
separate supervisor. Inspect the actual container HostConfig independently,
verify immutable image ID, read-only filesystem, no writable host/data mount,
network namespace with only loopback, no device/daemon access, and real cgroup
limits. The `normal`, `network`, `readonly` fixtures require expected result;
the `timeout` fixture must be killed within a bounded deadline and leave no
descendants or leftover container. Add bounded memory/output and process-limit
fixture tests, test host-file/network isolation using a synthetic sentinel
not real private files, and ensure cancel invokes the exact created container
ID/name even if the attached client hangs. A client timeout alone is **not**
container cancellation. Do not keep credentials/environment in worker inputs;
cap approved input and collect only bounded output bytes through the supervisor,
store artifacts via verified owner/session/run registry, enforce a cold-job
concurrency quota and no speculative re-execution after unknown outcome.
Only an independently verified scoped operator adapter can replace the
disabled route. PDFs require separately reviewed bounded parser/render support.
Neither Docker/bubblewrap nor these fixtures were executed in this development
environment.


Capability response distinguishes deterministic safe summary exports
(`pdfSummary: true`) from general PDF input/coding-worker support
(`pdf: false`, `python: false`). Scoped, separately consented small text
attachment recall is documented in Backend #23; it cannot parse PDF,
execute code or create an ambient file-read grant.

### Bounded broker contract (development fixtures; still fail-closed)

`gateway/stalker_worker_contract.py` is now the single shared set of
immutable-image/resource parameters for the offline operator plan and future
runner. `gateway/stalker_worker_broker.OperatorBroker` is a narrow,
operator-side lifecycle contract, not a tool route: it has **no Docker API
adapter, shell, subprocess, external connection, or host execution**. The
existing Stalker Python endpoint remains 503 and no deployed capability is
advertised. Its ready property is false. A future independently verified
adapter and a real scope-specific Python approval handler must be supplied by
the approved operator. The existing tool authority does not grant Python
merely because this code is present.

A call binds immutable UTF-8 source bytes (64 KiB maximum), full owner/session/
run/mode scope, and exact request ID and SHA-256 to a durable one-shot
authorization supplied by the trusted approval service. No browser/model can
supply image, daemon, host paths, mounts, environment or command-line options.
The broker chooses a unique random container name/ticket; allow only a
reviewed local image ID and vetted nonsecret interpreter defaults. It
requires actual Docker inspect readback of the created full container ID,
name/ticket/image, non-root interpreter/entrypoint, no network/host mounts,
read-only root, no capabilities or host namespaces, no-new-privileges,
bounded CPU/memory/swap/process/ulimits/tmpfs/logs and no restart policy.
Then start the **held** reviewed interpreter, which does not receive source
until independent actual host kernel/cgroup/namespace readbacks confirm
the exact running container, unprivileged user namespace and process,
seccomp/no-new-privileges, memory/swap/CPU/process quotas, read-only isolated
mounts and loopback-only network. If the real Docker runtime reports even a
benign dialect or mount form outside the verified schema, remain disabled
until an independent operator adapter verifies it; do not widen isolation.

The candidate adapter must keep stdin held until checks pass, then release
the exact approved source and close stdin. The runner allows one job at a
time, 10 seconds including admission/provisioning/readback/work, 64 KiB
total output, and a separate 5-second cleanup receipt deadline. It never
returns partial output or guesses success from a missing exit receipt.
Cancellation requires exact active scope/request and must kill/remove the
whole exact container plus descendants, verifying image/name/ticket if a
create receipt was lost. If removal cannot be proven, the broker quarantines
itself and refuses future work; the operator must reconcile and verify absence
independently. The actual adapter must obey bounded async IO and deadline
cancellation (including bounded chunk reads), and its cancellation method
must independently prove whole-container absence, not just client exit.
No fallback to an ordinary local Python process, shell or unjailed worker.

The test engine records inert fixture bytes, never evaluates source, never
launches a container and has no host access. Canonical tests verify order
(authorize, create, inspect, start held, kernel readback, release stdin,
read output/exit and exact cleanup), deny widened config, missing/wrong
actual kernel evidence, mismatched approval/replay, invalid input and
environment, output overflow, unknown exit and unverified cleanup, exact
scoped cancellation, timeout and uncertain create receipt cleanup by the
operator-generated ticket. The current disabled bridge and shared immutable
planner tests run alongside. This is an **interface and fixture proof only**:
real rootless/cgroup/seccomp/mount/network enforcement, authenticated
operator broker transport, exact runtime approval plumbing, real job
cancellation and bounded artifact transfer on the intended Linux host remain
required. No source was actually executed, no Docker daemon contacted and no
homelab change was made.
