import pytest

from factory import config, pipeline, runs, trace, vault
from factory.project import ProjectError, write_study


def by_id(p):
    return {t.requirement.id: t for t in trace.trace(p)}


def test_order_and_cycles(make):
    p = make("blank")
    write_study(p.root / "studies/S001-a", {"task": "script", "inputs": {"x": "@S002:out"}})
    write_study(p.root / "studies/S002-b", {"task": "script"})
    assert [s.key for s in pipeline.order(p.studies())] == ["S002", "S001"]
    assert pipeline.downstream(p.studies(), "S002") == ["S001"]
    write_study(p.root / "studies/S002-b", {"task": "script", "inputs": {"y": "@S001:out"}})
    with pytest.raises(ProjectError, match="cycle"):
        pipeline.order(p.studies())


def test_run_metrics_trace_and_staleness(make):
    p = make()
    assert pipeline.states(p)["S001"].status == pipeline.PENDING
    run = runs.execute(p, p.study("S001"))
    assert run.status == "done", vault.find_log(runs.run_dir(p, run)).read_text()
    assert run.metrics["G_geom"].unit == "cm2 sr"
    assert pipeline.states(p)["S001"].status == pipeline.OK
    assert by_id(p)["SYS-002"].status == trace.PASS
    assert by_id(p)["SYS-003"].status == trace.PENDING
    folder = runs.run_dir(p, run)
    assert (folder / "run/metrics.json").is_file() and (folder / "run/log.txt").is_file()
    assert not (folder / "metrics.json").exists() and not (folder / "log.txt").exists()

    # a run written in the earlier layout (committed in a project) is still read
    for name in ("metrics.json", "log.txt"):
        (folder / "run" / name).rename(folder / name)
    assert runs.read_metrics(folder)["G_geom"].unit == "cm2 sr"
    assert vault.find_log(folder) == folder / "log.txt"

    stack = p.root / "geometry/stack.yaml"
    stack.write_text(stack.read_text().replace("gap_mm: 20.0", "gap_mm: 500.0"))
    st = pipeline.states(p)
    assert st["S001"].status == pipeline.STALE
    assert st["sensor-head/S001"].status == pipeline.PENDING  # it never ran
    assert by_id(p)["SYS-002"].status == trace.STALE
    runs.execute(p, p.study("S001"))
    assert by_id(p)["SYS-002"].status == trace.FAIL


def test_cross_element_inputs_and_root_paths(make):
    p = make()
    s = p.study("sensor-head/S001")
    assert s.inputs["stack"] == "/geometry/stack.yaml"
    assert pipeline.resolve_inputs(p, s)["stack"] == p.root / "geometry/stack.yaml"
    assert runs.execute(p, s).metrics["mass"].unit == "g"
    write_study(p.root / "elements/fee/studies/S002-x",
                {"task": "script", "inputs": {"g": "@/S001:g", "m": "@sensor-head/S001:m"}})
    assert p.study("fee/S002").upstream() == ["S001", "sensor-head/S001"]


def test_staleness_flows_downstream(make):
    p = make("blank")
    d = p.root / "studies"
    write_study(d / "S001-a", {"task": "script", "params": {"file": "a.py"}})
    (d / "S001-a/a.py").write_text(
        "import os,pathlib\npathlib.Path(os.environ['FACTORY_OUTPUTS'],'v').write_text('1')\n")
    write_study(d / "S002-b", {"task": "script", "params": {"file": "b.py"},
                               "inputs": {"v": "@S001:v"}})
    (d / "S002-b/b.py").write_text(
        "import json,os\nprint(open(json.loads(os.environ['FACTORY_INPUTS'])['v']).read())\n")
    for key in ("S001", "S002"):
        assert runs.execute(p, p.study(key)).status == "done"
    assert {k: v.status for k, v in pipeline.states(p).items()} == {"S001": "ok", "S002": "ok"}
    (d / "S001-a/a.py").write_text((d / "S001-a/a.py").read_text() + "# changed\n")
    st = pipeline.states(p)
    assert st["S001"].status == st["S002"].status == pipeline.STALE
    assert "upstream" in st["S002"].reason


def test_failed_and_missing_tools(make):
    p = make("blank")
    write_study(p.root / "studies/S001-x", {"task": "script", "params": {"file": "x.py"}})
    (p.root / "studies/S001-x/x.py").write_text("raise SystemExit(3)\n")
    run = runs.execute(p, p.study("S001"))
    assert (run.status, run.returncode) == ("failed", 3)
    assert pipeline.states(p)["S001"].status == pipeline.FAILED
    t = make("plasma-thruster", "t")
    assert "warpx" in runs.execute(t, t.study("S002")).error


def test_flow_down_rolls_up(make):
    p = make()
    assert by_id(p)["SYS-005"].status == trace.PENDING  # ME-001 has not run
    runs.execute(p, p.study("sensor-head/S001"))
    t = by_id(p)["SYS-005"]
    assert (t.status, t.children) == (trace.PASS, ["ME-001"])
    # SYS-001 waits on SYS-003 (Geant4) and SYS-004 → EL-001 (ngspice)
    assert by_id(p)["SYS-001"].status == trace.PENDING
    assert trace.problems(p) == []


def test_software_tests_are_metrics(make):
    p = make()
    run = runs.execute(p, p.study("fsw/S001"))
    assert run.status == "done", vault.find_log(runs.run_dir(p, run)).read_text()
    assert run.metrics["tests"].value == 1 and run.metrics["tests_failed"].value == 0
    assert by_id(p)["SW-001"].status == trace.PASS


