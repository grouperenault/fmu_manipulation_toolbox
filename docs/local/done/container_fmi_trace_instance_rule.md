# FMI call trace: rule of the instance given to the embedded FMUs

> Point 2 of the review of `fe1e588a` (branch `feature/trace-fmi`). Follow-up of
> `docs/local/done/container_fmi_trace_debug.md`.

## Problem

The FMI signatures give only the instance to a function, and the wrappers of `trace.c` are shared by all the FMUs: a
wrapper finds its FMU by comparing the instance it receives with `fmu->component`, set by `fmu.c` when
`fmi*Instantiate` returns. A call made with another instance (e.g. a local variable, before `fmu->component` is set)
cannot reach the function of the FMU: the wrapper returns `fmi*Fatal` (or `NULL`), so the simulation breaks in the
debug mode only. Every call of `fmu.c` follows the rule today.

## Decision (validated with the user, 2026-12-04)

Option A: keep the lookup by `fmu->component` and **document the rule**: `fmu.c` calls the FMI functions of an
embedded FMU (other than `fmi*Instantiate`) only with `fmu->component`. An unknown instance stays reported on
`stderr`. Rejected: a copy of the instance in the registry (B), a message to the logger of a container of the
registry (C).

## Steps

1. **Comments**: the rule next to `component` and `fmi_functions` in `container/fmu.h`, and in `trace_find()` /
   `trace_unknown()` of `container/trace.c`. Build, run `ctest`.
   *Commit*: `container: document the instance given to the FMI functions of the embedded FMUs (FMI call trace)`
2. **Documentation**: the rule and its consequence in the section "FMI call trace" of
   `docs/developer/native-runtime.md`, then move this plan to `docs/local/done/`.
   *Commit*: `docs: rule of the instance given to the embedded FMUs, for the FMI call trace`

## Notes

- Fully implemented on 2026-12-04.
