import json
from pathlib import Path

import pytest

from factory.modules import kicad, registry
from factory.modules.api import Toolchain
from factory.project import Project


def test_registry_has_builtins():
    mods = registry.all_modules()
    assert {"core", "script", "geant4", "irene", "pic", "ngspice", "kicad", "freecad",
            "software"} <= set(mods)
    assert {"system", "generic", "electronics", "mechanical", "software"} <= set(registry.kinds())
    assert registry.kind("nonsense").id == "generic"
    assert registry.find_task("script")[1].id == "main"
    assert registry.find_task("geant4.run")[1].toolchain == "geant4"
    with pytest.raises(LookupError):
        registry.find_task("geant4.nope")


def test_params_are_typed_and_defaulted():
    _, task = registry.find_task("pic.run")
    params = task.resolve_params({"ranks": "4", "extra": 1})
    assert params == {"code": "warpx", "input": "input.deck", "ranks": 4, "extra": 1}
    assert task.toolchain_for(params) == "warpx"


def test_toolchain_versions_and_env(tmp_path):
    for v in ("11.2.0", "11.10.1", "11.4.3"):
        (tmp_path / "g4" / v / "bin").mkdir(parents=True)
    script = tmp_path / "g4/11.4.3/bin/env.sh"
    script.write_text('export G4FOO="$(pwd)/data"\n')
    tc = Toolchain("g4", env_script="bin/env.sh", root=tmp_path)
    assert tc.versions() == ["11.2.0", "11.4.3", "11.10.1"]
    assert tc.environment("11.4.3")["G4FOO"].endswith("11.4.3/data")
    with pytest.raises(LookupError, match="g4 9.0"):
        tc.environment("9.0")


def test_kicad_erc_counts_errors(tmp_path):
    from types import SimpleNamespace

    (tmp_path / "erc.json").write_text(json.dumps({"sheets": [
        {"violations": [{"severity": "error"}, {"severity": "warning"}]},
        {"violations": [{"severity": "error"}]},
    ]}))
    ctx = SimpleNamespace(outputs_dir=tmp_path)
    assert kicad.erc_collect(ctx)["erc_errors"].value == 2


def test_ngspice_meas_parsing(tmp_path):
    from types import SimpleNamespace

    from factory.modules import ngspice

    (tmp_path / "ngspice.log").write_text(
        "vmin                =  -3.67e-04 at=  2.1e-06\ngain = 3.670000e-01\n")
    found = ngspice.collect(SimpleNamespace(outputs_dir=tmp_path))
    assert found["gain"].value == pytest.approx(0.367)
    assert found["vmin"].value == pytest.approx(-3.67e-4)


def test_cargo_task_command_and_totals(tmp_path, monkeypatch):
    import shutil
    from types import SimpleNamespace

    from factory.modules import software

    monkeypatch.setattr(shutil, "which", lambda exe: "/bin/mise" if exe == "mise" else None)
    ctx = SimpleNamespace(
        params={"path": "design", "toolchain": "stable", "release": True, "features": ["a", "b"]},
        element_dir=tmp_path, run_dir=tmp_path / "run", outputs_dir=tmp_path / "run/output")
    cmd = software.cargo_command(ctx)
    assert cmd.argv == ["mise", "x", "rust@stable", "--", "cargo", "test", "--workspace",
                        "--release", "--features", "a,b"]
    assert cmd.cwd == tmp_path / "design"

    ctx.run_dir.mkdir()
    (ctx.run_dir / "log.txt").write_text(
        "test result: ok. 5 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out\n"
        "test result: FAILED. 2 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out\n")
    got = software.cargo_collect(ctx)
    assert (got["tests"].value, got["tests_passed"].value, got["tests_failed"].value) == (9, 7, 1)
    assert (ctx.outputs_dir / "cargo-test.log").exists()

    (ctx.run_dir / "log.txt").write_text("error: could not compile\n")
    with pytest.raises(ValueError):
        software.cargo_collect(ctx)


