# Proposed implementation plan — UI slice 01: Chat composer

**Status: awaiting owner approval; not started.**  
Product spec: [Stalker README](README.md). Verified visual reference: [idle](references/composer-idle.png) / [focused](references/composer-focused.png). Work is limited to this slice, not the full app or runtime.

## Current footing (read-only inspection)

- `web/package.json` already uses React, TypeScript, Vite, Vitest and shared Hermes packages; reuse this web workspace's build/test conventions.
- `web/src/pages/ChatPage.tsx` is a dashboard embedding the xterm TUI over a PTY WebSocket. It is not a native mobile graphical composer, and retrofitting its hidden terminal textarea is likely to produce keyboard/focus problems. Leave the existing Hermes dashboard/TUI route intact.
- `web/src/lib/gatewayClient.ts` implements a browser JSON-RPC adapter for session creation, prompt submission and message events. Keep a provider-agnostic interface compatible with this architecture; don't replace upstream agent/session logic.
- Desktop `apps/desktop/src/app/chat/composer/` has a mature React composer, draft/submit/voice hooks and edge-case tests. Read it as a behavior reference; avoid importing Electron-only desktop dependencies into a mobile PWA. Reuse portable primitives only where appropriate.

## Approved scope, if owner agrees

1. Add an isolated Stalker composer component and minimal temporary phone-sized preview harness in the web workspace. Do **not** redesign its whole navigation, messages, Activity or settings in this issue. Use synthetic messages only; no API key or real account data. Put state behind typed callbacks for draft, focus, attachment action, model selection, voice action, submit and stop. Distinguish demo events from actual runtime work.
2. Match the supplied recording's idle soft charcoal capsule, plus/placeholder/microphone, focused expanding surface and two-row control layout. Use a provisional pink CSS accent token (not green), with later theme customization; native icons with accessible names, not extra controls. Reference shows focus expanding while the keyboard enters, send appears with text, send dismisses keyboard, generation shows stop affordance, completed state returns to idle.
3. Native multiline textarea, IME-safe behavior (including mobile autocorrect/composition), bounded auto-growth, readable contrast, responsive focus/blur, draft preservation, safe-area padding and keyboard-aware visual viewport handling. Avoid keyboard overlay, scroll jumps, clipping, duplicate submit, unexpected loss of draft or custom keyboard emulation. Desktop Enter sends only when appropriate; Shift+Enter inserts a line, mobile sends via explicit control. Reduced-motion fallback.
4. Provide only functional interactions in the preview harness: type/edit, invoke a native file chooser for fixture attachments with remove, select from clearly labeled fixture provider choices, enter/cancel voice-input UI state (actual speech backend deferred), submit a mock reply transition, stop, restore draft on error. Explicitly label demo/live state; never send to a real model or claim actual execution in this slice.
5. Add focused Vitest component tests for callbacks, empty/multiline/draft/send/stop/error, keyboard composition and accessible controls. Run `npm run --workspace web typecheck`, targeted tests, and `npm run --workspace web build`; note any upstream baseline failure. Keep changes on a slice branch and show diff; no unrelated refactors.
6. Review on phone-sized viewport (~390×844 and narrow Android), keyboard shown/hidden where supported; compare resting/focused output and transition timing to the reference. Obtain actual renders, not source-only judgments. Independently capture **idle/focused screenshots and a short GIF of focus→type→send→stop/settle** if practical. Iterate specific failures within approved scope and available API credit; if the reference or testing environment prevents meaningful verification, pause and report. Show owner evidence plus links and known gaps before next issue.

## Out of scope

Two-tab nav implementation, full message list, history drawer gestures, real Hermes/model endpoint, provider setup/auth, actual microphone transcription, push notifications, recurring tasks, full PWA packaging, agent Activity and deployments. These have their own later approved slices. No paid model usage or implementation until owner explicitly approves this plan and the corresponding GitHub issue exists.
