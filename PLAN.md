# Factory — plan

> A universal workbench for developing anything — a particle telescope, a plasma
> thruster, a circuit board, a piece of software. One loop, applied at every level:
> describe, research, architect, conceive, analyse until proven, lock, then break the
> product into subsystems and run the same loop on each, down to a design, a report and a BOM.

Status: Phase 0b done (2026-10-12) plus the human-in-the-loop agent workflow (2026-10-18),
integrated agent sessions (2026-10-19) and the IRENE environment module (2026-10-28, built
from AFRL source, verified against AFRL's expected output); 56 tests; on GitHub. Geant4
not built yet (`xerces-c` is now installed).

## Vision

Developing a product is the same process whatever the product is:

1. **Describe** the system and write its **requirements**.
2. **Research**: literature review (Citadel), notes and analysis (Obsidian).
3. **Architect**: a **block diagram** — blocks, interfaces, which block meets which requirement.
4. **Conceive**: a concept design (anatomy figures, sketches, first numbers in Pascaline).
5. **Analyse and iterate**: simulations and calculations, compared against the requirements,
   with plots and 3D views of the results, until the architecture is **proven**.
6. **Lock**: an Obsidian report of the evidence, and a baseline that freezes the architecture.
7. **Decompose**: each block becomes a **subsystem** (electronics, mechanics, software…) with
   requirements allocated from the parent. **Each subsystem runs the same loop** with its own
   tools (SPICE for circuits, FEA for structures, unit tests for software).
8. **Design and deliver**: KiCad schematic and layout, 3D CAD, code — ending in a report,
   a BOM and manufacturing outputs.

Factory is the one interface over that loop. It does not replace the specialist tools; it
launches them, versions what they produce, runs the analyses, traces every result to a
requirement and writes the reports.

```
                 ┌──────────── System (particle telescope) ─────────────┐
                 │ describe → research → architect → concept → analyse ⟲ │
                 │                     → lock (report + baseline)         │
                 └───────────┬────────────────┬───────────────┬──────────┘
                    allocate │ requirements   │               │
             ┌───────────────▼───┐ ┌──────────▼────────┐ ┌────▼──────────────┐
             │ Front-end elec.   │ │ Sensor head (mech)│ │ Flight software   │
             │ same loop:        │ │ same loop:        │ │ same loop:        │
             │ SPICE ⟲ → KiCad   │ │ FEA/thermal ⟲ →   │ │ tests ⟲ → code    │
             │ → report + BOM    │ │ CAD → drawings,BOM│ │ → release         │
             └───────────────────┘ └───────────────────┘ └───────────────────┘
                                 roll-up: system BOM, verification matrix, reports
```

## Core model

The scaffold had *project → stages → studies*. Vision v2 makes it recursive:

| Noun | What it is | Lives in |
|---|---|---|
| **Project** | A git repo; settings, modules, toolchains, Obsidian link | `factory.toml` |
| **Element** | A node of the product breakdown: system, subsystem, component. Has a **kind** (system, electronics, mechanical, software, generic) that decides its default tools | `element.md` in its folder; children under `elements/` |
| **Gate** | The fixed loop every element goes through: Describe · Research · Architect · Concept · Analyse · Lock · Design · Deliver. Status comes from content, not ticking boxes; an element may **skip** gates (`skip: [research]`) | computed |
| **Requirement** | Text + verification method + optional metric criterion; `parent` links flow down from the parent element; `allocated` names the block that must meet it | `req/*.md` per element |
| **Architecture** | Blocks, ports, interfaces, requirement allocation. A block can become a child element | `architecture.yaml` per element |
| **Study** | An analysis or simulation: a module task + params + inputs; sweeps for trade studies | `studies/S001-*/study.toml` |
| **Run** | One execution with provenance and metrics | record in git; simulation data in Vault (one record per run), other runs' data beside the record |
| **Decision** | A recorded choice (trade-off outcome, architecture option chosen) with the evidence linked | `decisions/D001-*.md` |
| **Report** | Markdown generated from live data (description, diagram, trace table, plots, citations) + your text | Obsidian vault |
| **Note** | Anything you write while working: research, analysis, meetings | Obsidian vault |
| **Baseline** | An element locked at a gate: git tag `<element>/<gate>-vN` + the frozen report | git tags |
| **Deliverable** | What design produces: BOM, Gerbers, STEP, drawings, PDF, release | `out/` (generated, reproducible) |
| **Module** | Plugin: tasks, tools, viewers, file kinds, toolchains, element kinds, report blocks, checks | Python package |

### Gate status is computed, not declared

| Gate | Done when |
|---|---|
| Describe | `element.md` has a description and at least one requirement |
| Research | Citadel references listed in `element.md`, or notes in the element's vault folder |
| Architect | `architecture.yaml` exists; every requirement is allocated to a block (or to the element itself) |
| Concept | a concept note or figure exists |
| Analyse | every requirement with method *analysis* passes on up-to-date runs |
| Lock | a baseline tag exists and nothing it covers changed since (else: **unlocked by change**) |
| Design | design files exist and their checks pass (ERC/DRC, CAD checks, tests) |
| Deliver | deliverables are generated from the current design (BOM, outputs, final report) |

So "the architecture is proven against the requirements" is a visible state, not an opinion.
Changing a locked element's inputs shows it as unlocked; children whose allocated
requirements changed show as affected.

### Element kinds = module bundles (universal, not hardware-only)

| Kind | Analyse with | Design with | Deliver |
|---|---|---|---|
| system | geant4, pic/mhd, omere, script, pascaline | — (architecture) | system report, verification matrix, BOM roll-up |
| electronics | ngspice, script | KiCad (schematic, layout, ERC/DRC) | BOM, Gerbers, schematic PDF, report |
| mechanical | FEA (CalculiX/Elmer), thermal, script | FreeCAD / build123d | STEP, drawings, mechanical BOM |
| software | tests, benchmarks (pytest or cargo metrics) | code repo | release, test report |
| generic | script, pascaline | files | report |

New kinds come from modules (e.g. *optics*, *thruster*), not from the core.

## Architecture: block diagram as data

```yaml
# architecture.yaml (system)
blocks:
  - {id: head, title: Sensor head, kind: mechanical, element: sensor-head}
  - {id: fee,  title: Front-end electronics, kind: electronics, element: fee}
  - {id: fsw,  title: Flight software, kind: software}
interfaces:
  - {from: head.D1, to: fee.ch1, type: signal, label: charge pulse}
  - {from: fee.adc, to: fsw.spi, type: data, label: SPI 10 MHz}
allocate:
  SYS-004: [fee]        # energy threshold → front-end
  SYS-007: [head]       # mass
```

- Text in git is the source of truth (diffable, agent-editable).
- **TUI view**: rendered with box drawing (layout from Graphviz `dot -Tplain`); select a block
  to see its requirements, interfaces and child element.
- **Exports**: SVG (D2 or Graphviz) for reports; an **Obsidian Canvas** (`.canvas`) so the
  diagram is browsable next to the notes. Editing back from Canvas is a later option.
- `factory decompose fee` creates the child element with its allocated requirements stubbed
  as children (`EL-001 parent: SYS-004`).

## Seeing results: viewers

A **viewer** is a module capability, like a tool: file kinds → how to show them.

| Content | Viewer | How it feels in Omarchy |
|---|---|---|
| Plots (PNG/SVG from runs) | inline in the TUI (textual-image), like Citadel previews | in place |
| Interactive plots | matplotlib/plotly window | tiled window next to the TUI |
| 3D fields, meshes, ntuples → VTK (`.vtu`, `.vtk`, `.pvd`, HDF5) | **ParaView** standalone, opened by Factory with a prepared state (`pvpython` script per study) | its own window, Hyprland rule, theme colours |
| Quick 3D look: STEP, STL, GLTF, VTK | **f3d** (fast, minimal) | floating window, instant |
| Geometry for Geant4 (GDML) | Geant4 Qt viewer | window |
| Schematic / PCB | KiCad, or SVG export inline | window / in place |
| Block diagram | TUI render, Obsidian Canvas | in place / Obsidian |
| Reports | Obsidian, PDF via pandoc | Obsidian |

All available from the Arch repos: paraview 6.1, f3d 3.5, kicad 10, ngspice 47, freecad 1.1,
d2, graphviz; Obsidian is installed.

## Where things live (decided 2026-10-12)

| What | Where | Why |
|---|---|---|
| Sourced knowledge: papers, books, standards | **Citadel** | one library, cited by key |
| Produced knowledge: notes, analyses, reports | **Obsidian vault** (`<vault>/Projects/<project>/<element>/`) | where you read and write |
| Design data: requirements, architecture, studies, CAD, KiCad, code | **project git repo** | versioned, reproducible, diffable |
| Simulation data (IRENE, Geant4, PIC, ngspice runs) | **Vault** (`~/Data/simulations/<type>/…`) | too big for git; findable by every tool |
| Script and calculation runs | **project git repo** (`studies/<study>/runs/<run id>/`) | small; the work, not data |

- The vault is not set up yet; its path is a Factory setting (`vault` in
  `~/.config/factory/config.toml`). Without it, note and report features say so and wait.
- **Reports** are generated into the vault from a template per gate, with data blocks filled
  from the repo (description, block diagram SVG, trace table, plots, decisions, BOM) around
  sections you write; regenerating refreshes only the marked data blocks.
- **Locking** an element tags the repo and records the hash of each report and note it
  relies on, so a baseline still proves which evidence it was locked with even though the
  vault is outside git.
- Citations use Citadel keys; report generation resolves them through Citadel's JSON CLI.
- Requirements stay in the repo (design data, and the future requirements app edits them).
  An Obsidian Base can still show them if the vault links to the repo's `req/` folders.

### Run data in Vault (decided 2026-12-01)

The run store is replaced by Vault (`~/Projects/vault`), the user's results library, so
every tool finds a run by what it is rather than by a Factory path. (Not to be confused with
the Obsidian vault above.)

- One Vault record per run, `simulations/<type>/<project>-<study>-<run id>` (type from the
  module: `irene` → `rad_environment`, `geant4` → `transport`, else the module's name). The
  id is derived, so Factory needs no lookup; `[store] root` is the library (default `~/Data`).
- Record contents: `output/` (what the task wrote, `ctx.outputs_dir`), `log.txt`, `metrics.json`.
  `vault new` opens it when the run starts, `vault seal` hashes and closes it (complete, or
  failed for failed and cancelled runs); upstream runs (`@S001:…` inputs) become `parents`.
- Every run is filed, whatever its status. The run record in git stays the provenance.
- Factory calls the `vault` command; it does not import it. Without it a run cannot start.
- `factory store-migrate` copies the runs of the older store (`~/Data/factory`) into Vault;
  the old store is kept until the user deletes it.

### Only simulation data in Vault (decided 2026-12-01)

Vault organises data, not the scripts and calculations that use it; filing every run put 93
script runs (logs, metrics, plots) among the simulation results.

- Filed in Vault: runs of `irene` → `rad_environment`, `geant4` → `transport`, `pic` →
  `plasma`, `ngspice` → `circuit` (`vault.TYPES`). Supersedes "else the module's name" and
  "every run is filed" above.
- Every other run (`script`, `kicad`, `publication`, `software`, …) keeps `log.txt`,
  `metrics.json` and `output/` in `studies/<study>/runs/<run id>/`, beside its run record,
  committed with the project. The study fingerprint already skips `runs/`.
- `factory store-migrate` also moves such runs out of Vault into the project.

### One record layout (decided 2026-12-17)

Vault now defines one layout for every producer, so `~/Data` is organised by what the data
is, not by the tool that wrote it: `<root>/<domain>/<type>/<id>/` with `record.toml`,
`input/` (what the tool was given), `output/` (what it wrote, untouched), `run/` (log,
metrics) and `data/` (normalised copies). Vault renamed `transport` to
`radiation_transport` and refuses the old name.

- `geant4` runs are filed as `radiation_transport`. Supersedes `transport` above.
- Every new run, filed or kept in the project, writes `run/log.txt` and `run/metrics.json`
  (`factory.metrics.write`, IRENE's dose table) and its inputs in `input/` (`ctx.input_dir`,
  Geant4's CAD).
- Old runs are committed in projects and not rewritten: every reader (`factory log`, the
  TUI's run log, cargo's collect, metrics) falls back to top-level `log.txt`/`metrics.json`.
  Metrics from both places are merged, `run/` winning, so a script that still writes
  `$FACTORY_OUTPUTS/../metrics.json` keeps working.
- `factory store-migrate` copies into the new layout; `vault migrate` moves records already
  in Vault, so Factory does not rewrite them.

## Iteration and trade studies

- A study can **sweep** parameters (`[sweep] gap_mm = [10, 20, 50]`); the run produces a
  table of metrics per point and a plot. The TUI shows which points pass the requirements.
- Choosing an option writes a **decision** (`D003: gap 20 mm — passes SYS-002 with margin
  and keeps mass under SYS-007`) that links the runs as evidence.
- An element can hold **architecture variants** (`architecture.yaml`, `architecture.B.yaml`)
  analysed side by side until one is locked.

## Project layout

```
ptel/                                   ← git repo
├── factory.toml                        ← project settings, modules, toolchains
├── element.md                          ← root element: system description (kind: system)
├── req/SYS-001.md …
├── architecture.yaml
├── concept/  decisions/                 ← notes & reports go to the vault, not here
├── studies/S001-geometric-factor/
├── elements/
│   ├── fee/                            ← kind: electronics
│   │   ├── element.md  req/EL-001.md …  architecture.yaml (optional)
│   │   ├── studies/S001-csa-noise/     ← ngspice
│   │   ├── design/fee.kicad_pro …      ← KiCad
│   │   ├── out/bom.csv  out/gerbers/
│   └── sensor-head/                    ← kind: mechanical
│       ├── design/head.FCStd  studies/S001-modal/  out/head.step
└── .factory/                           ← cache (not committed)
```

Requirement ids carry the element prefix (`SYS-`, `EL-`, `ME-`, `SW-`), set in `element.md`.
Study ids are local to their element; across elements they are written `fee/S001`.

## TUI

```
┌ Factory · Particle telescope · main @ 3f2a… ─────────────── ⟳ fee/S002 62% ┐
│ Elements          │ System — gates                                         │
│ ▾ ◆ System    ●   │ Describe ✓  Research ✓  Architect ✓  Concept ✓          │
│   ├ ⏚ FEE     ○   │ Analyse ● 2 stale  Lock ○  Design —  Deliver —          │
│   ├ ▦ Head    ○   ├────────────────────────────────────────────────────────┤
│   └ λ FSW     ○   │ Overview Requirements Architecture Studies Results     │
│                   │ Design Reports                                          │
│ Trace (system)    │  ┌─────────┐ charge  ┌─────────┐ SPI  ┌─────────┐       │
│ ✓ 9 ✗ 1 ● 2 ○ 3   │  │  Head   │────────▶│   FEE   │─────▶│   FSW   │       │
│                   │  └─────────┘ pulse   └─────────┘      └─────────┘       │
└ r run · v view · o open · g report · L lock · d decompose · ? help ───────┘
```

- **Left**: the element tree with each element's gate progress, and the trace summary.
- **Right**: the gate bar for the selected element, then tabs: Overview · Requirements
  (with parent/children flow-down) · Architecture (block diagram) · Studies · Results
  (runs, metrics, plots inline, `v` opens ParaView/f3d) · Design (files, tools, checks) ·
  Reports (generate, open in Obsidian).
- Everything stays a CLI verb with `--json` for agents.

## Agents and the human in the loop (decided 2026-10-18)

Factory is agent-first, and the human stays the engineer of record.

- **Start an agent** with `a` in the TUI (or `factory agent [element] [-t task] [-w]`):
  Claude Code opens in its own Omarchy window in the project folder, briefed with the
  element, its next gate, open decisions and unreviewed work, and asked to summarise and
  propose before it builds.
- **The `factory` skill** carries the recipe and the protocol: orient on decisions and
  pending review; propose before cross-cutting work; `factory ask` on real trade-offs;
  leave changes uncommitted with a **proposal** (`.factory/proposal.md`, line one = commit
  title); hand over.
- **Guardrails, enforced:** every project has `.claude/settings.json` denying `git commit`,
  `push`, `reset`, `checkout`, `restore`, `tag`, `rebase`, `factory lock`, `decide`,
  `approve`, `reject` (verified: a live session's commit was blocked). Prefix rules can be
  sidestepped (`git -C . commit`), so the real gate is review: nothing reaches history
  unless the human approves it.
- **Review tab** (`8`, label shows the count): the proposal, pending changes per element
  with diffs, and decisions. `y` approves (commit; all, or the selected element's files),
  `x` discards a file, `enter` answers a decision. CLI: `factory review | approve | reject`.
- **Decisions** (`decisions/D001-*.md` per element): proposed with options and a
  recommendation (`factory ask`); accepted or rejected only by the human (`factory decide`
  or the Review tab), with a note kept in the record. Accepted decisions bind the agent.
- The TUI refreshes by itself when files change, so it follows the agent live.
- **The agent belongs to the project** (2026-10-19). The top bar shows `◆ agent working`
  while a Claude Code session runs in the project folder. `a` opens one dialog: go to the
  running session (focuses its window), continue the last saved session (after a usage
  limit resets), continue a copy, or start a new one on the selected element with a task.
  CLI: `factory agent --sessions | --continue | --fork`. Sessions are Claude Code's own
  transcripts (`~/.claude/projects/<folder>`); Factory only finds them.
- **Handover:** a session can stop at any moment, so the proposal doubles as the handover:
  written at the first change, with a `## Where I stopped` section kept current. A new
  session's brief tells it to read the proposal first.

## Workflow assistant (decided 2026-11-11)

Chosen with the user: everything below, Claude Code as the default agent, the agent pane
as both a tab and a drawer, shell commands asked in the pane (with "always this session"),
and subtle fun (toasts, top-bar animation, progress).

Factory knows the state of every element, so it can say what comes next, prepare
the work for an agent, and keep the story of the project. The aim: open Factory
and know in five seconds what needs you, what the agents are doing, and what to
do next. Do it with one key, and enjoy watching the factory fill up.

### Home: "what now?"
A new first tab (`1`; the other tabs shift along) for the whole project, not one element:
- **Waiting on you:** changes to review, open decisions, agents that finished a turn
  or are asking permission, stale studies. Each line has an action on Enter.
- **Agents:** every session, showing the agent, element, task, state
  (working / waiting / done), and its last line.
- **Next steps:** each element's current gate and the first unticked item on its checklist.
- **Journey:** one row per element with eight gate cells
  (`■■■■◐□□□`), plus the project's progress as a percentage.
- **Recently:** the latest entries from the journal.

### Guided gates
Each gate becomes a short **checklist** computed from disk (as gates are today, item by
item rather than one line). For example, Describe has: description written,
needs listed, requirements with a verification method, every requirement traced
to a need. Every item has two ways forward:
- `space`: **do it yourself.** Factory opens the right file or dialog: the editor on
  `element.md`, a new requirement, a new study, decompose.
- `a`: **hand it to an agent.** Factory starts a session with a prepared brief: the element,
  the gate, the open items, accepted decisions, and the gate's **playbook**.
  Playbooks are short Markdown recipes per gate (`src/factory/playbooks/<gate>.md`),
  with project overrides in `playbooks/<gate>.md`, kept in git, so how to run the Analyse gate
  of a hardware project is written once and improved over time.

### Pluggable agents with an integrated agent pane
Factory becomes an **Agent Client Protocol (ACP) client**. ACP is JSON-RPC over stdio, so
one client works with any agent that speaks it:

| Agent | Command |
|---|---|
| Copilot CLI | `copilot --acp` (native) |
| opencode | `opencode acp` (native) |
| Claude Code | `claude-code-acp` (Zed's adapter, npm `@zed-industries/claude-code-acp`) |
| Codex | `codex-acp` (Zed's adapter, npm `@zed-industries/codex-acp`) |

- Agents are listed in the config: a name, a command, and an optional default model.
  `factory.toml [agent] default = "copilot"` picks one per project. `a` lets you choose.
- Models (decided 2026-11-16): `[agent] model` for every session and request dev session,
  `[agent.models]` per element kind (CAD and electrical work on `mechanical`/`electronics`
  elements can use another model), and `[agent] fallback` to switch to, once, when a
  prompt fails for want of credit or capacity. Set over ACP `session/set_model`; the pane
  header names the model in use.
- **The Agent pane** (a tab, and a drawer that toggles from any tab) shows the
  conversation streaming in: messages, the agent's plan, tool calls with the files
  they touch, and a prompt box. Sessions are listed per element and can be resumed (ACP
  `session/load`, where the agent supports it).
- **Guardrails that don't depend on the agent:** Factory answers the agent's permission
  requests itself:
  - Reads, and edits inside the project, are allowed.
  - Shell commands are asked in the pane (with an "always for this session" option).
  - `git commit/push/reset/…` and `factory lock/decide/approve/reject` are always denied.

  Review stays the real gate: nothing reaches history unless you approve it.
- **Open in its own window** remains available for any agent's full terminal UI, as `a`
  does today with Claude Code.
- **Agent instructions:** projects carry `AGENTS.md`, which Copilot, Codex and opencode
  read; `CLAUDE.md` points to it. The `factory` skill is installed for Copilot and Claude.

### Kickoff
The New Project dialog gets **"Describe your idea"**, a few free-text lines. After
creating the project, Factory starts the default agent with the kickoff playbook. The
agent:
1. interviews you in the pane;
2. writes the system description and needs;
3. drafts requirements and a first architecture;
4. records each real trade-off as a decision;
5. proposes the first subsystems.

Everything lands in Review as one proposal. You approve, and the journey starts at
Describe ✓.

### Journal
The project's story on one timeline, read from:
- git (approvals, locks, decompositions)
- decisions (asked, accepted with a note)
- runs (pass/fail, metrics that moved)
- `.factory/journal.jsonl` for what git doesn't see: sessions started and finished,
  rejections, gates passed

A Journal tab and `factory journal [--since] [--element] [--json | --md]`. `--md` writes a
handover or weekly note that can go to the Obsidian vault.

### Fun, without noise
- **Celebrations:** passing a gate, locking a baseline, or approving a proposal is
  marked with a toast and a moment of life in the top-bar factory (smoke puffs, the
  windows light up). A first lock shows a small banner.
- **Progress:** the journey bars, the percentage, and a streak ("4 days building").
- **A calmer layout:**
  - Tabs: Home · Gates · Requirements · Architecture · Studies (runs inside) · Files ·
    Agent · Review · Journal.
  - Modules move to the help/settings screen.
  - A command palette (`ctrl+p`) for everything.
- Every visual change is checked against the theme with offscreen screenshots.

### Build order
1. ✓ **Journal + Home**: the data layer everything else reads.
   `factory home --json`, `factory next`.
2. ✓ **Guided gates**: checklists, playbooks, `space` / `a` on each item.
3. ✓ **ACP client + Agent pane + guardrails**: `acp.py` (client and policy), `live.py`
   (one session per element, resumed with `session/load`), the pane as drawer and tab;
   `AGENTS.md`; `factory skill install`. Tried against Copilot and the Claude adapter.
4. ✓ **Kickoff**: the idea in the New Project dialog (or `factory new --idea`) becomes the
   system description; `.factory/kickoff` makes the first open start the agent on the
   kickoff playbook (interview, then description, requirements, architecture, decisions).
5. ✓ **Fun & layout**: celebrations, journey, tab regroup, command palette.

Each step is tested, usable on its own, and pushed when green.

## What changes in the scaffold (Phase 0b)

Kept as is: module API, registry, runs, run store, provenance, fingerprints, staleness,
trace logic, CLI pattern, TUI shell and theme.

Changes:
1. `Element` (folder with `element.md`) replaces the flat project; `Project` becomes the
   root element + settings. Requirements, studies, decisions, reports are per element.
2. Fixed **gates** with computed status replace configurable stages.
3. `architecture.yaml` model + validation + allocation; TUI render; Canvas/SVG export.
4. Module API gains **viewers**, **element kinds**, **report blocks**.
5. Requirement flow-down (`parent`, `allocated`) in the trace.
6. Templates become element trees (telescope: system + fee + sensor-head + fsw; thruster:
   system + PPU + thruster head + feed system; software: system + services).

## Templates (decided 2026-10-18)

Three, no more for now: **hardware** (system budgets, electronics, mechanics, firmware),
**software** (components, code verified by tests) and **publication** (claims, outline as
the architecture, analyses behind every number, PDF build with page and word metrics).
The particle-telescope and plasma-thruster trees live on as test fixtures.

## Phases

0. ✓ Scaffold (flat). ✓ **0b** — elements, gates, architecture model, viewers API, flow-down.
1. **Architecture view** — TUI block diagram, SVG/Canvas export, `decompose`.
2. **Reports & Obsidian** — report templates, data blocks, Citadel citations, vault link, Bases.
3. **Viewers** — inline plots, f3d, ParaView launcher with per-study state, Hyprland rules.
3b. ✓ **Environment** — IRENE (AE9/AP9) `irene.environment`: orbit → spectra (CSV), Geant4
   GPS sources, TID vs Al depth; `irene.run` for any hand-written input; `tools/build-irene`.
4. **Geant4** — build toolchain; `factory-g4` generic app; stack → GDML; response; bowtie.
   - 2026-11-14: Geant4 is installed by `tools/build-geant4` (source build, same toolchain
     layout as IRENE), requested by a project whose analytic CSDA model needs scattering and
     bremsstrahlung. The generic `factory-g4` application remains Phase 2.
   - 2026-11-15: `factory-g4` (`modules/g4app`, `tools/build-factory-g4`), requested by the
     Relativistic Particle Tracker: GDML or a `stack.yaml` (converted to GDML by `stack.py`),
     GPS macro source, physics-list parameter, per-volume deposits plus `back`/`escape` flags
     in `events.csv`. Per-event CSV rather than HDF5 for now (no extra dependency); the
     viewer tool still needs a Qt-enabled Geant4.
   - 2026-11-15: 3D view without Qt: `factory-g4 --tracks N` writes `tracks.csv`; the run builds
     `scene.vtk` (legacy VTK polylines: wireframe outlines, so tracks inside solids stay
     visible) opened by f3d/ParaView through the existing viewers. No live animation: runs are
     batch and fast.
   - 2026-11-15: Brick (`~/Projects/brick`, parts library, `brick export`) is the home of 3D
     parts; Factory does not model CAD. `stack.yaml` gains `cad:` (a pinned ref, a position and
     rotation): `stack.fetch` exports GDML through the `brick` CLI, refuses an unpinned ref or a
     pin mismatch, and `to_gdml` merges the part's volumes into the world (its own world box is
     dropped); the run keeps `cad.json`. This replaces the request for rectangular box volumes
     (factory-3): a rectangular aperture is a Brick part. A new request kind `design` is a job
     for a tool that makes things (another collimator, a parameter sweep): like `data` it
     needs no branch or pull request, and what comes back is a list of pinned refs.
   - 2026-11-16: a stack may be `cad:` parts alone (factory-4): `layers` is optional once a
     part places the geometry, so a head drawn entirely in Brick needs no dummy vacuum layer.
     A stack with neither is still refused.
   - 2026-11-18: `factory-g4` uses MT (`-t`, default all cores). With default per-event seeding
     its output does not depend on the thread count: rows and tracks are written in event order
     (checked byte-identical at 1, 4 and 24 threads; 100k 2 MeV
     e- in 300 um Si: 6.0 s on 1 thread, 1.5 s on 24). First step of factory-6; the GPU (Celeritas/AdePT)
     evaluation follows separately, validated against this CPU result.
   - 2026-11-19: Only `factory-g4` chooses a default worker count. Bound its reorder buffer to
     1024 events and 1 MiB of row data; beyond either limit, merge temporary sorted streams at
     run end rather than holding a study's worth of completed events in memory.
   - 2026-11-19: factory-5: `threads` takes `auto` (the cores this process may use divided by
     the runs of the project in flight, at least 1), and `[geant4] threads` in `factory.toml` is
     the project default (a study's own `threads` wins). Unset still means the application's
     default, so existing studies are unchanged. The run record keeps the count used. `auto`
     counts the runs running when a run starts, so runs started in the same instant may
     oversubscribe a little. Sharding a macro's beams over runs is not done: it needs seeds per
     shard and a merge, and `factory-g4` already uses every core for a single run.
   - 2026-11-23: factory-7: a layer may be a rectangle, `half_x_mm` + `half_y_mm` (a GDML box),
     exclusive with `radius_mm` / `half_mm`; z stacking and `gap_mm` are unchanged. Detector
     layers stay in `layers` (sensitive by default); Brick remains the home of housings and
     apertures. `factory-g4` is untouched: it reads the GDML.
   - 2026-12-08: factory-13: Brick is now eBrick (`~/Projects/ebrick`, command `ebrick`; the
     `brick` command is gone). `stack.fetch` runs `ebrick export`; requests to it go
     `--to ebrick` (targets are named by folder); refs may carry an optional `ebrick:` prefix,
     which eBrick resolves. Closed `brick-N` requests stay as filed. Earlier entries keep
     the old name.
   - 2026-11-19: factory-6: keep GPU transport out of `geant4.run`. A successful GPU run can
     replace tessellated solids with spheres, and aggregate deposits do not establish the
     event-level EMZ response. See the [side evaluation and reproduction steps](tools/studies/gpu-em.md).
5. **Baselines** — lock/unlock, tags, frozen reports, change impact on children.
6. **Electronics** — ngspice studies (metrics from `.meas`), KiCad ERC/DRC, BOM + Gerbers.
7. **Mechanics** — FreeCAD/build123d, STEP export, FEA (CalculiX/Elmer), drawings.
8. **Software kind** — test/benchmark metrics; release deliverable.
9. **Environment** — OMERE (Wine) / AE9AP9; trade-study sweeps; install into Omarchy; MCP.

### software.cargo (decided 2026-12-02)

- `software.cargo` runs `cargo test --workspace` (params `path`, `toolchain`, `release`,
  `features`) through `mise x rust@<toolchain>`, else `rustup run`, else plain `cargo`. It
  sums the `test result:` lines into `tests`, `tests_passed`, `tests_failed` like
  `software.pytest`, and keeps the log as `output/cargo-test.log`. Requested by Reliability.

### bspice (decided 2026-12-02)

- `bspice.run` runs BetterSPICE headless (`bspice <analysis> <file> --out json`) for
  `.bsc`/`.cir`/`.kicad_sch` in the study folder: KiCad stays the design, BetterSPICE the
  what-if notebook. Metrics come from the JSON (node voltage, -3 dB bandwidth, integrated
  noise, tran extremes). A gmin retry in the output fails the run: raised gmin hides
  femtoampere errors. Filed in Vault as `circuit`, like ngspice. Requested by electrometer
  (factory-10). The JSON layout and CLI option names were written without the binary at
  hand (tolerant parsing; `OPTIONS` and `args` in `modules/bspice.py`): confirm on first use.

### Run record host (decided 2026-12-08)

- `host` in a run record is `FACTORY_HOST`, else `host` in the user's `config.toml`, else the
  hostname; `-` or empty omits it. User-level on purpose: a project's `factory.toml` is
  committed and would itself name the host. Requested by Reliability (factory-12).

## Open questions

- Vault location (not set up yet).
- Projects root (default `~/Hardware`, any folder per project since 2026-11-11); run data
  in Vault (default library `~/Data`, `[store] root`).
- Element ids/prefixes: free per project, or a fixed scheme (SYS / EL / ME / SW)?
