"""Private, fail-closed approval ledger for a Stalker Hermes adapter.

Not a public API. Scope, grants, request_id and tool proposals must come from
trusted server components. No endpoint, model, or request body may supply grants.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time


# This is an upper bound, NOT a default grant. No general shell, unrestricted
# file/Python, raw connector, delegate, or arbitrary MCP forwarding.
_TOOLS = {
    "chat": frozenset({"web_search", "todo"}),
    "agent": frozenset({"web_search", "browser_navigate", "cronjob", "todo", "stalker_connector_read", "stalker_fixture_browser", "stalker_fixture_coding"}),
}


@dataclass(frozen=True)
class Scope:
    owner: str
    session_id: str
    run_id: str
    mode: str

    def __post_init__(self):
        if self.mode not in _TOOLS or not all(
            isinstance(k, str) and 0 < len(k) <= 256
            for k in (self.owner, self.session_id, self.run_id)
        ):
            raise ValueError("invalid server scope")

    @property
    def key(self):
        return self.owner, self.session_id, self.run_id, self.mode


@dataclass(frozen=True)
class Action:
    """Immutable bytes shared by the server's reviewer and dispatch adapter."""
    tool: str
    payload: bytes

    def __post_init__(self):
        if type(self.tool) is not str or type(self.payload) is not bytes:
            raise ValueError("immutable tool action required")

    @classmethod
    def freeze(cls, tool: str, arguments: dict):
        if not isinstance(arguments, dict):
            raise ValueError("expected JSON object")
        data = json.dumps(arguments, sort_keys=True, separators=(",", ":"),
                          allow_nan=False, ensure_ascii=True).encode("ascii")
        if len(data) > 65_536:
            raise ValueError("action too large")
        return cls(tool, data)

    @property
    def fingerprint(self):
        return hashlib.sha256(self.payload).digest()


