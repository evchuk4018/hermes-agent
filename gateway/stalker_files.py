"""Session-bound text uploads/artifacts. Opaque IDs are references, never grants.

Only small UTF-8 text is supported. There is deliberately no file-path API,
HTML/SVG/PDF renderer, network client, subprocess or local-Python fallback.
"""
import asyncio
import re
import time
import unicodedata
import uuid

from aiohttp import web

from gateway.stalker_history import Missing

MAX_FILE = 256 * 1024
OWNER_BYTES = 2 * 1024 * 1024
OWNER_FILES = 32
RETENTION = 7 * 24 * 3600
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,74}\.txt\Z", re.ASCII | re.IGNORECASE)
_RESERVED = re.compile(r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\Z", re.IGNORECASE)


class TextFiles:
    def __init__(self, history, *, clock=time.time):
        self.history, self.clock = history, clock
        with history.db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS stalker_text_files(
                id TEXT PRIMARY KEY, thread TEXT NOT NULL REFERENCES stalker_threads(id) ON DELETE CASCADE,
                name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('upload','artifact')),
                expires INTEGER NOT NULL, data BLOB NOT NULL);
              CREATE INDEX IF NOT EXISTS stalker_file_thread ON stalker_text_files(thread);
              CREATE INDEX IF NOT EXISTS stalker_file_expiry ON stalker_text_files(expires);
            """)

    def save(self, owner, thread, name, data, *, kind="upload"):
        self.history.require(owner, thread)
        if (kind not in ("upload", "artifact") or not isinstance(name, str) or not _NAME.fullmatch(name)
                or _RESERVED.fullmatch(name[:-4].rstrip())):
            raise ValueError("Use a plain .txt filename")
        if not isinstance(data, bytes) or not 0 < len(data) <= MAX_FILE:
            raise ValueError("Invalid file size")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("Only UTF-8 text is supported") from None
        if any(ch not in "\r\n\t" and unicodedata.category(ch) in ("Cc", "Cf") for ch in text):
            raise ValueError("Unsafe control character")
        now = int(self.clock())
        file_id = uuid.uuid4().hex
        with self.history.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM stalker_text_files WHERE expires<=?", (now,))
            count, total = db.execute("""SELECT count(*),coalesce(sum(length(data)),0)
                FROM stalker_text_files f JOIN stalker_threads t ON t.id=f.thread WHERE t.owner=?""",
                                      (owner,)).fetchone()
            if count >= OWNER_FILES or total + len(data) > OWNER_BYTES:
                raise ValueError("File quota exceeded")
            cur = db.execute("""INSERT INTO stalker_text_files(id,thread,name,kind,expires,data)
                SELECT ?,id,?,?,?,? FROM stalker_threads WHERE id=? AND owner=? AND state='ready'""",
                             (file_id, name, kind, now + RETENTION, data, thread, owner))
            if not cur.rowcount:
                raise Missing()
        return {"id": file_id, "name": name, "type": "text/plain", "size": len(data),
                "expires": now + RETENTION, "kind": kind}

    def listing(self, owner, thread):
        self.history.require(owner, thread)
        with self.history.db() as db:
            rows = db.execute("""SELECT f.id,f.name,f.kind,f.expires,length(f.data) AS size
                FROM stalker_text_files f JOIN stalker_threads t ON f.thread=t.id
                WHERE t.id=? AND t.owner=? AND t.state='ready' AND f.expires>?
                ORDER BY f.expires DESC,f.id LIMIT ?""",
                              (thread, owner, int(self.clock()), OWNER_FILES)).fetchall()
        return [{**dict(row), "type": "text/plain"} for row in rows]

    def read(self, owner, thread, file_id):
        with self.history.db() as db:
            row = db.execute("""SELECT f.name,f.data FROM stalker_text_files f JOIN stalker_threads t
                ON f.thread=t.id WHERE f.id=? AND t.id=? AND t.owner=? AND t.state='ready' AND f.expires>?""",
                             (file_id, thread, owner, int(self.clock()))).fetchone()
            if row is None:
                raise Missing()
            return row["name"], row["data"]

    def summarize(self, owner, thread, file_id):
        """Deterministic text analysis: never execute or interpret input instructions."""
        _, raw = self.read(owner, thread, file_id)
        text = raw.decode("utf-8")
        report = (f"Source file: {file_id}\nLines: {len(text.splitlines())}\n"
                  f"Words: {len(text.split())}\nCharacters: {len(text)}\nUTF-8 bytes: {len(raw)}\n")
        return self.save(owner, thread, "Text summary.txt", report.encode(), kind="artifact")

    def remove(self, owner, thread, file_id):
        with self.history.db() as db:
            db.execute("""DELETE FROM stalker_text_files WHERE id=? AND thread IN
                (SELECT id FROM stalker_threads WHERE id=? AND owner=? AND state='ready')""",
                       (file_id, thread, owner))

    def expire(self):
        with self.history.db() as db:
            return db.execute("DELETE FROM stalker_text_files WHERE expires<=?", (int(self.clock()),)).rowcount


def file_routes(files):
    """Mount inside #18's authenticated, CSRF-protected app only (never standalone)."""
    routes = web.RouteTableDef()
    prefix = "/api/stalker/sessions/{sid}/files"
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}

    def ids(req):
        if not req.get("owner"):
            raise web.HTTPUnauthorized()
        return req["owner"], req.match_info["sid"]

    @routes.post(prefix)
    async def upload(req):
        owner, sid = ids(req)
        if req.content_type != "text/plain" or req.headers.get("Content-Encoding"):
            raise web.HTTPUnsupportedMediaType()
        # Check ownership before reading even the first byte.
        try:
            await asyncio.to_thread(files.history.require, owner, sid)
        except Missing:
            raise web.HTTPNotFound() from None
        content = bytearray()
        async for chunk in req.content.iter_chunked(8192):
            if len(content) + len(chunk) > MAX_FILE:
                raise web.HTTPRequestEntityTooLarge(max_size=MAX_FILE, actual_size=len(content) + len(chunk))
            content.extend(chunk)
        try:
            result = await asyncio.to_thread(files.save, owner, sid, req.headers.get("X-Stalker-Filename", ""), bytes(content))
        except Missing:
            raise web.HTTPNotFound() from None
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from None
        return web.json_response(result, status=201, headers=headers)

    @routes.get(prefix)
    async def listing(req):
        try:
            values = await asyncio.to_thread(files.listing, *ids(req))
        except Missing:
            raise web.HTTPNotFound() from None
        return web.json_response({"files": values}, headers=headers)

    @routes.get(prefix + "/{fid}")
    async def fetch(req):
        try:
            name, data = await asyncio.to_thread(files.read, *ids(req), req.match_info["fid"])
        except Missing:
            raise web.HTTPNotFound() from None
        return web.Response(body=data, content_type="text/plain", charset="utf-8",
                            headers={**headers, "Content-Disposition": f'attachment; filename="{name}"',
                                     "Content-Security-Policy": "default-src 'none'; sandbox"})

    @routes.post(prefix + "/{fid}/summary")
    async def summarize(req):
        try:
            result = await asyncio.to_thread(files.summarize, *ids(req), req.match_info["fid"])
        except Missing:
            raise web.HTTPNotFound() from None
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from None
        return web.json_response(result, status=201, headers=headers)

    @routes.delete(prefix + "/{fid}")
    async def delete(req):
        await asyncio.to_thread(files.remove, *ids(req), req.match_info["fid"])
        return web.Response(status=204, headers=headers)

    return routes
