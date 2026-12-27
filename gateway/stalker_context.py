"""Opt-in, quoted recall for Stalker. Never an extractor or a system prompt.

The caller supplies the authenticated owner's History and the SessionDB for
that SAME upstream profile. No profile-wide memory, files or FTS scan.
"""
import hashlib
import re
import time
from dataclasses import dataclass

from agent.redact import redact_sensitive_text
from tools.threat_patterns import first_threat_message

from gateway.stalker_history import Missing


MAX_SHARED = 12
MAX_CONTEXT_BYTES = 2048
MAX_PREFS = 32
_KEY = re.compile(r"[a-z][a-z0-9_-]{0,47}\Z")


@dataclass(frozen=True)
class Quote:
    session_id: str
    message_id: int
    role: str
    timestamp: float
    text: str
    trust: str = "untrusted_history"


def _key(value):
    if not isinstance(value, str) or not _KEY.fullmatch(value):
        raise ValueError("Use a short preference name")
    return value


def _safe(text):
    # Drop the whole message if it contains detectable secrets; don't clip
    # first, which would confound scanners. No promise to detect every secret.
    return (isinstance(text, str) and bool(text.strip()) and "\x00" not in text
            and redact_sensitive_text(text, force=True, redact_url_credentials=True) == text
            and first_threat_message(text, scope="strict") is None)


class ScopedRecall:
    def __init__(self, history, sessions):
        self.history, self.sessions = history, sessions
        with history.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS stalker_recall_grants(
                    thread TEXT PRIMARY KEY REFERENCES stalker_threads(id) ON DELETE CASCADE);
                CREATE TABLE IF NOT EXISTS stalker_preference_refs(
                    owner TEXT NOT NULL, name TEXT NOT NULL,
                    thread TEXT NOT NULL REFERENCES stalker_recall_grants(thread) ON DELETE CASCADE,
                    message_id INTEGER NOT NULL, revision BLOB NOT NULL, changed REAL NOT NULL, PRIMARY KEY(owner,name));
            """)

    def share(self, owner, thread, enabled):
        """Explicit owner setting, never a model-callable action. Off by default."""
        if type(enabled) is not bool:
            raise ValueError("Expected boolean consent")
        self.history.require(owner, thread, "chat")
        with self.history.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not enabled:
                db.execute("DELETE FROM stalker_recall_grants WHERE thread=?", (thread,))
                return
            existing = self._shared(db, owner)
            if thread not in existing and len(existing) >= MAX_SHARED:
                raise ValueError("Too many shared chats")
            db.execute("INSERT OR IGNORE INTO stalker_recall_grants VALUES(?)", (thread,))

    @staticmethod
    def _shared(db, owner):
        return [r[0] for r in db.execute("""
            SELECT g.thread FROM stalker_recall_grants g JOIN stalker_threads t ON t.id=g.thread
             WHERE t.owner=? AND t.mode='chat' AND t.state='ready' ORDER BY t.updated DESC
             LIMIT ?""", (owner, MAX_SHARED))]

    def _rows(self, thread, mid=None):
        # SessionDB's global search API filters by source but not by session.
        # This bounded projection of its existing table never reads other
        # sessions/metadata/tool calls and never serializes huge blobs to Python.
        scope = ("SELECT id FROM messages WHERE session_id=? ORDER BY id DESC LIMIT 32"
                 if mid is None else "SELECT id FROM messages WHERE session_id=? AND id=?")
        query = f"""
            WITH candidates AS MATERIALIZED ({scope})
            SELECT m.id, m.role, m.timestamp, m.content
              FROM candidates c JOIN messages m ON m.id=c.id JOIN sessions s ON s.id=m.session_id
             WHERE s.source='hermes_browser' AND s.archived=0 AND s.hidden=0 AND s.parent_session_id IS NULL
               AND m.active=1 AND m.role IN ('user','assistant')
               AND m.tool_calls IS NULL AND m.tool_call_id IS NULL
               AND m.display_kind IS NULL AND typeof(m.content)='text'
               AND length(CAST(m.content AS BLOB)) BETWEEN 1 AND 4096 ORDER BY m.id DESC"""
        args = [thread]
        if mid is not None:
            args.append(mid)
        with self.sessions._read_ctx() as conn:
            return conn.execute(query, args).fetchall()

    def recall(self, owner, agent_thread, query, *, budget=MAX_CONTEXT_BYTES):
        self.history.require(owner, agent_thread, "agent")
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 96:
            raise ValueError("Enter a short search")
        if type(budget) is not int or not 1 <= budget <= MAX_CONTEXT_BYTES:
            raise ValueError("Invalid recall budget")
        pattern = re.compile(re.escape(query.strip()), re.IGNORECASE)
        results = []
        with self.history.db() as db:
            # Read consent and gather results in a single read transaction.
            db.execute("BEGIN")
            for thread in self._shared(db, owner):
                for row in self._rows(thread):
                    raw = row["content"]
                    hit = pattern.search(raw)
                    if hit is None or not _safe(raw):
                        continue
                    # Retain the hit, not just the opening of a long message.
                    snippet = raw[max(0, hit.start() - 48):hit.end() + 112]
                    excerpt = snippet.encode()[:min(384, budget)].decode(errors="ignore")
                    if not excerpt:
                        continue
                    results.append(Quote(thread, row["id"], row["role"], row["timestamp"], excerpt))
                    budget -= len(excerpt.encode())
                    if budget < 4 or len(results) == 8:
                        return results
        return results

    def pin(self, owner, name, source, message_id):
        """User selects an existing safe, short user message as a preference.

        Store only a pointer. Deleted/rewound/edited history is rechecked on
        each read; disabling sharing removes pins and a later regrant cannot
        resurrect them. Upserting a name is the explicit correction operation.
        """
        name = _key(name)
        if type(message_id) is not int or not 0 < message_id < 2**63:
            raise ValueError("Invalid message ID")
        with self.history.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if source not in self._shared(db, owner):
                raise Missing()
            rows = self._rows(source, message_id)
            if not rows or rows[0]["role"] != "user":
                raise Missing()
            raw = rows[0]["content"]
            if len(raw.encode()) > 512 or not _safe(raw):
                raise ValueError("Choose a short, non-sensitive user message")
            if db.execute("SELECT count(*) FROM stalker_preference_refs WHERE owner=? AND name<>?",
                          (owner, name)).fetchone()[0] >= MAX_PREFS:
                raise ValueError("Too many preferences")
            db.execute("""INSERT INTO stalker_preference_refs VALUES(?,?,?,?,?,?)
                ON CONFLICT(owner,name) DO UPDATE SET thread=excluded.thread,
                message_id=excluded.message_id,revision=excluded.revision,changed=excluded.changed""",
                       (owner, name, source, message_id, hashlib.sha256(raw.encode()).digest(), time.time()))

    def preference(self, owner, agent_thread, name):
        self.history.require(owner, agent_thread, "agent")
        with self.history.db() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT thread,message_id,revision FROM stalker_preference_refs WHERE owner=? AND name=?",
                             (owner, _key(name))).fetchone()
            if row and row["thread"] in self._shared(db, owner):
                for src in self._rows(row["thread"], row["message_id"]):
                    if (src["role"] == "user" and len(src["content"].encode()) <= 512
                        and hashlib.sha256(src["content"].encode()).digest() == row["revision"]
                        and _safe(src["content"])):
                        return Quote(row["thread"], src["id"], "user", src["timestamp"], src["content"])
        return None

    def forget(self, owner, name):
        with self.history.db() as db:
            db.execute("DELETE FROM stalker_preference_refs WHERE owner=? AND name=?", (owner, _key(name)))
