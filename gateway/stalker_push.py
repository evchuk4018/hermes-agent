"""Local private subscription/outbox state for a future verified push sender.

No network requests, Web Push transport, service-worker registration, VAPID
generation, account connection, or browser permission prompt. The actual
production feature remains unavailable. Trusted first-party opt-in must be
bound to the authenticated Agent session; model text never calls these APIs.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import base64
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import ec

from gateway.stalker_activity import AgentScope, _now, _quiet

MAX_DEVICES = 8
MAX_DEVICE_RECORDS = 64
MAX_DELIVERIES = 10_000


@dataclass(frozen=True)
class Delivery:
    reservation: str
    device: str
    notice: int
    payload: dict
    subscription: dict = field(repr=False)


def _bytes(value, size):
    if (
        not isinstance(value, str)
        or len(value) > 128
        or not re.fullmatch(r"[A-Za-z0-9_-]+", value)
    ):
        raise ValueError("Invalid subscription key")
    raw = base64.urlsafe_b64decode(value + "=" * ((-len(value)) % 4))
    if len(raw) != size:
        raise ValueError("Invalid subscription key size")
    return raw


class PushStore:
    def __init__(
        self, path, *, encryption_key: bytes, allowed_hosts: set[str], history
    ):
        self.path = Path(path).absolute()
        self.history = history
        if not allowed_hosts or any(
            not re.fullmatch(r"[a-z0-9.-]+", h) for h in allowed_hosts
        ):
            raise ValueError("Configure exact trusted endpoint hosts")
        self.hosts = frozenset(allowed_hosts)
        self.crypto = Fernet(
            encryption_key
        )  # library-provided authenticated encryption
        folder = self.path.parent
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = folder.lstat()
        if (
            folder.resolve() != folder
            or not stat.S_ISDIR(info.st_mode)
            or (
                os.name == "posix"
                and (info.st_uid != os.getuid() or info.st_mode & 0o077)
            )
        ):
            raise ValueError("Require owner-only push storage directory")
        fd = os.open(
            self.path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600
        )
        try:
            info = os.fstat(fd)
            if (
                self.path.resolve() != self.path
                or not stat.S_ISREG(info.st_mode)
                or (
                    os.name == "posix"
                    and (info.st_uid != os.getuid() or info.st_mode & 0o077)
                )
            ):
                raise ValueError("Require owner-only push storage file")
        finally:
            os.close(fd)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS devices(
                  owner TEXT,session TEXT,device TEXT,endpoint_hash TEXT,secret BLOB,active INTEGER,
                  PRIMARY KEY(owner,session,device), UNIQUE(owner,session,endpoint_hash));
                CREATE TABLE IF NOT EXISTS delivery(
                  owner TEXT,session TEXT,device TEXT,notice INTEGER,activity TEXT,
                  state TEXT,reservation TEXT UNIQUE,
                  PRIMARY KEY(owner,session,device,notice));
            """)

    @property
    def ready(self):
        """No verified transport or live subscription route exists."""
        return False

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _scope(self, scope):
        if not isinstance(scope, AgentScope):
            raise PermissionError("Missing Agent session")
        scope.check()
        self.history.require(scope.owner, scope.session, "agent")
        return scope.owner, scope.session

    def _subscription(self, value):
        if not isinstance(value, dict) or set(value) != {"endpoint", "keys"}:
            raise ValueError("Invalid subscription")
        endpoint = value["endpoint"]
        keys = value["keys"]
        if (
            not isinstance(endpoint, str)
            or not 1 <= len(endpoint) <= 2048
            or any(ord(c) < 33 or ord(c) > 126 for c in endpoint)
        ):
            raise ValueError("Invalid endpoint")
        if not isinstance(keys, dict) or set(keys) != {"p256dh", "auth"}:
            raise ValueError("Invalid subscription keys")
        url = urlsplit(endpoint)
        if (
            url.scheme != "https"
            or url.hostname not in self.hosts
            or url.username
            or url.password
            or url.port not in (None, 443)
            or not url.path
            or url.path == "/"
            or url.query
            or url.fragment
            or "\\" in endpoint
        ):
            raise ValueError("Endpoint not in approved allowlist")
        # Validate actual P-256 SEC1 public point using cryptography.
        ec.EllipticCurvePublicKey.from_encoded_point(
            ec.SECP256R1(), _bytes(keys["p256dh"], 65)
        )
        _bytes(keys["auth"], 16)
        return {
            "endpoint": endpoint,
            "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
        }

    @staticmethod
    def _device(id):
        if not isinstance(id, str) or str(UUID(id)) != id:
            raise ValueError("Invalid device ID")
        return id

    def enroll(self, scope, device, subscription, *, explicit_opt_in=False):
        key = self._scope(scope)
        if explicit_opt_in is not True:
            raise PermissionError("Explicit first-party opt-in required")
        device = self._device(device)
        subscription = self._subscription(subscription)
        endpoint_hash = sha256(subscription["endpoint"].encode()).hexdigest()
        sealed = self.crypto.encrypt(json.dumps(subscription, sort_keys=True).encode())
        with self.db() as db:
            previous = db.execute(
                "SELECT active,endpoint_hash FROM devices WHERE owner=? AND session=? AND device=?",
                (*key, device),
            ).fetchone()
            if previous and previous["endpoint_hash"] != endpoint_hash:
                raise ValueError("Revoke old device and choose a new device ID")
            if (
                not previous
                and db.execute(
                    "SELECT count(*) FROM devices WHERE owner=? AND session=?", key
                ).fetchone()[0]
                >= MAX_DEVICE_RECORDS
            ):
                raise ValueError("Device history limit reached")
            if not previous or not previous["active"]:
                n = db.execute(
                    "SELECT count(*) FROM devices WHERE owner=? AND session=? AND active=1",
                    key,
                ).fetchone()[0]
                if n >= MAX_DEVICES:
                    raise ValueError("Device limit reached")
            try:
                db.execute(
                    "INSERT INTO devices VALUES(?,?,?,?,?,1) ON CONFLICT(owner,session,device) "
                    "DO UPDATE SET secret=excluded.secret,active=1",
                    (*key, device, endpoint_hash, sealed),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Subscription already attached to a device") from exc

    def list_devices(self, scope):
        key = self._scope(scope)
        with self.db() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT device,active FROM devices WHERE owner=? AND session=?", key
                )
            ]

    @staticmethod
    def _revoke(db, key, device):
        # Do not erase historical delivery tombstones. Remove encrypted key
        # material immediately and cancel anything not already claimed.
        db.execute(
            "UPDATE devices SET secret=NULL,active=0 WHERE owner=? AND session=? AND device=?",
            (*key, device),
        )
        db.execute(
            "UPDATE delivery SET state='canceled' WHERE owner=? AND session=? AND device=? AND state='queued'",
            (*key, device),
        )

    def revoke(self, scope, device):
        key = self._scope(scope)
        with self.db() as db:
            self._revoke(db, key, self._device(device))

    @staticmethod
    def _released(activity, scope, notice):
        if type(notice) is not int or not 1 <= notice < 2**63:
            raise ValueError("Invalid notification ID")
        # Exact existing inbox membership and local quiet-hours rule. No
        # model-generated content, and no new notification inferred here.
        with activity.db() as db:
            row = db.execute(
                "SELECT t.id,t.state,t.spec FROM inbox i JOIN notice n ON n.seq=i.notice_id "
                "JOIN topic t ON t.id=n.topic WHERE i.seq=? AND t.owner=? AND t.session=?",
                (notice, scope.owner, scope.session),
            ).fetchone()
        if not row or row["state"] == "canceled":
            return None
        spec = json.loads(row["spec"])
        if _quiet(_now(), spec["zone"], spec["start"], spec["end"]):
            return None
        return row["id"]

    def enqueue(self, scope, activity, notice):
        key = self._scope(scope)
        activity_id = self._released(activity, scope, notice)
        if activity_id is None:
            return 0
        with self.db() as db:
            n = 0
            for row in db.execute(
                "SELECT device FROM devices WHERE owner=? AND session=? AND active=1",
                key,
            ):
                device = row["device"]
                count = db.execute(
                    "SELECT count(*) FROM delivery WHERE owner=? AND session=? AND device=?",
                    (*key, device),
                ).fetchone()[0]
                if count >= MAX_DELIVERIES:
                    continue
                n += db.execute(
                    "INSERT OR IGNORE INTO delivery VALUES(?,?,?,?,?,'queued',NULL)",
                    (*key, device, notice, activity_id),
                ).rowcount
            return n

    def claim(self, scope, activity, device, notice):
        """Reserve one generic payload for the future trusted private sender.

        No automatic retry after a crash/uncertain receipt. A future dispatcher
        must recheck active consent immediately before transport, synchronize
        revocation against in-flight work, and enforce DNS/redirect/network policy.
        """
        key = self._scope(scope)
        device = self._device(device)
        aid = self._released(activity, scope, notice)
        if aid is None:
            return None
        with self.db() as db:
            row = db.execute(
                "SELECT p.secret FROM delivery d JOIN devices p USING(owner,session,device) "
                "WHERE d.owner=? AND d.session=? AND d.device=? AND d.notice=? AND "
                "d.activity=? AND d.state='queued' AND p.active=1",
                (*key, device, notice, aid),
            ).fetchone()
            if not row:
                return None
            details = self._subscription(json.loads(self.crypto.decrypt(row["secret"])))
            reservation = uuid4().hex
            db.execute(
                "UPDATE delivery SET state='claimed',reservation=? WHERE owner=? AND session=? AND device=? AND notice=?",
                (reservation, *key, device, notice),
            )
            return Delivery(
                reservation,
                device,
                notice,
                {"version": 1, "activity": aid, "notice": notice},
                details,
            )

    def finish(self, scope, delivery, outcome):
        key = self._scope(scope)
        if outcome not in ("delivered", "failed", "unknown", "expired"):
            raise ValueError("Invalid confirmed delivery outcome")
        with self.db() as db:
            changed = db.execute(
                "UPDATE delivery SET state=? WHERE owner=? AND session=? AND device=? AND notice=? "
                "AND reservation=? AND state='claimed'",
                (outcome, *key, delivery.device, delivery.notice, delivery.reservation),
            ).rowcount
            if changed and outcome == "expired":
                self._revoke(db, key, delivery.device)
            return bool(changed)

    def recover(self, *, sender_stopped=False):
        if sender_stopped is not True:
            raise ValueError("Confirm the private sender is stopped")
        with self.db() as db:
            return db.execute(
                "UPDATE delivery SET state='unknown' WHERE state='claimed'"
            ).rowcount
