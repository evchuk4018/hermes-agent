"""Opt-in, private Stalker run identity admission on an isolated Hermes listener.

This does not enable tools. An authenticated edge asserts an already-owned
session; this listener independently locks session mode and consumes each local
run ID once. No public client, model prompt or ordinary Hermes bearer may assert
a Stalker scope.
"""
from contextlib import closing
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3

from hermes_cli.stalker_permissions import Scope


class AdmissionDenied(Exception):
    pass


def configured(secret, ordinary_key, host):
    return bool(
        isinstance(secret, str) and re.fullmatch(r"[!-~]{32,256}", secret)
        and isinstance(ordinary_key, str) and ordinary_key
        and not hmac.compare_digest(secret.encode(), ordinary_key.encode())
        and host in ("127.0.0.1", "::1")
    )


def parse_scope(headers, expected, session_id):
    token = headers.get("X-Stalker-Bridge-Token", "")
    value = headers.get("X-Stalker-Scope", "")
    if not isinstance(token, str) or not hmac.compare_digest(token.encode(), expected.encode()):
        raise AdmissionDenied()
    if not isinstance(value, str) or len(value) > 512:
        raise AdmissionDenied()
    try:
        fields = json.loads(value)
        if (not isinstance(fields, dict) or set(fields) != {"owner", "session_id", "run_id", "mode"}
                or fields["owner"] != "owner"
                or fields["session_id"] != session_id
                or not re.fullmatch(r"stalker_[a-f0-9]{32}", session_id)
                or not isinstance(fields["run_id"], str)
                or not re.fullmatch(r"[a-f0-9]{32}", fields["run_id"])):
            raise AdmissionDenied()
        return Scope(**fields)
    except (ValueError, TypeError, RecursionError):
        raise AdmissionDenied() from None


class NativeAdmission:
    """Private durable identity registry; one accepted upstream run per local id."""
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        if os.name == "posix" and self.path.stat().st_mode & 0o077:
            raise AdmissionDenied()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS private_sessions (
                session_id TEXT PRIMARY KEY, owner TEXT NOT NULL, mode TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS private_runs (
                run_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, upstream TEXT NOT NULL UNIQUE)""")

    def reserve(self, scope, upstream):
        if not isinstance(upstream, str) or not re.fullmatch(r"run_[a-f0-9]{32}", upstream):
            raise AdmissionDenied()
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT owner, mode FROM private_sessions WHERE session_id=?",
                             (scope.session_id,)).fetchone()
            if row and row != (scope.owner, scope.mode):
                raise AdmissionDenied()
            if not row:
                db.execute("INSERT INTO private_sessions VALUES (?,?,?)",
                           (scope.session_id, scope.owner, scope.mode))
            try:
                db.execute("INSERT INTO private_runs VALUES (?,?,?)",
                           (scope.run_id, scope.session_id, upstream))
            except sqlite3.IntegrityError:
                raise AdmissionDenied() from None

    def resolve(self, scope, upstream):
        """A later private event/decision uses the same complete binding."""
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("""SELECT r.upstream,s.owner,s.mode FROM private_runs r
                JOIN private_sessions s ON s.session_id=r.session_id
                WHERE r.run_id=? AND r.session_id=?""",
                (scope.run_id, scope.session_id)).fetchone()
            return row == (upstream, scope.owner, scope.mode)
