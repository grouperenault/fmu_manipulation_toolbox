# Instrumented container: trace of the FMI calls to the embedded FMUs

> Repository copy of this plan: `docs/local/container_fmi_trace.md` (created at step 0, moved to
> `docs/local/done/` once fully implemented).
>
> **Superseded** by `docs/local/done/container_fmi_trace_debug.md`: the compilation switch `FMI_TRACE` and the file
> `container_trace.log` are gone; the trace follows the debug mode of the container and is sent to the logger of the
> importer (category `logFmiCalls`). Note that the commit `fe1e588a` left `#define FMI_TRACE` uncommented in
> `trace.h`, contrary to what this plan and its documentation said.

## Problem

For debugging, we want a build of the container runtime that writes every FMI API call made to the embedded
FMUs into a log file: which FMU, which function, the parameters and values, and the returned status.
The code must stay simple and non-intrusive. The build is selected by a compilation directive that lives in a
single file.

## Decisions (validated with the user)

| Topic            | Decision |
|------------------|----------|
| Approach         | **Interposition**: wrappers in a new file `container/trace.c`. Only a hook in `fmu.c`, no call site changes. |
| Activation       | `#define FMI_TRACE` to uncomment at the top of `container/trace.h` (no CMake option). |
| Log file         | `container_trace.log` (hard-coded) in the process working directory, truncated when a first container of the process opens it, then opened in append mode. |
| Several containers in one process | One shared file; each line is prefixed with the container instance name. |
| Values           | All values (each `vr` and its value; strings in full; binaries as hex). |
| Line timing      | One `>` line **before** the call (inputs), one `<` line **after** the call (status + outputs). |
| Extra info       | Time of the container (`container->time`, changed from the wall clock at the user's request), FMI status, `fflush` after each line. No thread id. |
| Tests            | No new automated test. Manual validation only. |

## Design

All FMI calls to the embedded FMUs already go through the function pointers `fmu->fmi_functions.version_2/3.xxx`,
and all of them are in `container/fmu.c`. The pointers are filled by `fmu_map_functions()`.

### `container/trace.h`
- `// #define FMI_TRACE` at the top: the single switch.
- `TRACE_HOOK(fmu)` and `TRACE_UNHOOK(fmu)` macros: they call `trace_hook()` / `trace_unhook()` when
  `FMI_TRACE` is defined and expand to nothing otherwise, so `fmu.c` needs no `#ifdef`.

### `container/trace.c` (whole content under `#ifdef FMI_TRACE`)
- **Registry**: a dynamic array of `{ fmu_t *fmu; fmu_interface_t real; }`, protected by a mutex
  (Win32 `SRWLOCK` / `pthread_mutex_t`, which also serializes the writes in multi-thread mode).
  - `trace_hook(fmu)`: opens the file on the first call (`"w"`), copies `fmu->fmi_functions` into `real`, then
    replaces each **non-NULL** pointer used by the container with its wrapper. NULL pointers stay NULL, so the
    existing checks such as `!fmi3EnterConfigurationMode` in `config.c` still work.
  - `trace_unhook(fmu)`: removes the entry, so no stale `fmu_t*` remains after `fmu_unload()`.
  - Lookup: by `component` (`entry->fmu->component == c`), or by `instance_name` for `fmi2Instantiate` and
    `fmi3Instantiate*`, which have no component yet.
- **Writer**: `trace_begin(fmu, dir, func)` takes the lock and writes
  `t=<container time> [<container instance>] '<fmu name>' > fmi2DoStep(` (first a wall-clock timestamp, see the
  notes). Small helpers write scalars and arrays
  (`vr=[..]`, `value=[..]` with `%.17g` for floats, quoted strings, hex for binaries), and `trace_end()` writes the
  newline, calls `fflush`, and releases the lock.
- **Wrappers**: one per FMI function called by `fmu.c`, generated with macros for the Get/Set families. Each wrapper:
  1. finds the entry,
  2. writes the `>` line with the inputs,
  3. calls `entry->real.version_N.xxx(...)`,
  4. writes the `<` line with `status=` and the outputs: Get values, DoStep flags, event info, states,
     derivatives, event indicators, intervals, shifts, and the instance pointer for Instantiate.

Example:
```
t=0 [MyContainer] 'gain' > fmi2SetReal(nvr=2, vr=[3, 5], value=[1.5, 2])
t=0 [MyContainer] 'gain' < fmi2SetReal: status=fmi2OK
t=0.10000000000000001 [MyContainer] 'gain' > fmi2GetReal(nvr=1, vr=[7])
t=0.10000000000000001 [MyContainer] 'gain' < fmi2GetReal: status=fmi2OK, value=[3]
```

### Wrapped functions (those called by `fmu.c`)
- **FMI-2**: Instantiate, FreeInstance, SetupExperiment, Enter/ExitInitializationMode, Terminate, Reset,
  Get/Set Real/Integer/Boolean/String, DoStep, GetBooleanStatus, GetRealStatus, EnterEventMode,
  NewDiscreteStates, EnterContinuousTimeMode, CompletedIntegratorStep, SetTime, SetContinuousStates,
  GetDerivatives, GetEventIndicators, GetContinuousStates.
- **FMI-3**: InstantiateCoSimulation, InstantiateModelExchange, FreeInstance, Enter/ExitInitializationMode,
  EnterEventMode, Terminate, Reset, Enter/ExitConfigurationMode, Get/Set Float32/Float64/Int8/UInt8/Int16/UInt16/
  Int32/UInt32/Int64/UInt64/Boolean/String/Binary/Clock, GetIntervalDecimal, GetShiftDecimal,
  UpdateDiscreteStates, EnterStepMode, DoStep, EnterContinuousTimeMode, CompletedIntegratorStep, SetTime,
  SetContinuousStates, GetContinuousStateDerivatives, GetEventIndicators, GetContinuousStates.
- Mapped functions that the container never calls (FMU state, directional derivatives, ...) are not wrapped.

### Changes outside the new files (intentionally minimal)
- `container/fmu.c`: `#include "trace.h"`, `TRACE_HOOK(fmu)` at the end of `fmu_map_functions()` when
  `status == 0`, and `TRACE_UNHOOK(fmu)` at the start of `fmu_unload()`.
- `container/CMakeLists.txt`: add `trace.c trace.h` to `CONTAINER_SOURCES`. When the define is off, the file
  compiles to nothing.

## Steps

0. **Store the plan**: copy this plan to `docs/local/container_fmi_trace.md`.
   *Commit*: `docs(local): plan of the FMI call trace of the container`
1. **Infrastructure**: `trace.h` (switch + macros), `trace.c` (registry, mutex, log file, timestamp, writer
   helpers, hook/unhook without wrappers yet), hook lines in `fmu.c`, and `CMakeLists.txt`. Build the default
   configuration (trace OFF) and with the trace ON, and run `ctest` with the trace OFF.
   *Commit*: `container: add the infrastructure of the FMI call trace (FMI_TRACE in trace.h)`
2. **FMI-2 wrappers**: all FMI-2 functions listed above, hooked in `trace_hook()`.
   *Commit*: `container: trace the FMI-2 calls to the embedded FMUs`
3. **FMI-3 wrappers**: all FMI-3 functions listed above, hooked in `trace_hook()`.
   *Commit*: `container: trace the FMI-3 calls to the embedded FMUs`
4. **Manual validation**: enable `FMI_TRACE` and build win64. Simulate an FMI-2 container and an FMI-3 container
   (existing test data, CS and ME, plus multi-thread mode). Check `container_trace.log`: `>`/`<` pairs, FMU names,
   values, status, and no interleaving inside a line. Then disable the define, rebuild, and run `ctest` to make sure
   the default binary is unchanged. No commit unless fixes are needed.
5. **User documentation**: add an "FMI call trace (instrumented build)" section to
   `docs/developer/native-runtime.md` (how to enable, file name and location, line format, performance warning),
   and add an entry to `CHANGELOG.md`. Then move the plan to `docs/local/done/`.
   *Commit*: `docs: document the instrumented container (FMI call trace)`

## Notes / considerations
- **Change made during validation**: a nested container is another copy of the runtime (with its own static data)
  writing to the same file. Opening the file in `"w"` mode in each copy made the lines overwrite each other. Now the
  file is truncated when a first container opens it (the process-wide environment variable
  `FMU_CONTAINER_TRACE_STARTED` keeps its absolute path, so a container in another directory truncates its own
  file), and every copy opens it in append mode (`FILE_APPEND_DATA` on Windows, `O_APPEND` on POSIX) with a 64 KiB
  buffer, so that each line is written by a single write.
- **Follow-up request**: the lines are stamped with the time of the container (`container->time`, `t=%.17g`) instead
  of the wall clock.
- **Validation result**: with the trace ON, ctest passes and the integration tests (container, ME, reset, perf,
  clocks, LS-BUS) produce balanced logs (`>` count = `<` count) with no malformed lines. The 4 failures of
  `tests/integration/test_lsbus.py` (log length mismatch) also happen with the trace OFF and with the previous DLL,
  so they are not related to this change.
- Overhead: a linear lookup over the registry (a few FMUs), formatting, and `fflush` for every call. This is meant
  for debugging builds only and is off by default.
- The FMU logger callbacks (`logger_embedded_fmu2`, ...) are not FMI API calls, so they are not traced.
- `tests/test_xcp_container.c` overrides `fmi3GetBinary` directly in `fmi_functions`. This has no impact because
  the tests are built with the trace OFF.
- The binaries shipped in `fmu_manipulation_toolbox/resources/` must be built with the trace OFF. The
  documentation will say so.