def test_viewer_lookup(tmp_path, monkeypatch):
    import shutil
    from pathlib import Path
    monkeypatch.setattr(shutil, "which", lambda exe: f"/usr/bin/{exe}")
    assert registry.viewer_for(Path("field.vtu")).id == "paraview"
    assert registry.viewer_for(Path("head.step")).id == "f3d"
    assert registry.viewer_for(Path("plot.png")).id == "image"
    assert registry.viewer_for(Path("notes.txt")) is None



def test_suite_lists_the_projects_tools_first(make):
    p = make()
    p.enable("irene")
    p.enable("geant4", False)  # a study still runs geant4.run, so the project still uses it
    p = Project.load(p.root)
    assert p.modules[-1] == "irene" and "geant4" not in p.modules
    rows = {m.id: (uses, studies) for m, uses, studies in registry.suite(p)}
    assert rows["irene"] == (True, []) and rows["geant4"][0] and rows["geant4"][1]
    assert not rows["pic"][0]
    flags = [uses for _, uses, _ in registry.suite(p)]
    assert flags == sorted(flags, reverse=True)


STACK = {
    "layers": [
        {"name": "Kap", "material": "G4_KAPTON", "thickness_um": 50, "half_mm": 10},
        {"name": "D1", "material": "G4_Si", "thickness_um": 300, "radius_mm": 5, "gap_mm": 1},
    ],
    "volumes": [{"name": "Coll", "material": "G4_W", "rmin_mm": 6, "rmax_mm": 15,
                 "z_mm": 0, "length_mm": 5}],
}


def test_stack_becomes_gdml_with_the_front_face_at_zero():
    import xml.etree.ElementTree as ET

    from factory.modules import stack

    root = ET.fromstring(stack.to_gdml(STACK))
    z = {pv.get("name"): float(pv.find("position").get("z")) for pv in root.iter("physvol")}
    assert z["Kap_pv"] == pytest.approx(0.025)  # 50 um centred behind z = 0
    assert z["D1_pv"] == pytest.approx(0.05 + 1 + 0.15)
    assert stack.sensitive(STACK) == ["Kap", "D1"]
    with pytest.raises(stack.StackError, match="radius_mm"):
        stack.to_gdml({"layers": [{"name": "X", "material": "G4_Si", "thickness_um": 1}]})


def test_rectangular_layer_is_a_box_with_its_own_x_and_y():
    import xml.etree.ElementTree as ET

    from factory.modules import stack

    rect = {"name": "D2", "material": "G4_Si", "thickness_um": 300,
            "half_x_mm": 3.5, "half_y_mm": 5.6, "gap_mm": 1}
    root = ET.fromstring(stack.to_gdml({"layers": [rect]}))
    box = next(b for b in root.iter("box") if b.get("name") == "D2_s")
    assert (float(box.get("x")), float(box.get("y")), float(box.get("z"))) == (7, 11.2, 0.3)
    assert next(pv for pv in root.iter("physvol") if pv.get("name") == "D2_pv").find(
        "position").get("z") == "1.15"
    half_x_only = {k: v for k, v in rect.items() if k != "half_y_mm"}
    for layer in (half_x_only, {**rect, "half_mm": 5}, {**rect, "radius_mm": 5}):
        with pytest.raises(stack.StackError):
            stack.placements({"layers": [layer]})


PART_GDML = """<?xml version="1.0"?>
<gdml><define><position name="plate_v0" unit="mm" x="0" y="0" z="0"/></define>
<materials/><solids>
<tessellated name="plate_solid"><triangular vertex1="plate_v0" vertex2="plate_v0"
 vertex3="plate_v0"/></tessellated>
<box name="plate_world_solid" lunit="mm" x="20" y="20" z="10"/></solids>
<structure><volume name="plate"><materialref ref="G4_Al"/><solidref ref="plate_solid"/></volume>
<volume name="plate_world"><materialref ref="G4_Galactic"/><solidref ref="plate_world_solid"/>
<physvol name="plate_pv"><volumeref ref="plate"/></physvol></volume></structure>
<setup name="Default" version="1.0"><world ref="plate_world"/></setup></gdml>"""
CAD_STACK = {"layers": [{"name": "D1", "material": "G4_Si", "thickness_um": 300, "radius_mm": 5}],
             "cad": [{"name": "Plate", "ref": "plate/sim@v2#sha256:abc", "sensitive": True,
                      "position_mm": [1, 2, -20], "rotation_deg": [0, 0, 90]}]}


