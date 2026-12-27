"""Private, explicitly provisioned synthetic watch source, never an external connector.

A native cron script stages its observation against the active native execution.
Activity consumes it only after Hermes confirms that execution completed. The
source grant, observed value and notification transition share Activity's DB.
No arbitrary URL, account, script, prompt, credentials or local path is accepted.
"""
from pathlib import Path
import json
import re
import uuid
from datetime import datetime, timezone

from cron import jobs, executions
from gateway.stalker_watch_policy import Observation, WatchState, observe

SOURCE = "synthetic_fixture"
VALUES = ("pending", "available", "unavailable")
_QUERY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{0,79}")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS watch_fixture(
 owner TEXT NOT NULL, session TEXT NOT NULL, query TEXT NOT NULL,
 generation TEXT NOT NULL, enabled INTEGER NOT NULL, material TEXT NOT NULL,
 verified INTEGER NOT NULL, PRIMARY KEY(owner,session,query));
CREATE TABLE IF NOT EXISTS watch_receipt(
 topic TEXT NOT NULL, execution TEXT NOT NULL, generation TEXT NOT NULL,
 material TEXT NOT NULL, verified INTEGER NOT NULL,
 PRIMARY KEY(topic,execution));
CREATE TABLE IF NOT EXISTS watch_progress(
 topic TEXT PRIMARY KEY, fingerprint TEXT, completed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS watch_consumed(
 topic TEXT NOT NULL, execution TEXT NOT NULL, PRIMARY KEY(topic,execution));
"""


def initialize(db):
    for statement in _SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)


def fixture_write(activity, scope, query, material, *, verified=True, grant=None):
    """Operator-only synthetic data fixture. No HTTP/model dispatch entry point."""
    scope.check()
    if not isinstance(query,str) or not _QUERY.fullmatch(query) or material not in VALUES or type(verified) is not bool:
        raise ValueError("Invalid synthetic source")
    with activity.db() as db:
        if grant is None:
            generation = uuid.uuid4().hex
            db.execute("INSERT INTO watch_fixture VALUES(?,?,?,?,1,?,?) "
                       "ON CONFLICT(owner,session,query) DO UPDATE SET generation=excluded.generation,"
                       "enabled=1,material=excluded.material,verified=excluded.verified",
                       (scope.owner,scope.session,query,generation,material,int(verified)))
            return generation
        n = db.execute("UPDATE watch_fixture SET material=?,verified=? WHERE owner=? AND session=? "
                       "AND query=? AND generation=? AND enabled=1",
                       (material,int(verified),scope.owner,scope.session,query,grant)).rowcount
        if not n:
            raise PermissionError("No valid fixture grant")
        return grant


def revoke_fixture(activity, scope, query):
    """Revocation prevents reads and discards unreleased notifications."""
    scope.check()
    with activity.db() as db:
        db.execute("UPDATE watch_fixture SET enabled=0 WHERE owner=? AND session=? AND query=?",
                   (scope.owner,scope.session,query))
        rows = db.execute("SELECT id,spec,job,state FROM topic WHERE owner=? AND session=?",
                          (scope.owner,scope.session)).fetchall()
        for r in rows:
            watch = json.loads(r["spec"]).get("watch")
            if watch and watch["query"] == query:
                cancel(db,r["id"],r["job"])


def bind(db, scope, watch):
    if (not isinstance(watch,dict) or set(watch) != {"source","query","stop_when"} or
        watch["source"] != SOURCE or not isinstance(watch["query"],str) or
        not _QUERY.fullmatch(watch["query"]) or
        (watch["stop_when"] is not None and watch["stop_when"] not in VALUES)):
        raise ValueError("Invalid watch")
    row = _source(db,scope.owner,scope.session,watch["query"])
    if not row or not row["enabled"]:
        raise PermissionError("Source unavailable")
    return dict(watch,generation=row["generation"])


def _source(db,owner,session,query):
    return db.execute("SELECT * FROM watch_fixture WHERE owner=? AND session=? AND query=?",
                      (owner,session,query)).fetchone()


def authorized(db,row,watch):
    # Preflight reads only authorization metadata, not material.
    source = db.execute("SELECT generation,enabled FROM watch_fixture WHERE owner=? AND session=? AND query=?",
                        (row["owner"],row["session"],watch["query"])).fetchone()
    return bool(source and source["enabled"] and source["generation"] == watch["generation"])


def cancel(db,key,job):
    if job:
        jobs.pause_job(job,reason="Stalker watch source revoked")
    db.execute("UPDATE topic SET state='canceled',changed=? WHERE id=? AND state NOT IN ('completed','canceled')",
               (datetime.now(timezone.utc).isoformat(),key))
    db.execute("DELETE FROM notice WHERE topic=? AND visible=0",(key,))


def install(home,key):
    """One fixed audited program, parameterized ONLY by an internal hex key."""
    if not re.fullmatch(r"[a-f0-9]{64}",key):
        raise ValueError("Invalid internal watch key")
    folder=home/"scripts"
    folder.mkdir(mode=0o700,exist_ok=True)
    name=f"stalker-watch-{key}.py"
    path=folder/name
    # Explicit checkout path avoids falling back to a different installed
    # Hermes copy when the scheduler is started outside this source tree.
    root=str(Path(__file__).resolve().parents[1])
    body=("import os, sys\nfrom pathlib import Path\n"
          "os.environ['HERMES_HOME'] = str(Path(__file__).absolute().parent.parent)\n"
          f"sys.path.insert(0, {root!r})\n"
          "from gateway.stalker_watch_runtime import collect\n"
          f"collect({key!r})\n").encode()
    try:
        with path.open("xb") as fd:
            fd.write(body)
    except FileExistsError:
        pass
    if path.is_symlink() or path.read_bytes()!=body:
        raise RuntimeError("Private watch script changed")
    return name


def collect(key):
    """Executed by real native no_agent cron, never by model/browser dispatch."""
    from gateway.stalker_activity import Activity, AgentScope
    activity=Activity()
    with activity.db() as db:
        row=db.execute("SELECT * FROM topic WHERE id=?",(key,)).fetchone()
        if not row or row["state"] not in ("queued","running"):
            return
        scope=AgentScope(row["owner"],"agent",row["session"])
    # Materialize already verified earlier results before the next source read.
    # This handles a terminal watch even when the browser never reconnects.
    activity.reconcile(scope,key)
    with activity.db() as db:
        row=activity._owned(db,scope,key)
        watch=json.loads(row["spec"]).get("watch")
        if not watch or row["state"] not in ("queued","running") or not authorized(db,row,watch):
            return
        execution=executions.latest_execution(row["job"])
        if not execution or execution["status"] != "running":
            raise RuntimeError("No confirmed native execution")
        if db.execute("SELECT 1 FROM watch_receipt WHERE topic=? AND execution=?",(key,execution["id"])).fetchone():
            return
        # Query precisely the persisted local synthetic source, with the same
        # transaction preventing revoke/replace between preflight and read.
        src=_source(db,scope.owner,scope.session,watch["query"])
        db.execute("INSERT INTO watch_receipt VALUES(?,?,?,?,?)",
                   (key,execution["id"],watch["generation"],src["material"],src["verified"]))


def consume(db,row,watch,execution,at):
    key=row["id"]
    progress=db.execute("SELECT * FROM watch_progress WHERE topic=?",(key,)).fetchone()
    if progress and progress["completed"]:
        return True
    receipt=db.execute("SELECT * FROM watch_receipt WHERE topic=? AND execution=?",
                       (key,execution)).fetchone()
    if not receipt or receipt["generation"] != watch["generation"] or not authorized(db,row,watch):
        return False
    if not db.execute("INSERT OR IGNORE INTO watch_consumed VALUES(?,?)",(key,execution)).rowcount:
        return False
    result=observe(
        WatchState(watch["source"],watch["query"],progress["fingerprint"] if progress else None),
        Observation(watch["source"],watch["query"],bool(receipt["verified"]),receipt["material"],
                    watch["stop_when"] is not None and receipt["material"] == watch["stop_when"]),
        source_enabled=True,scope_approved=True)
    db.execute("INSERT INTO watch_progress VALUES(?,?,?) ON CONFLICT(topic) DO UPDATE SET "
               "fingerprint=excluded.fingerprint,completed=excluded.completed",
               (key,result.state.fingerprint,int(result.state.completed)))
    if result.notification_key:
        # Stable per-execution key, not per read/restart. A later material
        # transition back to a former state is a new verified change.
        text=f"{json.loads(row['spec'])['text']}: {receipt['material']}"
        db.execute("INSERT OR IGNORE INTO notice(topic,dedupe,at,text) VALUES(?,?,?,?)",
                   (key,execution+":"+result.notification_key,at,text))
    return result.state.completed
