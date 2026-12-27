import json
import sqlite3
from types import SimpleNamespace

import pytest

from gateway.stalker_history import History
from gateway.stalker_lifecycle import Runs
from gateway.stalker_operator_connectors import (
    FixtureConnection, OperatorConnectorAdmission, load_operator_config,
)
from gateway.stalker_tool_guard import Refused
from hermes_cli.stalker_permissions import ApprovalLedger
from tools.registry import ToolRegistry


@pytest.fixture
def setup(tmp_path):
    history = History(tmp_path / "history.db")
    runs = Runs(history)

    def start(mode, key):
        thread = history.allocate("owner", mode)
        history.mark_ready("owner", thread["id"])
        row, _ = runs.reserve("owner", thread["id"], key, "fixture", "private")
        runs.update("owner", row["id"], status="running")
        return row["id"]

    engine = SimpleNamespace(history=history, runs=runs)
    config = tmp_path / "operator.json"
    def write(enabled=True, transport="fixture"):
        config.write_text(json.dumps({"enabled": enabled, "connections": [
            {"owner":"owner", "connector": connector, "account":"acct-a", "transport":transport,
             "records":["record-a"], "queries":{"review":"record-a".split()}}
            for connector in ("gmail", "drive", "github")
        ]}))
        config.chmod(0o600)
    return engine, start("agent","a"), start("chat","b"), config, write


@pytest.mark.parametrize("connector", ["gmail", "drive", "github"])
def test_operator_scoped_reads_and_query_aliases(setup, tmp_path, connector):
    engine, agent, chat, config, write = setup
    write()
    gate = OperatorConnectorAdmission(engine, ApprovalLedger(tmp_path / "approvals.db"),
                                      load_operator_config(config), tmp_path / "audit.db")
    conn = FixtureConnection("owner", connector, "acct-a", {"record-a":"fixture"})
    assert gate.status("owner", connector) == "disconnected"
    with pytest.raises(Refused):
        gate.connect("owner", connector, FixtureConnection("owner", connector, "acct-b",
                                                           {"record-a":"fixture"}))
    with pytest.raises(Refused):
        gate.connect("owner", connector, FixtureConnection("owner", connector, "acct-a",
                                                           {"record-a":"fixture","other":"forbidden"}))
    gate.connect("owner", connector, conn)
    assert gate.status("owner", connector) == "fixture_connected"
    assert gate.plan_query("owner", agent, connector, "review")["records"] == ("record-a",)
    with pytest.raises(Refused):
        gate.plan_query("owner", agent, connector, "arbitrary search")
    with pytest.raises(Refused):
        gate.prepare("owner", chat, connector, "record-a")
    with pytest.raises(Refused):
        gate.prepare("owner", agent, connector, "other")
    rid = gate.prepare("owner", agent, connector, "record-a")["request_id"]
    assert not conn.calls
    assert gate.decide("owner", agent, connector, rid, "once")
    assert gate.invoke("owner", agent, connector, rid)["text"] == "fixture"
    assert conn.calls == ["record-a"]
    next_id = gate.prepare("owner", agent, connector, "record-a")["request_id"]
    assert gate.decide("owner", agent, connector, next_id, "once")
    gate.revoke("owner", connector)
    with pytest.raises(Refused):
        gate.invoke("owner", agent, connector, next_id)
    assert conn.calls == ["record-a"]
    assert gate.status("owner", connector) == "disconnected"
    with sqlite3.connect(gate.path) as db:
        assert [r[0] for r in db.execute("SELECT event FROM operator_audit")] == [
            "admission_denied","admission_denied","fixture_connected","revoked",
        ]
        assert "record-a" not in "\n".join(db.iterdump())


def test_disabled_or_unverified_registry_never_dispatched(setup, tmp_path):
    engine, agent, _, config, write = setup
    assert load_operator_config(config) == ()
    write(enabled=False)
    assert load_operator_config(config) == ()
    write(transport="native-mcp")
    gate = OperatorConnectorAdmission(engine, ApprovalLedger(tmp_path / "approvals.db"),
                                      load_operator_config(config), tmp_path / "audit.db")
    assert gate.status("owner", "gmail") == "provider_verification_required"
    fixture = FixtureConnection("owner", "gmail", "acct-a", {"record-a":"fixture"})
    for fake in (fixture, ToolRegistry(), fixture.registry):
        with pytest.raises(Refused):
            gate.connect("owner", "gmail", fake)
    with pytest.raises(Refused):
        gate.prepare("owner", agent, "gmail", "record-a")
    assert fixture.calls == []


def test_config_rejects_invalid_permissions_and_scope(setup):
    _, _, _, config, write = setup
    write()
    config.chmod(0o644)
    with pytest.raises(Refused):
        load_operator_config(config)
    config.chmod(0o600)
    raw = json.loads(config.read_text())
    raw["connections"][0]["queries"] = {"review":["unapproved"]}
    config.write_text(json.dumps(raw))
    with pytest.raises(Refused):
        load_operator_config(config)