def fake_ebrick(tmp_path, pin="abc"):
    def export(ref, dest):
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "plate.gdml").write_text(PART_GDML)
        return {"ref": ref.split("#")[0] + f"#sha256:{pin}", "path": str(dest / "plate.gdml"),
                "pin": pin, "behind": None, "access": "open", "licence": "CC0"}
    return export


def test_cad_part_from_ebrick_is_merged_into_the_world(tmp_path):
    import xml.etree.ElementTree as ET

    from factory.modules import stack

    cad = stack.fetch(CAD_STACK, tmp_path / "inputs", export=fake_ebrick(tmp_path))
    root = ET.fromstring(stack.to_gdml(CAD_STACK, cad))
    world = next(v for v in root.iter("volume") if v.get("name") == "World")
    pv = next(p for p in world.iter("physvol") if p.get("name") == "plate_pv")
    assert pv.find("position").attrib["z"] == "-20"
    assert pv.find("rotation").attrib["z"] == "90"
    assert [v.get("name") for v in root.iter("volume")].count("plate_world") == 0
    assert stack.sensitive(CAD_STACK, cad) == ["D1", "plate"]
    assert cad[0].pin == "abc" and cad[0].ref.endswith("#sha256:abc")

    from factory.modules import scene

    box = scene.cad_outlines(cad)  # 20 x 20 x 10 box turned by Geant4's convention, then moved
    xs = {round(p[0], 6) for pts, _ in box for p in pts}
    assert len(box) == 12 and xs == {-9.0, 11.0}
    assert scene._turn((1, 0, 0), (0, 0, 90)) == pytest.approx((0, -1, 0))


def test_stack_of_cad_parts_only_needs_no_layers(tmp_path):
    import xml.etree.ElementTree as ET

    import yaml

    from factory.modules import stack

    path = tmp_path / "stack.yaml"
    path.write_text(yaml.safe_dump({"cad": CAD_STACK["cad"]}))
    spec = stack.load(path)
    cad = stack.fetch(spec, tmp_path / "inputs", export=fake_ebrick(tmp_path))
    world = next(v for v in ET.fromstring(stack.to_gdml(spec, cad)).iter("volume")
                 if v.get("name") == "World")
    assert [p.get("name") for p in world.iter("physvol")] == ["plate_pv"]
    assert stack.sensitive(spec, cad) == ["plate"]
    path.write_text("world_margin_mm: 10\n")
    with pytest.raises(stack.StackError, match="no layers or cad"):
        stack.load(path)


def test_cad_part_must_be_pinned_and_match_its_pin(tmp_path):
    from factory.modules import stack

    unpinned = {**CAD_STACK, "cad": [{"name": "P", "ref": "plate/sim@latest"}]}
    with pytest.raises(stack.StackError, match="pin"):
        stack.fetch(unpinned, tmp_path, export=fake_ebrick(tmp_path))
    with pytest.raises(stack.StackError, match="pin"):
        stack.fetch(CAD_STACK, tmp_path, export=fake_ebrick(tmp_path, pin="other"))


