"""Operator-side isolated runner contract, not a live Stalker tool.

No Docker/socket/filesystem/network/subprocess implementation is provided.
A verified operator adapter must create a held container, inspect its actual
immutable config and kernel limits before releasing stdin, and prove removal.
The public bridge remains unavailable. Fixture engines never execute bytes.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from hashlib import sha256
import re
from typing import AsyncIterator, Protocol

from gateway.stalker_worker_contract import (
    FILE_LIMIT,
    LABEL,
    MEMORY,
    NANO_CPUS,
    PIDS,
    PYTHON,
    PYTHON_ARGS,
    TMPFS,
    UID,
    Sandbox,
)
from hermes_cli.stalker_permissions import Scope

MAX_INPUT = 64 * 1024
MAX_OUTPUT = 64 * 1024
MAX_SECONDS = 10
CLEANUP_SECONDS = 5


class BoundaryError(RuntimeError):
    pass


@dataclass(frozen=True)
class Call:
    scope: Scope
    request: str
    source: bytes = field(repr=False)

    def validate(self):
        if (
            not isinstance(self.scope, Scope)
            or not isinstance(self.request, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", self.request)
            or type(self.source) is not bytes
            or not 1 <= len(self.source) <= MAX_INPUT
            or b"\0" in self.source
        ):
            raise ValueError("Invalid exact worker request")
        self.source.decode("utf-8", "strict")

    @property
    def fingerprint(self):
        return sha256(self.source).hexdigest()


@dataclass(frozen=True)
class KernelReadback:
    """Only from independent host kernel checks, never request/config flags."""

    container: str
    uid: int
    caps: int
    no_new_privileges: bool
    seccomp_filter: bool
    isolated_namespaces: bool
    private_user_namespace: bool
    network_interfaces: tuple[str, ...]
    memory_bytes: int
    swap_bytes: int
    cpu_nanos: int
    pids: int
    root_readonly: bool
    tmpfs_bytes: int
    tmpfs_flags: frozenset[str]
    host_mounts: tuple[str, ...]


class OperatorEngine(Protocol):
    async def create(self, sandbox: Sandbox) -> str: ...
    async def inspect(self, container: str) -> dict: ...
    async def start_held(self, container: str) -> None: ...
    async def kernel_readback(self, container: str) -> KernelReadback: ...
    async def write_stdin_and_close(self, container: str, source: bytes) -> None: ...
    def output(self, container: str) -> AsyncIterator[bytes]: ...
    async def exit_status(self, container: str) -> int: ...
    async def cancel_remove_and_verify(
        self, sandbox: Sandbox, container: str | None
    ) -> bool:
        """Verify exact operator random name/ticket and image. Handle unknown
        create receipt by label; kill entire container and prove absence.
        """
        ...


class ApprovalGate(Protocol):
    async def claim(self, scope: Scope, request: str, source_sha256: str) -> bool:
        """Actual owner/run/exact-source authorization, durable one-shot claim."""
        ...


@dataclass(frozen=True)
class Outcome:
    status: str
    output: bytes = field(default=b"", repr=False)


def verify_inspect(
    spec: Sandbox, container: str, doc: dict, approved_env: tuple[str, ...]
):
    """Structural actual Docker readback; insufficient alone."""
    try:
        c, h, s = doc["Config"], doc["HostConfig"], doc["State"]
        tmp = h["Tmpfs"]
        tmpopts = set(tmp["/tmp"].split(","))
        expected = {"rw", "noexec", "nosuid", "nodev"}
        sizes = {"size=16m", f"size={TMPFS}"}
        ulimits = {r["Name"]: (r["Soft"], r["Hard"]) for r in h["Ulimits"]}
        security = set(h["SecurityOpt"])
        checks = (
            doc["Id"] == container,
            doc["Name"] == "/" + spec.name,
            doc["Image"] == spec.image,
            c["Labels"].get(LABEL) == spec.ticket,
            c["User"] == f"{UID}:{UID}",
            c["Entrypoint"] == [PYTHON],
            c["Cmd"] == list(PYTHON_ARGS),
            c["OpenStdin"] is True,
            c["Tty"] is False,
            sorted(c["Env"]) == sorted(approved_env),
            not c.get("Volumes"),
            s["Running"] is False,
            c["WorkingDir"] == "/tmp",
            h["AutoRemove"] is True,
            h["RestartPolicy"]["Name"] in ("no", ""),
            h["NetworkMode"] == "none",
            h["IpcMode"] == "none",
            h["ReadonlyRootfs"] is True,
            h["Privileged"] is False,
            set(h["CapDrop"]) == {"ALL"},
            not h.get("CapAdd"),
            security
            in (
                {"no-new-privileges"},
                {"no-new-privileges=true"},
                {"no-new-privileges:true"},
            ),
            not h.get("Binds"),
            not h.get("Mounts"),
            not h.get("VolumesFrom"),
            not h.get("Devices"),
            not h.get("DeviceRequests"),
            not h.get("DeviceCgroupRules"),
            not h.get("PortBindings"),
            h.get("PublishAllPorts") is False,
            not h.get("Links"),
            not h.get("ExtraHosts"),
            not h.get("PidMode"),
            h.get("UsernsMode") != "host",
            h.get("UTSMode") != "host",
            not doc["Mounts"],
            set(tmp) == {"/tmp"},
            tmpopts - sizes == expected,
            len(tmpopts & sizes) == 1,
            h["Memory"] == MEMORY,
            h["MemorySwap"] == MEMORY,
            h["NanoCpus"] == NANO_CPUS,
            h["PidsLimit"] == PIDS,
            h["LogConfig"]["Type"] == "none",
            h["Init"] is True,
            ulimits
            == {"nofile": (32, 32), "core": (0, 0), "fsize": (FILE_LIMIT, FILE_LIMIT)},
        )
        if not all(checks):
            raise BoundaryError("Unverified container configuration")
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BoundaryError("Incomplete container configuration") from None


def verify_kernel(container: str, proof: KernelReadback):
    if not isinstance(proof, KernelReadback):
        raise BoundaryError("Incomplete kernel isolation proof")
    checks = (
        proof.container == container,
        proof.uid == UID,
        proof.caps == 0,
        proof.no_new_privileges is True,
        proof.seccomp_filter is True,
        proof.isolated_namespaces is True,
        proof.private_user_namespace is True,
        set(proof.network_interfaces) == {"lo"},
        type(proof.memory_bytes) is int and 0 < proof.memory_bytes <= MEMORY,
        type(proof.swap_bytes) is int and proof.swap_bytes == 0,
        type(proof.cpu_nanos) is int and 0 < proof.cpu_nanos <= NANO_CPUS,
        type(proof.pids) is int and 0 < proof.pids <= PIDS,
        proof.root_readonly is True,
        type(proof.tmpfs_bytes) is int and 0 < proof.tmpfs_bytes <= TMPFS,
        {"noexec", "nosuid", "nodev"} <= proof.tmpfs_flags,
        not proof.host_mounts,
    )
    if not all(checks):
        raise BoundaryError("Unverified kernel isolation")


def _validated_environment(env):
    safe = {
        "PATH",
        "LANG",
        "LC_ALL",
        "GPG_KEY",
        "PYTHON_VERSION",
        "PYTHON_SHA256",
        "PYTHON_SETUPTOOLS_VERSION",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONUNBUFFERED",
    }
    if not isinstance(env, tuple) or len(env) > len(safe):
        raise ValueError("Review the immutable image environment")
    names = []
    for value in env:
        if not isinstance(value, str) or len(value) > 1024 or "=" not in value:
            raise ValueError("Invalid image environment")
        name = value.split("=", 1)[0]
        if name not in safe or name in names:
            raise ValueError("Refuse unexpected worker environment")
        names.append(name)
    return env


class OperatorBroker:
    """One bounded job at a time; no concrete production engine is shipped.

    Instantiate only in operator-owned adapter code or synthetic tests.
    The actual Stalker route never constructs this class; ready is False
    until a real provisioning/release path has been independently verified.
    """

    def __init__(
        self,
        *,
        image: str,
        approved_environment: tuple[str, ...],
        engine: OperatorEngine,
        approval: ApprovalGate,
    ):
        self.image = Sandbox.new(image).image
        self.approved_env = _validated_environment(approved_environment)
        self.engine, self.approval = engine, approval
        self._active = None
        self._task = None
        self._user_cancel = False
        self._unsafe = False

    @property
    def ready(self):
        return False

    async def run(self, call: Call) -> Outcome:
        call.validate()
        if self._unsafe or self._active is not None:
            return Outcome("unavailable")
        self._active = call
        self._task = asyncio.current_task()
        self._user_cancel = False
        spec = Sandbox.new(self.image)
        container = None
        creation_attempted = False
        source_attempted = False
        status = "denied"
        output = b""
        external_cancel = False
        deadline = asyncio.get_running_loop().time() + MAX_SECONDS
        try:
            async with asyncio.timeout(MAX_SECONDS):
                if (
                    await self.approval.claim(
                        call.scope, call.request, call.fingerprint
                    )
                    is not True
                ):
                    return Outcome("denied")
                creation_attempted = True
                ident = await self.engine.create(spec)
                if not isinstance(ident, str) or not re.fullmatch(
                    r"[a-f0-9]{64}", ident
                ):
                    raise BoundaryError("Unverified container identity")
                container = ident
                verify_inspect(
                    spec,
                    container,
                    await self.engine.inspect(container),
                    self.approved_env,
                )
                # Source is held until independently checked kernel enforcement.
                await self.engine.start_held(container)
                verify_kernel(container, await self.engine.kernel_readback(container))
                source_attempted = True
                await self.engine.write_stdin_and_close(container, call.source)
                chunks = bytearray()
                async for chunk in self.engine.output(container):
                    if asyncio.get_running_loop().time() >= deadline:
                        raise TimeoutError("Worker deadline exceeded")
                    if (
                        type(chunk) is not bytes
                        or not chunk
                        or len(chunk) > MAX_OUTPUT - len(chunks)
                    ):
                        raise BoundaryError("Output limit exceeded")
                    chunks.extend(chunk)
                code = await self.engine.exit_status(container)
                if type(code) is int and code == 0:
                    status, output = "completed", bytes(chunks)
                else:
                    status = "failed" if type(code) is int else "uncertain"
        except TimeoutError:
            status = "timeout"
        except asyncio.CancelledError:
            status = "canceled"
            external_cancel = not self._user_cancel
        except BoundaryError:
            status = "failed"
        except Exception:
            # No raw engine errors or partial content. If stdin may have
            # been released but no exit receipt arrived, do not invent failure
            # or replay an already-consumed exact approval.
            status = "uncertain" if source_attempted else "failed"
        finally:
            if creation_attempted:
                try:
                    cleanup = asyncio.create_task(
                        self.engine.cancel_remove_and_verify(spec, container)
                    )
                    # If the caller/timeout leaves a shielded cleanup running,
                    # consume its eventual exception. The broker still remains
                    # quarantined until an operator verifies cleanup externally.
                    cleanup.add_done_callback(
                        lambda task: None if task.cancelled() else task.exception()
                    )
                    if (
                        await asyncio.wait_for(asyncio.shield(cleanup), CLEANUP_SECONDS)
                        is not True
                    ):
                        self._unsafe = True
                except (Exception, asyncio.CancelledError):
                    self._unsafe = True
            self._active = self._task = None
        if external_cancel:
            raise asyncio.CancelledError
        if self._unsafe:
            return Outcome("uncertain")
        return Outcome(status, output if status == "completed" else b"")

    async def cancel(self, scope: Scope, request: str) -> bool:
        active = self._active
        task = self._task
        if (
            not active
            or not task
            or task is asyncio.current_task()
            or (active.scope, active.request) != (scope, request)
        ):
            return False
        self._user_cancel = True
        task.cancel()
        await asyncio.shield(task)
        return not self._unsafe
