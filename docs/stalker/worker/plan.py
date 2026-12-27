"""Offline command-plan for a future operator-run isolated worker rehearsal.

Only plans a FIXED stdin fixture. Does not contact a daemon or execute code.
The web/model-facing worker continues to return unavailable. No generic
container launcher, host path, arbitrary Docker options, or request code.
"""

from dataclasses import dataclass
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from gateway.stalker_worker_contract import Sandbox  # noqa: E402


@dataclass(frozen=True)
class Rehearsal:
    name: str
    argv: tuple[str, ...]
    stdin: str
    cancel: tuple[str, ...]


def plan(image_id: str, fixture: str = "normal") -> Rehearsal:
    sandbox = Sandbox.new(image_id)
    fixtures = {
        "normal": "print(sum(range(10)))\n",
        "timeout": "import time\ntime.sleep(60)\n",
        "network": "import socket\nassert all(name in ('lo',) for _,name in socket.if_nameindex())\nprint('loopback-only')\n",
        "readonly": "from pathlib import Path\ntry:\n    Path('/worker-write-probe').write_text('test')\nexcept OSError:\n    print('read-only')\nelse:\n    raise RuntimeError('unexpected write')\n",
    }
    if fixture not in fixtures:
        raise ValueError("Only a fixed synthetic fixture may be planned")
    name = sandbox.name
    argv = (
        "docker",
        "--host",
        "unix:///var/run/docker.sock",
        "run",
        *sandbox.options(),
    )
    cancel = ("docker", "--host", "unix:///var/run/docker.sock", "rm", "-f", name)
    return Rehearsal(name, argv, fixtures[fixture], cancel)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image_id")
    parser.add_argument(
        "--fixture",
        choices=("normal", "timeout", "network", "readonly"),
        default="normal",
    )
    args = parser.parse_args()
    job = plan(args.image_id, args.fixture)
    # JSON for inspectable argument boundaries; do not eval or paste through a
    # shell. The future verified supervisor must pass this as an argv vector.
    print(
        json.dumps(
            {"argv": job.argv, "fixture": job.stdin, "cancel_argv": job.cancel},
            indent=2,
        )
    )
