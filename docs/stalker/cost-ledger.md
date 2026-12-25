# Stalker coding cost ledger

Record each completed, failed or timed-out DeepSeek/OpenCode pass. Costs are in USD, from OpenCode session metering when available; they are estimates, not provider invoices. Running issue totals are inclusive of retries. Remaining balance is intentionally not reported. Track any other provider/hosting charges separately only when explicitly incurred. Use the project total at the end; don't double-count issue revisions or unrelated test/experimental calls.

| Issue | Pass | Result | Estimated USD |
| --- | --- | --- | ---: |
| #2 | Initial implementation and two review corrections, Dec 24 | 18 tests, mobile touch verified, PR #9 | ~0.12* |
| #2 | Revision 1 | Partial TSX/CSS; timed out | 0.025373532 |
| #2 | Revision 2 | Completed motion/chip/neon/inset structure | 0.009969672 |
| #2 | Revision 3 | Corrected clipped stop and synchronized nav spacer | 0.004469604 |
| #2 | Revision 4 | Removed normal pill outline; preserved visible keyboard focus | 0.001399764 |
| #2 | Revision 5 | Native mobile font stack; Roboto rendered | 0.000944898 |
| | **Itemized revision subtotal** | | **0.042157470** |
| | **Issue #2 provisional cumulative** | | **~0.16*** |

*Original pass subtotal predates explicit per-session reporting and is approximated from rounded account-balance movement during the earlier work. Workspace session records are no longer available; the difference may include an earlier test or other activity. Do not present it as exact issue-specific metering. The five revision estimates are exact to the precision reported by OpenCode's session ledger. Issue #2 was owner-approved, merged in PR #9 and closed at about $0.16. Issue #3 has been authorized; subsequent passes will be recorded separately. Final project cost will be calculated from this ledger plus any subsequent approved provider/hosting costs; do not count this table's subtotal rows again.

## Issue #3 — two-tab navigation

| Issue | Pass | Result | Estimated USD |
| --- | --- | --- | ---: |
| #3 | Initial implementation | Independent fixture tabs, animated bottom nav, 24 tests | 0.031428636 |
| #3 | Review polish | Minimal scroll markers, stable thread IDs, roving keyboard navigation | 0.002484228 |
| #3 | Owner icon correction | Original six-lobed floral Agent icon | 0.008075826 |
| #3 | Visual correction | Rounded petal geometry after gear-like first render | 0.002194950 |
| #3 | Flower-to-frog animation | Matched cubic geometry and reversible rAF morph | 0.003961080 |
| #3 | Morph accessibility polish | Synchronous reduced-motion endpoint | 0.001316040 |
| #3 | Handcrafted liquid animation | Supervising assistant implemented at owner request, no DeepSeek calls | 0.000000000 |
| | **Issue #3 cumulative** | Owner approved and merged PR #11 | **0.049460760** |

**Project running estimate: ~$0.21** (issue #2 approximately $0.162, #3 $0.049461; exact itemized subtotal across both issues $0.091618230, plus approximate original issue #2 costs ~$0.12). No other coding or hosting costs included.

## Issue #4 — chat feed and streaming

| Issue | Pass | Result | Estimated USD |
| --- | --- | --- | ---: |
| #4 | A | In-memory thread/message feed and streaming | 0.023407008 |
| #4 | B | Rich Markdown/math, attachments, source progress; timed out after edits | 0.043896072 |
| #4 | C1 guided continuation | Supervisor-reviewed source pill and copy/loading polish | 0.012668106 |
| #4 | C2 guided continuation | Incremental rendering pacing and scroll anchoring | 0.021862944 |
| #4 | Supervisor correction | Bounded actual-browser scroll jump, source rows and code header polish | 0.000000000 |
| #4 | Supervisor motion revision | Fluid word reveal, scroll glide, soft copy feedback | 0.000000000 |
| #4 | Supervisor liquid revision | Buffered text pour and tactile ripple copy | 0.000000000 |
| | **Issue #4 final cumulative** | Owner approved and merged PR #12 | **0.101834130** |

**Project running estimate: ~$0.31** (issue #2 estimated $0.162; #3 $0.049460760; #4 $0.101834130). Exact metered subtotal $0.193452360 plus approximate initial $0.12. No remaining balance reported.


## Issue #5 — drawer and local chat history

| Issue | Pass | Result | Estimated USD |
| --- | --- | --- | ---: |
| #5 | A | Timed out after reading source; no edits | 0.007805196 |

| #5 | B guided continuation | Versioned local storage, validation, and searchable history projection | 0.002160894 |
| #5 | Supervisor motion | Drawer shell and gestures; no paid calls | 0.000000000 |

| #5 | C guided continuation | History persistence and search unit tests | 0.001655808 |

| #5 | Native agent revision | Four native agents, actual browser measurements and visual QA; no DeepSeek calls | 0.000000000 |

| #5 | Reference-match native swarm | New full-screen overlay reference, functional and frame comparison; no paid calls | 0.000000000 |

| #5 | Final palette correction | Exact rose-pink #E978A9; green frog #ABCF11, actual computed colors verified, no paid calls | 0.000000000 |
| | **Issue #5 final cumulative** | Owner approved and merged PR #13 | **0.011621898** |

**Project running estimate: ~$0.33** (metered subtotal $0.205074258 plus approximate original $0.12).
