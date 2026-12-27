"""Private operator configuration and exact MCP read admission.

Hermes MCP's generic registry has neither an independently verified account ACL
nor a stable authenticated connection handle. A registry name and readOnlyHint
are not proof of authorization. Production MCP activation therefore remains
fail-closed until a provider-specific verifier exists. The same admission
policy can be exercised against a genuinely isolated deterministic fixture.
"""
from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
from types import MappingProxyType

from gateway.stalker_connectors import ConnectorGate, Grant
from gateway.stalker_tool_guard import Refused
from hermes_cli.stalker_private_storage import private_sqlite_path
from tools.registry import ToolRegistry


_NAMES = {
    "gmail": ("mcp_gmail_get_message", "message_id"),
    "drive": ("mcp_drive_get_file", "file_id"),
    "github": ("mcp_github_get_issue", "issue_ref"),
}
_ID = re.compile(r"[A-Za-z0-9_-]{1,96}\Z", re.ASCII)


@dataclass(frozen=True)
class OperatorSpec:
    owner: str
    connector: str
    account: str
    transport: str
    records: frozenset[str]
    queries: tuple[tuple[str, tuple[str, ...]], ...]

    @classmethod
    def parse(cls, value):
        if (not isinstance(value, dict) or set(value) != {
                "owner", "connector", "account", "transport", "records", "queries"}
                or not all(isinstance(value[k], str) and _ID.fullmatch(value[k])
                           for k in ("owner", "connector", "account"))
                or value["connector"] not in _NAMES
                or value["transport"] not in ("fixture", "native-mcp")):
            raise Refused()
        records, queries = value["records"], value["queries"]
        if (not isinstance(records, list) or not 1 <= len(records) <= 32 or
                not all(isinstance(x, str) and _ID.fullmatch(x) for x in records)
                or len(set(records)) != len(records) or not isinstance(queries, dict)
                or len(queries) > 16):
            raise Refused()
        for query, ids in queries.items():
            if (not isinstance(query, str) or not 1 <= len(query) <= 200
                    or any(ord(c) < 32 for c in query) or not isinstance(ids, list)
                    or not ids or not all(isinstance(x, str) and x in records for x in ids)
                    or len(set(ids)) != len(ids)):
                raise Refused()
        return cls(value["owner"], value["connector"], value["account"],
                   value["transport"], frozenset(records),
                   tuple(sorted((q, tuple(ids)) for q, ids in queries.items())))


def load_operator_config(path):
    """Disabled if missing, strict schema, private operator-owned file only."""
    path = Path(path).absolute()
    if path.resolve(strict=False) != path:
        raise Refused()
    try:
        info = path.lstat()
    except FileNotFoundError:
        return ()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 32768
            or (os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077
                or path.parent.lstat().st_uid != os.getuid()
                or path.parent.lstat().st_mode & 0o077))):
        raise Refused()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as fh:
            if os.fstat(fh.fileno()) != info:
                raise Refused()
            raw = fh.read(32769)
        if len(raw) > 32768:
            raise Refused()
        config = json.loads(raw)
        if (not isinstance(config, dict) or set(config) != {"enabled", "connections"}
                or type(config["enabled"]) is not bool or not isinstance(config["connections"], list)
                or len(config["connections"]) > 16):
            raise Refused()
        specs = tuple(OperatorSpec.parse(entry) for entry in config["connections"])
        ids = {(s.owner, s.connector) for s in specs}
        if len(ids) != len(specs):
            raise Refused()
        return specs if config["enabled"] else ()
    except (OSError, ValueError, TypeError, RecursionError):
        raise Refused() from None


class FixtureConnection:
    """An isolated local test account. No caller-supplied registry or handler."""

    def __init__(self, owner, connector, account, records):
        if connector not in _NAMES or not isinstance(records, dict):
            raise Refused()
        self.owner, self.connector, self.account = owner, connector, account
        self.records = MappingProxyType(dict(records))
        if not all(isinstance(k, str) and _ID.fullmatch(k) and isinstance(v, str)
                   for k, v in self.records.items()):
            raise Refused()
        self.calls = []
        self.connected = True
        name, parameter = _NAMES[connector]
        self.registry = ToolRegistry()

        def handler(args, **kwargs):
            if not self.connected or set(args) != {parameter} or args[parameter] not in self.records:
                raise Refused()
            ident = args[parameter]
            self.calls.append(ident)
            return json.dumps({"id": ident, "text": self.records[ident]})

        self.registry.register(name, "mcp-" + connector, {
            "name": name, "description": "Private deterministic MCP read fixture",
            "parameters": {"type": "object", "properties": {parameter: {"type": "string"}},
                           "required": [parameter], "additionalProperties": False},
        }, handler)
        self.entry = self.registry.get_entry(name)

    def disconnect(self):
        self.connected = False


