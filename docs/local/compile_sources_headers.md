# Plan: FMI headers and exported functions of "Compile sources"

**Created**: 6 December 2026 — **Status**: to do — **Roadmap**: Version 2.2, `-compile-sources` item —
**Origin**: capsule 13 of `fmu_manipulation_demo` (`docs/local/capsule_compile_fmu.md`, "Limit found on FMI 2.0") —
**Follows**: [compile_sources.md](done/compile_sources.md), [compile_options.md](done/compile_options.md)

The FMI 2.0 source FMUs exported by OpenModelica compile without any error, but the binary exports
`Vehicle_fmi2DoStep`… instead of `fmi2DoStep`…: no importer loads it (FMPy: `dlsym … fmi2CancelStep: symbol not
found`), and the toolbox says "Binary … is built". The goal is that such FMUs compile into a usable binary, that the
user can always override the FMI headers of the toolbox, and that a binary without the FMI functions is never
reported as built.

---

## 1. Current state

| Topic | Where | Notes |
|---|---|---|
| Include path | `compiler.py`, `SourceCompiler.build_commands()` (l. 381-389) | `-Isources`, the `IncludeDirectory` of the build description, then `-I<package>/resources/fmi`; the options of the build description and of `-compile-options` come **after** in the command (`Toolchain.compile_command()`, l. 139-142): an `-I` given by the user is searched after the toolbox headers |
| Prefix handling | same, l. 385-388 | `DISABLE_PREFIX` always defined (Reference FMUs); `FMI3_OVERRIDE_FUNCTION_PREFIX` defined for FMI-3 only (D10 of `done/compile_sources.md`: "the FMI 2.0 headers have none") |
| FMI headers | `fmu_manipulation_toolbox/resources/fmi/` | FMI-2 headers in version **2.0.1** (no `FMI2_OVERRIDE_FUNCTION_PREFIX`); FMI-3 headers have `FMI3_OVERRIDE_FUNCTION_PREFIX`. Also used by the CMake builds: `cmake/fmutool.cmake:130`, `container/CMakeLists.txt:11, 82, 96, 112` |
| OpenModelica FMUs | `sources/<Model>_FMU.h` defines `FMI2_FUNCTION_PREFIX <Model>_` and `FMI3_FUNCTION_PREFIX <Model>_`; `sources/fmi/` holds the FMI **2.0.4** headers; its `sources/CMakeLists.txt` defines `FMI2_OVERRIDE_FUNCTION_PREFIX` / `FMI3_OVERRIDE_FUNCTION_PREFIX` for a shared library | FMI-3 export already compiles and runs (thanks to `FMI3_OVERRIDE_FUNCTION_PREFIX`); FMI-2 gives a prefixed binary |
| Check of the result | `SourceCompiler.compile()` (l. 441-454) | None: the library is copied into `binaries/<platform>/` as soon as the linker succeeds |
| Failure reporting | `OperationCompileSources.compilation_failed` | `True` when the compiler or the linker fails: the GUI opens the **Advanced Compile** dialog |
| Tests | `tests/integration/test_compile_sources.py`, data `tests/data/compile/{2.0,3.0}/{BouncingBall,Feedthrough}.fmu` (Reference FMUs) | No FMU with a function prefix cancelled by its own headers |

---

## 2. Goals

1. The FMI-2 source FMUs of OpenModelica compile into a binary that exports the standard FMI function names, with no
   additional option.
2. The FMI headers of the toolbox are the **last** resort: the include directories of the FMU, of the build
   description and of `-compile-options` take precedence.
3. After the link, the binary is checked: if the FMI functions are not exported, the compilation fails with a message
   that explains why (prefixed functions found), and nothing is written into the FMU.
4. Nothing changes for the FMUs that compile correctly today (Reference FMUs, OpenModelica FMI-3).

---

## 3. Decisions

Taken on 6 December 2026 (user):

- **D1 — Order of the include directories**: the `-I` (`/I` with MSVC) of the toolbox FMI headers moves to the **end**
  of the compilation command, after the definitions, the `compilerOptions` of the build description and the options
  of `-compile-options`. `-Isources` and the `IncludeDirectory` of the build description keep their place.
