# Factory file formats

All paths are relative to an element's folder. The system element is the project root;
a subsystem `fee` lives in `elements/fee/`, its own children in `elements/fee/elements/`.

## element.md

```markdown
---
title: Front-end electronics
kind: electronics        # system | electronics | mechanical | software | generic (factory tasks)
prefix: EL               # requirement id prefix
references: [2004_StatisticalTheoryMHDTurbulence_Verma]   # Citadel citekeys
skip: [concept]          # gates this element does not need
---
What the element is and does, in a paragraph.
```

## req/<ID>.md

```markdown
---
id: EL-001
title: Conversion gain
parent: SYS-004          # the requirement this one is derived from (flow-down)
method: analysis         # analysis | test | inspection | demonstration
status: draft
allocated: [csa]         # blocks of THIS element's architecture
criterion: {metric: gain, op: ">=", value: 0.3, unit: mV/fC}   # ops: >= > <= < ==
---
The CSA and shaper shall convert at least 0.3 mV per fC of input charge.
```

The metric name in `criterion` must equal the name a verifying study reports; when both
give a unit, they must match exactly.

## architecture.yaml

```yaml
blocks:
  - {id: fee, title: Front-end electronics, kind: electronics, element: fee,
     description: "CSA + shaper + discriminators"}      # element: the subsystem folder name
interfaces:
  - {from: head.D1, to: fee.ch1, type: signal, label: charge pulse}   # block.port
allocate:                     # alternative to `allocated:` in the requirement
  SYS-004: [fee]
```

A requirement with derived requirements counts as allocated.

## studies/S00N-name/study.toml

```toml
title = "Sensor head mass budget"
task = "script"               # factory tasks lists all tasks and their params
gate = "analyse"              # analyse | design | deliver
verifies = ["ME-001"]
description = "..."

[params]                      # task params, plus any extras your script reads
file = "mass.py"
housing_wall_mm = 2.0

[inputs]                      # name = path or another study's output
stack = "/geometry/stack.yaml"        # leading / = project root; else this element's folder
spectra = "@S001:spectra.csv"         # output of S001 in this element
response = "@/S002:response.h5"       # output of the system's S002
gain = "@fee/S001:ngspice.log"        # output of another element's study
```

The task's module must be in `[modules] enabled` of `factory.toml`.

## decisions/D00N-slug.md

Created with `factory ask` (prefer it to writing the file). After the user decides:

```markdown
---
id: D001
title: Detector stack baseline
status: accepted          # proposed | accepted | rejected
raised_by: agent
date: 2026-10-18
options:
  - {id: A, title: Si only, summary: "2 × Si, simplest, protons 1–100 MeV"}
  - {id: B, title: Si + CsI, summary: "adds a calorimeter, reaches 300 MeV"}
recommended: A
chosen: A
decided: 2026-10-19
---
Context: why it matters, evidence, numbers, citekeys.

## Decision

Accepted option A: Si only.
```

## .factory/proposal.md

Not committed. Line one is the commit title the user approves with.

```markdown
Sensor-head mass budget and collimator trade

- Added ME-002 (collimator half-angle) derived from SYS-002.
- New study sensor-head/S002 sweeps collimator length; ran it: 20 mm passes both.
- Assumed Al 6061 housing, 2 mm walls.
- Check: the tungsten density in mass.py (19.3 g/cm³).
- Asked D002: tungsten vs brass collimator.

## Where I stopped

- Done: ME-002, study S002 and its run.
- Half-done: sensor-head/architecture.yaml has the collimator block but no interface yet.
- Next: add the collimator–housing interface, then rerun `factory check`.
```

## A script study

The script runs from the study folder with Factory's Python (PyYAML available):

```python
import json, os
from factory import metrics

params = json.loads(os.environ["FACTORY_PARAMS"])
inputs = json.loads(os.environ["FACTORY_INPUTS"])     # name -> absolute path
out = os.environ["FACTORY_OUTPUTS"]                   # write files here (plots, tables)
metrics.write("mass", 107.0, "g")                     # what criteria check
```

Print the working (inputs, intermediate values, result) so the run log explains the number.

## A BetterSPICE study (`bspice.run`)

