"""Quiesced, private backup rehearsal; never uses actual credentials or deployment."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from cron import jobs, scheduler
from gateway.stalker_activity import Activity, AgentScope
from gateway.stalker_context import ScopedRecall
from gateway.stalker_files import TextFiles
from gateway.stalker_history import History, Missing
from gateway.stalker_lifecycle import Runs
from gateway.stalker_native_admission import NativeAdmission
from hermes_cli.stalker_permissions import Action, ApprovalLedger, Scope
from hermes_cli.stalker_recovery import capture, stage_restore
from hermes_state import SessionDB
from hermes_time import reset_cache


def owner_dir(path):
    path.mkdir(mode=0o700)
    return path


def native_sessions(profile):
    return SessionDB(profile / "state.db")


def remind(activity, scope, title):
    return activity.create(
        scope,
        str(uuid4()),
        title,
        zone="UTC",
        when=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        quiet_start="00:00",
        quiet_end="00:00",
    )


def fire(activity, key):
    with activity.db() as db:
        job = db.execute("SELECT job FROM topic WHERE id=?", (key,)).fetchone()[0]
    with jobs.use_cron_store(activity.home):
        assert jobs.trigger_job(job)
        assert scheduler.tick(verbose=False, sync=True) == 1


def test_full_local_state_rehearsal(tmp_path, monkeypatch):
    profile = owner_dir(tmp_path / "profile")
    edge = owner_dir(tmp_path / "edge")
    monkeypatch.setenv("HERMES_HOME", str(profile))
    monkeypatch.setenv("HERMES_TIMEZONE", "UTC")
    reset_cache()

    history = History(edge / "history.db")
    agent = history.allocate("owner", "agent")["id"]
    history.mark_ready("owner", agent)
    chat = history.allocate("owner", "chat")["id"]
    history.mark_ready("owner", chat)
    sessions = native_sessions(profile)
    sessions.create_session(agent, source="hermes_browser")
    sessions.create_session(chat, source="hermes_browser")
    sessions.append_message(chat, "user", "Favorite fruit is blueberry")
    sessions.append_message(chat, "assistant", "Noted")
    message = sessions.get_messages(chat)[0]["id"]
    recall = ScopedRecall(history, sessions)
    recall.share("owner", chat, True)
    recall.pin("owner", "favorite-fruit", chat, message)
    assert recall.preference("owner", agent, "favorite-fruit")
    files = TextFiles(history)
    file = files.save("owner", chat, "notes.txt", b"Private fixture artifact")
    runs = Runs(history)
    row, _ = runs.reserve("owner", agent, "completed-test", "one prompt", "route1")
    runs.update("owner", row["id"], status="completed", output="confirmed answer")
    active, _ = runs.reserve("owner", agent, "running-test", "next prompt", "route1")
    runs.update("owner", active["id"], status="running", output="partial")
    ledger = ApprovalLedger(profile / "stalker/native-approvals.db")
    legacy = ApprovalLedger(edge / "approvals.db")
    scope = Scope("owner", agent, active["id"], "agent")
    admission = NativeAdmission(profile / "stalker/native-admission.db")
    upstream = "run_" + uuid4().hex
    admission.reserve(scope, upstream)
    assert ledger.reserve_model_call(scope, "previous-model-call")
    proposal = Action.freeze("cronjob", {"action": "list"})
    for request in ("approved", "claimed"):
        assert ledger.propose(scope, request, proposal, grants={proposal})
        assert ledger.decide(scope, request, proposal, "once")
    assert ledger.claim(scope, "claimed", proposal, grants={proposal})
    assert legacy.propose(scope, "legacy-approved", proposal, grants={proposal})
    assert legacy.decide(scope, "legacy-approved", proposal, "once")
    # Sentinels test backup file allowlist without reading/writing real secrets.
    (profile / ".env").write_text("API_KEY=fixture-only-exclude")
    (profile / "auth.json").write_text('{"secret":"fixture-only-exclude"}')
    (profile / "config.yaml").write_text("key: fixture-only-exclude")
    (profile / "memories").mkdir(mode=0o700, exist_ok=True)
    (profile / "memories/USER.md").write_text("Private fixture preference")
    activity = Activity()
    agent_scope = AgentScope("owner", "agent", agent)
    done = remind(activity, agent_scope, "first")
    pending = remind(activity, agent_scope, "second")
    fire(activity, done)
    before = activity.inbox(agent_scope)
    assert len(before) == 1
    sessions.close()

    archive = tmp_path / "archive"
    with pytest.raises(ValueError, match="Stop"):
        capture(profile, edge, archive)
    assert capture(profile, edge, archive, writers_stopped=True) == archive
    assert not any(
        (archive / "profile" / name).exists()
        for name in [".env", "auth.json", "config.yaml"]
    )
    restored = stage_restore(archive, tmp_path / "restore")
    with pytest.raises(FileExistsError):
        stage_restore(archive, restored)

    # New, isolated roots restored, not overwriting the original.
    edge2 = restored / "edge"
    profile2 = restored / "profile"
    monkeypatch.setenv("HERMES_HOME", str(profile2))
    reset_cache()
    h = History(edge2 / "history.db")
    h.require("owner", agent, "agent")
    with pytest.raises(Missing):
        h.require("wrong-owner", agent, "agent")
    sr = native_sessions(profile2)
    assert sr.get_messages(chat)[0]["content"] == "Favorite fruit is blueberry"
    assert (
        TextFiles(h).read("owner", chat, file["id"])[1] == b"Private fixture artifact"
    )
    assert (profile2 / "memories/USER.md").read_text() == "Private fixture preference"
    assert ScopedRecall(h, sr).preference("owner", agent, "favorite-fruit") is None
    sr.close()
    r = Runs(h)
    assert r.get("owner", row["id"])["status"] == "completed"
    assert r.get("owner", active["id"])["status"] == "uncertain"
    replay, created = r.reserve("owner", agent, "running-test", "next prompt", "route1")
    assert replay["id"] == active["id"] and not created
    restored_ledger = ApprovalLedger(profile2 / "stalker/native-approvals.db")
    restored_legacy = ApprovalLedger(edge2 / "approvals.db")
    assert (
        restored_legacy.claim(scope, "legacy-approved", proposal, grants={proposal})
        is None
    )
    assert restored_ledger.claim(scope, "approved", proposal, grants={proposal}) is None
    assert restored_ledger.claim(scope, "claimed", proposal, grants={proposal}) is None
    assert not restored_ledger.propose(scope, "future", proposal, grants={proposal})
    assert not restored_ledger.reserve_model_call(scope, "previous-model-call")
    assert NativeAdmission(profile2 / "stalker/native-admission.db").resolve(
        scope, upstream
    )

    a = Activity()
    assert a.inbox(agent_scope) == before
    assert a.detail(agent_scope, pending)["status"] == "paused"
    with jobs.use_cron_store(profile2):
        assert not jobs.list_jobs()
        assert scheduler.tick(verbose=False, sync=True) == 0
    # Operator in this disposable known-quiesced fixture explicitly releases
    # the harmless pending reminder. No old outcome is silently replayed.
    a.control(agent_scope, pending, "resume")
    fire(a, pending)
    after = a.inbox(agent_scope)
    assert [n["activity"] for n in after] == [done, pending]
    assert a.inbox(agent_scope) == after
    assert not a.inbox(agent_scope, after=after[-1]["id"])


def test_snapshot_integrity_failure_is_not_published(tmp_path, monkeypatch):
    profile = owner_dir(tmp_path / "profile")
    edge = owner_dir(tmp_path / "edge")
    monkeypatch.setenv("HERMES_HOME", str(profile))
    sessions = native_sessions(profile)
    sessions.create_session("fixture", source="hermes_browser")
    sessions.close()
    History(edge / "history.db")
    archive = capture(profile, edge, tmp_path / "archive", writers_stopped=True)
    empty_ledger_restore = stage_restore(archive, tmp_path / "without-ledgers")
    assert not (empty_ledger_restore / "edge/approvals.db").exists()
    p = archive / "manifest.json"
    m = json.loads(p.read_text())
    m["files"]["profile/.env"] = {"bytes": 0, "sha256": ""}
    p.write_text(json.dumps(m))
    with pytest.raises(ValueError, match="Unexpected"):
        stage_restore(archive, tmp_path / "restore")
    assert not (tmp_path / "restore").exists()
    del m["files"]["profile/.env"]
    p.write_text(json.dumps(m))
    (archive / "profile/state.db").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        stage_restore(archive, tmp_path / "restore")
    assert not (tmp_path / "restore").exists()
