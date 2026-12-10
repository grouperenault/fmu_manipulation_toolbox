# Plan: choice of the Model-Exchange solver as a container option

**Created**: 10 December 2026 — **Status**: to do (decisions taken) — **Roadmap**: Version 2.1 (new item) —
**Origin**: question of the user on the documentation of the solver of the ME FMUs (fmu_manipulation_demo session)

The container integrates its Model-Exchange FMUs with a fixed-step solver that the C runtime offers in two variants,
forward Euler and RK4. Today the choice is only reachable through the variable `container.solver` of the built FMU,
declared as an input but read once at the end of the initialization: by the importer, or by a parent container
through a start value. It is not an option of the assembly: neither the JSON, nor the Container Builder, nor the SSP
file, nor the MCP server, nor the CLI know it, and the user documentation says "forward Euler" only. The goal is that
the solver is an option of each container, `me_solver`, carried by every description and every tool, built into the
container as its default, and that `container.solver` is declared as what it is: a fixed parameter.

---

## 1. Current state

| Topic | Where | Notes |
|---|---|---|
| Integrators | `container/solver.c` | `solver_integrate_euler`, `solver_integrate_rk4`; `solver_configure()` picks one from `integers32.locals[1]`: `0` Euler, `1` RK4, other values: error logged, Euler. The choice is logged as a warning |
| When the choice is read | `container/container.c` l. 826, `container_exit_initialization_mode()` | Once per initialization (again after a reset of the container): changing `container.solver` during the simulation has no effect |
| Default value at run time | `container/config.c` l. 1181, `container/container.c` l. 967 | `integers32.locals[1] = 0` (Euler), hard-coded: nothing in `container.txt` gives another default |
| `container.txt` | `docs/developer/container-txt-format.md` | Version 6 reserved the `integer32` slot of the solver (second reserved local, after `ts_multiplier`); current version 10. No field for its value |
| Interface of the container | `container/builder.py` l. 952-962, `make_fmu_xml()` | When the container has an ME FMU (`have_me`): `container.solver`, `integer32`, `causality="input"`, `variability="discrete"`, `start="0"`, description `"0:Euler, 1: RK4"`. Not present otherwise. Value reference allocated in any case (`container/layout.py` l. 220) |
| Nested containers | checked on 10 December 2026 | A start value of a parent on `container.solver` of a sub-container (`"start": [["inner.fmu", "container.solver", 1]]`) selects RK4 in the sub-container (log *Solver configured to use the RK4 integrator*, results different from Euler; `0` gives the same results as no start value). Being an input, it makes the build log "Input 'inner.fmu/container.solver' is not connected" (`container/builder.py` l. 762, at the error level) |
| Tests | `tests/integration/test_container_perf.py` l. 125-141 | Euler and RK4 checked by setting the start value of `container.solver` in the importer (FMPy `start_values`), before the initialization |
| JSON / `Assembly` / `AssemblyNode` | `assembly.py` | No option |
| SSP | `ssp.py`, options annotation `fc:Container` (l. ~797-805) | No attribute |
| Container Builder | `gui/fmucontainer/details/container_detail.py`, `ContainerParameters`, `assembly_io.py` | No field |
| MCP server / headless bridge | `assistant/models.py` `ContainerOptions`, `assistant/tools.py` `CONTAINER_OPTION_TYPES`, `assistant/headless.py` `DEFAULT_OPTIONS`, `assistant/analysis.py`, `gui/fmucontainer/mcp_bridge.py` | No option; `container.solver` is visible only as a port of a built container |
| CLI | `cli/fmucontainer.py` | No option (the other container options have one: `-mt`, `-vr`, `-sequential`...) |
| `fmusplit` | `split.py` | Nothing to read back (no value in `container.txt`) |
| Simulink export | `simulink.py` l. 817 | Model settings `SolverType=Fixed-step`, `FixedStep`; no `Solver`: Simulink picks it automatically. The ME FMU blocks are integrated by the solver of the model |
| Documentation | `docs/user-guide/fmucontainer/container.md` § *Model-Exchange support* | "built-in fixed-step solver (forward Euler)": RK4 and `container.solver` not mentioned |

---

## 2. Goals

1. `me_solver` (`"euler"` or `"rk4"`) is an option of each container (`AssemblyNode`), written and read by the JSON,
   the SSP file (options annotation), the Container Builder, the MCP server (and the headless bridge), the CLI, read
   back by `fmusplit`, and translated by the Simulink export.
