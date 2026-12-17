"""Runs that produce simulation data are filed in Vault, the user's results library
(``~/Projects/vault``); every other run (scripts, calculations, checks, documents) keeps its
data in the project, ``studies/<study>/runs/<run id>/`` beside its run record. Vault
organises data, not the work that produced it.

Every run folder has the one layout Vault defines for all producers: ``input/`` (what the
task was given), ``output/`` (what it wrote, untouched) and ``run/`` (``log.txt``,
``metrics.json``). Runs written before this layout keep ``log.txt`` and ``metrics.json``
beside ``output/`` and their inputs in ``inputs/``; every reader finds either.

A filed run is one Vault record, ``<library>/simulations/<type>/<project>-<study>-<run id>``,
with a deterministic id so Factory finds it without asking. Factory opens the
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
INPUT = "input"  # what the task was given: set-up, parameters, the files it read
OUTPUT = "output"  # what the task wrote, untouched
RUN = "run"  # how the run went: log.txt, metrics.json
LOG = "log.txt"
METRICS = "metrics.json"
# Earlier layouts: loose files beside output/ belong in run/; renamed folders.
OLD_FOLDERS = {"inputs": INPUT, "outputs": OUTPUT}
DATA = {".csv", ".txt", ".dat", ".npz", ".h5", ".root"}  # files that become datasets
# Modules whose runs are simulation data, and the Vault type they are filed under.
TYPES = {"irene": "rad_environment", "geant4": "radiation_transport", "pic": "plasma",
         "ngspice": "circuit", "bspice": "circuit"}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def record_type(study: Study) -> str | None:
    """The Vault type a study's runs are filed under, or None if they stay in the project."""
    return TYPES.get(study.task.split(".", 1)[0])


def filed(study: Study) -> bool:
    return record_type(study) is not None


def record_id(project: Project, study: Study, run_id: str) -> str:
    return slug(f"{project.id}-{study.key}-{run_id}")


def run_folder(project: Project, study: Study, run_id: str) -> Path:
    if not filed(study):
        return study.dir / "runs" / run_id
    return (
        project.store_root / DOMAIN / record_type(study) / record_id(project, study, run_id)
    )


def log_file(folder: Path) -> Path:
    """Where a new run writes its log."""
    return folder / RUN / LOG


def find_log(folder: Path) -> Path:
    """A run's log: ``run/log.txt``, or ``log.txt`` for a run in the earlier layout."""
    new, old = folder / RUN / LOG, folder / LOG
    return old if old.exists() and not new.exists() else new


def metrics_files(folder: Path) -> list[Path]:
    """A run's metrics files, earlier layout first (later ones win when merged)."""
    return [f for f in (folder / METRICS, folder / RUN / METRICS) if f.is_file()]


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
    """The run's folder for the task to write into, with its Vault record opened (once) if
    the run is filed in Vault."""
    folder = run_folder(project, study, run_id)
    if not filed(study):
        (folder / OUTPUT).mkdir(parents=True, exist_ok=True)
        (folder / RUN).mkdir(exist_ok=True)
    elif not (folder / "record.toml").exists():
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
        (folder / RUN).mkdir(parents=True, exist_ok=True)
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
    """Hash the run's files and close its record: complete, or failed (also when cancelled).
    Nothing to do for a run kept in the project."""
    if not filed(study):
        return
    folder = run_folder(project, study, run.id)
    _run(
        project,
        "seal",
        record_id(project, study, run.id),
        *(["--failed"] if run.status in ("failed", "cancelled") else []),
        *(a for spec in datasets(folder) for a in ("--dataset", spec)),
    )


def exists(project: Project, study: Study, run_id: str) -> bool:
    """Whether the run is filed in Vault."""
    return filed(study) and (run_folder(project, study, run_id) / "record.toml").exists()


def _copy(src: Path, folder: Path) -> None:
    """Copy a run's data into ``folder``, in the current layout."""
    folder.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name == "record.toml":
            continue
        if item.name in (LOG, METRICS):
            (folder / RUN).mkdir(exist_ok=True)
            dest = folder / RUN / item.name
        else:
            dest = folder / OLD_FOLDERS.get(item.name, item.name)
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)


def _misfiled(project: Project, study: Study, run_id: str) -> Path | None:
    """A Vault record of a run that is no longer filed in Vault (earlier, every run was)."""
    rid = record_id(project, study, run_id)
    return next((d for d in (project.store_root / DOMAIN).glob(f"*/{rid}")
                 if (d / "record.toml").is_file()), None)


def migrate(project: Project, old_store: Path, runs_of) -> list[tuple[str, str]]:
    """Put each run's data where it belongs: runs of data-producing modules into Vault,
    copied from an older run store (``<old>/<project>/<study>/<run>``); the others into the
    project, moved out of Vault if they were filed there, else copied from the older store.
    Returns ``(run id, what happened)``; a run already in place is left alone."""
    done = []
    for study in project.studies():
        for run in runs_of(project, study):
            old = old_store / project.id / study.key / run.id
            if run.status in ("queued", "running"):
                done.append((run.id, "still running"))
            elif not filed(study):
                folder = run_folder(project, study, run.id)
                stray = _misfiled(project, study, run.id)
                if stray:
                    _copy(stray, folder)
                    shutil.rmtree(stray)
                    if not any(stray.parent.iterdir()):
                        stray.parent.rmdir()
                    done.append((run.id, "moved from Vault to the project"))
                elif folder.is_dir() and any(folder.iterdir()):
                    done.append((run.id, "already in the project"))
                elif old.is_dir():
                    _copy(old, folder)
                    done.append((run.id, "copied to the project"))
            elif exists(project, study, run.id):
                seal(project, study, run)  # again, to add datasets to older records
                done.append((run.id, "already filed"))
            elif old.is_dir():
                folder = open_record(project, study, run.id, created=run.started,
                                     params=run.params)
                _copy(old, folder)
                seal(project, study, run)
                done.append((run.id, "filed"))
    return done