def test_geant4_run_command_from_a_stack(make, monkeypatch):
    import yaml

    from factory.modules.api import RunContext
    from factory.modules.geant4 import run_command

    p = make()
    stack_file = p.root / "stack.yaml"
    stack_file.write_text(yaml.safe_dump(STACK))
    study = p.study("S001")
    outputs = p.root / "out"
    ctx = RunContext(p, study, "r1", outputs.parent, {
        "app": "factory-g4", "macro": "m.mac", "physics": "QBBC", "sensitive": "", "threads": 4,
        "tracks": 5,
    }, {"stack": stack_file})
    fetched = []
    monkeypatch.setattr("factory.modules.stack.fetch", lambda _, dest: fetched.append(dest) or [])
    argv = run_command(ctx).argv
    assert fetched == [ctx.run_dir / "input"]  # CAD the run read goes in input/
    gdml = ctx.outputs_dir / "geometry.gdml"
    assert gdml.is_file()
    assert argv[:9] == ["factory-g4", "--gdml", str(gdml), "--physics", "QBBC",
                        "--tracks", "5", "--sensitive", "Kap,D1"]
    assert argv[-3:] == [str(study.dir / "m.mac"), "-t", "4"]

    ctx.params.update(app="custom-g4", threads=None)
    assert "-t" not in run_command(ctx).argv

    # [geant4] threads = "auto" in factory.toml: the cores shared by the runs in flight, recorded
    monkeypatch.setattr("os.sched_getaffinity", lambda _: set(range(24)))
    monkeypatch.setattr("factory.modules.geant4._in_flight", lambda _: 4)
    p.geant4 = {"threads": "auto"}
    argv = run_command(ctx).argv
    assert argv[-2:] == ["-t", "6"] and ctx.params["threads"] == 6
    ctx.params["threads"] = 2  # a study's own value wins
    assert run_command(ctx).argv[-2:] == ["-t", "2"]


def test_g4app_orders_events_and_tracks_across_runs(tmp_path):
    import os
    import subprocess
    from itertools import groupby
    from pathlib import Path

    from factory.modules import stack
    from factory.modules.geant4 import TOOLCHAIN

    prefix = TOOLCHAIN.prefix()
    if not prefix:
        pytest.skip("requires the Geant4 toolchain")
    build = tmp_path / "build"
    subprocess.run(["cmake", "-S", Path(stack.__file__).parent / "g4app", "-B", build,
                    f"-DCMAKE_PREFIX_PATH={prefix}"], check=True)
    subprocess.run(["cmake", "--build", build], check=True)
    env = {**os.environ, **TOOLCHAIN.environment()}
    geometry = tmp_path / "g.gdml"
    geometry.write_text(stack.to_gdml({"layers": [
        {"name": "D1", "material": "G4_Si", "thickness_um": 300, "radius_mm": 5},
    ]}))
    macro = tmp_path / "run.mac"
    macro.write_text("/gps/particle e-\n/gps/pos/centre 0 0 -1 mm\n/gps/direction 0 0 1\n"
                     "/run/eventModulo 1500 0\n/gps/energy 2 MeV\n/run/beamOn 6000\n"
                     "/gps/energy 1 MeV\n/run/beamOn 300\n")
    results = []
    for workers in (1, 4):
        out = tmp_path / str(workers)
        out.mkdir()
        subprocess.run([build / "factory-g4", "--gdml", geometry, "--tracks", "3",
                        "-t", str(workers), macro], cwd=out, check=True, timeout=90,
                       env={**env, "FACTORY_OUTPUTS": str(out)})
        results.append(tuple((out / f).read_bytes() for f in ("events.csv", "tracks.csv")))
    assert results[0] == results[1]
    events, tracks = results[0]
    assert [r.split(b",")[1] for r in events.splitlines()[1:]] == [b"2"] * 6000 + [b"1"] * 300
    assert [key for key, _ in groupby(r.split(b",")[0] for r in tracks.splitlines()[1:])] == [
        b"0", b"1", b"2", b"0", b"1", b"2"]


def test_scene_is_valid_vtk_with_outlines_and_tracks(tmp_path):
    from factory.modules import scene

    tracks = tmp_path / "tracks.csv"
    tracks.write_text("event,track,parent,particle,x,y,z\n"
                      "0,1,0,e-,0,0,-5\n0,1,0,e-,0,0,0\n0,1,0,e-,1,0,0.1\n"
                      "0,2,1,gamma,1,0,0.1\n0,2,1,gamma,2,0,3\n0,3,1,e-,1,0,0.1\n")
    out = scene.build(STACK, tracks, tmp_path / "scene.vtk")
    text = out.read_text().splitlines()
    n_points = int(next(t for t in text if t.startswith("POINTS")).split()[1])
    head = next(i for i, t in enumerate(text) if t.startswith("LINES"))
    n_lines = int(text[head].split()[1])
    cells = [list(map(int, t.split())) for t in text[head + 1:head + 1 + n_lines]]
    assert sum(len(c) - 1 for c in cells) == n_points
    assert max(i for c in cells for i in c[1:]) == n_points - 1
    kinds = [int(t) for t in text[-n_lines:]]
    assert kinds.count(0) == 1 and kinds.count(1) == 1  # the 1-point track is dropped
    assert kinds.count(scene.OUTLINE) == n_lines - 2


