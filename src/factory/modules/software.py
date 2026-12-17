"""Software elements: tests and benchmarks are the verification; their counts are metrics."""

from __future__ import annotations

import re
import shutil
import sys
import xml.etree.ElementTree as ET

from .. import vault
from ..model import Metric
from .api import Command, ElementKind, FileKind, Module, Param, RunContext, Task


def pytest_command(ctx: RunContext) -> Command:
    report = ctx.outputs_dir / "junit.xml"
    return Command([ctx.params.get("python") or sys.executable, "-m", "pytest", "-q",
                    f"--junitxml={report}", ctx.params["path"]], cwd=ctx.element_dir)


def pytest_collect(ctx: RunContext) -> dict[str, Metric]:
    root = ET.parse(ctx.outputs_dir / "junit.xml").getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    total = int(suite.get("tests", 0))
    bad = int(suite.get("failures", 0)) + int(suite.get("errors", 0))
    return {"tests": Metric(total), "tests_failed": Metric(bad),
            "tests_passed": Metric(total - bad - int(suite.get("skipped", 0)))}


def cargo_command(ctx: RunContext) -> Command:
    p = ctx.params
    cargo = ["cargo", "test", "--workspace"]
    if p["release"]:
        cargo.append("--release")
    if p["features"]:
        cargo += ["--features", ",".join(p["features"])]
    toolchain = p["toolchain"]
    if shutil.which("mise"):
        argv = ["mise", "x", f"rust@{toolchain}", "--", *cargo]
    elif shutil.which("rustup"):
        argv = ["rustup", "run", toolchain, *cargo]
    else:
        argv = cargo
    return Command(argv, cwd=ctx.element_dir / p["path"])


RESULT = re.compile(r"^test result: .*?(\d+) passed; (\d+) failed; (\d+) ignored", re.M)


def cargo_collect(ctx: RunContext) -> dict[str, Metric]:
    """Sum the ``test result:`` line of every test binary and doctest run."""
    log = vault.find_log(ctx.run_dir)
    ctx.outputs_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(log, ctx.outputs_dir / "cargo-test.log")
    found = [tuple(map(int, m.groups())) for m in RESULT.finditer(log.read_text(errors="replace"))]
    if not found:
        raise ValueError("no 'test result:' line in the cargo log (did the build fail?)")
    passed, failed, ignored = (sum(col) for col in zip(*found, strict=True))
    return {"tests": Metric(passed + failed + ignored), "tests_failed": Metric(failed),
            "tests_passed": Metric(passed)}


module = Module(
    id="software",
    title="Software",
    description="Code elements: test suites and benchmarks as verification.",
    kinds=[ElementKind("software", "Software", "λ", ("software", "script"), "SW",
                       "Firmware, flight software, ground tools.")],
    tasks=[Task(id="pytest", title="pytest suite", command=pytest_command,
                collect=pytest_collect, outputs=("junit.xml",),
                params=(Param("path", str, "design", help="tests, relative to the element"),
                        Param("python", str, None, help="interpreter"))),
           Task(id="cargo", title="cargo test (Rust workspace)", command=cargo_command,
                collect=cargo_collect, outputs=("cargo-test.log",),
                params=(Param("path", str, "design", help="workspace, relative to the element"),
                        Param("toolchain", str, "stable",
                              help="Rust toolchain, via mise or rustup"),
                        Param("release", bool, False, help="cargo test --release"),
                        Param("features", list, [], help="cargo features to enable")))],
    file_kinds=[FileKind("Python", ("*.py",), "λ"), FileKind("Rust", ("*.rs",), "λ")],
)
