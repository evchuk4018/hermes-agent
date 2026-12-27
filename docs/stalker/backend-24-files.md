# Backend 24: scoped text files, artifacts and source projection

Development component, not deployed. To integrate, register
`file_routes(TextFiles(history))` on #18's authenticated, origin-checked app,
before its static catch-all. The caller must never accept an owner supplied
by the request body, and an agent tool additionally needs the session/run
authorization from #22. Neither service opens a path supplied by a user.

- POST `/api/stalker/sessions/{sid}/files` with raw UTF-8 `text/plain` and
  `X-Stalker-Filename` (one plain ASCII .txt filename). Unsupported or encoded
  content is rejected. Byte limit enforced while reading. GET or DELETE
  `/api/stalker/sessions/{sid}/files/{id}` on the same owned, ready session;
  owner auth and session match are required even with a valid file ID.
  Responses download as attachments, not rendered HTML. No HTML/SVG/PDF preview.
- POST `/api/stalker/sessions/{sid}/files/{id}/summary` computes real line,
  word, character and byte counts locally and returns a downloadable .txt artifact.
  The operation is fixed, deterministic, and does not interpret the content.
- `TextFiles.save(..., kind="artifact")` stores actual output bytes and returns
  an opaque ID, size, type and expiry. Max 256 KiB per file, 2 MiB and 32 files
  per owner, including artifacts. Same-registry FK cleanup on thread deletion.
  Files are unreadable after seven days. Call `expire()` from maintenance for
  physical row cleanup even when idle; uploads also sweep expired rows. SQLite
  row deletion isn't a promise of forensic erasure or backup deletion.
- `citations()` projects the existing Hermes WebSearchProvider success/result
  shape into at most five title/HTTPS-link pairs labeled untrusted. No result
  descriptions, commands, credential-bearing query strings, provider error
  details or fetched contents are forwarded. It does not make a network request
  and isn't an SSRF guard for a future fetcher.

**Not supported yet:** PDF parsing/generation, cross-session file grants,
provisioned isolated Python with CPU, time, memory, disk and network policy,
cancellation, provider-backed search, explicit-query approval and UI streaming
cards. Never substitute host Python, host shell, an unconfined Docker mount or
an implicit search provider. Local tests verify real bytes with aiohttp and a
real temporary registry. Search output is an explicitly synthetic provider
fixture; no external requests, code execution worker, keys or paid calls.