def _bspice_study(make, tmp_path, monkeypatch, stdout, stderr="", analysis="ac"):
    """A study that runs a fake ``bspice`` printing the given JSON; like 1.0.0 it rejects
    --node, and --output outside ``noise``."""
    import stat

    fake = tmp_path / "bin" / "bspice"
    fake.parent.mkdir()
    fake.write_text(f"#!/bin/sh\ncase \"$*\" in *--node*) exit 2;; esac\n"
                    f"case \"$1\" in noise) ;; *) case \"$*\" in *--output*) exit 2;; esac;; esac\n"
                    f"cat <<'J'\n{stdout}\nJ\necho '{stderr}' >&2\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{fake.parent}:/usr/bin:/bin")
    p = make()
    study = p.root / "elements/fee/studies/S009-bspice"
    study.mkdir()
    (study / "circuit.bsc").write_text("{}")
    (study / "study.toml").write_text(
        f'title = "AC"\ntask = "bspice.run"\n[params]\nfile = "circuit.bsc"\n'
        f'analysis = "{analysis}"\n'
        'output = "out"\nfstart = 0.001\nfstop = 10\n')
    return Project.load(p.root), "fee/S009"


AC = json.dumps({"frequency": [0.01, 0.1, 1, 10], "traces": {"V(out)": [100, 90, 10, 1]}})


def test_bspice_study_extracts_metrics(make, tmp_path, monkeypatch):
    from factory import runs

    p, sid = _bspice_study(make, tmp_path, monkeypatch, AC)
    run = runs.execute(p, p.study(sid))
    assert run.status == "done", run.error
    assert run.metrics["dc_gain"].value == 100
    assert 0.1 < run.metrics["bandwidth_3db"].value < 0.2  # 70.7 between 0.1 (90) and 1 (10)


def test_bspice_1_0_0_json(make, tmp_path, monkeypatch):
    from factory import runs

    p, sid = _bspice_study(make, tmp_path, monkeypatch,
                           (Path(__file__).parent / "bspice_ac_1_0_0.json").read_text())
    run = runs.execute(p, p.study(sid))  # runs[0].result, V(OUT) in dB -> linear
    assert run.status == "done", run.error
    assert run.metrics["dc_gain"].value == pytest.approx(1.31e11, rel=0.01)
    assert 0.1 < run.metrics["bandwidth_3db"].value < 1e6



def test_bspice_1_0_0_op_json(make, tmp_path, monkeypatch):
    from factory import runs

    p, sid = _bspice_study(make, tmp_path, monkeypatch,
                           (Path(__file__).parent / "bspice_op_1_0_0.json").read_text(),
                           analysis="op")
    run = runs.execute(p, p.study(sid))
    assert run.status == "done", run.error
    assert run.metrics["v_out"].value == pytest.approx(-1.818e-3, rel=1e-3)


def test_bspice_gmin_retry_fails_the_run(make, tmp_path, monkeypatch):
    from factory import runs

    p, sid = _bspice_study(make, tmp_path, monkeypatch, AC,
                           stderr="warning: convergence failed, gmin raised to 1e-9")
    run = runs.execute(p, p.study(sid))
    assert run.status == "failed" and run.returncode == 3


def test_bspice_integrated_noise():
    from factory.modules import bspice

    # flat 2 /sqrt(Hz) over 0..4 Hz, clipped to 1..3 Hz -> 2 * sqrt(2)
    assert bspice.integrated_noise([0, 1, 2, 3, 4], [2] * 5, 1, 3) == pytest.approx(2 * 2**0.5)
