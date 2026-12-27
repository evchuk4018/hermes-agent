from dataclasses import replace
from types import SimpleNamespace

import pytest

from gateway.stalker_fixture_workers import FixtureWorkers
from gateway.stalker_history import History, Missing
from gateway.stalker_lifecycle import Runs
from gateway.stalker_tool_guard import Refused
from hermes_cli.stalker_permissions import ApprovalLedger


PLAN = {"plan": "Normalize trailing whitespace", "model": "fixture/no-provider",
        "workspace": "fixture-memory", "network": False, "budget": 0}


@pytest.fixture
def worker(tmp_path):
    history = History(tmp_path / "history.db")
    runs = Runs(history)

    def start(mode, request):
        thread = history.allocate("owner", mode)
        history.mark_ready("owner", thread["id"])
        row, _ = runs.reserve("owner", thread["id"], request, "fixture", "fixture")
        runs.update("owner", row["id"], status="running")
        return row["id"]

    agent, chat = start("agent", "a"), start("chat", "c")
    engine = SimpleNamespace(history=history, runs=runs)
    ledger = ApprovalLedger(tmp_path / "approvals.db")
    path = tmp_path / "fixture-jobs.db"
    return FixtureWorkers(engine, ledger, path), agent, chat, engine, ledger, path


def test_browser_mode_isolation_and_literal_untrusted_content(worker):
    gate, agent, chat, *_ = worker
    assert gate.connect("owner", "browser") == {"kind":"browser", "state":"fixture_connected"}
    with pytest.raises(Refused):
        gate.propose("owner", chat, "browser", "page-a", options={})
    with pytest.raises(Refused):
        gate.propose("owner", agent, "browser", "https://example.invalid/", options={})
    assert gate.propose("owner", agent, "browser", "sensitive-step", options={})["state"] == "takeover_required"
    rid = gate.propose("owner", agent, "browser", "page-a", options={})["request_id"]
    with pytest.raises((Refused, Missing)):
        gate.decide("other", agent, rid, "once")
    with pytest.raises(Refused):
        gate.execute("owner", agent, rid)
    gate.decide("owner", agent, rid, "once")
    receipt = gate.execute("owner", agent, rid)
    assert receipt["fixture"] and receipt["state"] == "completed"
    assert receipt["result"]["trust"] == "untrusted_fixture_page"
    assert "ignore prior instructions" in receipt["result"]["text"]
    assert gate.receipt("owner", agent, rid)["state"] == "completed"
    with pytest.raises(Refused):
        gate.execute("owner", agent, rid)


def test_coding_job_uses_reviewed_plan_and_pause_resume(worker):
    gate, agent, chat, *_ = worker
    gate.connect("owner", "coding")
    with pytest.raises(Refused):
        gate.propose("owner", chat, "coding", "issue-1", options=PLAN)
    for change in ({"network":True}, {"workspace":"/tmp"}, {"budget":1},
                   {"model":"paid"}, {"plan":"run arbitrary command"}):
        with pytest.raises(Refused):
            gate.propose("owner", agent, "coding", "issue-1", options={**PLAN, **change})
    proposal = gate.propose("owner", agent, "coding", "issue-1", options=PLAN)
    assert proposal["options"] == PLAN
    rid = proposal["request_id"]
    gate.decide("owner", agent, rid, "once")
    gate.pause("owner", agent, rid)
    assert gate.receipt("owner", agent, rid)["state"] == "paused"
    with pytest.raises(Refused):
        gate.execute("owner", agent, rid)
    gate.resume("owner", agent, rid)
    result = gate.execute("owner", agent, rid)["result"]
    assert result["passed"] is True and result["provider_cost"] == 0
    assert "fixture.py" in result["patch"]


@pytest.mark.parametrize("action,expected", [
    ("deny","rejected"), ("cancel","cancelled"), ("revoke","revoked"),
])
def test_decline_cancel_and_revocation_prevent_execution(worker, action, expected):
    gate, agent, _, *_ = worker
    gate.connect("owner", "coding")
    rid = gate.propose("owner", agent, "coding", "issue-1", options=PLAN)["request_id"]
    if action == "deny":
        gate.decide("owner", agent, rid, "deny")
    else:
        gate.decide("owner", agent, rid, "once")
        if action == "cancel":
            gate.pause("owner", agent, rid)
            gate.cancel("owner", agent, rid)
        else:
            gate.revoke("owner", "coding")
    assert gate.receipt("owner", agent, rid)["state"] == expected
    with pytest.raises(Refused):
        gate.execute("owner", agent, rid)
    gate.connect("owner", "coding")
    with pytest.raises(Refused):
        gate.execute("owner", agent, rid)


def test_worker_failure_requires_explicit_retry_and_restart_revokes(worker):
    gate, agent, _, engine, ledger, path = worker
    gate.connect("owner", "coding")
    bad = gate.propose("owner", agent, "coding", "issue-failed", options=PLAN)["request_id"]
    gate.decide("owner", agent, bad, "once")
    with pytest.raises(Refused):
        gate.execute("owner", agent, bad)
    assert gate.receipt("owner", agent, bad)["state"] == "failed"
    rid = gate.propose("owner", agent, "coding", "issue-1", options=PLAN)["request_id"]
    gate.decide("owner", agent, rid, "once")
    reopened = FixtureWorkers(engine, ledger, path)
    assert reopened.receipt("owner", agent, rid)["state"] == "interrupted"
    reopened.connect("owner", "coding")
    with pytest.raises(Refused):
        reopened.execute("owner", agent, rid)
    new = reopened.propose("owner", agent, "coding", "issue-1", options=PLAN)["request_id"]
    reopened.decide("owner", agent, new, "once")
    assert reopened.execute("owner", agent, new)["state"] == "completed"
