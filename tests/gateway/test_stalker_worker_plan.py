"""Validate actual operator-side immutable rehearsal plan; no container launch."""

import importlib.util
from pathlib import Path
import sys

import pytest


@pytest.fixture
def planner():
    path = Path(__file__).resolve().parents[2] / "docs/stalker/worker/plan.py"
    spec = importlib.util.spec_from_file_location("stalker_worker_offline_plan", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_operator_plan_is_pinned_bounded_and_local(planner):
    image = "sha256:" + "a" * 64
    first = planner.plan(image, "normal")
    assert first.stdin == "print(sum(range(10)))\n"
    assert first.argv[:4] == ("docker", "--host", "unix:///var/run/docker.sock", "run")
    assert first.argv[-5:] == (image, "-I", "-B", "-u", "-")
    assert first.cancel[-3:] == ("rm", "-f", first.name)
    for required in (
        "--pull=never",
        "--network=none",
        "--read-only",
        "--ipc=none",
        "--user=65534:65534",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=16",
        "--memory=134217728",
        "--memory-swap=134217728",
        "--cpus=0.5",
    ):
        assert required in first.argv
    assert not {
        "--privileged",
        "--pid=host",
        "--network=host",
        "--mount",
        "-v",
        "--env-file",
    }.intersection(first.argv)
    assert planner.plan(image).name != first.name
    for bad in (
        "python:latest",
        "https://example.invalid/python",
        image + " --privileged",
    ):
        with pytest.raises(ValueError):
            planner.plan(bad)
    with pytest.raises(ValueError):
        planner.plan(image, "user code")
