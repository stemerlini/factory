"""A run's data lives in Vault, the user's results library (``~/Projects/vault``).

Each run is one Vault record, ``<library>/simulations/<type>/<project>-<study>-<run id>``,
with a deterministic id so Factory finds it without asking: the record holds the run's
``log.txt``, ``metrics.json`` and ``output/`` (what the task wrote). Factory opens the
record with ``vault new`` when a run starts and seals it (checksums, status) when it ends;
the run record in git stays the provenance. The library is ``[store] root`` in
``factory.toml`` (default ``~/Data``, or ``$VAULT_LIBRARY``).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from .model import Run, Study

if TYPE_CHECKING:
    from .project import Project

DOMAIN = "simulations"
OUTPUT = "output"
DATA = {".csv", ".txt", ".dat", ".npz", ".h5", ".root"}  # files that become datasets
TYPES = {"irene": "rad_environment", "geant4": "transport"}  # other modules: their own name


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def record_type(study: Study) -> str:
    module = study.task.split(".", 1)[0]
    return TYPES.get(module) or slug(module).replace("-", "_") or "factory"


def record_id(project: Project, study: Study, run_id: str) -> str:
    return slug(f"{project.id}-{study.key}-{run_id}")


def run_folder(project: Project, study: Study, run_id: str) -> Path:
    return (
        project.store_root / DOMAIN / record_type(study) / record_id(project, study, run_id)
    )


def command() -> str:
    found = shutil.which("vault") or str(Path.home() / ".local/bin/vault")
    if not Path(found).exists():
        raise RuntimeError("vault is not installed (run tools/install-omarchy in ~/Projects/vault)")
    return found


def _run(project: Project, *args: str) -> None:
    env = {**os.environ, "VAULT_LIBRARY": str(project.store_root)}
    done = subprocess.run([command(), *args], env=env, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"vault {args[0]}: {(done.stderr or done.stdout).strip()}")


def open_record(
    project: Project,
    study: Study,
    run_id: str,
    *,
    created: str = "",
    params: dict | None = None,
    parents: list[str] | None = None,
) -> Path:
    """The run's folder, with its Vault record opened (once) for the task to write into."""
    folder = run_folder(project, study, run_id)
    if not (folder / "record.toml").exists():
        args = [
            "new",
            "--domain", DOMAIN,
            "--type", record_type(study),
            "--id", record_id(project, study, run_id),
            "--title", f"{study.title} ({study.key})",
            "--project", project.id,
            "--tool", study.task,
            "--tag", "factory",
        ]  # fmt: skip
        if created:
            args += ["--created", created]
        for key, value in (params or {}).items():
            if isinstance(value, str | int | float | bool):
                args += ["--param", f"{key}={value}"]
        for parent in parents or []:
            args += ["--parent", parent]
        _run(project, *args)
    return folder


def datasets(folder: Path) -> list[str]:
    """``--dataset`` specs for the data files in ``output/``: one per file, one per numbered
    series (``name_001.txt`` … → ``name_*.txt``). A guess from names, not from content."""
    groups: dict[str, list[str]] = {}
    for f in sorted((folder / OUTPUT).rglob("*")):
        if f.suffix in DATA and f.is_file() and not set(",=+") & set(f.name):
            if re.search(r"input|ephem", f.name, re.I):
                continue  # what the tool was given, not a result
            rel = f.relative_to(folder).as_posix()
            groups.setdefault(re.sub(r"\d+(?=\.[^.]+$)", "*", rel), []).append(rel)
    specs, names = [], set()
    for key, files in groups.items():
        path = key if len(files) > 1 else files[0]
        name = base = slug(re.sub(r"^output/|\*?\.[^./]+$", "", path).replace("*", "")) or "data"
        for n in range(2, 1000):
            if name not in names:
                break
            name = f"{base}-{n}"
        names.add(name)
        low = name.lower()
        species = (
            "electron" if re.search(r"spectrum-e\b|ae9|electron", low)
            else "proton" if re.search(r"spectrum-p\b|ap9|proton", low)
            else ""
        )  # fmt: skip
        quantity = next((q for q in ("flux", "dose", "spectrum") if q in low), name)
        spec = f"name={name},quantity={quantity},format={Path(path).suffix[1:]},files={path}"
        specs.append(spec + (f",species={species}" if species else ""))
    return specs


def seal(project: Project, study: Study, run: Run) -> None:
    """Hash the run's files and close its record: complete, or failed (also when cancelled)."""
    folder = run_folder(project, study, run.id)
    _run(
        project,
        "seal",
        record_id(project, study, run.id),
        *(["--failed"] if run.status in ("failed", "cancelled") else []),
        *(a for spec in datasets(folder) for a in ("--dataset", spec)),
    )


def exists(project: Project, study: Study, run_id: str) -> bool:
    return (run_folder(project, study, run_id) / "record.toml").exists()


def migrate(project: Project, old_store: Path, runs_of) -> list[tuple[str, str]]:
    """Copy the runs of an older run store (``<old>/<project>/<study>/<run>``) into the
    library. Returns ``(run id, what happened)``; a run already filed is left alone."""
    done = []
    for study in project.studies():
        for run in runs_of(project, study):
            old = old_store / project.id / study.key / run.id
            if not old.is_dir():
                continue
            if exists(project, study, run.id):
                if run.status not in ("queued", "running"):
                    seal(project, study, run)  # again, to add datasets to older records
                done.append((run.id, "already filed"))
                continue
            if run.status in ("queued", "running"):
                done.append((run.id, "still running"))
                continue
            folder = open_record(project, study, run.id, created=run.started, params=run.params)
            for item in old.iterdir():
                dest = folder / (OUTPUT if item.name == "outputs" else item.name)
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dest)
            seal(project, study, run)
            done.append((run.id, "filed"))
    return done
