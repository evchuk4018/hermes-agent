"""Operator isolation contract fixtures. No Python source is executed."""

import asyncio
from dataclasses import replace

import pytest

from gateway import stalker_worker_broker as broker
from gateway import stalker_worker_contract as limits
from hermes_cli.stalker_permissions import Scope

IMAGE = "sha256:" + "a" * 64
CONTAINER = "b" * 64
ENV = ("PATH=/usr/local/bin:/usr/bin", "LANG=C.UTF-8")


class Gate:
    def __init__(self, call):
        self.expected = (call.scope, call.request, call.fingerprint)
        self.used = False

    async def claim(self, scope, request, fingerprint):
        if self.used or (scope, request, fingerprint) != self.expected:
            return False
        self.used = True
        return True


class FixtureEngine:
    """Trusted synthetic event recorder, no subprocess, network or eval."""

    def __init__(self):
        self.events = []
        self.created = None
        self.sent = None
        self.inspection_mutation = lambda doc: None
        self.proof_mutation = lambda proof: proof
        self.cleanup_ok = True
        self.chunks = [b"fixture output"]
        self.hold = False
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()
        self.lose_exit = False

    async def create(self, spec):
        self.events.append("create")
        self.created = spec
        return CONTAINER

    async def inspect(self, container):
        self.events.append("inspect")
        assert container == CONTAINER
        doc = {
            "Id": container,
            "Name": "/" + self.created.name,
            "Image": IMAGE,
            "Config": {
                "Labels": {limits.LABEL: self.created.ticket},
                "User": f"{limits.UID}:{limits.UID}",
                "Entrypoint": [limits.PYTHON],
                "Cmd": list(limits.PYTHON_ARGS),
                "OpenStdin": True,
                "Tty": False,
                "Env": list(ENV),
                "WorkingDir": "/tmp",
            },
            "HostConfig": {
                "NetworkMode": "none",
                "IpcMode": "none",
                "ReadonlyRootfs": True,
                "Privileged": False,
                "CapDrop": ["ALL"],
                "SecurityOpt": ["no-new-privileges"],
                "PublishAllPorts": False,
                "Tmpfs": {"/tmp": f"rw,noexec,nosuid,nodev,size={limits.TMPFS}"},
                "Ulimits": [
                    {"Name": x, "Soft": v, "Hard": v}
                    for x, v in [
                        ("nofile", 32),
                        ("core", 0),
                        ("fsize", limits.FILE_LIMIT),
                    ]
                ],
                "Memory": limits.MEMORY,
                "MemorySwap": limits.MEMORY,
                "NanoCpus": limits.NANO_CPUS,
                "PidsLimit": limits.PIDS,
                "LogConfig": {"Type": "none"},
                "Init": True,
                "AutoRemove": True,
                "RestartPolicy": {"Name": "no"},
            },
            "State": {"Running": False},
            "Mounts": [],
        }
        self.inspection_mutation(doc)
        return doc

    async def start_held(self, container):
        assert container == CONTAINER
        self.events.append("start_held")

    async def kernel_readback(self, container):
        self.events.append("kernel_readback")
        proof = broker.KernelReadback(
            container,
            limits.UID,
            0,
            True,
            True,
            True,
            True,
            ("lo",),
            limits.MEMORY,
            0,
            limits.NANO_CPUS,
            limits.PIDS,
            True,
            limits.TMPFS,
            frozenset({"noexec", "nosuid", "nodev"}),
            (),
        )
        return self.proof_mutation(proof)

    async def write_stdin_and_close(self, container, source):
        assert container == CONTAINER
        self.events.append("stdin")
        self.sent = source  # inert bytes; fixture never runs code

    async def output(self, container):
        assert container == CONTAINER
        self.events.append("output")
        if self.hold:
            self.waiting.set()
            await self.release.wait()
        for chunk in self.chunks:
            yield chunk

    async def exit_status(self, container):
        self.events.append("exit")
        if self.lose_exit:
            raise RuntimeError("fixture lost receipt")
        return 0

    async def cancel_remove_and_verify(self, sandbox, container):
        self.events.append("remove")
        assert sandbox == self.created and container == CONTAINER
        return self.cleanup_ok


def fixture():
    call = broker.Call(
        Scope("owner", "session", "run", "agent"), "request", b"print(4)\n"
    )
    engine = FixtureEngine()
    gate = Gate(call)
    worker = broker.OperatorBroker(
        image=IMAGE, approved_environment=ENV, engine=engine, approval=gate
    )
    return call, engine, worker