- **D2 — FMI 2.0.4 headers**: the FMI-2 headers of `resources/fmi/` are replaced by those of FMI **2.0.4** (official
  `modelica/fmi-standard` release, tag `v2.0.4`, 2-clause BSD), which know `FMI2_OVERRIDE_FUNCTION_PREFIX`.
  `FMI2_OVERRIDE_FUNCTION_PREFIX` is then always defined for FMI-2, as `FMI3_OVERRIDE_FUNCTION_PREFIX` for FMI-3
  (D10 of `done/compile_sources.md` is revised). The container and remoting builds, which use the same headers, must
  still build and pass their tests.
- **D3 — No detection of the headers shipped in `sources/`**: rejected; with D1 the user can give
  `-compile-options "-Isources/fmi"` if ever needed.
- **D4 — Check of the exported functions**: after the link, a child Python process (`sys.executable`, `-I`) loads the
  built library (still in the temporary build directory) with `ctypes` and reports the missing functions. A crash of
  the library at load time, or a Windows file lock, stays in the child process. Functions looked up:
  - FMI-2: `fmi2GetVersion`, `fmi2Instantiate`, `fmi2FreeInstance`, plus `fmi2DoStep` if the FMU has
    `<CoSimulation>` with this model identifier, `fmi2GetDerivatives` if it has `<ModelExchange>` with it;
  - FMI-3: `fmi3GetVersion`, `fmi3FreeInstance`, plus `fmi3InstantiateCoSimulation`,
    `fmi3InstantiateModelExchange`, `fmi3InstantiateScheduledExecution` for each interface declared with this model
    identifier.
- **D5 — Missing functions**: `OperationError("Binary of '<id>' does not export the FMI functions …")`, nothing is
  copied into `binaries/`, `compilation_failed` is set to `True` (the GUI opens **Advanced Compile**). When the
  child finds `<id>_fmi2DoStep` (or another `<prefix>fmi…` name built from the model identifier), the message says
  that the functions are prefixed and names the macro to define (`FMI2_OVERRIDE_FUNCTION_PREFIX` /
  `FMI3_OVERRIDE_FUNCTION_PREFIX`, or the headers of the FMU to use with `-compile-options`). A library that the
  child cannot load at all (missing dependency, crash) is reported the same way, with the error of the loader.
- **D6 — Test material**: a small synthetic FMU in `tests/data/compile/2.0/`: the FMI-2 Reference `Feedthrough.fmu`
  repackaged without binaries, with `FMI2_FUNCTION_PREFIX Feedthrough_` defined in its sources (before the include
  of `fmi2Functions.h`, as OpenModelica does) and its own FMI 2.0.4 headers in `sources/fmi/`; described in
  `tests/data/compile/README.md`. No OpenModelica FMU in the test data.

---

## 4. Steps

### Step 1 — Test material and failing tests

- Build `tests/data/compile/2.0/FeedthroughPrefixed.fmu` (D6) from `2.0/Feedthrough.fmu`: remove `binaries/`; in
  `sources/fmi2Functions.c` (l. 17-21), define `FMI2_FUNCTION_PREFIX` unconditionally instead of under
  `#ifndef DISABLE_PREFIX` (the toolbox always defines `DISABLE_PREFIX`), as OpenModelica does; add
  `sources/fmi/fmi2*.h` (2.0.4). Document how it was made in `tests/data/compile/README.md`.
- Check by hand with the current code that it reproduces the defect: the compilation succeeds and `nm` shows
  `Feedthrough_fmi2DoStep`.
- Tests in `tests/integration/test_compile_sources.py`, marked `xfail(strict=True)` until steps 2-3:
  - `test_prefixed_fmi2_compiles`: compiled and simulated (FMPy loads it);
  - `test_compile_options_include_wins`: with `-compile-options "-I<dir>"` where `<dir>` holds a modified
    `fmi2Functions.h` (e.g. an `#error` marker), the compilation uses it (fails with the marker).

Commit message: `tests: FMI-2 source FMU whose functions are prefixed, as exported by OpenModelica`