2. The built container uses this option as its default solver, without any action of the importer; the importer and
   a parent container can still choose another one before the initialization, through the parameter
   `container.solver`.
3. `container.solver` is a fixed parameter: no "not connected" message when a parent leaves it, a description that
   matches the behaviour of the runtime.
4. Without the option, the behaviour does not change (Euler); `container.txt` moves to version 11 and the causality of
   `container.solver` changes, both noted in the CHANGELOG.
5. The user documentation describes the two solvers, the option, when the choice is read, and the trade-off.

---

## 3. Decisions

Taken on 10 December 2026 (user):

- **Approach**: a new option (approach A), rather than start values on the own inputs of the container (B) or the
  documentation of the current behaviour only (C).
- **D1 — Name and values**: `me_solver`, `"euler"` (default) or `"rk4"`: the name says that only the ME FMUs are
  concerned. The runtime values of `container.solver` stay `0` / `1`.
- **D2 — Default of the runtime**: `container.txt` version 11 carries the solver, a fifth value on the flags line
  `# Container flags <MT> <Profiling> <Sequential> <MT_THRESHOLD_US> <ME_SOLVER>` (`0` Euler, `1` RK4); `config.c`
  initializes `integers32.locals[1]` with it; the `start` of `container.solver` is the same value; `fmusplit` reads it
  back.
- **D3 — `container.solver`** (revised the same day): becomes a parameter, `causality="parameter"`,
  `variability="fixed"`, `initial="exact"`, `start` = `me_solver`. It is set before the initialization, by the importer
  or by a parent container (start value), as today; no "not connected" message any more. `container.ts_multiplier`
  stays an input (it changes during the simulation).
- **D4 — Option on a container without ME FMU**: accepted, without warning, and ignored at build time (no
  `container.solver`). The Container Builder may set it on every container if that is simpler.
- **D5 — CLI**: `-me-solver euler|rk4`, default of every container of the description (as `-mt`, `-vr`); the
  description prevails.
- **D6 — Container Builder**: a combo box *ME solver* in the detail panel of the container, always enabled (D4); the
  node of the assembly always gets the value, the JSON writes it only when it is not `euler`.
- **D7 — SSP**: attribute `meSolver="rk4"` on `fc:Container`, written only when it is not `euler` (as `mtThreshold`),
  absent = `euler` when read: the files written today do not change.
- **D8 — Simulink export**: Simulink has the same solvers: `euler` → `ode1`, `rk4` → `ode4`, set as the `Solver` of the
  model. The model has one solver: the `me_solver` of the **root container** decides, with a warning naming the
  sub-containers with ME FMUs whose `me_solver` differs. Without any ME FMU in the assembly, `Solver` is not written
  (as today).
- **D9 — Branch**: `feature/me-solver-option` from `integration`, independent of `fix/exposed-ports`; one commit per
  step.

---

## 4. Steps

### Step 1 — Runtime, `container.txt` and interface (D2, D3)

- `container.txt` version 11: `<ME_SOLVER>` after `<MT_THRESHOLD_US>` on the flags line; `config.c` reads it (absent
  before version 11: `0`), stores it, and initializes `integers32.locals[1]` with it in `config_container()` and in the
  reset path of `container.c` (l. 967). Unknown value: error at load time.
- `container/builder.py`: `make_fmu_txt()` writes the value; `make_fmu_xml()` declares `container.solver` as a fixed
  parameter (D3) with this `start`, description `"ME solver: 0 = euler, 1 = rk4 (read at initialization)"`.
- The parameter must still be settable by the start values of a parent (check that the start values of an FMU are
  set before its `EnterInitializationMode`, which FMI requires for a fixed parameter) and by the importer.
- `docs/developer/container-txt-format.md`: version 11, flags line.
- Rebuild the runtime libraries of the platforms available here (the others by the CI).
- Tests: `test_container_perf.py` (Euler and RK4 still selected by the start value of the importer); a nested
  container whose parent sets `container.solver` of its sub-container (the case checked on 10 December 2026, with
  `VanDerPol.fmu` without its Co-Simulation interface): RK4 selected, no "not connected" message; the XML of
  `container.solver` (parameter, fixed); an older `container.txt` still loaded.
- Commit: *container: container.solver is a fixed parameter, its default written in container.txt*.

### Step 2 — `Assembly`, JSON, `make_fmu`, `fmusplit`

