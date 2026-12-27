"""Durable private projections of Hermes cron into the Stalker Agent.

Call only behind an authenticated adapter and an explicitly approved scheduling
action. Owner, mode and session are resolved by the server, not by a model.
This module never runs agent text, dispatches cron, or sends off-device.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from cron import executions, jobs
from cron.scheduler_provider import InProcessCronScheduler, resolve_cron_scheduler
from hermes_constants import get_hermes_home
from hermes_time import now as hermes_now
from gateway import stalker_watch_runtime as watches

MAX_NEW_PER_DAY = 32
MAX_ACTIVE = 20
MAX_DAYS = 90
# Nothing supplied by a user ever becomes source, stdout, a path or a command.
_SCRIPT = "stalker-reminder-v1.py"
_BODY = b'print("[SILENT]")\n'


@dataclass(frozen=True)
class AgentScope:
    owner: str
    mode: str
    session: str

    def check(self):
        if self.mode != "agent" or not self.owner or not self.session:
            raise PermissionError(
                "Scheduling and notifications require the Agent session"
            )


def _now():
    return datetime.now(timezone.utc)


def _clock(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:[01]\d|2[0-3]):[0-5]\d", value
    ):
        raise ValueError("Expected HH:MM")
    return time.fromisoformat(value)


def _quiet(now, zone, start, end):
    clock = now.astimezone(ZoneInfo(zone)).time()
    a, b = _clock(start), _clock(end)
    return a <= clock < b if a <= b else clock >= a or clock < b


def _schedule(when, daily, zone, count):
    tz = ZoneInfo(zone)
    if (when is None) == (daily is None):
        raise ValueError("Choose one absolute timestamp or one daily local time")
    if type(count) is not int or not 1 <= count <= MAX_DAYS:
        raise ValueError("Reminder occurrence limit exceeded")
    if daily is not None:
        t = _clock(daily)
        # Hermes evaluates recurring cron in its profile timezone. Never convert
        # a wall time to one fixed UTC offset: it would shift across DST.
        if getattr(hermes_now().tzinfo, "key", None) != zone:
            raise ValueError("Daily reminders require the configured Hermes timezone")
        return f"{t.minute} {t.hour} * * *"
    dt = datetime.fromisoformat(when)
    if dt.utcoffset() is None or count != 1:
        raise ValueError("One-time reminders require an offset and one occurrence")
    # A spring-gap wall hour annotated with the wrong offset is NOT an instant
    # in the selected zone. Fall-back ambiguity is resolved by the supplied offset.
    if dt.astimezone(tz).isoformat() != dt.isoformat():
        raise ValueError("Timestamp and timezone disagree")
    return dt.isoformat()


def _install_sentinel(home):
    folder = home / "scripts"
    folder.mkdir(mode=0o700, exist_ok=True)
    p = folder / _SCRIPT
    try:
        with p.open("xb") as f:
            f.write(_BODY)
    except FileExistsError:
        pass
    if p.is_symlink() or p.read_bytes() != _BODY:
        raise RuntimeError("The private reminder script is missing or changed")


class Activity:
    def __init__(self):
        self.home = get_hermes_home().resolve()
        folder = self.home / "stalker"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = folder / "activity.db"
        self.path.touch(mode=0o600, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS topic(
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, session TEXT NOT NULL,
                    spec TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 0,
                    job TEXT, state TEXT NOT NULL, created TEXT NOT NULL, changed TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS recent ON topic(owner,created);
                CREATE INDEX IF NOT EXISTS active ON topic(owner,session,state);
                CREATE TABLE IF NOT EXISTS event(
                    topic TEXT NOT NULL, id TEXT NOT NULL, status TEXT NOT NULL, at TEXT NOT NULL,
                    PRIMARY KEY(topic,id));
                CREATE TABLE IF NOT EXISTS notice(
                    seq INTEGER PRIMARY KEY, topic TEXT NOT NULL, dedupe TEXT NOT NULL,
                    at TEXT NOT NULL, visible INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(topic,dedupe));
                CREATE TABLE IF NOT EXISTS inbox(
                    seq INTEGER PRIMARY KEY, notice_id INTEGER NOT NULL UNIQUE);
            """)
            db.execute("BEGIN IMMEDIATE")
            if "text" not in {r[1] for r in db.execute("PRAGMA table_info(notice)")}:
                db.execute("ALTER TABLE notice ADD COLUMN text TEXT")
            watches.initialize(db)

    @contextmanager
    def db(self):
        if get_hermes_home().resolve() != self.home:
            raise RuntimeError("Hermes profile changed")
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            with jobs.use_cron_store(self.home):
                yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _owned(self, db, scope, key):
        scope.check()
        row = db.execute(
            "SELECT * FROM topic WHERE owner=? AND session=? AND id=?",
            (scope.owner, scope.session, key),
        ).fetchone()
        if not row:
            raise KeyError("Unknown activity")
        return row

    def create(
        self,
        scope,
        request_id,
        text,
        *,
        zone,
        when=None,
        daily=None,
        count=1,
        quiet_start="22:00",
        quiet_end="07:00",
        watch=None,
    ):
        scope.check()
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1000:
            raise ValueError("A reminder needs 1–1000 characters")
        _clock(quiet_start)
        _clock(quiet_end)
        schedule = _schedule(when, daily, zone, count)
        if not isinstance(resolve_cron_scheduler(), InProcessCronScheduler):
            raise RuntimeError(
                "Stalker reminders currently support the local Hermes scheduler only"
            )
        if watch is not None and daily is None:
            raise ValueError("Watch requires recurring cadence")
        spec_data = dict(
                text=text.strip(),
                zone=zone,
                schedule=schedule,
                daily=daily,
                count=count,
                start=quiet_start,
                end=quiet_end,
            )
        key = hashlib.sha256(
            json.dumps([scope.owner, scope.session, str(UUID(request_id))]).encode()
        ).hexdigest()
        with self.db() as db:
            if watch is not None:
                spec_data["watch"] = watches.bind(db, scope, watch)
            spec = json.dumps(spec_data, sort_keys=True)
            row = db.execute("SELECT spec FROM topic WHERE id=?", (key,)).fetchone()
            if row and row["spec"] != spec:
                raise ValueError("Request ID already used with a different reminder")
            if not row:
                n = db.execute(
                    "SELECT count(*) FROM topic WHERE owner=? AND state NOT IN "
                    "('completed','canceled')",
                    (scope.owner,),
                ).fetchone()[0]
                if n >= MAX_ACTIVE:
                    raise ValueError("Active reminder limit reached")
                now = _now()
                new = db.execute(
                    "SELECT count(*) FROM topic WHERE owner=? AND created>=?",
                    (scope.owner, (now - timedelta(days=1)).isoformat()),
                ).fetchone()[0]
                if new >= MAX_NEW_PER_DAY:
                    raise ValueError("Daily reminder creation limit reached")
                db.execute(
                    "INSERT INTO topic(id,owner,session,spec,state,created,changed) VALUES(?,?,?,?,?,?,?)",
                    (
                        key,
                        scope.owner,
                        scope.session,
                        spec,
                        "registering",
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
        self.reconcile(scope, key)
        return key

    def reconcile(self, scope, key):
        """Safe at startup or on read; cron runs independently of frontend polling."""
        with self.db() as db:
            row = self._owned(db, scope, key)
            spec = json.loads(row["spec"])
            job_id = row["job"]
            watch = spec.get("watch")
            if watch and not watches.authorized(db,row,watch):
                watches.cancel(db,key,job_id)
                return
            if row["state"] == "completed":
                self._release(db, key, spec)
                return
            if row["state"] == "registering":
                if not isinstance(resolve_cron_scheduler(), InProcessCronScheduler):
                    raise RuntimeError("Local Hermes cron provider required")
                if watch:
                    script = watches.install(self.home,key)
                else:
                    _install_sentinel(self.home)
                    script = _SCRIPT
                # The intent was committed first. If the bridge died after
                # Hermes created the job, adopt exactly that job, never refire it.
                tag = f"stalker:{key}:{row['generation']}"
                matches = [
                    j for j in jobs.list_jobs(include_disabled=True) if j["name"] == tag
                ]
                if len(matches) > 1:
                    raise RuntimeError("Ambiguous reminder registration")
                if matches:
                    job = matches[0]
                    if not (
                        job.get("script") == script
                        and job.get("no_agent") is True
                        and job.get("deliver") == "local"
                    ):
                        raise RuntimeError(
                            "Reminder job no longer matches its registered scope"
                        )
                else:
                    kwargs = dict(schedule=spec["schedule"], repeat=spec["count"])
                    if row["generation"]:
                        kwargs = dict(schedule="1m", repeat=1)
                    try:
                        job = jobs.create_job(
                            "",
                            name=tag,
                            deliver="local",
                            no_agent=True,
                            script=script,
                            **kwargs,
                        )
                    except ValueError:
                        # Registration can miss the native one-shot grace window
                        # while the host is down. Do not leave a stuck intent or
                        # dispatch another, newly timed reminder on its behalf.
                        db.execute(
                            "UPDATE topic SET state='failed',changed=? WHERE id=?",
                            (_now().isoformat(), key),
                        )
                        db.execute(
                            "INSERT OR IGNORE INTO event VALUES(?,?,?,?)",
                            (
                                key,
                                "registration",
                                "registration_failed",
                                _now().isoformat(),
                            ),
                        )
                        return
                job_id = job["id"]
                db.execute(
                    "UPDATE topic SET job=?,state='queued' WHERE id=?", (job_id, key)
                )
            state = row["state"]
            if state in {"paused", "canceled"} or not job_id:
                return
            # Hermes owns execution, claim/heartbeat, missed-run coalescing and
            # failure state. Only confirmed completed executions can yield notices.
            runs = executions.list_executions(job_id=job_id, limit=500)
            changed_run = False
            terminal_watch = False
            for r in reversed(runs):
                status = r["status"]
                at = r["finished_at"] or r["started_at"] or r["claimed_at"]
                update = db.execute(
                    "INSERT INTO event VALUES(?,?,?,?) ON CONFLICT(topic,id) "
                    "DO UPDATE SET status=excluded.status,at=excluded.at "
                    "WHERE event.status<>excluded.status OR event.at<>excluded.at",
                    (key, r["id"], status, at),
                )
                changed_run = changed_run or bool(update.rowcount)
                if status == "completed" and watch:
                    terminal_watch = watches.consume(db,row,watch,r["id"],at) or terminal_watch
                elif status == "completed":
                    # Daily reminders never double-notify on a DST fold.
                    day = (
                        datetime
                        .fromisoformat(r["claimed_at"])
                        .astimezone(ZoneInfo(spec["zone"]))
                        .date()
                    )
                    dedupe = str(day) if spec["daily"] is not None else "once"
                    db.execute(
                        "INSERT OR IGNORE INTO notice(topic,dedupe,at) VALUES(?,?,?)",
                        (key, dedupe, at),
                    )
            last = runs[0] if runs else None
            job = jobs.get_job(job_id)
            state = "queued"
            if last and last["status"] in {"failed", "unknown"}:
                state = "failed"
            elif last and last["status"] in {"claimed", "running"}:
                state = "running"
            elif not job:
                state = "failed"
            elif (
                not last
                and job["schedule"]["kind"] == "once"
                and jobs.compute_next_run(job["schedule"]) is None
            ):
                state = "failed"
            elif job["state"] == "completed":
                state = (
                    "completed" if last and last["status"] == "completed" else "failed"
                )
            elif job["state"] in {"error", "paused"}:
                state = "failed" if job["state"] == "error" else "paused"
            if terminal_watch:
                jobs.pause_job(job_id, reason="Stalker watch complete")
                state = "completed"
            db.execute(
                "UPDATE topic SET state=?,changed=? WHERE id=? AND (state<>? OR ?)",
                (state, _now().isoformat(), key, state, changed_run),
            )
            self._release(db, key, spec)

    @staticmethod
    def _release(db, key, spec):
        if not _quiet(_now(), spec["zone"], spec["start"], spec["end"]):
            # Allocate the cursor only on release, so an older quiet-hours
            # row never appears behind a cursor the client already passed.
            db.execute(
                "INSERT OR IGNORE INTO inbox(notice_id) "
                "SELECT seq FROM notice WHERE topic=? AND visible=0 ORDER BY seq",
                (key,),
            )
            db.execute(
                "UPDATE notice SET visible=1 WHERE topic=? AND visible=0", (key,)
            )

    def control(self, scope, key, action):
        # A watch cancellation must not release unseen source receipts first.
        with self.db() as db:
            watch = json.loads(self._owned(db,scope,key)["spec"]).get("watch")
        if action != "cancel" or not watch:
            self.reconcile(scope, key)
        with self.db() as db:
            row = self._owned(db, scope, key)
            state = row["state"]
            pending = db.execute(
                "SELECT 1 FROM notice WHERE topic=? AND visible=0 LIMIT 1", (key,)
            ).fetchone()
            if (
                action == "cancel"
                and state != "canceled"
                and (state != "completed" or pending)
            ):
                if row["job"]:
                    jobs.pause_job(row["job"], reason="Canceled in Stalker")
                state = "canceled"
                db.execute("DELETE FROM notice WHERE topic=? AND visible=0", (key,))
            elif action == "pause" and state in {"queued", "running"}:
                if not jobs.pause_job(row["job"], reason="Paused in Stalker"):
                    raise RuntimeError("Hermes job not found")
                state = "paused"
            elif action == "resume" and state == "paused":
                if not jobs.resume_job(row["job"]):
                    raise RuntimeError("Hermes job not found")
                state = "queued"
            elif (
                action == "retry"
                and state == "failed"
                and not json.loads(row["spec"])["daily"]
            ):
                last = executions.latest_execution(row["job"]) if row["job"] else None
                if not last or last["status"] != "failed" or row["generation"] >= 2:
                    raise ValueError(
                        "No confirmed retryable failure or retry limit reached"
                    )
                jobs.pause_job(row["job"], reason="Stalker explicit retry")
                db.execute(
                    "UPDATE topic SET generation=generation+1,job=NULL WHERE id=?",
                    (key,),
                )
                state = "registering"
            else:
                raise ValueError("Action not available")
            changed = _now().isoformat()
            db.execute(
                "UPDATE topic SET state=?,changed=? WHERE id=?", (state, changed, key)
            )
            db.execute(
                "INSERT INTO event VALUES(?,?,?,?)",
                (key, "action:" + changed, state, changed),
            )
        if state == "registering":
            self.reconcile(scope, key)

    def detail(self, scope, key):
        self.reconcile(scope, key)
        with self.db() as db:
            r = self._owned(db, scope, key)
            events = db.execute(
                "SELECT id,status,at FROM event WHERE topic=? ORDER BY at,id", (key,)
            )
            spec = json.loads(r["spec"])
            watch = spec.get("watch")
            details = {
                "id": key,
                "title": spec["text"],
                "status": r["state"],
                "changed": r["changed"],
                "events": [dict(e) for e in events],
            }
            if watch:
                details["watch"] = {k: watch[k] for k in ("source","query","stop_when")}
                details["watch"].update(daily=spec["daily"],count=spec["count"])
            return details

    def refresh(self, scope):
        """Reconcile active intents and deferred notices, e.g. on bridge startup/return."""
        scope.check()
        with self.db() as db:
            keys = [
                r[0]
                for r in db.execute(
                    "SELECT id FROM topic WHERE owner=? AND session=? AND (state NOT IN "
                    "('completed','canceled','paused') OR EXISTS (SELECT 1 FROM notice n WHERE "
                    "n.topic=topic.id AND n.visible=0 AND topic.state='completed'))",
                    (scope.owner, scope.session),
                )
            ]
        for key in keys:
            self.reconcile(scope, key)

    def timeline(self, scope, *, limit=30, before=None):
        scope.check()
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid page size")
        if before is not None and (
            not isinstance(before, (list, tuple))
            or len(before) != 2
            or not all(isinstance(x, str) for x in before)
        ):
            raise ValueError("Invalid activity cursor")
        self.refresh(scope)
        where = " AND (changed,id)<(?,?)" if before else ""
        with self.db() as db:
            rows = db.execute(
                "SELECT id,spec,state,changed FROM topic WHERE owner=? "
                "AND session=?" + where + " ORDER BY changed DESC,id DESC LIMIT ?",
                (scope.owner, scope.session, *(before or []), limit),
            )
            return [
                {
                    "id": r["id"],
                    "title": json.loads(r["spec"])["text"],
                    "status": r["state"],
                    "changed": r["changed"],
                }
                for r in rows
            ]

    def inbox(self, scope, *, after=0, limit=50):
        """Read-only presentation rows; never add notification text to model history."""
        scope.check()
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or type(after) is not int
            or after < 0
        ):
            raise ValueError("Invalid inbox cursor or limit")
        self.refresh(scope)
        with self.db() as db:
            rows = db.execute(
                "SELECT i.seq,t.id,t.spec,n.at,n.text FROM topic t JOIN notice n "
                "ON n.topic=t.id JOIN inbox i ON i.notice_id=n.seq "
                "WHERE t.owner=? AND t.session=? AND i.seq>? ORDER BY i.seq LIMIT ?",
                (scope.owner, scope.session, after, limit),
            )
            return [
                {
                    "id": r["seq"],
                    "activity": r["id"],
                    "at": r["at"],
                    "text": r["text"] if r["text"] is not None else json.loads(r["spec"])["text"],
                }
                for r in rows
            ]