class OperatorConnectorAdmission:
    """One config snapshot; only verified isolated fixture bindings can attach."""
    def __init__(self, engine, ledger, specs, audit_path):
        if not all(isinstance(s, OperatorSpec) for s in specs):
            raise Refused()
        self.engine, self.ledger = engine, ledger
        self._specs = {(s.owner, s.connector): s for s in specs}
        self._active = {}
        self._mutex = threading.RLock()
        self.path = private_sqlite_path(audit_path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS operator_audit (
                       owner TEXT, connector TEXT, event TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)""")

    def _log(self, owner, connector, event):
        owner = owner if isinstance(owner, str) and _ID.fullmatch(owner) else "invalid"
        connector = connector if connector in _NAMES else "invalid"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO operator_audit(owner,connector,event) VALUES (?,?,?)",
                       (owner, connector, event))

    def status(self, owner, connector):
        spec = self._specs.get((owner, connector))
        if spec is None:
            return "disabled"
        if spec.transport == "native-mcp":
            return "provider_verification_required"
        if (owner, connector) not in self._active:
            return "disconnected"
        return "fixture_connected"

    def connect(self, owner, connector, connection):
        """Only trusted operator path, not a browser or model-facing method."""
        with self._mutex:
            spec = self._specs.get((owner, connector))
            # Do not accept annotation claims or arbitrary native registries:
            # no live provider verification contract exists yet.
            if (spec is None or spec.transport != "fixture" or type(connection) is not FixtureConnection
                    or not connection.connected or
                    (connection.owner, connection.connector, connection.account) != (
                     spec.owner, spec.connector, spec.account)
                    or frozenset(connection.records) != spec.records
                    or connection.registry.get_entry(_NAMES[connector][0]) is not connection.entry):
                self._log(owner, connector, "admission_denied")
                raise Refused()
            active = self._active.get((owner, connector))
            if active and active[1] is connection:
                raise Refused()
            self.revoke(owner, connector)
            gate = ConnectorGate(self.engine, self.ledger, connection.registry)
            gate.connect(Grant.new(owner, connector, spec.records))
            self._active[(owner, connector)] = (gate, connection)
            self._log(owner, connector, "fixture_connected")

    def revoke(self, owner, connector):
        with self._mutex:
            binding = self._active.pop((owner, connector), None)
            if binding:
                gate, conn = binding
                gate.revoke(owner, connector)
                conn.disconnect()
                self._log(owner, connector, "revoked")

    def _gate(self, owner, connector):
        binding = self._active.get((owner, connector))
        if not binding:
            raise Refused()
        gate, conn = binding
        spec = self._specs[(owner, connector)]
        if (not conn.connected or (conn.owner, conn.connector, conn.account) != (
                owner, connector, spec.account) or frozenset(conn.records) != spec.records
                or conn.registry.get_entry(_NAMES[connector][0]) is not conn.entry):
            self.revoke(owner, connector)
            raise Refused()
        return gate

    def plan_query(self, owner, run_id, connector, query):
        """A query aliases a fixed reviewed record subset; no search RPC."""
        with self._mutex:
            gate = self._gate(owner, connector)
            gate._scope(owner, run_id)
            if not isinstance(query, str):
                raise Refused()
            ids = dict(self._specs[(owner, connector)].queries).get(query)
            if ids is None:
                raise Refused()
            return {"records": ids, "requires_individual_read_approval": True, "fixture": True}

    def prepare(self, owner, run_id, connector, record):
        with self._mutex:
            return self._gate(owner, connector).prepare(owner, run_id, connector, record)

    def decide(self, owner, run_id, connector, request_id, choice):
        with self._mutex:
            return self._gate(owner, connector).decide(owner, run_id, request_id, choice)

    def invoke(self, owner, run_id, connector, request_id):
        with self._mutex:
            return self._gate(owner, connector).invoke(owner, run_id, request_id)
