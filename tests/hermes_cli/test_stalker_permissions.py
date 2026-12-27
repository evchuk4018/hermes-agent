from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import sqlite3
from threading import Barrier

import pytest

from hermes_cli.stalker_permissions import Action, ApprovalLedger, Scope


S = Scope("owner", "stalker_session", "run", "agent")
A = Action.freeze("web_search", {"query": "TEST_PRIVATE_QUERY_9834"})
G = frozenset({A})
RID = "upstream-approval-id"


@pytest.fixture
def ledger(tmp_path):
    return ApprovalLedger(tmp_path / "ledger.db")


def proposed(ledger):
    assert ledger.propose(S, RID, A, grants=G)


def approved(ledger):
    proposed(ledger)
    assert ledger.decide(S, RID, A, "once")


def test_simulated_dispatch_and_restart(tmp_path):
    path = tmp_path / "ledger.db"
    store = ApprovalLedger(path)
    approved(store)
    calls = []
    for _ in range(2):
        reopened = ApprovalLedger(path)
        action = reopened.claim(S, RID, A, grants=G)
        if action:
            calls.append((action.tool, json.loads(action.payload)))
            assert reopened.finish(S, RID, succeeded=True)
    assert calls == [("web_search", {"query": "TEST_PRIVATE_QUERY_9834"})]
    assert reopened.status(S, RID, A) == "completed"
    with sqlite3.connect(path) as db:
        assert [row[0] for row in db.execute("SELECT outcome FROM audit ORDER BY rowid")] == [
            "pending", "approved", "claimed", "completed",
        ]
        assert "TEST_PRIVATE_QUERY_9834" not in "\n".join(db.iterdump())


@pytest.mark.parametrize("field,value", [
    ("owner", "other"), ("session_id", "other"), ("run_id", "other"), ("mode", "chat"),
])
def test_bound_to_server_scope(ledger, field, value):
    proposed(ledger)
    other = replace(S, **{field: value})
    assert ledger.status(other, RID, A) is None
    assert not ledger.decide(other, RID, A, "once")
    ledger.cancel(other)
    assert ledger.decide(S, RID, A, "once")
    assert ledger.claim(other, RID, A, grants=G) is None
    assert ledger.claim(S, RID, A, grants=G) == A


def test_exact_action_and_request_binding(ledger):
    original = {"target": "https://example.invalid/document", "count": 1}
    action = Action.freeze("browser_navigate", original)
    assert ledger.propose(S, RID, action, grants={action})
    original["target"] = "https://other.invalid"
    for wrong in (Action.freeze("browser_navigate", original), Action("cronjob", action.payload)):
        assert not ledger.decide(S, RID, wrong, "once")
        assert ledger.status(S, RID, wrong) is None
    assert not ledger.decide(S, "different request", action, "once")
    assert not ledger.decide(S, RID, action, "always")
    assert ledger.decide(S, RID, action, "once")
    assert ledger.claim(S, RID, Action.freeze("browser_navigate", original), grants={action}) is None
    assert ledger.claim(S, RID, action, grants={action}).payload == action.payload


@pytest.mark.parametrize("tool", ["browser_navigate", "cronjob", "execute_code", "terminal", "unknown"])
def test_chat_ceiling_independent_of_grants(ledger, tool):
    chat = replace(S, mode="chat")
    action = Action.freeze(tool, {})
    assert not ledger.propose(chat, RID, action, grants={action})
    assert not ledger.decide(chat, RID, action, "once")
    assert ledger.claim(chat, RID, action, grants={action}) is None


def test_no_grant_and_withdrawn_grant(ledger):
    assert not ledger.propose(S, RID, A, grants=set())
    assert not ledger.propose(S, RID, A, grants={A.tool})
    approved(ledger)
    assert ledger.claim(S, RID, A, grants=set()) is None
    assert ledger.status(S, RID, A) == "revoked"
    assert ledger.claim(S, RID, A, grants=G) is None


@pytest.mark.parametrize("approve_first", [False, True])
def test_expiry_does_not_slide(tmp_path, approve_first):
    now = [100]
    store = ApprovalLedger(tmp_path / "db", clock=lambda: now[0])
    assert store.propose(S, RID, A, grants=G, ttl=5)
    now[0] = 104
    assert store.propose(S, RID, A, grants=G, ttl=900)
    if approve_first:
        assert store.decide(S, RID, A, "once")
    now[0] = 105
    assert store.status(S, RID, A) == "expired"
    assert not store.decide(S, RID, A, "once")
    assert store.claim(S, RID, A, grants=G) is None


def test_reject_is_final(ledger):
    proposed(ledger)
    assert ledger.decide(S, RID, A, "deny")
    assert not ledger.decide(S, RID, A, "once")
    assert ledger.claim(S, RID, A, grants=G) is None
    assert not ledger.propose(S, RID, A, grants=G)


@pytest.mark.parametrize("approve_first", [False, True])
def test_cancel_covers_pending_and_future_actions(ledger, approve_first):
    (approved if approve_first else proposed)(ledger)
    ledger.cancel(S)
    assert ledger.status(S, RID, A) == "cancelled"
    assert not ledger.propose(S, "later-event", A, grants=G)
    assert not ledger.decide(S, RID, A, "once")
    assert ledger.claim(S, RID, A, grants=G) is None


def test_concurrent_dispatch_claimed_only_once(ledger):
    approved(ledger)
    barrier = Barrier(4)

    def claim(_):
        barrier.wait(timeout=10)
        return ledger.claim(S, RID, A, grants=G)

    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(claim, range(4))).count(A) == 1
    assert ledger.status(S, RID, A) == "claimed"
    # A service restart must not retry an action of unknown outcome.
    assert ApprovalLedger(ledger.path).claim(S, RID, A, grants=G) is None
    assert ledger.finish(S, RID, succeeded=False)
    assert not ledger.finish(S, RID, succeeded=True)
    assert ledger.status(S, RID, A) == "failed"


@pytest.mark.parametrize("choice,expected", [("once", "approved"), ("deny", "rejected")])
def test_real_hermes_wait_and_exact_request_resolution(ledger, choice, expected):
    """Exercise the actual in-process Hermes wait; no model or tool executes."""
    from tools.approval import (
        _await_gateway_decision,
        list_gateway_approvals,
        resolve_gateway_approval,
    )

    gateway_key = "test:private:stalker"
    ids = []

    def notify(event):
        rid = event["request_id"]
        ids.append(rid)
        assert [p["request_id"] for p in list_gateway_approvals(gateway_key)] == [rid]
        assert ledger.propose(S, rid, A, grants=G)
        assert ledger.decide(S, rid, A, choice)
        assert resolve_gateway_approval(gateway_key, choice, request_id=rid) == 1

    outcome = _await_gateway_decision(gateway_key, notify, {
        "command": "local-fixture", "description": "No external call", "pattern_keys": [],
    })
    assert outcome["resolved"] and outcome["choice"] == choice
    assert ledger.status(S, ids[0], A) == expected
    assert resolve_gateway_approval(gateway_key, choice, request_id=ids[0]) == 0
    assert list_gateway_approvals(gateway_key) == []