@pytest.mark.asyncio
async def test_release_only_after_independent_readbacks_and_exact_approval():
    call, e, w = fixture()
    assert not w.ready
    denied = await w.run(replace(call, source=b"unapproved bytes"))
    assert denied.status == "denied" and not e.events
    result = await w.run(call)
    assert result.status == "completed" and result.output == b"fixture output"
    assert e.events == [
        "create",
        "inspect",
        "start_held",
        "kernel_readback",
        "stdin",
        "output",
        "exit",
        "remove",
    ]
    assert e.sent == call.source
    assert (await w.run(call)).status == "denied"
    with pytest.raises(ValueError):
        await w.run(replace(call, source=b"x" * (broker.MAX_INPUT + 1)))
    with pytest.raises(ValueError):
        broker.OperatorBroker(
            image="python:latest",
            approved_environment=ENV,
            engine=e,
            approval=Gate(call),
        )
    with pytest.raises(ValueError):
        broker.OperatorBroker(
            image=IMAGE,
            approved_environment=("API_KEY=secret",),
            engine=e,
            approval=Gate(call),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["HostConfig"].update(NetworkMode="host"),
        lambda d: d["HostConfig"].update(Binds=["/host:/inside"]),
        lambda d: d["HostConfig"].update(SecurityOpt=["seccomp=unconfined"]),
        lambda d: d.update(Image="sha256:" + "c" * 64),
        lambda d: d["HostConfig"].update(Memory=0),
        lambda d: d["Config"].update(Env=[*ENV, "SECRET=value"]),
    ],
)
async def test_widened_or_missing_inspection_never_releases_source(change):
    call, e, w = fixture()
    e.inspection_mutation = change
    result = await w.run(call)
    assert result.status == "failed" and e.events == ["create", "inspect", "remove"]
    assert e.sent is None and not result.output


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "proof_change",
    [
        lambda p: replace(p, private_user_namespace=False),
        lambda p: replace(p, swap_bytes=limits.MEMORY),
        lambda p: replace(p, network_interfaces=("lo", "eth0")),
        lambda p: replace(p, host_mounts=("/host",)),
        lambda p: replace(p, tmpfs_bytes=limits.TMPFS * 2),
    ],
)
async def test_actual_kernel_proof_is_required_before_stdin(proof_change):
    call, e, w = fixture()
    e.proof_mutation = proof_change
    result = await w.run(call)
    assert result.status == "failed"
    assert e.events == ["create", "inspect", "start_held", "kernel_readback", "remove"]
    assert e.sent is None


@pytest.mark.asyncio
async def test_output_bound_unknown_exit_and_unverified_cleanup():
    call, e, w = fixture()
    e.chunks = [b"a" * (broker.MAX_OUTPUT + 1)]
    result = await w.run(call)
    assert result.status == "failed" and not result.output and e.events[-1] == "remove"
    call, e, w = fixture()
    e.lose_exit = True
    result = await w.run(call)
    assert result.status == "uncertain" and not result.output
    call, e, w = fixture()
    e.cleanup_ok = False
    result = await w.run(call)
    assert result.status == "uncertain" and not result.output
    assert (await w.run(call)).status == "unavailable"


@pytest.mark.asyncio
async def test_cancel_exact_scope_and_single_job():
    call, e, w = fixture()
    e.hold = True
    task = asyncio.create_task(w.run(call))
    await asyncio.wait_for(e.waiting.wait(), 2)
    assert (await w.run(call)).status == "unavailable"
    foreign = Scope(
        "foreign", call.scope.session_id, call.scope.run_id, call.scope.mode
    )
    assert not await w.cancel(foreign, call.request)
    assert not await w.cancel(call.scope, "other")
    assert await w.cancel(call.scope, call.request)
    result = await task
    assert (
        result.status == "canceled" and not result.output and e.events[-1] == "remove"
    )


@pytest.mark.asyncio
async def test_timeout_kills_entire_exact_fixture_job(monkeypatch):
    call, e, w = fixture()
    e.hold = True
    monkeypatch.setattr(broker, "MAX_SECONDS", 0.1)
    result = await w.run(call)
    assert result.status == "timeout" and not result.output and e.events[-1] == "remove"


@pytest.mark.asyncio
async def test_unknown_create_receipt_requires_exact_operator_ticket_cleanup(
    monkeypatch,
):
    call, e, w = fixture()

    async def uncertain_create(spec):
        e.created = spec
        e.events.append("create")
        await asyncio.Event().wait()

    async def cleanup(spec, container):
        assert spec == e.created and container is None
        e.events.append("remove-by-ticket")
        return True

    e.create = uncertain_create
    e.cancel_remove_and_verify = cleanup
    monkeypatch.setattr(broker, "MAX_SECONDS", 0.1)
    result = await w.run(call)
    assert result.status == "timeout" and e.events == ["create", "remove-by-ticket"]


@pytest.mark.asyncio
async def test_empty_output_chunk_cannot_hold_worker_forever():
    call, e, w = fixture()

    async def empty(container):
        while True:
            yield b""

    e.output = empty
    result = await w.run(call)
    assert result.status == "failed" and not result.output and e.events[-1] == "remove"
