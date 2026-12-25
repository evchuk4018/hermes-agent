# UI 04 — Chat drawer and history review

Issue #5. Owner approved the scoped implementation on Dec 25, 2026.
The independent Stalker fixture retains the previously approved composer, feed, frog
motion and two tabs; Hermes' original routes remain untouched.

## Running fixture evidence

- [Drawer gesture and history GIF](ui-04-drawer.gif)
- [Opened drawer](ui-04-drawer-open.png)
- [Thread actions](ui-04-drawer-actions.png)

Captured from the actual local mobile browser using only synthetic demo conversations.
The review GIF is a compact rendering of the recorded interaction, not a separate mockup.
Reference: the supplied ordinary Chat recording shows a left-side dark compact drawer,
horizontal content movement, pinned/recent sections, search and a circular new-chat
control. Agent Activity is deliberately not included here; see #6.

## Verification

- 50 focused Vitest tests passed (composer, feed, rich text and history).
- Web TypeScript check and production Vite build passed.
- Chromium mobile emulation at 390×844, 360×780, and landscape 844×390:
  tap open/close, real touch swipe from the left, swipe left to close, vertical
  movement does not open, and 12-point drag progress tracks finger travel.
- At all three sizes: search by actual message text, no-results and clear,
  creating and switching distinct chats, rename, pin, cancel and confirm deletion,
  independent draft restoration, running a local mock response while switching
  threads, local reload restoration, and separate Agent thread.
- Separate production-build browser verification restored a scroll position of
  65 pixels across switching and reload. Reload during generation restored the
  partial response as stopped, with an idle composer (no restart).
- No page errors or external browser requests during the three-viewport test.
  Physical iOS/Android devices and real model/backend operations are unverified.

## Estimated DeepSeek usage

A timed out during read-only exploration: $0.007805196.
B guided continuation, history module: $0.002160894.
C guided continuation, tests: $0.001655808.
Supervisor integration, motion correction and QA: $0.
**Cumulative issue #5 $0.011621898.** See the main cost ledger for project totals.
Do not merge until the owner approves.

## Owner revision — native agent swarm

Revised at Evan's explicit request: quicker, smoother drawer and entirely
bubble-free copy controls. Four native subagents handled implementation,
copy design, independent visual criticism, and independent real browser QA;
supervisor integrated and repeated the render and regression tests. No
additional OpenCode or DeepSeek API calls.

- Direct pointer updates paint only the drawer progress CSS property, rather
  than re-rendering the full chat on every pointer frame. Analytic critically
  damped spring is interruptible at the current painted position and carries
  release velocity; subtle search/list parallax follows the same progress.
  Rapid reversal, horizontal-vs-vertical lock, and pointer capture handoff
  are tested; the first implementation's actual touch-open failure was
  caught and fixed rather than accepted.
- Message and code copy surfaces are transparent, borderless and shadowless.
  The message affordance retains a 44px invisible touch target, glyph-only
  elastic press/rebound, and a pink animated check; clipboard content is
  unchanged. Keyboard focus remains available without a bright ring on
  touch-open.
- [New real-time capture](ui-04-drawer-revision.gif);
  [resting copy controls](ui-04-copy-idle.png);
  [copied state](ui-04-copy-success.png).
- [Independent baseline data](ui-04-browser-baseline.json) and
  [revised data](ui-04-browser-revision.json), captured via actual Chromium
  painted transforms. [Reproducible optional QA harness](ui-04-browser-qa.cjs)
  requires Playwright and a running fixture, not a new app dependency.

| Emulated viewport | Previous open/close | Revised open/close |
| --- | ---: | ---: |
| 390×844 | 323/306 ms | 284/280 ms |
| 360×780 | 292/297 ms | 256/279 ms |
| 844×390 | 338/298 ms | 274/270 ms |

Maximum finger tracking error under 0.29 CSS px across 12 sampled touch
movements. All three sizes passed actual reversal, rapid open/close,
vertical cancellation, horizontal table scrolling, draft/history and
message/code clipboard verification; no page errors or external requests.
Native swipe/touch does not show the close-button focus ring; keyboard Enter
and Escape work. All 50 focused tests, typecheck and production build
passed again. Physical-device timing is not verified, and emulated timing
depends on machine workload.

Supervisor captured the final running app at real elapsed frame timestamps;
the native GIF is resampled for playback, not a mocked animation. Independent
visual reviewer confirmed the motion and copy improvements and the
supervisor removed the remaining unwanted touch-open ring.

**Additional DeepSeek cost $0.000000000; cumulative issue cost $0.011621898.**
Await further owner review; do not merge automatically.
