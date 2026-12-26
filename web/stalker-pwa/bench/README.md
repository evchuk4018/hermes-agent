# Production interaction review

This benchmark serves a copy of the static build on loopback. It exercises
the normal root entry, service worker, saved drafts, settings and history.
It never connects to a model or requests the microphone. All input and
attachments are synthetic. Keep output **outside the checkout**.

## Reproducing the comparison

Use Node 24 with the lockfile, Python 3.12, Playwright for Python, Chromium
and Pillow (for GIFs). Set CHROMIUM to the browser executable if needed.
Use one browser binary and a fresh output directory for each run.
From the repository root, after building both worktrees:

```sh
# Run the same driver from this revision against either static build.
P=web/stalker-pwa/bench
DIST=web/stalker-pwa/dist
OUT="$(mktemp -d)"
python "$P/bench.py" "$DIST" "$OUT/standard" 5
python "$P/bench.py" "$DIST" "$OUT/long" long
python "$P/bench.py" "$DIST" "$OUT/profile" trace
python "$P/summarize.py" "$OUT/standard" "$OUT/long" "$OUT/profile"
python "$P/bench.py" "$DIST" "$OUT/film" film
python "$P/render.py" "$OUT/film" "$OUT/review.gif"
python "$P/drag.py" "$DIST"
# Additional candidate-only checks for the new controls
python "$P/verify_motion.py" "$DIST" "$OUT/details"
```

The baseline is 6782e5041fc610eabd4ee4d0944c5e68133c4a76. Build each
revision with `npm ci --workspace web --ignore-scripts` and
`npm run build:stalker --workspace web`. Run the separate worker gate
in the parent README too. Use a new output folder for a new build. Completed
trial files are skipped when resuming an interrupted batch.

## Reading the data

- Five fresh browser contexts per phone per CPU profile, 20 standard
  workflows per build. Both sizes use mobile viewport emulation, touch
  and DPR 2. Each trial measures a cold context, a controlled warm reload
  and an offline reload after interactions. A fresh context still shares
  a browser process and host caches. The stress run repeats each profile
  once with 24 saved conversations and 356 messages, including 80 in the
  selected Chat. It checks the persisted seed after the old document has
  flushed its pagehide state.
- Each trial taps a question, opens Activity and a task, returns, opens
  and cancels browser voice UI, focuses the composer, simulates a 280 px
  visual viewport inset, types and sends, copies the streamed reply,
  morphs tabs, types in Chat and stops generation, drags the drawer, filters
  history, changes accent, dismisses and returns to Agent. A missed first
  search tap is recorded as retrySearch and replayed once so that the
  rest of the run remains measurable. Check retry count and dragFallback
  in the raw data alongside successful input durations.
- Launch measures navigation start to a task just after the first rAF
  with the mounted text field. Inputs measure the DOM event timestamp to
  a task queued in the next rAF. This includes main-thread queueing and
  frame scheduling. It approximates visible response and cannot measure
  photons, device input hardware, native keyboards or haptics. Event
  Timing records, frame intervals, transitions, active scroll positions,
  layout shifts and long tasks are in each JSON file. The summary reports
  medians and nearest-rank p95. Small-sample p95 may be the observed max.
  The pooled rows combine both viewports for each CPU profile.
- The built-in synthetic reply deliberately starts releasing words at
  92 ms and completes no earlier than 950 ms. The rich and source demos
  use 2.4 seconds. domsend and domcomplete include these fixture waits.
  The drawer settles under its existing spring. The bottom morph retains
  its 520 ms trajectory and the Activity sheet uses 425 ms. Measure
  responsiveness separately from the duration of those animations.
- slow% is the proportion of sampled interaction frame intervals above
  25 ms per run. shiftNoInput sums layout-shift scores without recent
  input during interaction, not windowed CLS. scrollReversePx counts
  backward movement during an anchored send. TaskDuration and its script,
  style and layout counters are CDP deltas in milliseconds. Heap is a
  snapshot before interaction, subject to garbage-collection timing.
  The gzipped trace opens in Chromium DevTools. Nested event durations
  overlap and cannot be added to infer wall time. Sizes use decoded
  bytes and local gzip estimates, not network traffic on a deployed host.
- The screen recording is separate from the timing trials. It includes
  an attachment above a message, a landscape check and captured stills.
  GIFs sample actual screencast timestamps at 20 fps. Use PNGs to inspect
  sharpness. The additional DPR 3 checks independently sample computed
  pupil transforms, word positions, blink and geometry, reduced motion,
  attachment-only messages and first-use math after going offline.