- `AssemblyNode(..., me_solver="euler")` (D1), validation of the value (`euler`, `rk4`), `json_encode` (written only
  when not `euler`), JSON decoding, `default_me_solver` of `Assembly` (for D5), `make_fmu` passing it to the builder
  (`FMUContainer.make_fmu(..., me_solver=...)`); no warning without ME FMU (D4).
- `split.py`: read `<ME_SOLVER>` of `container.txt` version 11 into the `me_solver` of each container.
- Tests: JSON round trip, build with `"me_solver": "rk4"` (the `container.txt` and the `start` of the XML) and its
  results equal to those of the importer setting `container.solver` to 1, `fmusplit` of that container, a container
  without ME FMU with the option (no `container.solver`, no message), refused value.
- Commit: *assembly: me_solver, the solver of the ME FMUs of each container*.

### Step 3 — SSP

- `ssp.py`: attribute `meSolver` of `fc:Container` (D7), written and read; the schema of the annotation, if any.
- Tests (`tests/integration/test_ssp_export.py`, `tests/unit/test_ssp_reader.py`): round trip, absent attribute =
  `euler`, file written without the option unchanged.
- Commit: *ssp: me_solver in the options annotation*.

### Step 4 — CLI

- `cli/fmucontainer.py`: `-me-solver euler|rk4` (D5), passed as `default_me_solver`; help text.
- Tests (`tests/integration/test_cli_*`): the option, its precedence below the description, refused value.
- Commit: *fmucontainer: option -me-solver*.

### Step 5 — Simulink export

- `simulink.py` (D8): `Solver` = `ode1` / `ode4` from the `me_solver` of the root container when the assembly has an
  ME FMU (at any level), not written otherwise; warning naming the sub-containers with ME FMUs whose `me_solver`
  differs from the root's.
- Tests (`tests/unit/test_simulink_model.py`, reference `.m` if any): `ode4` with `rk4`, `ode1` with `euler`, no
  `Solver` without ME FMU, the warning.
- Commit: *simulink: the solver of the model follows me_solver*.

### Step 6 — Container Builder

- `ContainerParameters` and `details/container_detail.py`: combo box *ME solver* (D6), always enabled;
  `assembly_io.py`: import and export of the option; dirty state on change.
- Tests (`tests/gui/`): load a JSON with `"me_solver": "rk4"`, the combo shows it, **Save** writes it back; a
  container without ME FMU keeps the combo enabled.
- Commit: *gui: choice of the ME solver in the Container Builder*.

### Step 7 — MCP server and headless bridge

- `assistant/models.py` (`ContainerOptions.me_solver: Literal["euler", "rk4"] | None`, description: solver of the
  Model-Exchange FMUs of the container, read at initialization), `assistant/tools.py` (`CONTAINER_OPTION_TYPES`),
  `assistant/headless.py` (`DEFAULT_OPTIONS`), `assistant/analysis.py` (options listed),
  `gui/fmucontainer/mcp_bridge.py` (`set_container_options`, and the options returned by the tools that describe the
  container), `assistant/knowledge.py` (one line).
- Tests: `tests/unit/test_assistant_server_contract.py` (schema), headless round trip, GUI bridge.
- Commit: *assistant: me_solver among the container options*.

### Step 8 — Documentation

- `docs/user-guide/fmucontainer/container.md` § *Model-Exchange support*: the two solvers (Euler: one evaluation of
  the derivatives per step; RK4: four, a larger step for the same accuracy), the option `me_solver` in JSON (and in
  the options table, l. ~271) and in SSP, the parameter `container.solver` (start = `me_solver`, set before the
  initialization by the importer or a parent, then fixed); § *SSP export*: the attribute; § *Simulink export*: `ode1` /
  `ode4`, the root decides.
- `docs/user-guide/fmucontainer/gui-usage.md`: the combo box; the container parameters table (l. ~649).
- `docs/user-guide/fmucontainer/ai-assistant.md`: the option of `set_container_options`.
- CLI documentation of `fmucontainer`: `-me-solver`.
- `CHANGELOG.md`: **ADDED** `me_solver` (JSON, SSP, GUI, MCP, CLI, Simulink); **CHANGED** `container.solver` is a fixed
  parameter (it was an input), `container.txt` version 11. `docs/local/ROADMAP.md`: item closed.
- Move this plan to `docs/local/done/`.
- Commit: *docs: choice of the ME solver*.
