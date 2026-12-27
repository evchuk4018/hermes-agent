"""Private, offline Stalker + Hermes state snapshot/restore staging.

Not a runtime service or automatic rollback. The operator must stop all
writers on both the edge and profile before capture, and must provision new
empty private directories on restore. Old approval decisions and stale jobs
are never activated by this module. No provider config, auth, or credentials
are copied. Keep archives containing personal session history private.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile

from hermes_cli.backup import _safe_copy_db
from hermes_cli.stalker_permissions import ApprovalLedger, Scope

_REQUIRED = frozenset({"edge/history.db", "profile/state.db"})
_OPTIONAL = frozenset({
    "edge/approvals.db",  # legacy edge-owned decisions
    "profile/stalker/native-approvals.db",
    "profile/stalker/native-admission.db",
    "profile/stalker/activity.db",
    "profile/cron/jobs.json",
    "profile/cron/executions.db",
    "profile/scripts/stalker-reminder-v1.py",
    "profile/memory_store.db",
})
_MAX_FILES = 120
_MAX_BYTES = 4 * 1024**3


def _private_directory(path):
    path = Path(path)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or path.resolve() != path.absolute():
        raise ValueError("Use a real, non-symlink directory")
    if os.name == "posix" and (st.st_uid != os.getuid() or st.st_mode & 0o077):
        raise ValueError("Use owner-only directories (0700)")
    return path


def _allowed(key):
    if key in _REQUIRED | _OPTIONAL:
        return True
    parts = key.split("/")
    return (
        len(parts) == 3
        and parts[:2] == ["profile", "memories"]
        and parts[-1] in {"MEMORY.md", "USER.md"}
    )


def _regular(path):
    p = Path(path)
    if p.resolve() != p.absolute() or not stat.S_ISREG(p.lstat().st_mode):
        raise ValueError("State inputs must be regular, non-symlink files")
    return p


def _digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda: f.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


@contextmanager
def _new_tree(dest):
    dest = Path(dest).absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Refusing to replace existing state")
    _private_directory(dest.parent)
    # Staging and atomic rename use the same filesystem. A partial/failed
    # restore is never published at the requested destination.
    with tempfile.TemporaryDirectory(prefix=".stalker-stage-", dir=dest.parent) as temp:
        root = Path(temp) / "tree"
        root.mkdir(mode=0o700)
        yield root
        if dest.exists() or dest.is_symlink():
            raise FileExistsError("Destination appeared during staging")
        root.rename(dest)


def _file_copy(src, dst, *, database):
    _regular(src)
    dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    dst.touch(mode=0o600, exist_ok=False)
    if database:
        if not _safe_copy_db(src, dst):
            raise ValueError("Could not snapshot a state database")
        with closing(sqlite3.connect(dst)) as db:
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Database integrity check failed")
    else:
        shutil.copyfile(src, dst)
    dst.chmod(0o600)


def _validate_layout(keys):
    if not _REQUIRED <= keys:
        raise ValueError("Required Stalker/Hermes state is missing")
    if (
        "profile/stalker/activity.db" in keys
        and not {
            "profile/cron/jobs.json",
            "profile/cron/executions.db",
            "profile/scripts/stalker-reminder-v1.py",
        }
        <= keys
    ):
        raise ValueError(
            "Activity and its complete native scheduling state are required"
        )


def capture(profile, edge, destination, *, writers_stopped=False):
    """Capture local sensitive state. Caller attests writers are quiesced."""
    if writers_stopped is not True:
        raise ValueError("Stop bridge, ticker, and all Hermes state writers first")
    roots = {
        "profile": _private_directory(Path(profile).absolute()),
        "edge": _private_directory(Path(edge).absolute()),
    }
    inputs = {}
    for key in (
        _REQUIRED
        | _OPTIONAL
        | {"profile/memories/MEMORY.md", "profile/memories/USER.md"}
    ):
        scope, relative = key.split("/", 1)
        p = roots[scope] / relative
        if p.exists() or p.is_symlink():
            inputs[key] = _regular(p)
    _validate_layout(inputs.keys())
    if (
        len(inputs) > _MAX_FILES
        or sum(p.stat().st_size for p in inputs.values()) > _MAX_BYTES
    ):
        raise ValueError("Snapshot size limit exceeded")
    if any(Path(destination).absolute().is_relative_to(r) for r in roots.values()):
        raise ValueError("Snapshot destination must be outside live roots")
    with _new_tree(destination) as stage:
        manifest = {}
        total = 0
        for key, source in sorted(inputs.items()):
            target = stage / key
            _file_copy(source, target, database=key.endswith(".db"))
            size = target.stat().st_size
            total += size
            if total > _MAX_BYTES:
                raise ValueError("Snapshot size limit exceeded")
            manifest[key] = {"bytes": size, "sha256": _digest(target)}
        with (stage / "manifest.json").open("x") as f:
            json.dump({"format": 1, "files": manifest}, f, sort_keys=True)
        (stage / "manifest.json").chmod(0o600)
    return Path(destination)


def _verify(snapshot):
    root = _private_directory(Path(snapshot).absolute())
    manifest_file = _regular(root / "manifest.json")
    if manifest_file.stat().st_size > 64 * 1024:
        raise ValueError("Invalid snapshot manifest")
    manifest = json.loads(manifest_file.read_text())
    if not isinstance(manifest, dict):
        raise ValueError("Invalid snapshot manifest")
    files = manifest.get("files")
    if (
        manifest.get("format") != 1
        or not isinstance(files, dict)
        or not 1 <= len(files) <= _MAX_FILES
    ):
        raise ValueError("Invalid snapshot manifest")
    _validate_layout(files.keys())
    total = 0
    for key, record in files.items():
        if not _allowed(key) or not isinstance(record, dict):
            raise ValueError("Unexpected snapshot member")
        src = _regular(root / key)
        length = src.stat().st_size
        total += length
        if (
            total > _MAX_BYTES
            or length != record.get("bytes")
            or _digest(src) != record.get("sha256")
        ):
            raise ValueError("Snapshot checksum or size mismatch")
    return root, files


def _disarm(root):
    """Restored historical state is read-only evidence until explicitly reviewed."""
    for path in (
        root / "edge/approvals.db",
        root / "profile/stalker/native-approvals.db",
    ):
        if not path.exists():
            continue
        ledger = ApprovalLedger(path)
        with closing(sqlite3.connect(ledger.path)) as db:
            scopes = db.execute(
                "SELECT owner,session_id,run_id,mode FROM approvals UNION "
                "SELECT owner,session_id,run_id,mode FROM model_calls"
            ).fetchall()
        for scope in scopes:
            # Preserve claimed/terminal receipts, revoke usable decisions.
            ledger.cancel(Scope(*scope))

    with closing(sqlite3.connect(root / "edge/history.db")) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "stalker_runs" in tables:
            db.execute(
                "UPDATE stalker_runs SET status='uncertain',revision=revision+1 "
                "WHERE status IN ('accepted','running','stopping')"
            )
        # An old snapshot may predate a user's data-sharing revocation.
        # Preserve the original archive for review; never revive consent.
        if "stalker_recall_grants" in tables:
            db.execute("DELETE FROM stalker_recall_grants")

    job_file = root / "profile/cron/jobs.json"
    if job_file.exists():
        doc = json.loads(job_file.read_text())
        if not isinstance(doc, dict) or not isinstance(doc.get("jobs"), list):
            raise ValueError("Invalid native job store")
        for job in doc["jobs"]:
            # Do not rewind terminal outcomes or erase native dispatch counts.
            if job.get("enabled") or job.get("state") in {
                "scheduled",
                "running",
                "error",
            }:
                job["enabled"] = False
                job["state"] = "paused"
                job["paused_reason"] = "Restored snapshot: operator review required"
        job_file.write_text(json.dumps(doc, indent=2))

    # A pending quiet-hours notice from an old checkpoint must not become
    # a fresh alert just because the restored wall clock is later. Keep
    # native history and already-delivered inbox IDs; suppress deferred notices.
    activity = root / "profile/stalker/activity.db"
    if activity.exists():
        with closing(sqlite3.connect(activity)) as db, db:
            db.execute("UPDATE notice SET visible=-1 WHERE visible=0")
            db.execute(
                "UPDATE topic SET state='paused' "
                "WHERE state IN ('registering','queued','running','failed')"
            )


def stage_restore(snapshot, destination):
    """Verify into new isolated profile + edge directories, never activate them."""
    source, files = _verify(snapshot)
    if Path(destination).absolute().is_relative_to(source):
        raise ValueError("Destination must be outside archive")
    with _new_tree(destination) as stage:
        for key in sorted(files):
            # Copies are themselves verified; a changed archive cannot be
            # substituted between validation and the actual staged restore.
            target = stage / key
            _file_copy(source / key, target, database=False)
            if _digest(target) != files[key]["sha256"]:
                raise ValueError("Snapshot changed during restore")
            if key.endswith(".db"):
                with closing(sqlite3.connect(target)) as db:
                    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                        raise ValueError("Restored database integrity check failed")
        _disarm(stage)
    return Path(destination)


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot = commands.add_parser("capture")
    snapshot.add_argument("--profile", type=Path, required=True)
    snapshot.add_argument("--edge", type=Path, required=True)
    snapshot.add_argument("--destination", type=Path, required=True)
    snapshot.add_argument(
        "--writers-stopped",
        action="store_true",
        required=True,
        help="Explicit operator attestation, not an automated lock",
    )
    restore = commands.add_parser("stage")
    restore.add_argument("--snapshot", type=Path, required=True)
    restore.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "capture":
            capture(
                args.profile,
                args.edge,
                args.destination,
                writers_stopped=args.writers_stopped,
            )
        else:
            stage_restore(args.snapshot, args.destination)
    except (ValueError, OSError, sqlite3.Error):
        parser.exit(
            1,
            "Stalker recovery failed. No new destination published. Inspect private state and manifest.\n",
        )
    print("Private state prepared; no services started.")


if __name__ == "__main__":
    main()
