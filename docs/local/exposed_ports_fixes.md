# Plan: names of the exposed ports (GUI, SSP export with `ts_multiplier`, `auto_output`)

**Created**: 7 December 2026 — **Status**: to do (decisions taken) — **Roadmap**: Version 2.1, the last three items (Container Builder
names of the exposed ports, SSP export with `ts_multiplier`, `auto_output` name in lowercase) —
**Origin**: capsules 28 and 29 of `fmu_manipulation_demo` (`docs/local/capsule_sub_containers.md`,
`docs/local/capsule_ts_multiplier.md`, step 6)

Three bugs found while preparing the capsules 28 and 29. All three are about the name under which a port is
exposed by a container, and they stack up in the Container Builder: `scheduled.json` of the capsule 29 cannot be
saved again from the GUI, either as FMU or as SSP. The goal is that an assembly loaded in the Container Builder is
saved again (JSON, FMU, SSP) with the same exposed names as the CLI, that a sub-container with `ts_multiplier` is
written as SSP, and that `auto_output` / `auto_input` name the ports of an instance after the instance as written.

---

## 1. Current state

| Topic | Where | Notes |
|---|---|---|
| **Bug A** — SSP export of a sub-container with `ts_multiplier` | `ssp.py`, `SSPWriter._interface()` (l. ~1037) | `container.make_fmu_xml(..., step_size, False, False, layout)`: the 4th argument (`ts_multiplier`) is always `False`, so the interface of the sub-container written for its parent has no `container.ts_multiplier`, and the link of the parent to it fails in `SSPWriter._resolved()` ("Cannot link 'Chassis.Multiplier' to 'container.ts_multiplier': Port 'chassis.fmu/container.ts_multiplier' does not exist"). The options annotation already carries `tsMultiplier` (`ssp.py` l. 805), and the reader restores it |
| Check of A | headless, 7 December 2026 | With `node.ts_multiplier` passed (patch), `Assembly("scheduled.json").write_ssp()` succeeds, and the SSP read back has `ts_multiplier: true` on `chassis` and `thermal` and both links to `container.ts_multiplier` |
| **Bug B** — `auto_output` / `auto_input` name of an instance in lowercase | `container/builder.py`, `FMUContainer._auto_name()` | `<fmu.id>.<port>` when the port name is already exposed; `EmbeddedFMU.id` (`container/embedded.py` l. 260) is `Path(name).stem.lower()`: `brakerear.Disc.MaxTemperature` for the instance `BrakeRear.fmu`. Released in 2.0 (commit `3836ff96`, *Create FMU instances from the MCP server*) |
| Other users of `fmu.id` | `builder.py` (reset input `container.<id>.reset`, `container.<id>.rt_ratio`, profiling `container.<id>.*`, `auto_local` and `auto_parameter` names `<id>.<port>`, link names, scheduled clocks), `rules.py` l. 179 (link name), `xcp.py` (names, directory of the XCP definitions) | Documented in lowercase for the reset (`container-reset.md` l. 27). Changing `id` itself would rename variables of containers built since 1.x |
| Doc of B | `container.md` l. 52-54 | "exposed as `<fmu>.<port>` instead (e.g. `bb_position-1.position1`)": the example is already in lowercase, the case is not stated |
| **Bug C** — Container Builder drops the exposed names | `gui/fmucontainer/assembly_io.py` | Import: "Apply exposed output/input ports" (l. ~380-397) ignores `_exposed_name` and stores `user_exposed_outputs[port] = True`. Export: `create_assembly()` (l. ~640-648) writes `add_output(reference, port_name, port_name)` / `add_input(port_name, reference, port_name)`. Routing of the links that cross a sub-container, `_apply_links_on_assembly_node()` (l. ~505-520): the port created on the sub-container is named after the inner port (`add_output(link[0], link[1], link[1])`, `add_input(input_name, link[2], link[3])`) |
| Effects of C | capsules 28 and 29 | Two instances exposing the same port collide (`Disc.MeanTemperature` twice: **Save** fails with "already connected"); the inputs of `thermal` (`BrakeFront.Wheel.Omega`, `BrakeRear.Wheel.Omega`) become two `Wheel.Omega`; **Save** as FMU and as SSP fail with "Port 'BrakeFront.fmu/BrakeFront.Disc.SurfaceTemperature' does not exist". The CLI exports the same JSON without error. The `configuration` node and the `ts_multiplier` links survive the round trip |
| Storage of the exposed ports | `gui/fmucontainer/graph/node.py` l. 78-79 and 563-564 | `user_exposed_outputs` / `user_exposed_inputs: dict[str, bool]` |
| Readers of these flags | `details/fmu_detail.py` (l. 229-241, 329-378: check boxes), `details/wire_detail.py` l. 1000, `mcp_bridge.py` l. 416, 431 | Test or set the boolean |
| Propagation to the root | `_propagate_exposed_outputs()` / `_propagate_exposed_inputs()` | Already use the exposed name of the child (`child.output_ports` values): correct once the child has the right names |
| GUI save as SSP | `assembly_io.py` `save_as_ssp()` l. 734, `mcp_bridge.py` `save_as_ssp()` l. 504 | `create_assembly()` then `Assembly.write_ssp()`: hit by C, then by A |
| Tests | `tests/integration/test_ssp_export.py` (no `ts_multiplier`), `tests/gui/test_fmucontainer_instances.py` (`test_saving_then_loading_keeps_the_instances`, `test_the_same_fmu_in_two_sub_containers`: no exposed name differing from the port name), no test of `_auto_name` with an instance whose name has capitals | — |

