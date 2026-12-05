# FMI call trace: cosmetics of the lines

> Point 9 of the review of `fe1e588a` (branch `feature/trace-fmi`). Follow-up of
> `docs/local/done/container_fmi_trace_debug.md`.

## Problem

Some lines of the FMI call trace (`container/trace.c`) are not consistent with the others or not readable:

- the `<` line of `fmi2FreeInstance` / `fmi3FreeInstance` (functions without status) ends with a `:` followed by
  nothing: `t=1 'stub.fmu' < fmi2FreeInstance:`;
- the argument `s` of `fmi2GetBooleanStatus` / `fmi2GetRealStatus` is written as an integer: `s=3`.

The review also pointed at `< fmi2Instantiate: instance=0x…` (no comma): it has the same form as
`< fmi2DoStep: status=fmi2OK` (a single field after the `:`), so it is consistent and kept.

## Decisions (validated with the user, 2026-12-04)

| Topic                    | Decision |
|--------------------------|----------|
| `<` line of FreeInstance | No colon: `t=1 'stub.fmu' < fmi2FreeInstance`. |
| `<` line of Instantiate  | Kept: `t=0 'stub.fmu' < fmi2Instantiate: instance=0x7a4fc04140`. |
| `fmi2StatusKind`         | The name only: `s=fmi2Terminated`; an unknown value gives `s=?(7)`. |

## Design

- `trace_return()`: with no status, nothing is written after the function name. The wrappers of `Instantiate` write
  `: instance=%p` themselves (same output as today).
- `trace_status_kind2()`: name of a `fmi2StatusKind` (`fmi2DoStepStatus`, `fmi2PendingStatus`,
  `fmi2LastSuccessfulTime`, `fmi2Terminated`), `NULL` for an unknown value, written as `?(<value>)`.

## Steps

1. **Code and tests**: the changes of `trace.c`; `test_trace.c` checks the `<` line of `fmi2FreeInstance` and of
   `fmi2Instantiate`, and the `>` line of `fmi2GetBooleanStatus`. Build, run `ctest`.
   *Commit*: `container: FMI call trace without the trailing colon of FreeInstance, with the name of fmi2StatusKind`
2. **Documentation**: check the examples of `docs/developer/native-runtime.md` and of the user guide (no example of
   these lines today: nothing to change unless one is added), then move this plan to `docs/local/done/`.
   *Commit*: `docs: plan of the cosmetics of the FMI call trace done`

## Notes

- Fully implemented on 2026-12-04. Step 2: neither `docs/developer/native-runtime.md` nor the user guide shows the
  lines of `FreeInstance`, `Instantiate` or `Get*Status`, and the entry of `CHANGELOG.md` (unreleased feature) does
  not describe the format: no documentation change.
