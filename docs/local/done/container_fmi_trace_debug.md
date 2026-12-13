# FMI call trace enabled by the debug mode of the container

> Follow-up of `docs/local/done/container_fmi_trace.md` (commit `fe1e588a`, branch `feature/trace-fmi`).
> Fully implemented on 2026-12-04.

## Problem

The FMI call trace is selected at compile time (`#define FMI_TRACE` in `container/trace.h`) and written in a file
(`container_trace.log`). We want it to be part of the shipped runtime and to follow the **debug mode** of the
container (`container->logger.debug`, set by `loggingOn` of `fmi*Instantiate` and by `fmi*SetDebugLogging`), and to
be written through the logger of the importer.

## Decisions (validated with the user, 2026-12-04)

| Topic                       | Decision |
|-----------------------------|----------|
| Compilation switch          | `FMI_TRACE` is **removed**: the trace is always compiled. Without the debug mode no wrapper is installed, so no overhead. |
| Output                      | The **logger of the importer**. The file `container_trace.log`, `trace_open()`, the environment variable `FMU_CONTAINER_TRACE_STARTED` and the 64 KiB buffer are removed. |
| Runtime toggle              | **Dynamic**: `fmi*SetDebugLogging` on the container hooks (on) or unhooks (off) the embedded FMUs. |
| Long lines                  | **Truncated** to the 4096 bytes of the logger buffer, with a `...` marker at the end of a cut line. |
| Log category                | A **new category `logFmiCalls`**, declared in the `LogCategories` of the containers (`builder.py`). First named `Trace`, renamed because third-party FMUs already declare and use a category `Trace` (e.g. the demo FMUs of LS-BUS): relayed by a parent container, their messages were taken for the trace. |
| Propagation                 | `fmi*SetDebugLogging` on the container is **propagated** to every embedded FMU (nested containers follow the toggle). |
| Lock                        | The lock protects **only the registry**. Each line is sent by one call of the callback; the concurrent calls from the worker threads are left to the importer, as for the existing messages. |
| P1 — Relay by a parent      | A nested container sends its trace to the logger of its parent (`logger_embedded_fmu2/3`): the relay **keeps the category `logFmiCalls`**; any other category stays mapped to `Info`/`Error` (the categories of a third-party FMU are not declared by the container). |
| P2 — Line prefix            | The `[<container instance>]` prefix is **dropped**: `t=<time> '<fmu>' > fmi2DoStep(...)`. The FMI-2 logger gets the instance name, and the relay prefixes the messages of a nested container with its FMU name. |
| P3 — Propagated categories  | `nCategories = 0` (all categories) to the embedded FMUs. The containers keep ignoring the categories they receive (trace on ⇔ debug on). |
| Refused propagation         | An embedded FMU that does not return OK to `fmi*SetDebugLogging`: a warning is logged, the propagation goes on with the next FMUs, and the container returns `fmi*Warning`. The trace toggles anyway. |
| P4 — Tests                  | **Automated tests**: a native test in `container_tests` (hook at instantiation with `loggingOn`, unhook/hook by `SetDebugLogging`, `logFmiCalls` messages received by the test logger, truncation marker), plus the `logFmiCalls` category in the tests of `builder.py`. |

## Design

### `container/trace.h`
- No `FMI_TRACE`, no `TRACE_FILENAME`, no `TRACE_HOOK`/`TRACE_UNHOOK` macros: plain prototypes
  `trace_hook(fmu_t *)` and `trace_unhook(fmu_t *)`, and `TRACE_LINE_MAX_LEN`.

### `container/logger.c` / `logger.h`
- New `logger_trace(const logger_t *logger, const char *message)`: sends `message` as is with the status OK and
  the category `logFmiCalls` (factorized with `logger_log()`, which takes the category as a parameter).
- `logger_embedded_fmu2/3`: the relay keeps the category `logFmiCalls` (P1).

### `container/trace.c`
- **Registry**: unchanged (`{fmu, real}` + lock). `trace_hook()` does nothing if the FMU is already hooked
  (idempotent, needed by the dynamic toggle); `trace_unhook()` does nothing if it is not.
- **Line buffer**: a local `trace_line_t { char data[4096]; size_t len; }` per line. The helpers append to it with
  `vsnprintf`; once it is full, the end is replaced by `...` and the next appends are ignored. The `>` line is
  sent before the call and the `<` line after it, each by `logger_trace()`. `TRACE_PRINTF`/`fputc` disappear.
- **Escaping**: unchanged in this plan (review point 4 handled separately if requested).
- `fmi2SetDebugLogging` / `fmi3SetDebugLogging` of the embedded FMUs are wrapped too.