class ApprovalLedger:
    """Use a file in the owner's private profile directory, never shared storage.

    Entries persist across server restarts. Claim commits *before* execution.
    A crash between claim and completion requires reconciliation, never retry.
    """
    def __init__(self, path, *, clock=time.time):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # This is server-owned local state; create with private file permissions
        # rather than inheriting a potentially permissive service umask.
        self.path.touch(mode=0o600, exist_ok=True)
        if os.name == "posix" and self.path.stat().st_mode & 0o077:
            raise PermissionError("approval ledger must be private")
        self.clock = clock
        with self._write() as db:
            for statement in (
                """CREATE TABLE IF NOT EXISTS approvals (
                    owner TEXT, session_id TEXT, run_id TEXT, mode TEXT,
                    request_id TEXT, tool TEXT, fingerprint BLOB,
                    expires_at REAL, state TEXT,
                    PRIMARY KEY (owner, session_id, run_id, request_id))""",
                """CREATE TABLE IF NOT EXISTS stopped (
                    owner TEXT, session_id TEXT, run_id TEXT, mode TEXT,
                    PRIMARY KEY (owner, session_id, run_id, mode))""",
                """CREATE TABLE IF NOT EXISTS model_calls (
                    owner TEXT,session_id TEXT,run_id TEXT,mode TEXT,call_id TEXT,
                    PRIMARY KEY (owner, session_id, run_id, mode, call_id))""",
                """CREATE TABLE IF NOT EXISTS audit (
                    ticket INTEGER, at REAL NOT NULL, outcome TEXT NOT NULL)""",
            ):
                db.execute(statement)

    @contextmanager
    def _write(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _log(self, db, ticket, outcome):
        db.execute("INSERT INTO audit VALUES (?,?,?)", (ticket, self.clock(), outcome))

    def _entry(self, db, scope, request_id):
        row = db.execute(
            """SELECT rowid,tool,fingerprint,expires_at,state FROM approvals WHERE
               owner=? AND session_id=? AND run_id=? AND mode=? AND request_id=?""",
            (*scope.key, request_id),
        ).fetchone()
        if row and row[4] in {"pending", "approved"} and self.clock() >= row[3]:
            self._set(db, row[0], "expired")
            return (*row[:4], "expired")
        return row

    def _set(self, db, ticket, state):
        db.execute("UPDATE approvals SET state=? WHERE rowid=?", (state, ticket))
        self._log(db, ticket, state)

    def _permitted(self, scope, grants, action):
        # Call-specific grants come only from the server's typed adapters after
        # validating arguments, destination, connected account and user intent.
        # A general grant to the tool name is never sufficient.
        return action.tool in _TOOLS[scope.mode] and action in grants

    def reserve_model_call(self, scope, call_id):
        """Reject a repeated provider tool-call ID, even after a restart."""
        if not isinstance(call_id, str) or not 0 < len(call_id) <= 256:
            return False
        with self._write() as db:
            cur = db.execute("INSERT OR IGNORE INTO model_calls VALUES (?,?,?,?,?)",
                             (*scope.key, call_id))
            return bool(cur.rowcount)

    def propose(self, scope, request_id, action, *, grants, ttl=300):
        """Register one exact upstream request; repeated events do not renew it."""
        if not isinstance(request_id, str) or not (0 < len(request_id) <= 256):
            raise ValueError("missing upstream request id")
        if not isinstance(ttl, int) or not (1 <= ttl <= 900):
            raise ValueError("invalid lifetime")
        with self._write() as db:
            if not self._permitted(scope, grants, action) or db.execute(
                "SELECT 1 FROM stopped WHERE owner=? AND session_id=? AND run_id=? AND mode=?",
                scope.key,
            ).fetchone():
                self._log(db, None, "refused")
                return False
            row = self._entry(db, scope, request_id)
            if row:
                return row[4] == "pending" and row[1:3] == (action.tool, action.fingerprint)
            cur = db.execute(
                "INSERT OR IGNORE INTO approvals VALUES (?,?,?,?,?,?,?,?, 'pending')",
                (*scope.key, request_id, action.tool, action.fingerprint, self.clock() + ttl),
            )
            if cur.rowcount:
                self._log(db, cur.lastrowid, "pending")
            return bool(cur.rowcount)

    def status(self, scope, request_id, action):
        """Reconnect using an independently restored, exact upstream proposal."""
        with self._write() as db:
            row = self._entry(db, scope, request_id)
            if row and row[1:3] == (action.tool, action.fingerprint):
                return row[4]
            return None

    def decide(self, scope, request_id, action, choice):
        """Only authenticated owner input reaches this method; one-shot only."""
        if choice not in {"once", "deny"}:
            return False
        with self._write() as db:
            row = self._entry(db, scope, request_id)
            if not row or row[4] != "pending" or row[1:3] != (action.tool, action.fingerprint):
                return False
            self._set(db, row[0], "approved" if choice == "once" else "rejected")
            return True

    def claim(self, scope, request_id, action, *, grants):
        """Only the winning dispatcher may use the returned immutable action."""
        with self._write() as db:
            row = self._entry(db, scope, request_id)
            if not row or row[4] != "approved" or row[1:3] != (action.tool, action.fingerprint):
                return None
            if not self._permitted(scope, grants, action):
                self._set(db, row[0], "revoked")
                return None
            self._set(db, row[0], "claimed")
            return action

    def finish(self, scope, request_id, *, succeeded: bool):
        """Record only confirmed runner outcomes, never raw results or errors."""
        if type(succeeded) is not bool:
            raise ValueError("expected confirmed outcome")
        with self._write() as db:
            row = self._entry(db, scope, request_id)
            if not row or row[4] != "claimed":
                return False
            self._set(db, row[0], "completed" if succeeded else "failed")
            return True

    def withdraw(self, scope, request_id):
        """Invalidate a proposed call whose upstream wait ended without use."""
        with self._write() as db:
            row = self._entry(db, scope, request_id)
            if row and row[4] in {"pending", "approved"}:
                self._set(db, row[0], "revoked")

    def cancel(self, scope):
        """Stop pending, approved, and future calls; cannot undo a claimed tool."""
        with self._write() as db:
            db.execute("INSERT OR IGNORE INTO stopped VALUES (?,?,?,?)", scope.key)
            rows = db.execute(
                """SELECT rowid FROM approvals WHERE owner=? AND session_id=? AND
                   run_id=? AND mode=? AND state IN ('pending','approved')""", scope.key,
            ).fetchall()
            for ticket, in rows:
                self._set(db, ticket, "cancelled")