### Step 2 — FMI headers last, FMI 2.0.4 headers (D1, D2)

- `SourceCompiler.build_commands()`: `FMI_HEADERS_DIRECTORY` no longer in `include_directories`; passed to
  `Toolchain.compile_command()` as a new argument (e.g. `fallback_include_directories`), emitted after `options`.
  Update the docstring of `build_commands()` and the comment of `FMI_HEADERS_DIRECTORY` ("appended to the include
  path" → "last of the command line").
- Replace `resources/fmi/fmi2Functions.h`, `fmi2FunctionTypes.h`, `fmi2TypesPlatform.h` by the 2.0.4 ones (diff
  reviewed: only the override mechanism and the comments are expected to change).
- Define `FMI2_OVERRIDE_FUNCTION_PREFIX` for FMI-2 (`definitions.setdefault`), update the comment of l. 385.
- Unit tests of the command line order (`build_commands()` with a fake `Toolchain`, gcc and msvc families).
- Rebuild the container and the remoting (CMake presets) and run their tests: no change expected.
- Remove the `xfail` of the two tests of step 1.

Commit message: `compile-sources: FMI headers of the toolbox last of the include path, FMI 2.0.4 headers`

### Step 3 — Check of the exported functions (D4, D5)

- `compiler.py`: a function (e.g. `missing_fmi_functions(library, fmi_version, interfaces, model_identifier)`) that
  runs the child Python with a small inline script (`ctypes.CDLL`, `hasattr`), returns the missing names and the
  prefixed names found, or the load error. Timeout on the child.
- `SourceCompiler.compile()`: called after the link, before the copy into `binaries/`; raises `OperationError` (D5).
  `compile()` needs the interfaces of the model identifier: taken from `BuildConfiguration` (new attribute filled by
  `build_configurations()`) or given by `OperationCompileSources`.
- `OperationCompileSources`: `compilation_failed = True` on this error too (D5).
- Log: one `INFO` line `Checking the FMI functions of '<library>'.` (homogeneous with D16 of
  `done/compile_sources.md`), the child command in `DEBUG`.
- Tests: a library built with the prefix forced (`-compile-options -UFMI2_OVERRIDE_FUNCTION_PREFIX`, or a source
  without the FMI functions) fails with the expected message and leaves no binary; `compilation_failed` is `True`;
  the Reference FMUs still pass.

Commit message: `compile-sources: check that the built binary exports the FMI functions`

### Step 4 — Manual checks

- The FMI-2 vehicle of OpenModelica with its sources (generated with `fmu_manipulation_demo/13-compile-fmu/reset.sh`
  switched to FMI 2.0): compiled without option, simulated by FMPy, same result as the original binary.
- The FMI-3 vehicle: unchanged (compiles, runs, `Body.Vx` at 3 s: 17.5268 m/s).
- GUI: **Compile sources** on an FMU whose binary lacks the functions opens **Advanced Compile**.
- Windows (MSVC) path to be checked by the user, as for `done/compile_sources.md`.

No commit (or, if fixes are needed, one commit per fix).

### Step 5 — User documentation

- `docs/user-guide/fmutool/cli-usage.md`, section "Compiling the Sources of an FMU": the toolbox FMI headers (FMI
  2.0.4 / 3.0) come last, after `-compile-options`; the binary is checked; new error "does not export the FMI
  functions" in the list of the errors (exit code 5); remove the limit on the FMI-2 OpenModelica FMUs if it is listed.
- `docs/user-guide/fmutool/gui-usage.md`, section "Compile Sources": the check and the dialog that opens on this error.
- `docs/user-guide/fmutool/python-api.md`: `OperationCompileSources` raises on a binary without the FMI functions.
- `docs/whats-new.md`: entry for 2.1.
- `docs/local/ROADMAP.md`: tick the `-compile-sources` item; `fmu_manipulation_demo/docs/local/capsule_compile_fmu.md`
  can mention the fix (in the demo repository, by the user).
- Move this plan to `docs/local/done/`.

Commit message: `docs: FMI headers and check of the exported functions of -compile-sources`
