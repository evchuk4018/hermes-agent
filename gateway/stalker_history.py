"""Stalker-private thread registry. Never enumerate unscoped Hermes sessions.

Hermes owns the transcript. This private database binds a random session ID to
one authenticated bridge owner, records read position and indexes only text
sent/received via this bridge. Use one private file per Hermes installation.
"""
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class Missing(LookupError):
    """Unknown, wrong mode, deleted and foreign resources are indistinguishable."""


class Conflict(ValueError):
    pass


class History:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Created empty with restrictive permissions before SQLite opens it.
        self.path.touch(mode=0o600, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS stalker_threads (
                  id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                  mode TEXT NOT NULL CHECK(mode IN ('chat','agent')),
                  title TEXT NOT NULL, read_id INTEGER NOT NULL DEFAULT 0,
                  state TEXT NOT NULL DEFAULT 'new', updated INTEGER NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS stalker_agent ON stalker_threads(owner)
                  WHERE mode = 'agent';
                CREATE INDEX IF NOT EXISTS stalker_order ON stalker_threads(owner,updated DESC,id DESC);
                CREATE TABLE IF NOT EXISTS stalker_text (
                  thread TEXT NOT NULL REFERENCES stalker_threads(id) ON DELETE CASCADE,
                  turn TEXT NOT NULL, prompt TEXT NOT NULL, reply TEXT NOT NULL DEFAULT '',
                  PRIMARY KEY(thread,turn)
                );
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def allocate(self, owner, mode):
        if not owner or mode not in ('agent', 'chat'):
            raise ValueError('Invalid principal or mode')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if mode == 'agent':
                row = db.execute("SELECT * FROM stalker_threads WHERE owner=? AND mode='agent'", (owner,)).fetchone()
                if row:
                    return dict(row)
            sid = 'stalker_' + uuid.uuid4().hex
            db.execute('INSERT INTO stalker_threads(id,owner,mode,title,updated) VALUES(?,?,?,?,?)',
                       (sid, owner, mode, 'Agent' if mode == 'agent' else 'New chat', time.time_ns()))
            return dict(db.execute('SELECT * FROM stalker_threads WHERE id=?', (sid,)).fetchone())

    def require(self, owner, session_id, mode=None, *, states=('ready',)):
        with self.db() as db:
            row = db.execute('SELECT * FROM stalker_threads WHERE owner=? AND id=?', (owner, session_id)).fetchone()
        if not row or (mode and row['mode'] != mode) or row['state'] not in states:
            raise Missing()
        return dict(row)

    def mark_ready(self, owner, session_id):
        with self.db() as db:
            db.execute("UPDATE stalker_threads SET state='ready' WHERE owner=? AND id=? AND state='new'",
                       (owner, session_id))
        return self.require(owner, session_id)

    def chats(self, owner, query='', limit=30, before=None):
        if not 1 <= limit <= 100 or len(query) > 256:
            raise ValueError('Invalid search or page size')
        clause, args = "", [owner]
        if before is not None:
            clause += ' AND (updated,id)<(?,?)'
            args.extend(before)
        if query:
            clause += """ AND (instr(lower(title),lower(?)) OR EXISTS
                (SELECT 1 FROM stalker_text s WHERE s.thread=t.id AND
                 (instr(lower(s.prompt),lower(?)) OR instr(lower(s.reply),lower(?)))))"""
            args.extend((query, query, query))
        with self.db() as db:
            rows = db.execute("""SELECT id,mode,title,read_id,updated FROM stalker_threads t
              WHERE owner=? AND mode='chat' AND state='ready'""" + clause +
              ' ORDER BY updated DESC,id DESC LIMIT ?', (*args, limit + 1)).fetchall()
        page = [dict(r) for r in rows[:limit]]
        # Nanosecond timestamps exceed JS Number precision; cursor carries a string.
        cursor = [str(page[-1]['updated']), page[-1]['id']] if len(rows) > limit else None
        for row in page:
            row['updated'] //= 1_000_000
        return page, cursor

    def title(self, owner, sid, value):
        self.require(owner, sid, 'chat')
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 160:
            raise ValueError('Title must be 1–160 characters')
        with self.db() as db:
            db.execute("UPDATE stalker_threads SET title=?,updated=? WHERE owner=? AND id=? AND state='ready'",
                       (value.strip(), time.time_ns(), owner, sid))

    def read(self, owner, sid, message_id):
        self.require(owner, sid)
        if type(message_id) is not int or not 0 <= message_id < 2 ** 53:
            raise ValueError('Invalid read position')
        with self.db() as db:
            db.execute('UPDATE stalker_threads SET read_id=max(read_id,?) WHERE owner=? AND id=?',
                       (message_id, owner, sid))
