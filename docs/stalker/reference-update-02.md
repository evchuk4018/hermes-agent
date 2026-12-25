# Stalker UI reference update 02 — normal controls, motion and final polish

Owner feedback after first composer render, Dec 24, 2026. This supersedes the prior usage-limited model chip and provisional pink styling. Four additional supplied clips were viewed; the examples come from different apps and each illustrates a specific interaction, not a requirement to combine their entire interfaces.

## Current approved composer correction (#2)

- The dashed outline on the prior model selector came from a usage-limit state, **not** the intended normal UI. Use a solid neutral charcoal compact rounded provider/model chip with normal text; do not reproduce a paywall/status decoration, extra lock or sparkle icon. Retain native/model selection semantics and full provider/model information in accessible label/title. [Normal chip reference](references/composer-normal-chip.png).
- Accent needs to be vivid neon pink rather than subdued pastel. Provisional token `#ff1493` (option to tune later), applied to caret/send/stop accent; ensure icon contrast. No green/blue default.
- Send/stop button is visually **inset** within the outer container. Keep a ~44px interaction target but a smaller 32–34px colored circular surface within it, center it and preserve ~12–15px visible horizontal clearance from the outside edge. The circle must not run flush into the enclosing capsule. [Inset send reference](references/send-button-inset.png).
- Feel is part of correctness. Smooth, quick focus expansion and collapse, responsive tap feedback, no layout snap/jumping button or keyboard overlap, soft ease-out, coherent icon transitions, honor reduced motion. Prefer 160–220ms visual transitions for bar morphs, avoid artificial input delays, test the actual touch sequence rather than assuming unit tests prove motion. Keep the existing send/stop regression protections; compact generating state and nav reservation remain correct. This iteration is limited to the approved composer slice; no new tabs/runtime/live recording backend.

## Additional reference observations for later slices

| Clip | Verified interactions and intended use |
| --- | --- |
| Dec 21 21:08:11, ~8s | Voice dictation changes composer to narrow recording bar, cancel X on left, animated dot/waveform strip, stop and inset submit controls on right. On stop/transcription, text appears in editable draft. Add to actual dictation UX slice, no automatic send. [Waveform crop](references/voice-waveform.png). |
| Dec 21 21:15:02, ~15s | General chat typing reveals inset send control. After sending and keyboard dismiss, user bubble and a compact progress/status summary appear; search reports pages found, source chips open a list; then answer streams. Represent externally visible progress and concise provider-sanctioned summaries, not hidden chain-of-thought. Search provider is independent/configurable. Source list and stop/scroll behavior belong to message rendering and future tool integration. |
| Dec 21 21:06:49, ~10s | Normal composer has filled model pill; menu transitions horizontally over the main chat, chat history divided into pinned/project and recent areas; search opens inline at the top and supports scrolling/selecting; preserve main UI/draft while drawer moves. These are visual/interaction references for history slice, not reasons to add extra primary tabs. |
| Dec 24 11:39:47, ~26s | Compact bottom nav and menu tile transitions, projects list with search, project opens into Chats and Sources segmented tabs, loading skeletons, scrollable history with summary previews, sources list with file type icons and names; add source controls, file open/dismiss. Consider project/source access as nested Chat history functionality, subject to separately approved scope; do not create extra primary tabs or publish private source names. |

Crops deliberately exclude usernames, personal conversation content and private project/file names. Full recordings are private; do not publish them. A dedicated Agent Activity reference is still required for exact Agent-specific behavior if it was not captured in these recordings.

## Supervisor review and final motion/performance gate

For every approved DeepSeek issue, encouragement is explicit: acknowledge what was done well, express confidence, then demand ambitious measurable improvements instead of accepting its first assertion that it is done. A good target may be 100× or 1,000× as a challenge to search for algorithmic wins, not a promise or fabricated KPI. Use reproducible baseline→change→retest cycles (at least a few bounded rounds where useful/feasible), increase ambition after the first gain, preserve correctness and UX, stop at diminishing returns, scope/credit limits or an actual blocker. Report actual measured improvements even if they are much smaller than the goal.

For UI motion: record phone-sized interaction sequences and compare against source; verify input latency, layout shifts, frame pacing and transition continuity with the browser's available measurements. Do not hardcode pretend timings, weaken tests or remove required functionality to win a benchmark. Test real iOS/Android hardware when available. Make a dedicated high-priority final polish issue after all UI slices are assembled; optimize only after its separate plan is explicitly approved. No background coding or paid agent calls without issue-specific approval.


**Per-pass reporting:** after each DeepSeek/OpenCode session (including failed or timed-out passes), report its API cost estimate and what changed or blocked. Use actual per-session accounting, label estimates; don't report the remaining account balance unless asked. Continue only within the same approved issue and stop if funds run out.


Dec 25 later owner correction: the provisional neon token above is superseded by the exact flat screenshot swatch **#E978A9**. Use it throughout pink UI accents, with tonal hover/press variations; frog remains green independently.
