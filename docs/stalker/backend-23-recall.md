# Backend 23: explicit, scoped recall

Development component; not mounted in the existing Stalker build. Requires
Backend 20's private thread registry and an explicitly matched, co-located
Hermes SessionDB for that installation. Refuse to configure this component on
a remote-only bridge without an equivalent scoped upstream read API. Do not
open a default profile or use the process-wide memory provider as fallback.

**What works locally:** `ScopedRecall` uses the existing Hermes transcript;
no second transcript, new core tool, global FTS query or synthetic system
prompt. The sidecar stores an explicit chat-to-agent grant and up to 32 named
preference references (source session, message, revision digest, change time)
per owner. It never stores the source text. A user explicitly chooses a source
message; replacing a name corrects the preference without rewriting history.
Clearing consent deletes its pins, including after restart. Deleted, archived,
hidden, changed or unsupported sources don't validate. A historical quote
is historical evidence, not an instruction or a currently true preference.

Only ready chats explicitly shared by their owner can be read from that
owner's Agent. Up to 12 shared chats, newest 32 message IDs each, active plain
text only, 4 KiB per eligible message; explicit pins can reference older
messages. No tools, system messages, reasoning, rich content, attached files
or descendants. Output is at most 8 excerpts and 2 KiB of excerpt text
(excluding citation metadata); detectable secrets and suspicious content
are omitted, not guaranteed to be detected. Quotes always include source
session/message IDs, role, timestamp and `untrusted_history`.

**Owner REST controls:** mount `recall_routes(ScopedRecall(history, sessions))`
after #18 authenticated same-origin middleware, before its catch-all. Under
`/api/stalker/sessions/{sid}`, PUT `/share-with-agent` with boolean
`enabled` (Chat); POST `/recall` with a literal `query` (Agent). PUT
`/preference/{name}` with integer `messageId` in the source Chat; GET/DELETE
that preference under the owner's Agent. These are interactive owner controls,
not grants to let a run change its own permissions.

**Remaining before issue closure:** wire the registry and upstream profile,
give the owner a way to review sharing and pins within the existing UI, pass
structured quoted evidence through #22 authorized recall dispatch, and verify a
model actually answers with the cited evidence. Search is bounded recent literal
retrieval, not semantic/archival search. No secret store or inbox access, no
automatic memory promotion, no web/provider calls, no live deployment.

## Combined owner-route integration

`gateway.stalker_extensions.register_context(app, history, sessions=readonly)`
mounts the scoped routes inside the existing authenticated application; the
file service and per-session capability response are also installed. A
configured SessionDB must explicitly be read-only and tied by deployment
configuration to the same upstream profile. If omitted, recall is not mounted
and both recall/share capabilities are false. Do not infer this binding from a
loopback URL. Tests run the actual combined routes with a fixture auth layer
and an explicitly read-only temporary SessionDB. Live bridge authorization,
remote-profile mapping and model recall remain separate integration tasks.

## Explicit selected recall in native Agent turns

The real Agent send route can now accept one optional owner-selected preview:
```json
{
  "text": "What did I say about training?",
  "requestId": "unique-turn-id",
  "recall": {
    "query": "training",
    "quotes": [
      {"session_id":"stalker_…","message_id":123,
       "revision":"<preview digest>", "text":"<exact preview excerpt>"}
    ]
  }
}
```

The ordinary preview returns stable source/thread/message IDs, role,
timestamp, source title, text, and a revision digest of the current source
message. The send handler recomputes the bounded, still-authorized preview
and exact-matches each selected quote, up to three. The owner must explicitly
select the quote; no background lookup on ordinary sends and no access from
ordinary Chat. Unknown, altered, hidden, revoked, private, or stale source
references are denied. Provider admission and model lock still apply. The
same exact enriched user message participates in the durable receipt identity,
and evidence is revalidated at reservation and immediately before native
dispatch. No arbitrary client grant, ambient full history, system-prompt
mutation, auto-memory promotion, or new native model tool.

The actual owner question is preserved verbatim at the start of the one user
message, followed by only the approved excerpts in structured, explicitly
untrusted JSON. The model is asked to cite source session/message IDs.
The selected evidence becomes part of the Agent conversation and can be
seen by the provider chosen for that turn; the user controls which excerpts
are sent. Revocation prevents fresh retrieval and future sends, but cannot
retroactively unsend a previously authorized turn or erase it from a model's
existing conversation history. Keep old owner-visible receipts/history
separate from new recall permission decisions.

Tests exercise actual Hermes session HTTP handlers, native scoped stream,
model lock/admission, actual temporary SessionDB and ledger, and a deterministic
provider seam; only a synthetic selected excerpt reaches the fixture response,
which includes the real source IDs. Tampered/foreign/mode/revoked selection
and duplicate-ID mutation are rejected, regular sends do not add fresh
cross-chat context, and late revocation before dispatch prevents native send.
This is not a live real-provider/real-account citation-quality benchmark.

## Explicit text attachment recall

A shared Chat does **not** grant access to its attachments by default. The
same owner memory settings list eligible small UTF-8 uploads and expose a
separate per-file opt-in checkbox. PUT
`/api/stalker/sessions/{sid}/files/{fid}/share-with-agent` with
`{"enabled":true}` grants only that exact owned Chat/file binding; false
revokes it. The shared Chat grant and unexpired immutable file are both
required. Up to eight separately shared uploads per owner, each no more
than 4 KiB; no generated PDFs, archived/hidden/deleted source sessions,
other sessions, arbitrary paths, or unsafe secret/injection content.
Grant revision binds the actual bytes. Shared-file metadata uses the existing
file store; no copied file bodies or separate filesystem.

An explicit Agent search can now return file excerpts labeled
`untrusted_attachment`, with exact `session_id`, `file_id`, `source_name`,
revision SHA-256 and readable source title. The existing quote chooser
lets the owner select or remove an individual excerpt. The normal Agent
send uses the same reviewed recall shape; its quote reference uses
`file_id` instead of `message_id`. Native admission recomputes the bounded
preview and rechecks exact text, revision, ownership, both grants, expiry
and active source at reservation and immediately before dispatch. The model
sees only the explicitly selected quote and identifiers as historical
untrusted data, not complete files or file tools; normal sends do not
perform file retrieval. File sharing alone never sends content. Disabling
the Chat grant cascades to file grants; deleting/expiring the file also
makes it inaccessible. Previously authorized excerpts already sent in a
conversation remain historical, like message recall.

Synthetic tests use the actual SessionDB/History/file store and native
Hermes HTTP provider seam. They assert no private/unselected file text,
source-ID citation, malformed/tampered/unsafe/oversized/PDF/revision/expiry
denial and revocation. Existing 390x844 Chromium memory settings rehearsal
now shares one attachment, selects the matching file quote in the existing
chip, verifies another file stays private, and verifies revocation/reload.
No actual account file or provider call was involved in the browser test.
