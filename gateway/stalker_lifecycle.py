"""Idempotent, durable projection of an individual session-scoped Hermes SSE run.

Keep the upstream POST/reader independent of browser disconnects. Reconnecting
clients read full snapshots by revision; never attach multiple consumers to
one upstream SSE queue and never substitute another provider or replay a POST.
"""
import json
import re
import time
import uuid

from gateway.stalker_history import Conflict, History, Missing

TERMINAL = {'completed', 'failed', 'cancelled', 'interrupted'}
LIVE = ('accepted', 'running', 'stopping', 'uncertain')


class Runs:
    def __init__(self, history: History):
        self.history = history
        with history.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS stalker_runs (
                  id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                  thread TEXT NOT NULL REFERENCES stalker_threads(id) ON DELETE CASCADE,
                  request TEXT NOT NULL, route_id TEXT NOT NULL, upstream TEXT,
                  status TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0,
                  revision INTEGER NOT NULL DEFAULT 1, output TEXT NOT NULL DEFAULT '',
                  baseline INTEGER NOT NULL DEFAULT 0, usage_json TEXT,
                  UNIQUE(owner, request)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS stalker_one_run ON stalker_runs(thread)
                  WHERE status IN ('accepted','running','stopping','uncertain');
            """)

    def receipt(self, owner, sid, request, text, requested_route=None):
        """Lookup is local. A lost response need not trigger upstream admission,
        polling billing/availability, or a second model request. A changed
        default is not a new intent for an existing immutable request ID.
        """
        if not isinstance(request,str) or not isinstance(text,str):
            raise ValueError('Invalid request')
        with self.history.db() as db:
            row = db.execute("""SELECT r.*,t.prompt FROM stalker_runs r JOIN stalker_text t
              ON r.thread=t.thread AND r.id=t.turn WHERE r.owner=? AND r.request=?""", (owner,request)).fetchone()
        if row:
            if row['thread']!=sid or row['prompt']!=text:
                raise Conflict('Request ID conflict')
            if requested_route is not None and json.loads(row['route_id'])[1]!=requested_route:
                raise Conflict('Request ID belonged to a different route')
        return dict(row) if row else None

    def reserve(self, owner, sid, request, text, route_id, baseline=0):
        if not isinstance(text, str) or not text.strip() or len(text) > 32000:
            raise ValueError('Invalid message')
        if not isinstance(request, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,96}', request):
            raise ValueError('Invalid request ID')
        with self.history.db() as db:
            db.execute('BEGIN IMMEDIATE')
            thread = db.execute("SELECT * FROM stalker_threads WHERE owner=? AND id=? AND state='ready'",
                                (owner, sid)).fetchone()
            if not thread:
                raise Missing()
            row = db.execute("""SELECT r.*,t.prompt FROM stalker_runs r JOIN stalker_text t
               ON t.thread=r.thread AND t.turn=r.id WHERE r.owner=? AND r.request=?""", (owner, request)).fetchone()
            if row:
                if (row['thread'], row['prompt'], row['route_id']) != (sid, text, route_id):
                    raise Conflict('Request ID was already used')
                return dict(row), False
            if db.execute("""SELECT 1 FROM stalker_runs WHERE thread=?
                AND status IN ('accepted','running','stopping','uncertain')""", (sid,)).fetchone():
                raise Conflict('A turn is already active or requires reconciliation')
            rid = uuid.uuid4().hex
            db.execute("""INSERT INTO stalker_runs(id,owner,thread,request,route_id,status,baseline)
                          VALUES(?,?,?,?,?,'accepted',?)""", (rid, owner, sid, request, route_id, baseline))
            if thread['mode'] == 'chat' and thread['title'] == 'New chat' and not db.execute(
                    'SELECT 1 FROM stalker_text WHERE thread=? LIMIT 1', (sid,)).fetchone():
                db.execute('UPDATE stalker_threads SET title=? WHERE id=?', (' '.join(text.split())[:72], sid))
            db.execute('INSERT INTO stalker_text(thread,turn,prompt) VALUES(?,?,?)', (sid, rid, text))
            db.execute('UPDATE stalker_threads SET updated=? WHERE id=?', (time.time_ns(), sid))
            return {**dict(db.execute('SELECT * FROM stalker_runs WHERE id=?', (rid,)).fetchone()), 'prompt':text}, True

    def get(self, owner, rid):
        with self.history.db() as db:
            row = db.execute('''SELECT r.*,t.prompt FROM stalker_runs r JOIN stalker_text t ON t.thread=r.thread
                              AND t.turn=r.id WHERE r.owner=? AND r.id=?''', (owner, rid)).fetchone()
        if row is None:
            raise Missing()
        return dict(row)

    def update(self, owner, rid, *, seq=None, upstream=None, status=None, delta='', output=None, usage=None):
        """Apply a sequenced source event, or an unsequenced authoritative status GET."""
        with self.history.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''SELECT r.*,t.prompt FROM stalker_runs r JOIN stalker_text t ON t.thread=r.thread
                              AND t.turn=r.id WHERE r.owner=? AND r.id=?''', (owner, rid)).fetchone()
            if not row:
                raise Missing()
            if row['status'] in TERMINAL or (seq is not None and seq <= row['seq']):
                return
            if upstream and row['upstream'] and upstream != row['upstream']:
                raise Conflict('Wrong upstream run')
            if seq is not None and seq != row['seq'] + 1:
                raise Conflict('Missing upstream event')
            if status is not None and status not in TERMINAL and status not in LIVE:
                raise ValueError('Invalid status')
            if row['status'] == 'stopping' and status in ('running','accepted'):
                status = 'stopping'
            value = (row['output'] + delta) if output is None else output
            if not isinstance(value,str) or len(value.encode('utf8')) > 2_000_000:
                raise ValueError('Invalid assistant output')
            db.execute("""UPDATE stalker_runs SET status=?,upstream=?,seq=?,revision=revision+1,output=?,usage_json=coalesce(?,usage_json)
                          WHERE id=?""", (status or row['status'], upstream or row['upstream'],
                                           seq or row['seq'], value, json.dumps(usage) if usage else None, rid))
            if status in TERMINAL:
                db.execute('UPDATE stalker_text SET reply=? WHERE thread=? AND turn=?', (value, row['thread'], rid))
                db.execute('UPDATE stalker_threads SET updated=? WHERE id=?', (time.time_ns(), row['thread']))

    def ingest(self, owner, rid, name, event, *, usage=None):
        row = self.get(owner, rid)
        if not isinstance(event, dict) or not isinstance(event.get('run_id'), str):
            raise ValueError('Invalid run event')
        if not re.fullmatch(r'run_[0-9a-f]{32}', event['run_id']):
            raise ValueError('Invalid upstream run identifier')
        if event.get('session_id') != row['thread']:
            # Never graft a different or unvalidated compression-rotated session.
            raise Conflict('Session identity changed; reconcile before continuing')
        seq = event.get('seq')
        if type(seq) is not int or seq < 1:
            raise ValueError('Invalid event sequence')
        kwargs = {'seq': seq, 'upstream': event['run_id'], 'usage': usage}
        if name == 'run.started':
            kwargs['status'] = 'running'
        elif name == 'assistant.delta':
            kwargs['delta'] = event['delta']
        elif name == 'assistant.completed':
            kwargs['output'] = event['content']  # final replaces all drafts
        elif name in ('run.completed','run.cancelled','run.failed','error'):
            kwargs['status'] = 'failed' if name == 'error' else name.split('.')[1]
        self.update(owner, rid, **kwargs)

    def active(self):
        with self.history.db() as db:
            return [dict(r) for r in db.execute("""SELECT * FROM stalker_runs WHERE
                     status IN ('accepted','running','stopping','uncertain')""")]

    def delete_chat(self, owner, sid):
        """Tombstone locally before destructive upstream call; only chat can be removed."""
        with self.history.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT * FROM stalker_threads WHERE id=? AND owner=? AND mode='chat'",
                             (sid, owner)).fetchone()
            if not row or row['state'] not in ('ready', 'deleting'):
                raise Missing()
            if db.execute("""SELECT 1 FROM stalker_runs WHERE thread=?
                       AND status IN ('accepted','running','stopping','uncertain')""", (sid,)).fetchone():
                raise Conflict('Cannot delete a chat with an unresolved run')
            db.execute("UPDATE stalker_threads SET state='deleting' WHERE id=?", (sid,))

    def finish_delete(self, owner, sid):
        with self.history.db() as db:
            db.execute("DELETE FROM stalker_threads WHERE owner=? AND id=? AND mode='chat' AND state='deleting'",
                       (owner, sid))


async def events(lines):
    """Parse named SSE with strict bounds; comment keepalives carry no content."""
    name, data, size = '', [], 0
    async for raw in lines:
        if len(raw) > 2_000_000:
            raise ValueError('Oversized event')
        line = raw.decode('utf8').rstrip('\r\n')
        if not line:
            if data:
                yield name, json.loads('\n'.join(data))
            name, data, size = '', [], 0
        elif line.startswith('event:'):
            name = line[6:].lstrip(' ')
        elif line.startswith('data:'):
            size += len(raw)
            if size > 2_000_000:
                raise ValueError('Oversized event')
            data.append(line[5:].removeprefix(' '))
