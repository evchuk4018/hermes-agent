# Stalker static demo

Use Node 24 and the repository lockfile. From the repository root run

```sh
npm ci --workspace web --ignore-scripts
npm run build:stalker --workspace web
python -m http.server 4173 --bind 127.0.0.1 --directory web/stalker-pwa/dist
```

Open http://127.0.0.1:4173/ for Agent or append `#chat`. Serve the contents of
`dist/` unchanged on a dedicated owner-only HTTPS origin or localhost.
Use a trailing slash for a subdirectory. Do not mount over the Hermes
dashboard or reuse an existing worker's scope. Keep the origin isolated
because localStorage is shared across paths. The build does not load the
dashboard Vite config or copy its public directory. No daemon is needed.

## Installation and updates

- Android Chrome users can choose Install app or Add to Home screen if
  offered. In iPhone Safari use Share → Add to Home Screen, then open the
  icon. Availability depends on browser, host, policy and device.
- Check Settings → Stalker for actual display mode and shell status.
  Verify the frog icon, cold launch, keyboard and safe areas on hardware
  separately. Chromium emulation checks layout and manifest support only.
- Offline support needs a successful online first load, service workers,
  available storage and access to the exact static bytes without cookies.
  Hosts that rewrite HTML or require cookies may allow only online use.
  The indicator reflects browser connectivity, not server availability.
- After deploying a new build, open online to let the browser check for
  updates. Close all windows in scope and relaunch to use the waiting
  build. There is no forced reload or background retry of user actions.
  Only the immutable build snapshot is precached. Offline navigation is
  limited to the scope root and index.html without queries.
- Demo replies and Activity are local fixtures. Drafts, history and
  preferences use the existing browser storage and can be lost on eviction
  or storage denial. Use synthetic data. There is no push registration,
  sync service or live agent. Browser dictation may use platform services
  if explicitly started. Haptics depend on browser and device support.

## Checks

From web run `../node_modules/.bin/tsc -b`, `npm test -- src/stalker` and
`npm run build:stalker`. With Python Playwright and its Chromium installed,
run `python stalker-pwa/check.py`. Optionally set CHROMIUM to a compatible
executable and STALKER_CAPTURES to an existing output directory.
The test serves a temporary copy on loopback and changes only its worker
version to exercise a waiting update. It emulates viewport insets and
connectivity, without performing a device install or requesting permissions.

## Authenticated text bridge (separate live build)

The development edge serves the existing composer at `/`. It is single-owner,
not a public Hermes proxy. Use a fresh origin with no previously installed
demo service worker. Static/demo builds retain their own worker and fixtures;
the edge refuses to serve them. Live mode never caches responses, loads fixture
transcripts, or falls back to a simulated reply. The only shared browser
storage is appearance/haptics. The workspace persists owned Agent/Chat threads and run receipts in the bridge's
private state directory. Ordinary runs have no model tools. An isolated fixture can
opt in to an exact read-only native todo proposal, with one-time approval or
rejection enforced at the Hermes executor. No general tool dispatch is exposed.

**Reproduce without credentials, accounts or model charges:** in a repository
Python venv with the standard Hermes dependencies, aiohttp and Playwright,
and the repository's Node 24 environment:

```sh
npm ci --workspace web --ignore-scripts
npm run build:stalker --workspace web -- --live
python web/stalker-pwa/bridge_check.py --workspace --chromium /path/to/chromium --capture /tmp/stalker-live.png
# Agent, two Chats, partial stream, disconnect/reconnect, stop, restart and stored draft:
python web/stalker-pwa/session_check.py --chromium /path/to/chromium
# Separate temporary profiles. The actual local model loop must pause for this card:
python web/stalker-pwa/bridge_check.py --workspace --chromium /path/to/chromium --decision once
python web/stalker-pwa/bridge_check.py --workspace --chromium /path/to/chromium --decision deny
# Without Chromium: same Hermes and deterministic local model, but no UI check.
python web/stalker-pwa/bridge_check.py --workspace --http-only
scripts/run_tests.sh tests/gateway/test_stalker_bridge.py
npm test --workspace web -- src/stalker
```

The check creates an isolated temporary Hermes home; strips inherited account
credentials; disables model tools, auxiliary title generation, and runtime
installs; starts the real Hermes HTTP adapter, native session store, AIAgent,
and an OpenAI-compatible *local deterministic test provider*. By default it asserts one
model call and matches a unique per-run receipt in the reply. The two approval
variants wait for a browser decision and require a second model call to receive
the actual scoped todo result or the explicit policy denial, respectively. It is not a test
of a commercial/model account or a physical phone.

**Manual development:** Use a dedicated loopback Hermes `api_server` with a
strong `API_SERVER_KEY`, `platform_toolsets.api_server: []`, no MCP, external
account bindings or fallback providers, and
`auxiliary.title_generation.enabled: false`. Configure the runtime's actual
model/provider locally. Supply the same gateway key and a *distinct*, random
`STALKER_OWNER_PASSWORD` and a separately generated 32–256 character admission secret via your secret manager.
Use `STALKER_BRIDGE_TOKEN` at the edge and `STALKER_PRIVATE_BRIDGE_TOKEN` on
the dedicated gateway, with matching `platforms.api_server.extra.stalker_private_profile: default`;
never use frontend env variables, command-line arguments, or checked-in secrets.

```sh
python -m gateway.stalker_bridge --origin http://127.0.0.1:4174 \
  --upstream http://127.0.0.1:8642 --profile-dir /private/stalker-profile \
  --state-dir /private/stalker-state
```

Open `http://127.0.0.1:4174/`; sign in through the browser authentication
prompt as `owner`. Never expose either loopback listener directly. A future
production reverse proxy must preserve the configured Host/Origin, terminate
HTTPS, and protect server secrets; there are **no deployment changes here**.
Before allowing production tools, integrate trusted pre-dispatch authorization
and approval gates. The tool catalog check is not a substitute for a sandbox
or an authoritative deny on tool execution.

The bridge authenticates before contacting Hermes. It checks `/health`,
`/v1/capabilities`, `/v1/models`, and authenticated `/v1/toolsets` before each
workspace run. The server resolves an operator-allowlisted model alias against
the selected private profile and Hermes inventory; it submits through native
session chat streaming with a confirmed provider/model lock. No generic run
submission or raw provider URL/credentials are exposed to the browser.

The operator must provision matching model routes, allowlisted aliases, and
Agent/Chat defaults in the selected profile. Do not point the bridge at unrelated
real-user credentials or allow an unconfigured fallback route. Server startup
requires an owner-private state directory (0700 on Unix) and SQLite files (0600).
Do not share a state directory between different gateway installations or owners.
Session history, model defaults, attachments, and approvals all use the same
authenticated owner. The old two-endpoint development probe is intentionally
**not** reachable in a workspace. Tests may select it on loopback only.

A remote edge can use a matching operator-provisioned route configuration mirror;
it does not implicitly read local Hermes transcripts or start cron work. Only
pass `--shared-profile-services` if the bridge and gateway really share that
specific profile, its actual session database, and an active native Hermes
scheduler. The flag enables a read-only session database binding for opt-in recall
and the existing scheduler's owner-scoped Activity service. Without it, recall
and Activity report unavailable; no second ticker or pretend notifications.

No production provider, phone installation, public reverse proxy, or homelab was
used by the diagnostic check. Durable run reconciliation and actual per-feature
acceptance must also be tested before any deployment.
