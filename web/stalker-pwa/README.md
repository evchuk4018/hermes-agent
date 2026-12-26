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
