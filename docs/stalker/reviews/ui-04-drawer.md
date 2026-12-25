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
