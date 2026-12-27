"""Session-bound text uploads/artifacts. Opaque IDs are references, never grants.

Only small UTF-8 text is supported. There is deliberately no file-path API,
HTML/SVG/PDF input renderer, network client, subprocess or local-Python fallback.
A fixed report can be exported as a generated PDF artifact.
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


def _mime(name, kind):
    return "application/pdf" if kind == "artifact" and name == "Text summary.pdf" else "text/plain"


def _summary_pdf(file_id, lines, words, chars, byte_count):
    """Generate a tiny one-page PDF using only fixed text and validated counts.

    No third-party renderer or PDF input is required. A fixed PDF 1.4
    structure, standard Helvetica font and calculated xref offsets are enough.
    """
    if not re.fullmatch(r"[a-f0-9]{32}", file_id) or any(
            type(n) is not int or not 0 <= n <= MAX_FILE
            for n in (lines, words, chars, byte_count)):
        raise ValueError("Invalid summary data")
    rows = (f"Source file: {file_id}", f"Lines: {lines}", f"Words: {words}",
            f"Characters: {chars}", f"UTF-8 bytes: {byte_count}")
    stream = ("BT /F1 19 Tf 54 730 Td (Text summary) Tj /F1 12 Tf "
              "0 -38 Td 22 TL " + " T* ".join(f"({row}) Tj" for row in rows)
              + " ET\n").encode("ascii")
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
        b"<< /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
    )
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    for offset in offsets[1:]:
        pdf += f"{offset:010d} 00000 n \n".encode()
    pdf += f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(pdf)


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
        return self._store(owner, thread, name, data, kind)

    def _store(self, owner, thread, name, data, kind):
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
        return {"id": file_id, "name": name, "type": _mime(name, kind), "size": len(data),
                "expires": now + RETENTION, "kind": kind}

    def listing(self, owner, thread):
        self.history.require(owner, thread)
        with self.history.db() as db:
            rows = db.execute("""SELECT f.id,f.name,f.kind,f.expires,length(f.data) AS size
                FROM stalker_text_files f JOIN stalker_threads t ON f.thread=t.id
                WHERE t.id=? AND t.owner=? AND t.state='ready' AND f.expires>?
                ORDER BY f.expires DESC,f.id LIMIT ?""",
                              (thread, owner, int(self.clock()), OWNER_FILES)).fetchall()
        return [{**dict(row), "type": _mime(row["name"], row["kind"])} for row in rows]

    def read(self, owner, thread, file_id):
        with self.history.db() as db:
            row = db.execute("""SELECT f.name,f.data FROM stalker_text_files f JOIN stalker_threads t
                ON f.thread=t.id WHERE f.id=? AND t.id=? AND t.owner=? AND t.state='ready' AND f.expires>?""",
                             (file_id, thread, owner, int(self.clock()))).fetchone()
            if row is None:
                raise Missing()
            return row["name"], row["data"]

    def summarize(self, owner, thread, file_id, *, fmt="text"):
        """Deterministic text analysis: never execute or interpret input instructions."""
        name, raw = self.read(owner, thread, file_id)
        if not _NAME.fullmatch(name) or fmt not in ("text", "pdf"):
            raise ValueError("Unsupported summary format")
        text = raw.decode("utf-8")
        report = (f"Source file: {file_id}\nLines: {len(text.splitlines())}\n"
                  f"Words: {len(text.split())}\nCharacters: {len(text)}\nUTF-8 bytes: {len(raw)}\n")
        if fmt == "pdf":
            # Only digits and a server-generated ID enter PDF content; no
            # filenames, submitted text, markup, paths or executable code.
            data = _summary_pdf(file_id, len(text.splitlines()), len(text.split()), len(text), len(raw))
            return self._store(owner, thread, "Text summary.pdf", data, "artifact")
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
        mime = _mime(name, "artifact")
        return web.Response(body=data, content_type=mime, charset="utf-8" if mime == "text/plain" else None,
                            headers={**headers, "Content-Disposition": f'attachment; filename="{name}"',
                                     "Content-Security-Policy": "default-src 'none'; sandbox"})

    @routes.post(prefix + "/{fid}/summary")
    async def summarize(req):
        try:
            result = await asyncio.to_thread(files.summarize, *ids(req), req.match_info["fid"],
                                             fmt=req.query.get("format", "text"))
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
