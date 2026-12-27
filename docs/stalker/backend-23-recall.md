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
