# UI 04 — reference-matched translucent menu

The owner rejected the earlier solid side drawer and supplied a replacement 2.13-second,
30fps mobile reference. This changes the design, not just the animation speed. The original
reference is private; all captures here are synthetic fixture content.

## Measured reference characteristics

- The current conversation stays stationary. A full-screen blurred glass wash
  covers the viewport, diffuse charcoal/blended accent on the left flowing to near
  black at the right. There is no hard panel edge, stage push, or narrow visible strip.
- The foreground enters from a short negative horizontal offset and fades in. Blur
  begins first (~0.433s), menu/footer becomes visible (~0.467s), text reaches its final
  position near ~0.567–0.600s; the color wash continues briefly. On closing (~1.633s),
  text leaves quickly, with blur clearing last by ~1.833s.
- At normalized 390×844: left inset ~29px, primary row centers ~99 and 155px, title
  x72px, 24px bold shortcut text with 56px rhythm. Headings about 17px and title rows
  about 17px, at ~48px intervals. Floating New capsule at x34, ~106×47px; right
  search/control capsule ~108×47px near x249, y763px.
- Only two authorized Stalker destinations: Chat and Agent. The example app's
  additional destinations, account specifics, personal titles, and status bar
  are not reproduced. Pink is the existing Stalker accent; the frog is the assistant.

## Implementation

The menu is now shared between Agent and Chat, but ordinary chat threads/drafts
remain separate from the permanent Agent thread. Underlying screen transform stays
zero. Gesture progress is updated imperatively, with an interruptible analytic
spring, backdrop blur/tint and foreground opacity/translation phases independently
derived from progress. Foreground travel is 56px, not the width of a side panel.

Flat Pinned/Chats titles, no idle card, preview or three-dot clutter. Long press or
context click/keyboard opens existing rename/pin/delete confirmation controls.
New and Search float above the scrolling list, with an unobtrusive frog dismiss
control. Ten synthetic histories are seeded only for fresh fixture state; existing
saved histories are untouched. No provider calls or new backend.
 
## Review evidence

The independent still reviewer normalized the reference to 390×844 and measured
the implementation's nav row centers ~96/152px (3px difference), nav text x72
(exact), adjusted Pinned y233 (2px difference after removing two extra destinations),
Chats y352 (1px difference), 48px title row rhythm, New x34 and y766 (4px difference),
and right capsule x252 (3px difference). Glass/shading and flat typography were
visually compared. Differences in blurred content, accent and mascot are intentional.

No protected private reference images are included in the repository. Actual
browser recording uses the synthetic fixture and captured frame timing rather than
a separate animated mockup.

Additional DeepSeek API cost: $0.00; issue #5 cumulative unchanged at $0.011621898.

### Final verification, after context and phase corrections

- [Real-time production/fixture capture](ui-04-reference-matched.gif); [final
  settled menu](ui-04-reference-matched-open.png); [context title
  after cancellation](ui-04-reference-context.png). The native room capture
  spans about 2.13 seconds at wall-clock frame timestamps. A compact copy is
  kept in the repo; this is captured browser content, not an HTML mockup.
- [390 functional](ui-04-reference-390-functional.json), [360/landscape
  functional](ui-04-reference-other-viewports.json), [final 390 phase
  measurement](ui-04-reference-final-phase.json). At 390×844 final 95% gesture
  progress was reached in 165/161ms open/close, and exact settle took
  249/244ms, in emulated Chromium; actual settled stage position never moved.
  At 36% gesture progress the shade was .554 opacity with 13.29px blur,
  and foreground opacity .169, −46.52px offset. Final full-screen shade
  reaches 24px blur. No sharp pane boundary. The still geometry remains
  unchanged after the phase correction.
- Independent QA verified 390×844, 360×780, 844×390: native swipe open/close,
  direct tracking, reversal and rapid tap, vertical cancellation, stationary
  stage, search and independent history, rename/pin/confirmed deletion and
  close/reopen, new chat, menu switching Agent/Chat, actual clipboard and
  horizontal table scroll. Zero page errors or external requests. A context
  row width collapse and native hold-release retargeting were caught and
  fixed before delivery.
- All 50 focused unit tests, web typecheck, and production build passed.
  An additional phase-only check verified final CSS endpoints and ordering;
  no functional source changes afterward. Physical phone frame rates and
  native OS bars are not verified.


### Owner palette correction
The supplied flat pink swatch (not the shaded 3D mascot) was sampled at four uniform pixels/regions: RGB 233,120,169 (**#E978A9**). All theme accents, user bubbles, links, copy feedback, caret/send and New use the corrected hue. Frog identity uses the separate green token **#ABCF11** from the earlier green reference, retaining the approved animation geometry. Actual browser computed colors matched exactly for bubble, send, New and the frog controls. [Updated color GIF](ui-04-reference-pink.gif) · [Agent screen](ui-04-reference-pink-agent.png) · [Menu](ui-04-reference-pink-menu.png). All 50 regression tests and typecheck passed. No additional DeepSeek usage.
