# Operator-configured exact connector admission (#26)

The private server-side `OperatorConnectorAdmission` wraps the existing
`ConnectorGate` and its exact action ledger. The operator may supply a
private owner-only JSON manifest, with no credential, endpoint or executable
fields. Missing or disabled manifests grant nothing. The parser rejects
unknown fields, duplicate owner/connector bindings, out-of-allowlist query
records, unsafe file permissions and symlinks. Each connection is tied to a
single owner, exact connector name, opaque account binding, and explicit
record list. Query aliases map a fixed reviewed string to a subset of those
records. They do not execute a search; each record read still needs a distinct
one-time owner decision.

Example synthetic configuration:

```json
{"enabled":true,"connections":[{"owner":"owner","connector":"gmail","account":"fixture-account","transport":"fixture","records":["record-a"],"queries":{"review-list":["record-a"]}}]}
```

Only the deterministic `FixtureConnection` implementation is admissible
today. It builds a private native Hermes ToolRegistry with one exact read
schema, no externally supplied handler, and an account fixture containing
exactly the configured record set. Tests cover Gmail, Drive and GitHub fixture
reads, account/scope mismatch, Chat denial, arbitrary query rejection,
one-shot owner approval and revocation. Connection admission/revocation events
are logged without record/query or credential contents. No connector setup or
dispatch route is mounted.

**Native MCP remains disabled even if an operator manifest asks for it.**
Hermes' native MCP handler resolves its server connection dynamically;
a registered MCP tool name, server-provided schema, and read-only hint do not
establish a verified provider account ACL, credential scope, or stable
transport/session identity. Those are independently necessary before this
policy can admit a real MCP provider; no claim from a model, registry name,
or tool annotation is sufficient. Implement provider-specific attestation
using an explicitly authorized test account, pinned provider identity,
least-privilege scoped token, limited operation schemas, proper query/record
ACL checks at that provider and revocation/timeout handling. Do not turn a
fixture into a production connection just by changing configuration.
