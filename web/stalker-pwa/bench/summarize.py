"""Generate pooled summaries and profile-specific nearest-rank p95s."""

from pathlib import Path
import json
import sys
import csv
import statistics
import math
import collections
import gzip


def pct(xs):
    if not xs:
        return ("", "", 0)
    return (
        round(statistics.median(xs), 2),
        round(sorted(xs)[math.ceil(0.95 * len(xs)) - 1], 2),
        len(xs),
    )


def summarize(group):
    vals = collections.defaultdict(list)
    for r in group:
        d = r["data"]
        for k in ["cold", "warm", "offline"]:
            vals[k].append(r[k]["ready"])
            vals[k + "Mount"].append(r[k]["mount"])
        vals["heapMiB"].append(r["start"]["JSHeapUsedSize"] / 2**20)
        vals["nodes"].append(r["start"]["Nodes"])
        for k in [
            "ScriptDuration",
            "LayoutDuration",
            "RecalcStyleDuration",
            "TaskDuration",
            "LayoutCount",
            "RecalcStyleCount",
        ]:
            vals[k].append((r["end"][k] - r["start"][k]) * (1000 if "Duration" in k else 1))
        inputs = d["inputs"]
        for phase, kind, start, delay, elapsed in inputs:
            if kind == "click":
                vals[phase].append(elapsed)
                vals["click"].append(elapsed)
            if kind == "pointerdown":
                vals["press"].append(elapsed)
            if kind == "pointermove":
                vals["move"].append(elapsed)
            if kind in ["keydown", "inset"]:
                vals[phase].append(elapsed)
                vals["key"].append(elapsed) if kind == "keydown" else None
        vals["retry"].append(int(any(x[0] == "retrySearch" for x in inputs)))
        start = next(x[2] for x in inputs if x[0] == "send" and x[1] == "click")
        for k in ["send", "complete", "lastWord"]:
            if k in d:
                vals["dom" + k].append(d[k] - start)
        active = [x for x in d["frames"] if x[0] not in ("launch", "done")]
        vals["frame"].extend(x[2] for x in active)
        vals["slow%"].append(100 * sum(x[2] > 25 for x in active) / len(active))
        for phase, t, dt in active:
            vals["frame." + phase].append(dt)
        vals["long"].append(sum(x[0] != "launch" for x in d["tasks"]))
        vals["shiftNoInput"].append(sum(x[4] for x in d["shifts"] if not x[5] and x[0] != "launch"))
        vals["shiftRaw"].append(sum(x[4] for x in d["shifts"] if x[0] != "launch"))
        if "visibleScroll" not in d:
            continue
        y = [x[2] for x in d["visibleScroll"] if x[0] == "send"]
        vals["scrollReversePx"].append(sum(max(a - b, 0) for a, b in zip(y, y[1:])))
        vals["scrollMaxPx"].append(max([abs(a - b) for a, b in zip(y, y[1:])] or [0]))
        for phase, kind, end, duration in d["animations"]:
            if kind == "transform" and phase in ("focus", "activity", "chat", "agent", "voice"):
                vals["motion." + phase].append(duration * 1000)
    return {k: pct(v) for k, v in vals.items()}


for path in map(Path, sys.argv[1:]):
    rs = [json.loads(f.read_text()) for f in sorted(path.glob("3*.json"))]
    if not rs:
        continue
    with (path / "stats.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow(["width", "cpu", "metric", "median", "p95", "n"])
        for size in [0, 390, 360]:
            for rate in [1, 4]:
                group = [r for r in rs if (size == 0 or size == r["width"]) and rate == r["rate"]]
                if not group:
                    continue
                stats = summarize(group)
                for k, s in stats.items():
                    w.writerow([size or "pooled", rate, k, *s])
                if not size:
                    print(
                        path,
                        rate,
                        "x",
                        len(group),
                        "retried",
                        sum(any(x[0] == "retrySearch" for x in r["data"]["inputs"]) for r in group),
                    )
                    print(
                        " ".join(
                            f"{k}={stats[k][0]}/{stats[k][1]}"
                            for k in [
                                "cold",
                                "warm",
                                "offline",
                                "click",
                                "key",
                                "move",
                                "frame",
                                "slow%",
                                "long",
                                "TaskDuration",
                                "ScriptDuration",
                                "RecalcStyleDuration",
                                "LayoutDuration",
                                "shiftNoInput",
                                "scrollReversePx",
                                "heapMiB",
                                "nodes",
                            ]
                            if k in stats
                        )
                    )
    if (path / "profile.json.gz").exists():
        ev = json.load(gzip.open(path / "profile.json.gz"))["traceEvents"]
        for k in ["Layout", "UpdateLayoutTree", "Paint", "RasterTask", "FunctionCall", "RunTask"]:
            a = [i["dur"] / 1000 for i in ev if i["name"] == k and "dur" in i]
            print(k, pct(a), round(sum(a)))
