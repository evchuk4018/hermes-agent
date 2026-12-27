import pytest

from gateway.stalker_history import History
from hermes_state import SessionDB


@pytest.fixture
def setup_db(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    hist = History(tmp_path / "registry.db")
    sessions = SessionDB(tmp_path / "state.db")
    ids = {}
    for owner, mode, label in [("eva", "agent", "agent"), ("eva", "chat", "chat"),
                                ("eva", "chat", "private"), ("max", "chat", "foreign")]:
        thread = hist.allocate(owner, mode)["id"]
        sessions.create_session(thread, source="hermes_browser")
        hist.mark_ready(owner, thread)
        ids[label] = thread
    yield hist, sessions, ids
    sessions.close()
