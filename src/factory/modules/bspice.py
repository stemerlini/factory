"""BetterSPICE: headless circuit studies (``bspice op|ac|noise|tran|dc <file> --out json``).

KiCad holds the design; BetterSPICE is the early-schematic and what-if notebook. The task
runs the CLI through a thin runner (``python -m factory.modules.bspice``) that keeps the
JSON in ``output/bspice.json`` and **fails the run when the solver reports a gmin retry**:
a gmin raised to 1 nS/100 nS silently hides femtoampere errors.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..model import Metric
from .api import Check, Command, FileKind, Module, Param, RunContext, Task

ANALYSES = ("op", "ac", "noise", "tran", "dc")
# study parameter -> bspice option; only set parameters are passed. ``output`` is passed as
# --output for ``noise`` only: the other analyses take no node and Factory reads it afterwards.
OPTIONS = {"source": "--source", "fstart": "--fstart", "fstop": "--fstop",
           "temperature": "--temp"}
RETRY = re.compile(r"gmin[^\n]{0,80}(retr|rais|increas|step|ramp|fallback)"
                   r"|(retr|rais|increas|step|ramp|fallback)[^\n]{0,80}gmin", re.I)
AXES = ("frequency", "freq", "f", "time", "t", "sweep", "x")
GROUPS = ("traces", "signals", "vectors", "nodes", "results", "data")


def gmin_retry(text: str) -> str | None:
    """The line of solver output that reports a gmin retry, if any."""
    for line in text.splitlines():
        if RETRY.search(line):
            return line.strip()
    return None


def run_command(ctx: RunContext) -> Command:
    p = ctx.params
    argv = [sys.executable, "-m", "factory.modules.bspice", str(ctx.outputs_dir / "bspice.json"),
            "bspice", p["analysis"], str(ctx.study.dir / p["file"]), "--out", "json"]
    for name, flag in OPTIONS.items():
        if p.get(name) not in (None, ""):
            argv += [flag, str(p[name])]
    if p["analysis"] == "noise" and p.get("output"):
        argv += ["--output", str(p["output"])]
    return Command(argv + str(p.get("args", "")).split(), cwd=ctx.study.dir)


def main(argv: list[str]) -> int:
    """Run bspice, keep its JSON, fail on a gmin retry."""
    out, cmd = Path(argv[0]), argv[1:]
    out.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    out.write_text(proc.stdout)
    sys.stderr.write(proc.stderr)
    if proc.returncode:
        return proc.returncode
    hit = gmin_retry(proc.stdout + "\n" + proc.stderr)
    if hit:
        sys.stderr.write(f"factory: the solver reported a gmin retry, so femtoampere results "
                         f"cannot be trusted: {hit}\n")
        return 3
    return 0


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        if "mag" in v:
            return _num(v["mag"])
        if "re" in v and "im" in v:
            return math.hypot(float(v["re"]), float(v["im"]))
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(_num(x) is not None for x in v):
        return math.hypot(*map(float, v))  # [re, im]
    return None


def _series(v: Any) -> list[float] | None:
    if isinstance(v, dict) and not {"mag", "re"} & set(v):
        v = next((v[k] for k in ("mag", "values", "data", "y") if k in v), None)
    if isinstance(v, dict) and "re" in v and "im" in v:
        v = [[a, b] for a, b in zip(v["re"], v["im"], strict=False)]
    if isinstance(v, dict) and "mag" in v:
        v = v["mag"]
    if not isinstance(v, list):
        return None
    nums = [_num(x) for x in v]
    return None if not nums or None in nums else nums  # type: ignore[return-value]


def _norm(name: str) -> str:
    m = re.fullmatch(r"[vi]\((.+)\)", name.strip(), re.I)
    return (m.group(1) if m else name).strip().lower()


def _result(data: Any) -> dict:
    """BetterSPICE 1.0 wraps each ``--temp`` corner in ``runs[]``; the first is analysed."""
    if isinstance(data, dict) and isinstance(data.get("runs"), list) and data["runs"]:
        inner = data["runs"][0]
        return inner.get("result", inner) if isinstance(inner, dict) else {}
    return data


def _by_name(data: dict, node: str) -> dict | None:
    """The ``series[]`` entry named V(<node>), if the JSON has that shape."""
    want = _norm(node)
    for item in data.get("series") or []:
        if isinstance(item, dict) and _norm(str(item.get("name", item.get("label", "")))) == want:
            return item
    return None


def find_trace(data: dict, node: str) -> list[float] | None:
    """Node's series (magnitude if complex), wherever the JSON keeps its traces."""
    want = _norm(node)
    for scope in [data] + [data[g] for g in GROUPS if isinstance(data.get(g), dict)]:
        for key, val in scope.items():
            if _norm(key) == want and (s := _series(val)) is not None:
                return s
    return None


def find_scalar(data: dict, node: str) -> float | None:
    want = _norm(node)
    for scope in [data] + [data[g] for g in GROUPS if isinstance(data.get(g), dict)]:
        for key, val in scope.items():
            if _norm(key) == want and (n := _num(val)) is not None:
                return n
    return None


