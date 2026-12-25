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

*Original pass subtotal predates explicit per-session reporting and is approximated from rounded account-balance movement during the earlier work. Workspace session records are no longer available; the difference may include an earlier test or other activity. Do not present it as exact issue-specific metering. The five revision estimates are exact to the precision reported by OpenCode's session ledger. Issue #2 still awaits owner review/merge; update the issue closing note with final cumulative total and confidence if another authorized pass occurs. No other issue development has been started. Final project cost will be calculated from this ledger plus any subsequent approved provider/hosting costs; do not count this table's subtotal rows again.