def test_failing_derived_requirement_fails_the_parent(make):
    p = make()
    me = p.root / "elements/sensor-head/req/ME-001.md"
    me.write_text(me.read_text().replace("value: 300", "value: 50"))
    runs.execute(p, p.study("sensor-head/S001"))
    assert by_id(p)["ME-001"].status == trace.FAIL
    assert by_id(p)["SYS-005"].status == trace.FAIL
    assert "ME-001" in by_id(p)["SYS-005"].reason


def test_fingerprints_match_runs_recorded_before_the_digest_cache(tmp_path):
    import hashlib

    (tmp_path / "d" / "sub").mkdir(parents=True)
    (tmp_path / "d" / "a.txt").write_text("alpha")
    (tmp_path / "d" / "sub" / "b.bin").write_bytes(b"\0beta")
    old = hashlib.sha256(b"a.txt\0alpha\0" + b"sub/b.bin\0\0beta\0").hexdigest()
    assert pipeline.hash_tree(tmp_path / "d") == old
    assert pipeline.hash_tree(tmp_path / "d" / "a.txt") == hashlib.sha256(b"alpha").hexdigest()
    (tmp_path / "d" / "a.txt").write_text("alphA")
    assert pipeline.hash_tree(tmp_path / "d") != old


def test_runs_are_filed_in_vault_with_their_parents(make, monkeypatch):
    import tomllib

    # as if script made Geant4's data: Vault accepts the type geant4 is filed under
    monkeypatch.setattr(vault, "TYPES", {"script": vault.TYPES["geant4"]})
    p = make("blank")
    d = p.root / "studies"
    write_study(d / "S001-a", {"task": "script", "params": {"file": "a.py"}})
    (d / "S001-a/a.py").write_text(
        "import os,pathlib\npathlib.Path(os.environ['FACTORY_OUTPUTS'],'v').write_text('1')\n")
    write_study(d / "S002-b", {"task": "script", "params": {"file": "b.py"},
                               "inputs": {"v": "@S001:v"}})
    (d / "S002-b/b.py").write_text("raise SystemExit(3)\n")
    up = runs.execute(p, p.study("S001"))
    down = runs.execute(p, p.study("S002"))

    def record(run):
        folder = runs.run_dir(p, run)
        assert folder.parent == p.store_root / "simulations" / "radiation_transport"
        return folder, tomllib.loads((folder / "record.toml").read_text())

    folder, rec = record(up)
    assert rec["status"] == "complete" and (folder / "output/v").is_file()
    assert {f["path"] for f in rec["files"]} >= {"output/v", "run/log.txt"}
    _, rec = record(down)
    assert rec["status"] == "failed" and len(rec["parents"]) == 1
    assert rec["parents"][0].endswith(up.id)


def test_calculations_stay_in_the_project_and_leave_vault(make):
    p = make("blank")
    d = p.root / "studies"
    write_study(d / "S001-a", {"task": "script", "params": {"file": "a.py"}})
    (d / "S001-a/a.py").write_text(
        "import os,pathlib\npathlib.Path(os.environ['FACTORY_OUTPUTS'],'v').write_text('1')\n")
    write_study(d / "S002-b", {"task": "script", "params": {"file": "b.py"},
                               "inputs": {"v": "@S001:v"}})
    (d / "S002-b/b.py").write_text(
        "import json,os\nv = json.loads(os.environ['FACTORY_INPUTS'])['v']\n"
        "assert open(v).read() == '1'\n")
    up = runs.execute(p, p.study("S001"))
    down = runs.execute(p, p.study("S002"))
    assert down.status == "done", vault.find_log(runs.run_dir(p, down)).read_text()
    assert runs.run_dir(p, up) == d / "S001-a/runs" / up.id
    assert (d / "S001-a/runs" / up.id / "output/v").is_file()
    assert not (p.store_root / "simulations").exists()

    # an older run that was filed in Vault moves back into the project
    study = p.study("S001")
    stray = p.store_root / "simulations/script" / vault.record_id(p, study, up.id)
    (stray / "output").mkdir(parents=True)
    (stray / "record.toml").write_text('id = "x"\n')
    (stray / "output/w").write_text("2")
    (stray / "log.txt").write_text("old log")  # earlier layout, put into the current one
    (stray / "inputs").mkdir()
    assert (up.id, "moved from Vault to the project") in vault.migrate(p, p.root, runs.history)
    assert (d / "S001-a/runs" / up.id / "output/w").read_text() == "2"
    assert (d / "S001-a/runs" / up.id / "run/log.txt").read_text() == "old log"
    assert (d / "S001-a/runs" / up.id / "input").is_dir()
    assert not (d / "S001-a/runs" / up.id / "record.toml").exists()
    assert not (p.store_root / "simulations/script").exists()


def test_host_in_run_records_is_configurable(make, monkeypatch):
    p = make()
    monkeypatch.setenv("FACTORY_HOST", "lab-pc")
    assert runs.execute(p, p.study("S001")).host == "lab-pc"
    monkeypatch.setenv("FACTORY_HOST", "-")
    assert runs.execute(p, p.study("S001")).host == ""
    monkeypatch.delenv("FACTORY_HOST")
    config.save({"host": "from-config"})
    assert runs.execute(p, p.study("S001")).host == "from-config"