### `container/container.c`
- **`container_set_debug_logging(container, on)`** (instead of a `trace_set()` in `trace.c`, as the other loops
  over the FMUs, e.g. `container_terminate()`): for each FMU of the container:
  - on: `trace_hook(fmu)`, then propagate `fmi*SetDebugLogging(on)` (so the call is traced);
  - off: propagate `fmi*SetDebugLogging(off)` (traced), then `trace_unhook(fmu)`.
  The propagation goes through a new `fmuSetDebugLogging()` in `fmu.c` (skipped when the optional function is
  not exported or the FMU is not instantiated).
- A failed hook (allocation) logs a `LOGGER_WARNING` (review point 3).

### Hooks in the container
- `fmu.c`: `fmu_map_functions()` calls `trace_hook(fmu)` when `fmu->container->logger.debug` (the logger is
  initialized before `config_container()`, which loads the FMUs). `fmu_unload()` calls `trace_unhook(fmu)` as today.
- `fmi2.c` / `fmi3.c`: `fmi*SetDebugLogging` calls `container_set_debug_logging()`, which sets `logger.debug`
  (before the propagation when on, after it when off, so that the propagation is traced).
- The embedded FMUs are instantiated with `loggingOn = logger.debug` (unchanged), so the nested containers start
  with the trace of their parent.

### `fmu_manipulation_toolbox/container/builder.py`
- `LogCategories`: add `<Category name="logFmiCalls" description="Trace of the FMI calls to the embedded FMUs."/>`.

## Steps

1. **Runtime switch and logger output**: remove `FMI_TRACE` and the file, add `logger_trace()`, the line buffer
   with truncation, the conditional hook in `fmu_map_functions()`, the warning on a failed hook. Build, run
   `ctest`.
   *Commit*: `container: FMI call trace enabled by the debug mode, written to the logger (category logFmiCalls)`
2. **Dynamic toggle and propagation**: `container_set_debug_logging()`, `fmuSetDebugLogging()`, the calls in `fmi2.c`/`fmi3.c`,
   relay of the `logFmiCalls` category. Build, run `ctest`.
   *Commit*: `container: fmi*SetDebugLogging toggles the FMI call trace and is propagated to the embedded FMUs`
3. **`logFmiCalls` log category** in `builder.py` and its tests; rebuild the runtime binaries of the package.
   *Commit*: `builder: declare the log category logFmiCalls of the containers`
4. **Tests**: native test in `container_tests` and `logFmiCalls` category in the tests of `builder.py` (P4).
   *Commit*: `tests: FMI call trace and its toggle by the debug mode`
4b. **LS-BUS references** (added at the user's request, after step 4): the 4 tests of `tests/integration/test_lsbus.py`
   failed before this plan. Cause: `REF-log-bus+nodes.txt` and `REF-log-nodes-only.txt` hold the line
   `Solver configuration.`, the stray `LOGGER_ERROR` removed from `solver.c` by `fe1e588a`; the line is removed
   from both references.
   *Commit*: `tests: LS-BUS reference logs without the stray "Solver configuration." line`
5. **Manual validation**: FMPy simulation of an FMI-2 and an FMI-3 container (CS, ME, multi-thread, nested) with
   and without `debug_logging`, toggle by `SetDebugLogging`; check the balanced `>`/`<` lines, the truncation and
   the absence of trace without debug. No commit unless fixes are needed.
6. **User documentation**: rewrite the section "FMI call trace" of `docs/developer/native-runtime.md` (activation
   by the debug mode, category `logFmiCalls`, format, truncation, propagation), mention it in the user guide of the
   container where the debug mode is described, update the entry of `CHANGELOG.md`, update the obsolete parts of
   `docs/local/done/container_fmi_trace.md`, then move this plan to `docs/local/done/`.
   *Commit*: `docs: FMI call trace enabled by the debug mode`

## Notes

- **Validation (step 5)**, darwin64 (arm64), FMPy 0.3.32, containers built from the Reference FMUs (the FMI-2 ones
  compiled from their sources, the x86_64 binaries of the test data do not load on arm64): FMI-2 CS, FMI-3 CS, FMI-2
  ME (an ME-only copy of `BouncingBall`), FMI-3 multi-thread (with and without worker threads, `mt_threshold` 0),
  FMI-3 container embedding an FMI-2 container. Without the debug mode: no `logFmiCalls` message. With it: as many
  `>` as `<` lines, no malformed line, no cut line (longest 368 bytes; the cut is covered by the native tests), the
  nested trace relayed with its FMU name. Toggle by `setDebugLogging` during the simulation: no trace before, the
  trace from the toggle on (first line: the traced propagation), only the traced propagation after the toggle off,
  and the nested container follows. No fix needed.
- `mkdocs` is not installed in the virtual environment: the documentation build was not checked.
- Points of the review of `fe1e588a` not handled here: the failure of an unknown instance (`fmi*Fatal` / `NULL`,
  reported on `stderr` since there is no logger), the escaping of the strings, the cosmetics of the lines.
