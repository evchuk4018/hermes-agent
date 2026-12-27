"""Deterministic scoped watch observation policy.

This is a consumer-side contract for #26's authorized connector adapters.
It never queries a URL, opens a mailbox, runs an agent, or accepts provider
prompts. A connector must return a *verified material value* (canonical stable
data) rather than raw untrusted output. Persist the result and insert any
notification in the same owner-scoped transaction. Do not invoke until the
actual checked connector identity, permission and source scope are available.
"""

from dataclasses import dataclass

from cron.monitor import hash_monitor_output


@dataclass(frozen=True)
class WatchState:
    source: str
    scope: str
    fingerprint: str | None = None
    completed: bool = False


@dataclass(frozen=True)
class Observation:
    source: str
    scope: str
    verified: bool
    material: str
    stop_verified: bool = False


@dataclass(frozen=True)
class Outcome:
    state: WatchState
    status: str
    notification_key: str | None = None


def observe(
    state: WatchState,
    receipt: Observation,
    *,
    source_enabled: bool,
    scope_approved: bool,
):
    if state.completed:
        return Outcome(state, "completed")
    if not source_enabled or not scope_approved:
        return Outcome(state, "denied")
    if (
        receipt.source != state.source
        or receipt.scope != state.scope
        or not receipt.verified
        or not isinstance(receipt.material, str)
        or not 1 <= len(receipt.material) <= 4096
    ):
        return Outcome(state, "unverified")
    fingerprint = hash_monitor_output(receipt.material)
    updated = WatchState(state.source, state.scope, fingerprint, receipt.stop_verified)
    if fingerprint == state.fingerprint and not receipt.stop_verified:
        return Outcome(updated, "unchanged")
    # Normal monitoring begins silently: merely establishing a source
    # baseline is not news. A verified terminal match is a material outcome.
    if state.fingerprint is None and not receipt.stop_verified:
        return Outcome(updated, "baseline")
    return Outcome(
        updated,
        "completed" if receipt.stop_verified else "changed",
        "observation:" + fingerprint,
    )
