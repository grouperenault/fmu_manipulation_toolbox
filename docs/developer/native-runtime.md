# Native runtime of the container

The runtime of a container FMU (`container/*.c`) is a C library that implements the FMI-2 and FMI-3 APIs of the
container and drives its embedded FMUs. This page describes its conventions.

## Numeric types

The twelve numeric types of the runtime are listed once, by the X-macro `FOR_ALL_NUMERIC_TYPES` of `fmu.h`:
`X(variable, fmi_type, c_type)`, e.g. `X(uintegers16, UInteger16, uint16_t)`. A per-type list is an expansion of it,
the other types (`strings`, `binaries`, `clocks`) being written explicitly:

```c
#define FREE(variable, fmi_type, c_type)       \
    free(container-> variable .links);         \
    free(container-> variable .ports);         \
    free(container-> variable .locals);

    FOR_ALL_NUMERIC_TYPES(FREE)
    FREE(strings, String, fmu_string_t)
#undef FREE
```

No separator is inserted between the expansions: each one must be a complete statement or declaration.

The container stores each type in one structure, `container_<type>_t`, named by the type in `container_t`: its local
variables (`container->reals64.locals`, `.nb_locals`: the values conveyed from one FMU to another and the variables
of the container), its ports (`.ports`, `.nb_ports`, by value reference) and the storage of their links (`.links`).

## Modules