```toml
task = "bspice.run"
[params]
file = "circuit.bsc"      # notebook (or .cir / .kicad_sch) kept in the study folder
analysis = "ac"           # op | ac | noise | tran | dc
output = "out"            # node the metrics are taken on (passed to bspice as --output for noise only)
source = "VIN"            # input source (optional)
fstart = 0.001            # Hz; also the lower edge of the noise integral
fstop = 10
temperature = 50          # °C
# args = "--steps 200"    # extra bspice options, verbatim
```

Runs `bspice <analysis> <file> --out json` (BetterSPICE 1.0.0: results are read from
`runs[0].result`, i.e. the first `temperature` corner; ac magnitudes are converted from dB to
linear) and keeps `output/bspice.json`. Metrics: op/dc
`v_<node>`; ac `dc_gain`, `peak_gain`, `bandwidth_3db`; noise `noise_rms` (density integrated
over fstart..fstop); tran `final`, `vmin`, `vmax`. **The run fails when the solver reports a
gmin retry** (gmin raised to nS hides femtoampere errors); the log shows the line. The module
must be in `enabled` in factory.toml.

## A Geant4 study (`factory-g4`)

```toml
task = "geant4.run"
[params]
macro = "run.mac"            # GPS source (e.g. isotropic, /gps/ang/type cos) and /run/beamOn
physics = "FTFP_BERT_EMZ"    # any Geant4 reference physics list
threads = 8                  # N or "auto" (cores / runs in flight); default: [geant4] threads in
                             # factory.toml, else factory-g4's all cores / a custom app's own
# sensitive = "D1,D2"        # volumes to record; default: the stack's layers
[inputs]
stack = "geometry/stack.yaml"   # or a .gdml file
```

```yaml
world_margin_mm: 50                       # vacuum around the stack
materials:                                # G4_* NIST names need no entry
  GAGG: {density_g_cm3: 6.63, formula: {Gd: 3, Al: 2, Ga: 3, O: 12}}
layers:                                   # front to back along +z, front face at z = 0
  - {name: Kapton, material: G4_KAPTON, thickness_um: 50, half_mm: 10}   # square
  - {name: D1, material: G4_Si, thickness_um: 300, radius_mm: 5}         # disc
  - {name: D3, material: G4_Si, thickness_um: 300, half_x_mm: 3.5, half_y_mm: 5.6}   # rectangle
  - {name: D2, material: G4_Si, thickness_um: 300, radius_mm: 5, gap_mm: 1}
volumes:                                  # housing, collimators: tubes at absolute z
  - {name: Collimator, material: G4_W, rmin_mm: 5, rmax_mm: 15, z_mm: -10, length_mm: 8}
cad:                                      # parts from eBrick, pinned; merged into the world
  - {name: Housing, ref: "repe-housing/geant4@v1#sha256:<pin>", position_mm: [0, 0, 20],
     rotation_deg: [0, 0, 0], sensitive: false}   # rotation as GDML <rotation>: frame turned
```

A `cad` part is exported as GDML by `ebrick export` (hash-checked; an unpinned ref is refused)
and its volumes placed with the origin of its frame at `position_mm`. Volume names are in
`ebrick show REF --json` (`selected.volumes`): use them in `sensitive`, or set `sensitive: true`.
The run writes `cad.json` (refs and pins). `layers` is optional when `cad` parts make the whole
geometry (a head drawn entirely in eBrick): no placeholder layer is needed. A ref may carry the
`ebrick:` prefix (optional; the old `brick:` prefix and prefix-less pins still resolve). Only
`ebrick` need be on PATH. The library is `~/Data/designs` (`EBRICK_LIBRARY`, or the older
`BRICK_LIBRARY`).

Output `events.csv`: `species,E_MeV,<volume>_keV…,back,escape`, one row per primary. `back` = the
primary last left the stack towards -z; `escape` = towards +z or sideways; both 0 = stopped
inside. `tracks = 20` (param, 0 = none) also writes `tracks.csv` and `scene.vtk` (outlines +
tracks, for f3d/ParaView). Volumes must not overlap. Place the GPS source in the macro in the same frame.