---

## 2. Goals

1. **A**: `Assembly.write_ssp()` writes an assembly whose sub-containers have `ts_multiplier`, and the file read back
   gives the same container (same `ts_multiplier`, same links to `container.ts_multiplier`).
2. **B**: the name given by `auto_output` / `auto_input` to a port of an instance keeps the case of the instance
   name (`BrakeRear.Disc.MaxTemperature`).
3. **C**: an assembly loaded in the Container Builder (JSON or SSP) and saved again gives the same exposed names as
   the CLI (`json_encode` equal on `input` / `output` / `link`); **Save** as FMU and as SSP of `scheduled.json`
   (capsule 29) and of `brakes.json` (capsule 28) succeed.
4. Nothing changes for the assemblies whose exposed names are the port names (the common case), nor for the
   variables named after `fmu.id` other than the ones decided in D1.

---

## 3. Decisions

Taken on 7 December 2026 (user):

- **D1 — Scope of the case change (B)**: the names built as `<FMU>.<port>` by the automatic rules keep the case of
  the instance name (`Path(cport.fmu.name).stem`): `_auto_name()` (`auto_input` / `auto_output` on a name already
  exposed) **and** `auto_local` / `auto_parameter` (`BrakeRear.Disc.MaxTemperature`, `Vehicle.mass`). `fmu.id` stays
  in lowercase, and so do the names that are not chosen by an automatic rule: `container.<id>.reset`,
  `container.<id>.rt_ratio`, the profiling `container.<id>.*`, the link names, the scheduled clocks, XCP. Accepted:
  the variables exposed by `auto_local` / `auto_parameter` of a container rebuilt with the fix are renamed when the
  FMU name has capitals (start values and scripts of the users).
- **D2 — Compatibility of B**: accepted as a fix, no compatibility option; a **CHANGED** entry in `CHANGELOG.md`
  that lists the renamed variables (`auto_input`, `auto_output`, `auto_local`, `auto_parameter`) and how to keep the
  old name (an explicit `input` / `output` rule).
- **D3 — Storage of the exposed names (C)**: `user_exposed_outputs` / `user_exposed_inputs` become
  `dict[str, str | None]` (exposed name, `None` when not exposed), as in the roadmap item; every reader changes
  (`details/fmu_detail.py`, `details/wire_detail.py`, `mcp_bridge.py`).
