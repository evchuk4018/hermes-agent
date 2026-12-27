"""Shared fixed resource contract for an operator rehearsal and runner.

This module neither runs Docker nor proves runtime isolation.
"""

from dataclasses import dataclass
import re
from uuid import uuid4

MEMORY = 128 * 1024**2
TMPFS = 16 * 1024**2
PIDS = 16
NANO_CPUS = 500_000_000
FILE_LIMIT = 1024**2
UID = 65534
PYTHON = "/usr/local/bin/python"
PYTHON_ARGS = ("-I", "-B", "-u", "-")
LABEL = "org.stalker.worker-ticket"


@dataclass(frozen=True)
class Sandbox:
    image: str
    name: str
    ticket: str

    @classmethod
    def new(cls, image):
        if not isinstance(image, str) or not re.fullmatch(
            r"sha256:[a-f0-9]{64}", image
        ):
            raise ValueError("Operator must pin a reviewed local image ID")
        ticket = uuid4().hex
        return cls(image, "stalker-worker-" + ticket, ticket)

    def options(self):
        return (
            "--name",
            self.name,
            "--label",
            LABEL + "=" + self.ticket,
            "--rm",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--ipc=none",
            f"--user={UID}:{UID}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            f"--pids-limit={PIDS}",
            f"--memory={MEMORY}",
            f"--memory-swap={MEMORY}",
            f"--cpus={NANO_CPUS / 1_000_000_000}",
            "--ulimit",
            "nofile=32:32",
            "--ulimit",
            "core=0:0",
            "--ulimit",
            f"fsize={FILE_LIMIT}:{FILE_LIMIT}",
            "--tmpfs",
            f"/tmp:rw,noexec,nosuid,nodev,size={TMPFS}",
            "--log-driver=none",
            "--init",
            f"--entrypoint={PYTHON}",
            "-i",
            self.image,
            *PYTHON_ARGS,
        )