def find_axis(data: dict) -> list[float] | None:
    for scope in [data] + [data[g] for g in GROUPS if isinstance(data.get(g), dict)]:
        for key in AXES:
            if key in scope and (s := _series(scope[key])) is not None:
                return s
    return None


def bandwidth(freq: list[float], mag: list[float]) -> float | None:
    """First frequency where the magnitude is 3 dB below its lowest-frequency value."""
    target = mag[0] / math.sqrt(2)
    for i in range(1, len(mag)):
        if mag[i] <= target < mag[i - 1]:
            f0, f1 = math.log10(freq[i - 1]), math.log10(freq[i])
            a, b = math.log10(mag[i - 1]), math.log10(mag[i])
            return 10 ** (f0 + (math.log10(target) - a) / (b - a) * (f1 - f0))
    return None


def integrated_noise(freq: list[float], density: list[float], lo: float | None,
                     hi: float | None) -> float:
    """rms over [lo, hi] of a noise density (per √Hz), trapezoid on its square."""
    total = 0.0
    for i in range(1, len(freq)):
        a, b = max(freq[i - 1], lo or -math.inf), min(freq[i], hi or math.inf)
        if b > a:
            total += (b - a) * (density[i - 1] ** 2 + density[i] ** 2) / 2
    return math.sqrt(total)


def collect(ctx: RunContext) -> dict[str, Metric]:
    raw = (ctx.outputs_dir / "bspice.json").read_text(errors="replace")
    if hit := gmin_retry(raw):
        raise RuntimeError(f"the solver reported a gmin retry: {hit}")
    data = _result(json.loads(raw))
    p = ctx.params
    node, analysis = p.get("output"), p["analysis"]
    if not node:
        return {}
    name = _norm(node)
    metrics: dict[str, Metric] = {}
    entry = _by_name(data, node)
    if analysis == "op" and name in [str(n).lower() for n in data.get("net_names", [])]:
        names = [str(n).lower() for n in data["net_names"]]
        return {f"v_{name}": Metric(float(data["node_v"][names.index(name)]))}
    if analysis == "noise" and isinstance(data.get("onoise"), list) and data.get("f"):
        lo = float(p["fstart"]) if p.get("fstart") else None
        hi = float(p["fstop"]) if p.get("fstop") else None
        return {"noise_rms": Metric(integrated_noise(data["f"], data["onoise"], lo, hi))}
    if entry and isinstance(entry.get("mag_db"), list):  # dB -> linear
        series = [10 ** (x / 20) for x in entry["mag_db"]]
    else:
        series = find_trace(data, node)
    axis = find_axis(data)
    if analysis in ("op", "dc") and series is None:
        v = find_scalar(data, node)
        return {f"v_{name}": Metric(v)} if v is not None else {}
    if series is None:
        raise ValueError(f"node {node!r} not found in the bspice JSON")
    if analysis == "op":
        metrics[f"v_{name}"] = Metric(series[0])
    elif analysis == "ac" and axis:
        metrics["dc_gain"] = Metric(series[0])
        metrics["peak_gain"] = Metric(max(series))
        if (bw := bandwidth(axis, series)) is not None:
            metrics["bandwidth_3db"] = Metric(bw, "Hz")
    elif analysis == "noise" and axis:
        lo = float(p["fstart"]) if p.get("fstart") else None
        hi = float(p["fstop"]) if p.get("fstop") else None
        metrics["noise_rms"] = Metric(integrated_noise(axis, series, lo, hi))
    elif analysis in ("tran", "dc"):
        metrics.update(final=Metric(series[-1]), vmin=Metric(min(series)),
                       vmax=Metric(max(series)))
    return metrics


def checks() -> list[Check]:
    path = shutil.which("bspice")
    return [Check("bspice", bool(path), path or "not installed (BetterSPICE 1.0.0 AppImage "
                                                "as ~/.local/bin/bspice)")]


module = Module(
    id="bspice",
    title="BetterSPICE",
    description="Headless BetterSPICE circuit studies; fails on a solver gmin retry.",
    tasks=[Task(id="run", title="BetterSPICE study", command=run_command, collect=collect,
                params=(Param("file", str, "circuit.bsc",
                              help=".bsc notebook, .cir or .kicad_sch in the study folder"),
                        Param("analysis", str, "op", help="|".join(ANALYSES)),
                        Param("output", str, help="output node (metrics are taken on it)"),
                        Param("source", str, help="input source"),
                        Param("fstart", float, unit="Hz", help="start frequency"),
                        Param("fstop", float, unit="Hz", help="stop frequency"),
                        Param("temperature", float, unit="°C"),
                        Param("args", str, "", help="extra bspice options, verbatim")),
                outputs=("bspice.json",))],
    file_kinds=[FileKind("BetterSPICE notebook", ("*.bsc",), "∿")],
    checks=checks,
)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