- **D4 — Name of a port created by the routing of a link that crosses a sub-container (C)**: the exposed name of the
  inner port if it already has one in the sub-container; otherwise the inner port name if free in the sub-container,
  else `<stem of the instance>.<port>` (the rule of `_auto_name` after D1).
- **D5 — Edition of the exposed name in the GUI**: out of scope; a new roadmap item (show and edit the exposed name
  in the ports table of the detail panel of the FMU).
- **D6 — Branch and order**: one branch `fix/exposed-ports`, one commit per step, in the order A, B, C.

---

## 4. Steps

### Step 1 — Bug A: `ts_multiplier` in the interface of a sub-container (SSP export)

- `ssp.py`, `SSPWriter._interface()`: pass `node.ts_multiplier` as the `ts_multiplier` argument of `make_fmu_xml()`.
- Check that `SSPWriter._resolved()` of the parent finds the port, and that `_system()` writes a connector
  `container.ts_multiplier` (kind `input`, type integer) on the sub-system: read back by `read_ssp()` as a link to
  `container.ts_multiplier`.
- Test (`tests/integration/test_ssp_export.py`): an assembly with a root FMU feeding `container.ts_multiplier` of a
  sub-container with `ts_multiplier: true` (data: `tests/data/containers/` FMUs, or a small dedicated JSON);
  `write_ssp()` then `Assembly(<ssp>)`: same `ts_multiplier`, same link; the container built from the SSP has the
  input `container.ts_multiplier` on the sub-container. Both SSP versions (`1.0`, `2.0`).
- Commit: *ssp: export the ts_multiplier input of the sub-containers*.

### Step 2 — Bug B: case of the names given by the automatic rules

- `container/builder.py` (D1): one helper `_auto_prefix(fmu)` = `Path(fmu.name).stem` (case kept), used by
  `_auto_name()` (`auto_input` / `auto_output` on a name already exposed), by `auto_local`
  (`local_portname = <prefix>.<port>`) and by `auto_parameter` (`parameter_name = <prefix>.<port>`). Unchanged:
  `fmu.id` and the names built from it (`container.<id>.*` of the profiling locals, reset, `rt_ratio`, link names,
  scheduled clocks, `xcp.py`).
- Check the readers that rebuild these names (Simulink export, SSP writer and reader — `test_ssp_reader.py` l. 591
  expects the names of `auto_local` —, `split.py`, assistant knowledge and `fmutool-agent`, MCP server contract):
  none must lowercase or expect the lowercase name of an auto port.
- Tests (`tests/unit/test_container_internals.py` or a new file): two instances `BrakeFront.fmu` / `BrakeRear.fmu`
  of one FMU: `auto_output` gives `Disc.MaxTemperature` and `BrakeRear.Disc.MaxTemperature`, the same for
  `auto_input`; `auto_local` / `auto_parameter` on an FMU with capitals (`Vehicle.fmu`) give `Vehicle.<port>`.
  Update the existing tests that assert a lowercase name (most test FMUs are in lowercase: `bb_velocity.fmu`...).
- Commit: *container: the automatic rules keep the case of the FMU name*.

### Step 3 — Bug C, import and export of the exposed names (Container Builder)

- Storage (D3): `user_exposed_outputs` / `user_exposed_inputs: dict[str, str | None]` in `graph/node.py` (both node
  classes; serialisation of the node if it is copied or undone). Readers: `details/fmu_detail.py` (the check box
  reads `is not None`; checking stores the name already known for the port or the port name, unchecking stores
  `None`, so a name loaded from a file survives an uncheck/check), `details/wire_detail.py` l. 1000 (`fed` set),
  `mcp_bridge.py` l. 416, 431 (expose with the port name, or the name given by the tool if it has one).