Each module of the runtime prefixes its functions and its types with its name: `cache_` (`cache.c`: the values set by
the importer and their synchronization with the embedded FMUs, see [DoStep FMI
Sequence](dostep-fmi-sequence.md#values-set-by-the-importer)), `config_` (`config.c`: the reading of `container.txt`,
one `config_read_*()` per section, and `config_container()`, the configuration of the container at its
instantiation), `datalog_`, `file_` (`file.c`: the reading of a text file, line by line without the comments, shared
by `container.txt` and `datalog.txt`), `fmu_`/`fmu` (embedded FMUs), `logger_`, `path_` (`path.c`: the paths of the
file system and the `file` URIs of RFC 3986), `solver_`, `thread_`, `trace_` (`trace.c`: the [FMI call
trace](#fmi-call-trace))... `container_` is the container itself
(`container.c`: its execution), whose FMI APIs are in `fmi2.c` and `fmi3.c`.

The resource locations follow the FMI version of each embedded FMU: a `file` URI for FMI-2
(`file:///C:/…/resources`, separators `/`, percent-encoded octets, `path_to_uri()`), a native path with a trailing
separator for FMI-3, or `NULL` when the FMU has no `resources` folder. The builder gives an empty `resources` folder
to every embedded FMU that has none, since some FMUs do not expect a `NULL` `resourcePath` (`strdup(resourcePath)`):
`NULL` only remains for the containers built before. The resource location of the container itself, given by its
importer, is decoded by `path_from_uri()`.

## Logger

Each instance of the container has its own logger, `container_t.logger` (`logger_t`: FMI version, callback and
environment given by the importer, instance name, debug flag). Several instances in one process do not share
anything, and `fmi2SetDebugLogging` / `fmi3SetDebugLogging` only change their own instance, and its embedded FMUs
(`container_set_debug_logging()`: see [FMI call trace](#fmi-call-trace)).

The messages are written with the macros `LOGGER_DEBUG(...)`, `LOGGER_WARNING(...)` and `LOGGER_ERROR(...)` of
`logger.h`. They log through the variable `logger` (`const logger_t *`) of the calling scope:

```c
fmu_status_t container_do_something(container_t *container) {
    const logger_t *logger = &container->logger;

    LOGGER_ERROR("Container: cannot do something (time=%e).", container->time);
    ...
}
```

The modules without a container get the logger as a parameter (`library_load()`, `convert_new()`,
`profile_new()`, `datalog_new()`) or through `config_file_t.logger`; an embedded FMU uses the one of its container
(`fmu->container->logger`). A `NULL` logger, or a `NULL` callback (allowed by FMI-3), sends no message. The
debug messages are sent only when the debug flag is set.

## Locale

The configuration files are read with a decimal dot whatever the locale of the importer. An FMU must not change the
global settings of its importer (FMI-3 §2.2.1), so the locale is never changed, even for a thread: in a line of numbers,
the dots are replaced by the decimal point of the locale before `sscanf()` (`config_line_to_host_decimal_point()`).

The configuration is refused if the decimal point of the locale has several bytes (`fa_IR.UTF-8`, for instance):
`sscanf()` may not read it (macOS), and it would misread the values.

The datalog follows the locale: its reals use its decimal point, and its columns are separated by a semicolon with a
decimal comma.

The embedded FMUs follow the locale of the importer too, in their logs for instance.

## Native tests

`container/tests` holds the C tests of the runtime, built by CMake as `container_tests` and run by CTest
(`cmake --workflow --preset <preset>` or `ctest --preset <preset>` from the root of the repository, see
[Compile C Components](../installation.md#step-3-compile-c-components), or `container_tests <test name>` for one test). The
sources of the runtime are compiled again with the tests, so that the internal functions can be called.

- `test.h`: assertion macros (`TEST_ASSERT`, `TEST_ASSERT_EQUAL_INT`); a test is a function that returns 0 on
  success, registered in the table of `test_main.c`.
- `stub_fmu.c`: an FMI-2 Co-Simulation FMU built with the tests. Its behaviour depends on the GUID given to
  `fmi2Instantiate` (e.g. `{stub-fail-instantiate}`, or `{stub-slow}`, whose steps last 2 ms); each type has 16
  variables, any other VR is an error.
- `stub_xcp_fmi2.c`, `stub_xcp_fmi3.c`: FMUs of FMI-LS-XCP (descriptors in `tests/data/ls-xcp` of the repository).
  Their XCP service only writes a journal, `<resources>/xcp.log`, of the configuration they receive and of when the
  service starts; the fixtures `xcp_fmi2` and `xcp_fmi3` (`tests/data/xcp/container_fmi<2|3>.txt`) check the
  Configuration Mode, the order of the start values and the cache of the values set by the importer (`cache_*`
  tests: nothing reaches the FMU before its synchronization, read after write, refused value).
- Fixtures: `tests/data/one_fmu/container.txt.in` is turned by CMake (`container_fixture()`) into
  `<build folder>/fixtures/<name>/container.txt`, with the stub FMU in `00/binaries/<platform>/`. The tests of
  malformed files (`test_malformed.c`) rewrite one line of the fixture `one_fmu` into the fixture `malformed`.
  `tests/data/two_fmus/container.txt.in` (`two_fmus_fixture()`) embeds a light stub and a slow one in the
  multi-thread mode, with a threshold that makes the slow one heavy (`mt_hybrid`), both (`mt_all_heavy`) or none
  (`mt_no_heavy`): `test_threads_lifecycle.c` checks the warm-up, the dispatch of the FMUs to the workers and the stop
  of the threads.

## Threads

The multi-thread mode (see [DoStep FMI Sequence](dostep-fmi-sequence.md#notes)) starts its worker threads at the end
of its warm-up (`container_dispatch()`), one per worker of the pool, and stops them in `container_free()`; a reset of
the container (`container_reset()`) keeps them, with the dispatch of the FMUs. A worker logs nothing: the main thread
logs the failed steps, so that the logger of the importer is only called from the thread of its calls. Two
exceptions: the messages of the embedded FMUs, relayed as they come, and the [FMI call trace](#fmi-call-trace) of the
debug mode, sent by the wrappers of the FMUs stepped by the workers.
`thread.c` gives the portable primitives: the threads, `thread_nb_cores()`, the barriers (`SYNCHRONIZATION_BARRIER`
on Windows, `pthread_barrier_t` on Linux, a barrier on `dispatch_semaphore` on macOS, which has none) and a gate that
holds the workers until they are all launched. During the warm-up, the steps of each FMU are timed by its
`profile_t warmup` (`profile_tic()` / `profile_toc()` of `profile.c`, as the profiling: a monotonic clock in ns,
`QueryPerformanceCounter` or `CLOCK_MONOTONIC`), whose `total_elapsed` sums their durations.

## Sanitizers

With `-DFMUTOOL_SANITIZE=ON` (GCC, Clang), the runtime and its tests are built with AddressSanitizer and
UndefinedBehaviorSanitizer; any undefined behaviour aborts. The preset `linux64-sanitize` builds and tests the
instrumented runtime: `cmake --workflow --preset linux64-sanitize`. The CI job `sanitizers` (Linux) runs the C tests with
the leak detection, then the integration tests with the instrumented `linux64` runtime, the ASan runtime being
loaded first in Python (`LD_PRELOAD`).

ThreadSanitizer has no preset: on Linux or macOS (Clang), configure a build folder with
`-DCMAKE_C_FLAGS=-fsanitize=thread` and the same flag for the linker (`CMAKE_EXE_LINKER_FLAGS`,
`CMAKE_SHARED_LINKER_FLAGS`, `CMAKE_MODULE_LINKER_FLAGS`), then build and run `container_tests` only (the target
`container` would replace the runtime of the package).

## FMI call trace

In the debug mode, the container traces every FMI call made to the embedded FMUs, to debug the dialog between the
container and its FMUs. The trace is part of the runtime: nothing to rebuild.

- **Activation**: the debug mode of the container, `loggingOn` of `fmi2Instantiate` / `fmi3Instantiate*` (e.g.
  `debug_logging=True` of FMPy), or later `fmi2SetDebugLogging` / `fmi3SetDebugLogging`. Without it, no wrapper is
  installed: the trace costs nothing.
- **Output**: the logger of the importer, with the status OK and the category `logFmiCalls`, declared in the
  `LogCategories` of the containers. The name avoids `Trace`, which third-party FMUs already declare and use (e.g.
  the demo FMUs of LS-BUS).
- **Propagation**: `fmi*SetDebugLogging` of the container is propagated to each embedded FMU, with all the
  categories (`nCategories = 0`); the categories given to the container are ignored (trace on ⇔ debug mode on). An
  FMU that does not return OK is reported by a warning, the propagation goes on, and the container returns
  `fmi*Warning`. A nested container is instantiated with the debug mode of its parent and follows its toggles; its
  parent relays its trace with the category `logFmiCalls`, prefixed with its FMU name (any other category of an
  embedded FMU is relayed as `Info` or `Error`).

Each call gives two messages: `>` before the call with its inputs, `<` after the call with its status and its outputs
(the values of a getter, the flags of `DoStep`, the event information...). Each message holds the time of the
container (`container->time`) and the name of the embedded FMU (a nested container has its own time):

```
t=0.10000000000000001 'sine.fmu' > fmi2DoStep(currentCommunicationPoint=0.10000000000000001, communicationStepSize=0.01, noSetFMUStatePriorToCurrentPoint=1)
t=0.10000000000000001 'sine.fmu' < fmi2DoStep: status=fmi2OK
t=0 'stub.fmu' > fmi2SetReal(nvr=1, vr=[2], value=[2.5])
t=0 'stub.fmu' < fmi2SetReal: status=fmi2OK
level1.fmu: t=0.20000000000000001 'stub.fmu' > fmi2GetString(nvr=1, vr=[0])
level1.fmu: t=0.20000000000000001 'stub.fmu' < fmi2GetString: status=fmi2OK, value=["short"]
```

All the values are written: reals with 17 significant digits, strings between quotes (not escaped), binaries as
`<size>:<hex>`. The outputs are written only when the status is `OK` or `Warning`. A message is limited to
`TRACE_LINE_MAX_LEN` (4096 bytes, `'\0'` included): a longer line is cut and ends with `...`.

`fmu_map_functions()` calls `trace_hook(fmu)` when the container is in the debug mode (its logger is initialized
before the FMUs are loaded), and `fmu_unload()` calls `trace_unhook(fmu)`. `container_set_debug_logging()` hooks the
FMUs then propagates the debug mode when it is enabled, and propagates it then unhooks them when it is disabled, so
that the propagation is traced; both functions do nothing when the FMU is already (un)hooked. `trace_hook()` replaces
the FMI functions of the FMU (`fmu->fmi_functions`) with the wrappers of `trace.c`, and `trace_unhook()` restores
them. A wrapper finds its FMU from the instance it receives (or from the environment given to `fmi*Instantiate`),
compared with `fmu->component`; hence the rule: `fmu.c` calls the FMI functions of an embedded FMU (other than
`fmi*Instantiate`, which sets `fmu->component`) with `fmu->component` only. A wrapper given another instance cannot
call the function of the FMU: it returns `fmi*Fatal` (`NULL` for `fmi*Instantiate`) and reports the instance on
`stderr`, so the simulation would fail in the debug mode only. Otherwise the wrapper
builds the `>` line in a local buffer, sends it by `logger_trace()`, calls the function of the FMU, then sends the
`<` line. Only the functions called by the container are wrapped; the optional ones that an FMU does not export stay
`NULL`. A lock protects the registry of the hooked FMUs; each line is sent by one call of the logger, and the
concurrent calls from the worker threads are left to the importer, as for the messages of the embedded FMUs. A
failed hook (allocation) is reported by a warning.