- `assembly_io.py`, import: store the exposed name of each exposed output (`output` third field) and input (`input`
  first field). The reset inputs (`ConfigurationNode.RESET_RUNTIME_PORT_NAME`) are unchanged.
- `assembly_io.py`, `create_assembly()`: `add_output(reference, port_name, <exposed name>)`,
  `add_input(<exposed name>, reference, port_name)`, the port name when no exposed name is stored.
- Tests (`tests/gui/test_fmucontainer_instances.py` or a new `test_fmucontainer_exposed_names.py`): load a JSON with
  two instances exposing one port under two names, `create_assembly()`, `json_encode()` equals the CLI's; **Save**
  as JSON then load again: same names.
- Commit: *gui: the Container Builder keeps the names of the exposed ports*.

### Step 4 — Bug C, ports created by the routing of the links through a sub-container

- `assembly_io.py`, `_apply_links_on_assembly_node()`: the output created on the sub-container reuses the exposed
  name of `link[0]/link[1]` in this node if it has one, otherwise the name of D4; the same for the inputs (fed ports
  `link[2]/link[3]`, except the reset inputs, already named after the FMU). The link passed up
  (`remaining_links_list`) points to that name.
- An input of a sub-container fed by two links from outside (two instances, one port name) gets two distinct names.
- Tests: `scheduled.json` (capsule 29: root `Scheduler`, sub-containers `chassis` and `thermal` with two instances of
  `BrakeThermal.fmu`) and `brakes.json` (capsule 28) copied as test data with their FMUs, or rebuilt from the
  `tests/data/` FMUs with the same shape (two instances in a sub-container, inputs and outputs exposed under
  `<instance>.<port>`, links from the root): load in the GUI, `create_assembly()`, `json_encode()` equals the CLI's;
  **Save** as FMU and as SSP succeed (`save_as_ssp()`, then the SSP read back by the CLI gives the same container).
- Commit: *gui: the routing through a sub-container keeps the exposed names*.

### Step 5 — Check with the capsules 28 and 29

- In `fmu_manipulation_demo`: load `29-ts-multiplier/scheduled.json` and `28-sub-containers/` assembly in the Container
  Builder, **Save** as JSON (same names as the file), as FMU (built, simulates as with the CLI: `compare.py` of 29),
  as SSP (read back by `fmucontainer`).
- Close the three roadmap items (`docs/local/ROADMAP.md`) and note the result in step 6 of
  `fmu_manipulation_demo/docs/local/capsule_ts_multiplier.md`.
- No commit in the toolbox (nothing to change), unless a defect is found.

### Step 6 — Documentation

- `CHANGELOG.md` (*Upstream*, *FMU Container*): **FIXED** SSP export of a sub-container with `ts_multiplier`;
  **FIXED** Container Builder keeps the names of the exposed ports (load and save, routing through sub-containers);
  **CHANGED** the names given by `auto_input` / `auto_output` (name already exposed), `auto_local` and
  `auto_parameter` keep the case of the FMU name (`BrakeRear.Disc.MaxTemperature`, `Vehicle.mass`): containers
  rebuilt from an FMU name with capitals expose these variables under a new name; an explicit `input` / `output`
  rule keeps the old one (D2).
- `docs/user-guide/fmucontainer/container.md` l. 52-54: state the case (`<FMU stem>.<port>`, as written), with an
  example with capitals, and the same for `auto_local` / `auto_parameter`; § *SSP export*: `ts_multiplier` of the
  sub-containers listed with the options and the connector `container.ts_multiplier`.
- `docs/local/ROADMAP.md`: new item for D5 (show and edit the exposed name in the ports table of the detail panel).
- `docs/user-guide/fmucontainer/gui-usage.md`: the exposed names of a loaded assembly are kept; the name given to a
  port exposed by the routing of a link through a sub-container (D4).
- Move this plan to `docs/local/done/`.
- Commit: *docs: names of the exposed ports, SSP export with ts_multiplier*.
