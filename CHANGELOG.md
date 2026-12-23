# FMU Manipulation Toolbox changelog
This package was formerly known as `fmutool`.

# Version 2.1.1

Changes since 2.1, with the same legend as 2.0.

## Graphical User Interfaces

- 🟠 **FIXED** crash of the graphical tools with Python 3.10 and 3.11 (`Fatal Python error: none_dealloc: deallocating
  None`, e.g. when an FMU is added in the Container Builder): PySide6 6.10 and newer miscount the references of `None`
  below Python 3.12, where `None` is not immortal. The `gui` and `test` extras require a PySide6 older than 6.10 below
  Python 3.12. See [Troubleshooting](docs/user-guide/fmutool/gui-usage.md#interface-crashes).

## FMU Container

- 🟠 **FIXED** `modelDescription.xml` of an FMI-3 container with a numeric array (exposed or linked, e.g. a
  `Float64` with a `<Dimension>`): its start values were written as a `<Start>` element instead of the attribute
  `start`, so the FMU did not validate against the XSD of the standard (checker: `Unexpected child with tag 'Start'`).
- 🟠 **FIXED** start value of an exposed `String` input set by the container (`start` of the JSON description,
  `set_start_value`): `modelDescription.xml` gave it with a leading newline (the format of `container.txt`), in FMI-2
  and FMI-3 containers; the runtime already used the right value.

# Version 2.1

Changes since 2.0, with the same legend as 2.0.

## FMU Container

- 🟢 **ADDED** **choice of the solver of the Model-Exchange FMUs**: option `me_solver` of each container, `euler`
  (default) or `rk4`, in the JSON description, the SSP options annotation (`meSolver`), the Container Builder (combo
  box), the AI Assistant (`set_container_options`), the command line (`fmucontainer -me-solver`) and the Python API
  (`AssemblyNode`, `make_fmu`); read back by `fmusplit`; the Simulink export sets the `Solver` of the model (`ode1`,
  `ode4`) from the root container. See [Choice of the solver](docs/user-guide/fmucontainer/container.md#choice-of-the-solver).
- 🔵 **CHANGED** `container.solver` (containers with Model-Exchange FMUs) is a fixed parameter, whose start value is
  `me_solver`; it was a discrete input, though read once at the end of the initialization. The importer, or a parent
  container through a start value, still sets it before; a parent no longer reports it as an unconnected input.
  `container.txt` is in version 11 (`<ME_SOLVER>` on the flags line).
- 🟢 **ADDED** **Simulink export** (alpha stage, a warning is logged): `fmucontainer -simulink toto.m`, **Save** as a
  *MATLAB script for Simulink* (`.m`) in the Container Builder, or `Assembly.make_simulink()`, write a MATLAB script whose function `toto()`
  builds and saves the Simulink model `toto_model.slx` (MATLAB R2024a or newer) with native FMU blocks: one atomic
  subsystem per sub-container, each FMU block sampled at the step of its container (fixed-step, single-tasking), the
  start values of the assembly, `Constant` blocks on the unconnected inputs, a *Unit Delay* in each loop, no
  numerical compensation of the co-simulation signals, a *Resettable Subsystem* for `reset_ports`, the layout left
  to Simulink. The FMUs stay in place, designated relatively to the script. See
  [Simulink export](docs/user-guide/fmucontainer/container.md#simulink-export).
- 🟢 **ADDED** runtime: **trace of the FMI calls** to the embedded FMUs in the debug mode of the container
  (`loggingOn`, or `fmi*SetDebugLogging`): a message before each call (inputs) and one after it (status and outputs),
  with the time of the container, the FMU and the values, sent to the logger of the importer with the new log category
  `logFmiCalls` (declared in the `modelDescription.xml` of the containers). See
  [Debug logging](docs/user-guide/fmucontainer/container.md#debug-logging).
- 🔵 **CHANGED** runtime: `fmi2SetDebugLogging` / `fmi3SetDebugLogging` of a container are propagated to its embedded
  FMUs (all categories); an FMU that refuses it gives a warning and the container returns `fmi*Warning`.
- 🟠 **FIXED** runtime: a clock ticked by an embedded FMU of FMI-3 during the event iteration (in
  `fmi3UpdateDiscreteStates`, e.g. an FMU that relays a clock it receives) was lost when the FMU it is linked to came
  after it in the order of the container, or before it without another update of the discrete states: it now
  reaches all of them.
- 🟠 **FIXED** runtime: a failure to read the outputs of an embedded FMU at the end of the initialization is reported
  by `fmi*ExitInitializationMode`, instead of being ignored; the container no longer crashes when it is freed after
  an allocation failure of its local binaries.
- 🟠 **FIXED** `<InitialUnknowns>` (FMI-2) and `<InitialUnknown>` (FMI-3) of the container listed every output,
  including the ones that copy `initial="exact"` and a start value from their embedded FMU (FMI-2 §2.2.8,
  FMI-3 §2.4.8): they now list the outputs with `initial="calculated"` or `"approx"` only.
- 🟠 **FIXED** the inputs `container.ts_multiplier` and `container.solver` of an FMI-2 container had an `initial`
  attribute, which FMI-2 does not allow on an input (§2.2.7); an input of an FMI-2 container never has one.
- 🔵 **CHANGED** runtime, multi-threaded mode (`-mt`): only the embedded Co-Simulation FMUs whose `doStep` is long
  get a thread. The container measures their steps over the first 20 internal steps; those that take at least a
  threshold (50 µs by default) are stepped by a pool of worker threads (at most one per core but one), the others by
  the main thread meanwhile; without such an FMU, the mono-thread parallel mode goes on. The multi-threaded mode is no
  longer slower than the mono-thread one on FMUs with short steps (3.8 times faster on the benchmark), and the
  results are unchanged. `container.txt` is now in version 10.
- 🟢 **ADDED** an FMI-3 container declares its time step in the `fixedInternalStepSize` attribute of
  `<CoSimulation>`, also with the `TS_MULTIPLIER` input (its internal steps stay on the grid of the time step).
- 🔵 **CHANGED** the step size of an embedded FMI-3 FMU is its `fixedInternalStepSize`, else the `stepSize` of its
  `<DefaultExperiment>`; an FMU with a `fixedInternalStepSize` imposes its step on the container (least common
  multiple), even when it can handle a variable communication step size. An FMI-3 sub-container thus imposes its
  step on its parent. The GUI tree shows the same step sizes, in italics for the FMUs whose step does not constrain
  the container. The FMI-LS-REF replay without `stepSize` keeps the `stepSize` of the `DefaultExperiment` of the FMU.
- 🟢 **ADDED** option `-mt-threshold <seconds>` of `fmucontainer` (`"mt_threshold"` of the JSON description, of the
  SSP container options, of the container options of the GUI and of the AI Assistant, `mt_threshold` of `make_fmu`
  and of the assembly API): the threshold of the multi-threaded mode. See [Multi-Threading](docs/user-guide/fmucontainer/multi-threading.md).
- 🔵 **CHANGED** runtime: the profiling (`container.<fmu>.rt_ratio`) reads a monotonic clock in nanoseconds instead
  of the wall clock in milliseconds.
- 🔵 **CHANGED** datalog: the file is flushed at the end of each communication step (`fmi*DoStep` of the container),
  not only when the buffer of the C library is full: it is complete at each communication step, during the
  simulation, and a crash of the simulation tool loses the current step at most.
- 🔵 **CHANGED** runtime: a value set on the container (`fmi*Set*`) goes to its cache, and the embedded FMU gets it
  when it needs it: before its next step, when it leaves its Initialization Mode, or when it is read. A value refused
  by an embedded FMU is reported by that call instead of `fmi*Set*`. The values set by the importer before the
  Initialization Mode prevail over the start values of the variables set again in it.
- 🟢 **ADDED** **FMI-LS-XCP 1.0.0**: the XCP services of the embedded FMUs (`containsXCPService`) are forwarded by the
  container: declared in its manifest, their A2L files copied, the variables that configure them exposed as
  `<fmu id>.<variable>`. Two services on the same port are refused at build time. The interfaces with direct memory
  access only are not forwarded (warning). See [LS-XCP Support](docs/user-guide/fmucontainer/ls-xcp.md).
- 🟢 **ADDED** a structural parameter of an embedded FMU can be exposed: the container sets it in the Configuration
  Mode of the FMU (forwarded from the Configuration Mode of an FMI-3 container, otherwise before its
  initialization). `container.txt` is now in version 9.
- 🟢 **ADDED** a `Boolean` output of an embedded FMU of the other FMI version (FMI-2 in an FMI-3 container, or
  the reverse) is exposed, converted by the container. The `Boolean` inputs of this kind still cannot be exposed.
  `fmusplit` does not restore these outputs.
- 🔵 **CHANGED** the start values of an embedded FMI-2 FMU are set before `fmi2SetupExperiment`, where an FMU may use
  its parameters (e.g. to start its XCP service).
- 🟠 **FIXED** a value set by the importer of the container before its initialization was overwritten by the start
  value of the embedded FMU: it prevails now.
- 🔵 **CHANGED** runtime: `fmi3GetIntervalDecimal` is no longer required when an embedded FMU is loaded, only by
  the clocks whose schedule needs it (not periodic, or without interval in the `modelDescription.xml`): the
  container is refused when it reads its clocks, with the FMU and the clock (FMI-3.0.1, 2.5: an importer should
  not rely on the functions it does not need).
- 🟠 **FIXED** datalog: the ticks of the clocks when the embedded FMUs leave their Initialization Mode were not logged
  (e.g. the operations of FMI-LS-BUS prepared in Initialization Mode, sent in the first Event Mode): a first row at the
  start time has them.
- 🟠 **FIXED** runtime: `fmi3GetBinary` of the container put the sizes of an embedded FMU's binaries at the index of
  the value reference instead of the index of the values: read in one call after an array of binaries, a binary
  had a wrong size.
- 🟠 **FIXED** runtime: the output arguments of `fmi3UpdateDiscreteStates` (and the `fmi2EventInfo` of
  `fmi2NewDiscreteStates`) are initialized before the call: an FMU that does not set them could terminate the
  simulation by chance (`terminateSimulation`), e.g. on Windows.
- 🟠 **FIXED** an FMI-2 array aggregate (`name[1]`, `name[2]`, ...) was exchanged with consecutive value
  references from its first element: each element is now exchanged with its own value reference (links and start
  values), as an element may have any value reference (e.g. an alias). Exposed by an FMI-3 container, only its
  first element was exchanged: an exposed aggregate is now a local variable of the container, its elements exchanged
  one by one after (outputs) or before (inputs) each step of the FMU.
- 🟠 **FIXED** the `resourcePath` given to an embedded FMI-3 FMU had no trailing file separator (FMI-3 §2.3.1): the
  FMUs that check it, like the Reference-FMUs since v0.0.42, could not be instantiated.
- 🟠 **FIXED** a clock or a clocked variable of an embedded FMU could be exposed on the container, explicitly or by
  `auto_input` / `auto_output` / `auto_local`: the container then accessed it outside the activation of its clock. It
  is now left out, reported as an error (explicit exposure: JSON, SSP, API) or a warning (implicit rules); the build
  goes on.
- 🟠 **FIXED** a time-based input clock of an embedded FMU that was not linked never ticked, and cannot be exposed:
  the container schedules it now, like the linked ones.
- 🟠 **FIXED** an embedded FMU that asked to terminate the simulation made the container fail (in Event Mode), or was
  ignored (at the end of its step, and for FMI-2 `fmi2Discard`): the container now stops at the time reached and
  tells its importer (FMI-3 `terminateSimulation`, FMI-2 `fmi2Discard` and `fmi2Terminated`).
- 🟠 **FIXED** checker FMI-LS-REF: a simulation terminated by the FMU was an error; it ends normally, the references
  after its end are not compared (warning). The FMI-3 Stair of the Reference-FMUs passes.
- 🟠 **FIXED** the resource locations given to the embedded FMUs: for FMI-2, a malformed URI (`file:////…`, `\`
  separators on Windows, octets not percent-encoded) is now a `file` URI of RFC 3986; no more doubled separator in
  their paths. An embedded FMU without `resources` folder gets an empty one: FMI-3 would give it a `NULL`
  `resourcePath` (2.3.1), which some FMUs do not expect.
- 🟠 **FIXED** LS-BUS: the frames sent by a Bus Simulation on its time-based `Tx_Clock` never reached the nodes: the clock
  was reset before the delivery of the clocked inputs.
- 🟠 **FIXED** LS-BUS: `Rx_Data` was set in the instant where `Tx_Data` was read. An FMU which evaluates its discrete states at this
  read refuses it (`fmi3SetBinary` or `fmi3SetClock`: *Discrete states have already been evaluated*, with the FMUs of SystemDesk):
  operations are now exchanged in two super-dense time instants.
- 🟠 **FIXED** LS-BUS: two nodes sending on their triggered `Tx_Clock` at the same time: the second one lost all the frames of the first one.
- 🟠 **FIXED** LS-BUS: the `Rx_Clock` of a Bus Simulation was not activated by the `countdown` `Tx_Clock` of a node.
- 🟠 **FIXED** datalog: a clock scheduled by the container was active on every row, and its column had the name of another
  clock, so that `datalog2pcap` wrote the operations of a Bus Simulation many times. It is now active on one row per tick, and
  named after the clock of the sender (`bus.Node1.Tx_Clock`).
- 🟠 **FIXED** the links of the sub-terminals were lost, without any message: a connection of Physical Signal Abstraction
  terminals made no link at all. A `Configuration` terminal on one side only raised a raw `KeyError`.
- 🟠 **FIXED** an FMU with a `GraphicalRepresentation` before its `Terminals` had no terminal, without any message.
- 🟢 **ADDED** LS-BUS up to 1.3.0-rc.1: LIN, FlexRay and Ethernet. See [LS-BUS](docs/user-guide/fmucontainer/ls-bus.md).
- 🟢 **ADDED** all the time-based clocks of FMI-3 are scheduled, their shift included (`constant`, `fixed`, `tunable`,
  `changing`), not only `countdown`. `container.txt` is now in version 8.
- 🟢 **ADDED** the parameters of LS-BUS `Configuration` terminals (`BusNotifications`, `DeliveryOnBoundary`) take the value of
  the Bus Simulation when it is known at build time.
- 🟢 **ADDED** a link between different LS-BUS types is refused, and different versions of a type give a warning.
- 🔴 **BREAKING** the datalog follows the locale of the simulation tool: with a decimal comma, the columns are separated by a
  semicolon. A locale whose decimal point has several bytes (`fa_IR.UTF-8`) is refused by the container.
- 🔴 **BREAKING** a nested terminal is designated by its full path in a link (`Seg1.P1`): its bare name is refused.
- 🔴 **BREAKING** `datalog2pcap datalog.csv -fmu container.fmu` writes PCAPNG for CAN, LIN, FlexRay and Ethernet, with
  native packets that Wireshark reads without plugin (SocketCAN, LIN, FlexRay, Ethernet), one interface per column of
  the datalog. The operations without native equivalent are shown as the Wireshark plugin of FMI-LS-BUS shows them,
  as text; the fields that a native packet cannot carry are in its comment. `-lsbus` writes exported PDUs for the
  plugin. The option `-can` and the PCAP output are removed. See [datalog2pcap](docs/user-guide/fmutool/cli-usage.md#datalog2pcap-convert-datalog-to-pcapng).
- 🟢 **ADDED** `datalog2pcap`: option `-output`; it is no longer experimental.
- 🔵 **CHANGED** `datalog2pcap` exits with the codes of `fmutool`, `fmucontainer` and `fmusplit` (3: input unreadable,
  4: invalid input, 6: output cannot be written), without a traceback: a cell of the datalog that is not valid stops
  the conversion with its line and column, and no partial PCAPNG file is left behind.
- 🟢 **ADDED** `fmutool -check` applies the rules of FMI-LS-BUS (`OperationLsBusCheck`).
- 🟠 **FIXED** SSP export of an LS-BUS terminal link: the connections between input clocks were silently lost, and the
  container built from the SSP file had no clock routing. They are written, and the SSP reader accepts them.
- 🟠 **FIXED** an FMU without `guid` or `instantiationToken` (e.g. a description only, without implementation) is
  refused with a clear `FMUContainerError`; it raised a raw `KeyError`.
- 🟠 **FIXED** SSP export of a system without component or without connection: the empty `Elements` and `Connections`
  it wrote are refused by the SSP schema; they are now left out.
- 🟠 **FIXED** SSP export of a sub-container with `ts_multiplier`: its interface had no input `container.ts_multiplier`,
  so the export of a link of the parent to it failed ("Port '…/container.ts_multiplier' does not exist").
- 🟠 **FIXED** the Container Builder lost the names of the exposed ports of a loaded assembly: each port was exposed
  under its own name, so two instances of an FMU exposing the same port collided, the outputs of a sub-container
  exposed up to the root under another name pointed to a port that does not exist, and **Save** as JSON, FMU or SSP
  failed or renamed the ports. The names are kept, and a link that crosses a sub-container goes through the name the
  sub-container had, otherwise the name of the port, or `<fmu>.<port>` (lowercase, as `auto_input` / `auto_output`)
  when it is taken.
- 🟢 **ADDED** **SSP export**: `Assembly.write_ssp()`, `fmucontainer -dump-ssp` and **Export as SSP** in the
  Container Builder. The routing is written resolved (the `auto_*` rules become connections), the options and the
  dropped ports of each container go in an annotation `fmu_manipulation_toolbox.container`, the start values,
  architecture wires, geometry, units and start/stop times are kept: the file is read back into the same container.
  SSP 2.0 by default, SSP 1.0 on request. See [SSP export](docs/user-guide/fmucontainer/container.md#ssp-export).
- 🔵 **CHANGED** the SSP support is **stable** (it was alpha): what the container cannot honour is refused or
  reported, never ignored silently. See [SSP Input file](docs/user-guide/fmucontainer/container.md#ssp-input-file).
- 🔵 **CHANGED** reading an SSP file: the options annotation of a system prevails over the command line; an exposed
  output may be a local variable (as `auto_local` does).
- 🔵 **CHANGED** `fmucontainer -dump`, the abbreviation of `-dump-json`, is now an explicit alias.
- 🟢 **ADDED** SSP **parameter values**: the `ParameterBindings` of components and systems (inline, `.ssv` file of
  the archive or of the FMU) become start values of the embedded FMUs, with the priorities of the standard,
  hierarchical names and connectors of systems followed through their connections.
- 🟢 **ADDED** the `startTime` and `stopTime` of the `DefaultExperiment` of an SSP become those of the container.
- 🟢 **ADDED** SSP files validated against the SSP 2.0.1 schema (warnings only); the schema is shipped in
  `resources/ssp-2.0/`.
- 🔴 **BREAKING** SSP files the container would build wrong are refused (`AssemblyError`): component that is not
  an FMU, connection transformation, `ParameterMapping`, connection through a signal dictionary, connected
  connectors of different units, value for a variable that cannot be parameterized. The connections are checked
  against the variables of the FMUs at read time.
- 🟠 **FIXED** an empty `startElement`/`endElement` of an SSP connection (as written by OMSimulator) is a connector
  of the system.
- 🔴 **BREAKING** `SSDParser` moved from `fmu_manipulation_toolbox.assembly` to the new module
  `fmu_manipulation_toolbox.ssp`, with `SSDConnector` and `validate_ssd`; `Assembly.read_ssp` is unchanged.
- 🟠 **FIXED** `fmusplit` on the LS-BUS containers of `container.txt` format 3 (toolbox 1.9.2): the clocked variables
  were read with a wrong line format, which raised a `ValueError`.
- 🟢 **ADDED** **architecture wires** in SSP files: a connection annotated
  `fmu_manipulation_toolbox.architecture-wire` describes a dependency between two components (directed,
  bidirectional or undirected, with a Markdown description) before the exchanged variables are known. It is not a
  link: it takes no part in the container and is not written in the JSON description; the Container Builder shows it
  as a hint. See [Architecture wires](docs/user-guide/fmucontainer/container.md#architecture-wires).
- 🔵 **CHANGED** SSP import: each component is embedded as `<component name>.fmu` (it was named after its FMU file,
  `<file>-<n>.fmu` for the components sharing a source), and the FMUs are extracted keeping their path inside the
  archive: two FMUs with the same file name in different directories no longer overwrite each other. A component
  `source` outside the archive is refused. SSP 2.0 files are read; a component without `source` (SSP 2.0) is
  ignored with a warning, together with its connections.
- 🔵 **CHANGED** messages of the builder, of `fmucontainer`, of `fmusplit` and of the runtime (logged through the
  importer): sentences with the names between quotes (`Port 'a.fmu/y'`). The automatic wiring writes
  `Auto link: 'a.fmu/y' → 'b.fmu/u'.` instead of `AUTO LINK: …`; the runtime writes the value references
  as `the clock 3` instead of `vr=3`, without `[DEBUG]` tag, and its modes as `Container uses the parallel mode with
  several threads…` instead of `Container use PARALLEL mode with MULTI thread…`. See
  [Log Messages](docs/developer/logging.md).
- 🔵 **CHANGED** the builder logs an `ERROR` instead of a `CRITICAL` when the embedded FMUs have no common OS or when
  the library of the runtime is not found: the container is produced, but it may not run.
- 🟠 **FIXED** `datalog2pcap` gave its version as the one of `FMUContainer`.

## AI agents

- 🟢 **ADDED** **assembly files in the MCP server, `fmutool-agent` and the skills**: `import_assembly` loads a JSON,
  CSV or SSP file to edit it (a non-empty assembly is only replaced with `replace=True`; without the GUI, a file with
  sub-containers is refused); `inspect_ssp` describes an SSP file without importing it, a refused file being an
  answer (`readable: false` and its `reason`). See
  [Assembly files](docs/user-guide/fmucontainer/ai-assistant.md#assembly-files).
- 🔴 **BREAKING** MCP tools and `fmutool-agent`: `save_assembly` replaces `save_as_json` and also writes SSP files,
  by the extension of the path; `add_link` is removed, `add_links` takes one link or several (a rejected link is
  reported in `failed`, not as an error).
- 🟢 **ADDED** **agent skills**: a Claude Code plugin (the repository is a marketplace:
  `/plugin marketplace add grouperenault/fmu_manipulation_toolbox`) with the skills `fmu-inspect`, `fmu-edit` and
  `fmu-container`, which drive the MCP server, or `fmutool-agent` without it; `tools/build_skill_zips.py` builds
  them for claude.ai. They need the toolbox 2.1 or later (`compatibility` field), and check it by the tools
  available. See [Agent skills](docs/user-guide/agent-skills.md).
- 🟢 **ADDED** `fmutool-agent`: the tools of the MCP server as a JSON command line (same arguments, same
  results), for agents that only run commands. It needs neither `fastmcp` nor Pydantic; the assembly is kept
  between calls in the file given by `--state`. `fmutool-agent list-tools` prints the version of the toolbox.
- 🟢 **ADDED** MCP tool `describe_port`: everything declared about one port (every attribute, FMI-3 dimensions,
  declared type and the attributes inherited from it, aliases, terminals).
- 🟢 **ADDED** MCP filters `type` and `variability` on `list_fmu_ports`, `inspect_fmu_file` and
  `apply_operation`; on an FMI-3 FMU, an FMI-2 type selects its family (`Real`: `Float32`, `Float64`).
- 🔴 **BREAKING** MCP tool `rename_ports_from_csv` replaced by `rename_ports`, which takes a `mapping`
  (`{"old": "new"}`) or the `csv`, and reports the names of the mapping absent from the FMU (`unknown`).
- 🔵 **CHANGED** shorter descriptions of some MCP tools and container options, to make room for the new tools
  in the context of small models.
- 🔵 **CHANGED** the actions of the AI Assistant are logged as `AI Assistant: link 'a.fmu/y' → 'b.fmu/u' added.`
  instead of `[AI] Linked …`, in the Container Builder and in `fmutool-mcp`.
- 🟠 **FIXED** AI Assistant of the Container Builder: `add_fmu` put every FMU at the same place of the canvas, the
  nodes piled up and their wires hidden; a new node is placed right of the right-most one.
- 🔵 **CHANGED** skills `fmu-edit` and `fmu-container`: the change (the ports and their new names, or the assembly
  and the output path) is shown and an explicit yes awaited before it is applied, even when the request already
  names the output file.

## fmutool and the Python API

- 🟢 **ADDED** checker: an FMI-3 FMU has exactly one variable with `causality="independent"` (FMI-3 §2.4.7.4); FMPy
  refuses an FMU without it ("Exactly one independent variable must be defined").
- 🟢 **ADDED** checker: `<InitialUnknowns>` / `<InitialUnknown>` must list the outputs with `initial="calculated"`
  or `"approx"` (clocks and clocked variables excepted, as the Reference FMUs do) and no output with
  `initial="exact"` (FMI-2 §2.2.8, FMI-3 §2.4.8).
- 🟢 **ADDED** **FMI-LS-REF** (1.0.0-alpha.1, with the draft MA-HS-Experiments): `fmutool -check` validates the
  manifest and the experiment files of an FMU (`OperationLsRefCheck`), **replays its experiments** (and the `result`
  files of the Reference FMUs) with the runtime of the FMU Container and compares its outputs with the references
  (`rtol=1e-3`, `atol=1e-6`). Each experiment runs in a dedicated process: a crash of the FMU, or a simulation longer
  than 60 s, fails this experiment only. New modules `experiments`, `timeseries` and `simulation`. See
  [FMU Checker](docs/user-guide/fmutool/checker.md#validation-of-the-results-fmi-ls-ref).
- 🟢 **ADDED** `simulation.replay` records an array output as one column per element, named as by the structured
  naming convention of FMI-3 (`y[1]`, `y[2]`..., `m[1,1]`, `m[1,2]`...: indices from 1, row-major order); a stimulus
  on an array input, or an output whose dimension is a structural parameter, is refused (`SimulationUnsupported`).
  An array output was read as a scalar: the replay failed.
- 🟢 **ADDED** `-ref-rtol`, `-ref-atol` and `-ref-timeout` options of `fmutool -check`, and the `rtol`, `atol` and
  `timeout` arguments of `OperationLsRefCheck`: the settings of the replay of FMI-LS-REF.
- 🟢 **ADDED** `OperationLsXcpCheck`, a built-in checker of the rules of FMI-LS-XCP 1.0.0 (manifest against its XSD,
  A2L files, role variables), run by `fmutool -check`. See [FMU Checker](docs/user-guide/fmutool/checker.md).
- 🟢 **ADDED** `-only-type` and `-only-variability` options of `fmutool`, and the `types` and `variabilities`
  arguments of `FMU.apply_operation`: an operation restricted to some types (an FMI-2 type selects its FMI-3
  family) or variabilities (the default of the standard when a port declares none), combined with the
  causality filters.
- 🟢 **ADDED** `OperationRename`: renaming, or removal, from a mapping of names; `OperationRenameFromCSV` derives
  from it.
- 🟢 **ADDED** `ModelVariable.causality` and `ModelVariable.variability`, with the defaults of the standard, and
  `ModelVariable.has_type`.
- 🟢 **ADDED** `-debug` option of `fmutool` and `fmutool-gui` (at launch): the `DEBUG` lines are logged, in the log
  area for `fmutool-gui`, e.g. the command lines of the compiler and of the linker of `-compile-sources`.
- 🔵 **CHANGED** the messages of every tool follow one convention ([Log Messages](docs/developer/logging.md)): a
  sentence, the names between single quotes, no level nor tag in the text, `FMI-2` / `FMI-3` as the spelling of the
  standard. `fmutool` writes `Reading 'module.fmu'.` and `Writing 'module-modified.fmu'.` instead of
  `READING Input='…'` and `WRITING Output='…'`, and `Operations restricted to causality 'parameter'.` for the
  filters. Scripts that parse these messages need to be updated.
- 🔵 **CHANGED** levels of the messages: `CRITICAL` for an error that prevents producing a result (a usage error, a
  failed operation, an FMU that cannot be read), also in the GUIs, which logged it as `ERROR`; `ERROR` for an error
  after which a result is produced, e.g. a non-compliance found by a checker. The exit codes and the count of the
  errors of `-check` do not change.
- 🔵 **CHANGED** remoting: when its client or server binary is missing, the operation fails and the FMU is not
  modified; it was saved without its remoting, after a `CRITICAL` message. The message says where the binary comes
  from: a build on Windows (CMake preset `win32` or `win64`), or a released package of the toolbox. See
  [Remoting](docs/user-guide/fmutool/remoting.md#limitation).

## Native code

- 🟢 **ADDED** a `CMakeLists.txt` at the root of the repository builds the container and the remoting code in one
  build folder, selected by the options `FMUTOOL_BUILD_CONTAINER` and `FMUTOOL_BUILD_REMOTING`. See the
  [Installation Guide](docs/installation.md).
- 🟢 **ADDED** CMake presets (`CMakePresets.json`), one per platform (`win64`, `win32`, `linux64`, `linux32`,
  `darwin64`) and `linux64-sanitize`: `cmake --workflow --preset <preset>` configures, builds and tests in
  `build-native/<preset>`. The CI builds the native binaries through them, in one job per OS.
- 🔵 **CHANGED** CMake 3.25 or higher is required.
- 🔴 **BREAKING** the `container/` and `remoting/` CMake projects can no longer be built on their own: they are built
  by the root project.
- 🟠 **FIXED** remoting, Linux: `semtimedop()` was used without its prototype (an error with gcc 14 and later), the
  semaphores were removed even when they were not created, and a failure of `ftruncate()` or `getcwd()` was not
  detected. The remoting code compiles without warnings on Linux again.
- 🔵 **CHANGED** the messages of the remoting client and server are written as the ones of the container runtime.

## Development

- 🟢 **ADDED** static checks of the Python sources: `ruff` (lint) and `mypy` (types, the package without the GUIs and
  the AI Assistant), configured in `pyproject.toml` and installed by the new `lint` extra (included in `all`). The
  `lint` job of the CI runs them and reports the errors without failing. See `CONTRIBUTING.md`.

## Graphical User Interfaces

- 🔵 **CHANGED** FMU Tool: the buttons are disabled until an FMU is loaded, and **Save modified FMU as** until an
  operation has modified it.
- 🟢 **ADDED** FMU Tool: alternative actions, shown while Option (macOS) or Alt (Windows, Linux) is held: **Selected
  Check** chooses the checkers and the settings of FMI-LS-REF, **Advanced Compile** sets the compilation options
  before compiling. See [GUI Usage](docs/user-guide/fmutool/gui-usage.md#2-operation-buttons-grid-upper-area).
- 🟢 **ADDED** FMU Tool: the extraction directory of the summary is a link that opens it in the file manager.
- 🔵 **CHANGED** Container Builder: the buttons are **Exit**, **Load** (Ctrl+O) and **Save** (Ctrl+S); Load and Save
  replace **Load FMU Container**, **Import**, **Export as JSON**, **Export as SSP** and **Save as FMU Container**: the
  extension of the file decides (`.fmu` container, `.json`, `.csv` or `.ssp` assembly file; saved as an FMU
  container, SSP or JSON). Load asks first when there are unsaved changes, as Exit does.
- 🟠 **FIXED** Container Builder: a load or an import that fails (e.g. an SSP file the reader refuses) shows its reason
  as a CRITICAL record and ends with "❌ … failed" instead of "✅ … finished"; the scene, the unsaved changes and the
  last directory are left as they were.
- 🟢 **ADDED** `fmucontainer-gui <file>` opens an FMU container (`.fmu`) or imports an assembly file (`.json`,
  `.csv`, `.ssp`) given on the command line.
- 🟢 **ADDED** Container Builder: the nodes imported from an SSP file are placed after the geometry of their
  components, and the [architecture wires](docs/user-guide/fmucontainer/gui-usage.md#architecture-wires) of the file
  are shown as dashed wires until their links are defined, with their direction and description in the wire details.
- 🟠 **FIXED** texts overflowing their widgets on Windows at a display scale of 125 % or 150 %: the scale is rounded
  down to 1 for the widgets, the fonts now get the DPI of a scale of 100 % too (`QT_FONT_DPI=96` while the
  application is created, unless `QT_FONT_DPI` is already set). From 175 %, fonts and widgets are scaled alike.
- 🟠 **FIXED** status bar of the GUIs: a long log record is elided (the whole line in the tooltip) instead
  of widening the window.
- 🟠 **FIXED** FMU Tool: a failure of **Save modified FMU as** (e.g. a folder that cannot be written) is logged,
  instead of an exception raised out of the window.
- 🔵 **CHANGED** FMU Tool: a horizontal rule separates the operations in the log area, instead of lines of dashes
  logged as messages; the welcome text is shown in the log area without being logged.
- 🟠 **FIXED** Container Builder: a failure of the MCP server of the AI Assistant was logged twice.
- 🔵 **CHANGED** an unexpected exception is logged with its type (`KeyError: 'x'`); the internal inconsistencies of
  the selection of the Container Builder are `DEBUG` messages.

# Version 2.0

Changes since 1.9.4.2, by theme: 🟢 **ADDED** new feature, 🔵 **CHANGED** change of behaviour or
API, 🟠 **FIXED** bug fix; 🔴 **BREAKING** marks what may require changes in scripts, custom operations or checkers.

## Installation and platforms

- 🔴 **BREAKING** Python 3.10 or higher is required: Python 3.9 reached its end of life in
  October 2025. On Python 3.9, pip installs 1.9.4.2, the last release supporting it.
- 🟢 **ADDED** Python 3.14 is supported, and tested by the CI on Windows, Linux and macOS. Python 3.13 remains the
  recommended version.
- 🟠 **FIXED** the Linux binaries (container, remoting) load again on Ubuntu 22.04 and the distributions with
  glibc 2.35 or newer: those of 1.9.4.2, built on Ubuntu 24.04, required glibc 2.38.
- 🔵 **CHANGED** `PySide6` (the GUI toolkit) is no longer installed by default. `pip install fmu-manipulation-toolbox`
  only installs the **CLI** (`fmutool`, `fmucontainer`, `fmusplit`, `datalog2pcap`) and the
  **Python API**, neither of which import `PySide6`. Extras: `gui` for the **Graphical User
  Interfaces** (`fmutoolbox`, `fmutool-gui`, `fmueditor`, `fmucontainer-gui`), `mcp` for the AI
  Assistant, `all` for everything including the test tools:
  `pip install "fmu-manipulation-toolbox[gui]"`. See the [Installation Guide](docs/installation.md).
- 🔵 **CHANGED** packaging: the package is described by `pyproject.toml` (`setup.py` and `setup.cfg` are removed)
  and its version comes from the git tags (setuptools-scm). The version is displayed without
  the `V` prefix of the tags: `1.9.4.2` instead of `V1.9.4.2`. The source distribution (sdist)
  contains the Python package and the C sources of the native binaries (`container/`,
  `remoting/`; the FMI headers are in the package, `resources/fmi/`), without the test data, the documentation and
  the prebuilt binaries; the wheel is unchanged and embeds the binaries.
- 🔵 **CHANGED** development: `requirements.txt` only contains `-e .[all]`, the dependencies being declared
  in `pyproject.toml`; the tests need the package installed (`pip install -e ".[all]"`,
  pip >= 21.3). CI and test suite improved.
- 🔵 **CHANGED** native code: `container` and `remoting` share their CMake settings (`cmake/` folder, included in the
  sdist). The remoting code is now compiled in C23 with the same warnings and optimizations as the container
  (IPO/LTO, optional PGO). The build options are renamed `FMUTOOL_WARNINGS_AS_ERRORS`, `FMUTOOL_STRICT_CONVERSION`
  and `FMUTOOL_PGO` (formerly `CONTAINER_*`). See the [Installation Guide](docs/installation.md).
- 🟢 **ADDED** native tests of the container runtime (`container/tests`, run by CTest and by the CI on every
  platform) and the build option `FMUTOOL_SANITIZE` (AddressSanitizer and UndefinedBehaviorSanitizer), used by a new
  CI job. See [Native runtime of the container](docs/developer/native-runtime.md).

## AI Assistant (MCP server)

- 🟢 **ADDED** `fmucontainer-gui`: **AI Assistant** — the Container Builder can expose its assembly
  capabilities to an AI agent (e.g. GitHub Copilot in *Agent* mode) through a
  [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) server. Toggle it from the
  **Configuration** menu (*AI Assistant On/Off*); the agent drives the live canvas, with every
  action marked as an unsaved change and written to the log panel. The server uses the
  Streamable HTTP transport bound to `127.0.0.1:8765/mcp` (port overridable with
  `FMUCONTAINER_MCP_PORT`); the time the tools wait for the GUI is configurable with
  `FMUCONTAINER_MCP_TIMEOUT` (60 s by default, ten times that for builds). The address is written to the log once
  the server really listens, and a server that cannot start is reported. The guide has a
  [Troubleshooting](docs/user-guide/fmucontainer/ai-assistant.md#troubleshooting) section (IDE proxy, `localhost`).
- 🟢 **ADDED** `fmutool-mcp`: a **standalone MCP server**, launched by the MCP client over the **stdio**
  transport (Claude Desktop, VS Code, Cline, ...) and requiring neither a display nor a running
  GUI. It serves the same tools as the GUI assistant, on top of the public `Assembly` API.
  `--root DIR` (or `FMUCONTAINER_MCP_ROOT`) confines the agent to a directory tree;
  `--transport http` is also available for clients that attach to an already-running server.
- 🟢 **ADDED** MCP tools: assembly edition (`add_fmu`, `remove_fmu`, `add_link`, `add_links` in bulk with
  per-link failures, `remove_link`, `expose_input`/`expose_output`, `set_start_value`/
  `unset_start_value`, `set_container_options`, `save_as_json`, `save_as_fmu` reporting its
  progress), port introspection filterable by causality or name pattern and paginated, and
  **single-FMU tools** (`summarize_fmu`, `check_fmu`, `dump_ports_csv`, `rename_ports_from_csv`,
  `apply_operation`), which never modify their source FMU. Four prompts (`build_container`,
  `diagnose_assembly`, `inspect_fmu`, `analyze_assembly`) and reference resources (`guide://usage`,
  `fmi://conventions`, `container://options`, `assembly://current`, `fmu://{name}/ports`) carry
  the know-how of the tool to any MCP client. Invalid arguments are reported with a short,
  actionable message.
- 🟢 **ADDED** MCP answers sized for small contexts (local models such as Qwen): pages of 50 ports (200 at
  most), without the undeclared attributes and with descriptions cut after 80 characters;
  `check_fmu` reports a whole verdict (`compliant`: schema valid and no checker error) and
  groups the messages of the same rule; `get_assembly_json` gives a large assembly one container,
  then one section, at a time; the tool definitions take about 4,400 tokens. See the
  *Local models* section of the [AI Assistant guide](docs/user-guide/fmucontainer/ai-assistant.md).
- 🟢 **ADDED** MCP **assembly analysis**, nested containers included: the `analyze_assembly` tool summarises an
  assembly (container tree, options, exposed ports and links grouped by FMU and name prefix) or lints it:
  structural traps (nested `mt`, step ratios, inputs fed twice, duplicate outputs, fan-outs...) and the ports,
  checked by replaying the assembly into the container builder without building it (refused entries, lossy
  conversions, different units, inputs left unfed). The `analyze_assembly` prompt describes the content and the
  behaviour of the loaded assembly; `diagnose_assembly` starts from the lint. `get_assembly_json` and
  `assembly://current` designate the FMUs by name, like the other tools. See *Analysing an assembly* in the
  [AI Assistant guide](docs/user-guide/fmucontainer/ai-assistant.md).
- 🟢 **ADDED** optional **bearer-token authentication** for the HTTP transport (`--token generate`, or
  `FMUCONTAINER_MCP_TOKEN`). The loopback interface keeps remote machines out, but not the other
  processes of the same machine, which can otherwise read and write files through the server.

## FMU Container

- 🟢 **ADDED** **several instances of the same FMU** in a container: each instance has its own name
  (`bb_position-1.fmu`, ...) and its file in the new optional `path` block of the JSON; the Container Builder,
  the MCP tools, SSP import and `fmusplit` handle them. See
  [Embedding the same FMU several times](docs/user-guide/fmucontainer/container.md#embedding-the-same-fmu-several-times).
- 🟠 **FIXED** a container called with a communication step that is not a multiple of its internal step (e.g. a
  sub-container at 0.02 s in a parent at 0.01 s) returned without reaching the end of the step, and made its
  internal step later with the inputs of a later instant. Each internal step now uses the inputs of its beginning
  and holds its outputs until its end; the warning "CommunicationStepSize should be divisible" is removed. See
  [Communication step and internal step](docs/user-guide/fmucontainer/container.md#communication-step-and-internal-step).
- 🟠 **FIXED** a `TS_MULTIPLIER` below 1 (e.g. 0, received during the initialization) gave a nominal step of 0 and
  a `doStep` of 0 to the embedded FMUs: it counts as 1, as it already did for the step of the container.
- 🔵 **CHANGED** the container **propagates the links** between its embedded FMUs **during the initialization**:
  in the order of the links, each FMU gets its linked inputs, leaves its Initialization Mode, then its outputs are
  read for the FMUs after it, so that an FMU is initialized with the values of the FMUs it depends on (as Simulink
  does). A loop of links is cut before its first FMU (warning at the build). The initial values, and the results of the
  FMUs whose initialization depends on their inputs, may change. `container.txt` format version 7. See
  [Initialization of the embedded FMU's](docs/user-guide/fmucontainer/container.md#initialization-of-the-embedded-fmus)
  and [From Simulink to an FMU Container](docs/examples/simulink-to-container.md).
- 🟢 **ADDED** in `sequential` mode, the build warns when the order of the Co-Simulation FMUs in the configuration
  does not match the topological order of their links, and gives this order. See
  [Sequential mode](docs/user-guide/fmucontainer/container.md#sequential-mode).
- 🟢 **ADDED** documentation: [From Simulink to an FMU Container](docs/examples/simulink-to-container.md),
  how to rebuild a Simulink assembly of FMU blocks as a container (mapping of the concepts, worked example) and
  the behaviour differences to take into account: initialization, unconnected inputs, sample times, delays,
  computation time.
- 🟢 **ADDED** `fmucontainer-gui`: **Link Assistant** — a window opened from the *Wire Details* panel to define
  in bulk the links of a wire between FMUs with hundreds of ports. Tab **Rules**: a criterion (same name,
  prefix / suffix replacement, regular expression, similar names), optionally ignoring case and separators,
  proposes links updated while typing, with a status (✔, ⚠ lossy conversion / different units / similar
  name, ✖ input already fed / types not convertible / arrays of different sizes) and check boxes. Tab
  **Manual**: two filtered port lists to pair the leftovers. The staged links of both tabs and both
  directions are written into the wire by **Apply** only. See the
  [Link Assistant](docs/user-guide/fmucontainer/gui-usage.md#link-assistant).
- 🔵 **CHANGED** `fmucontainer-gui`: the **Auto-Connect** button of the *Wire Details* panel is replaced by
  **Link Assistant**, which opens on the *Same name* criterion: the links of same name are proposed for
  review, one direction at a time, instead of being added at once in both directions. The tabs of the panel
  have one width.
- 🟠 **FIXED** GUI: the titles styled `title` (FMU name in FMU Tool and FMU Editor) were not bold nor larger:
  the font rule of the stylesheet was ignored by Qt.

- 🟢 **ADDED** **Model-Exchange FMUs** can be embedded: all of them are advanced in a single container-wide
  loop by an embedded fixed-step solver (forward Euler by default, RK4 available), so that their
  state derivatives, state events and time events stay consistent; Co-Simulation and
  Model-Exchange FMUs can be mixed, and an FMU providing both is embedded in Co-Simulation mode.
  The number of continuous states and of event indicators is computed from `<ModelStructure>`.
  `container.txt` format version 6.
- 🔴 **BREAKING** a rule naming an unknown FMU or port, or setting a start value on a `binary`
  or `clock` port, stops the build with `FMUContainerError`. Such rules were logged and ignored,
  so a typo silently produced a container without the connection.
- 🔴 **BREAKING** an input of an embedded FMU is fed by one source only: a container input
  and a connection to the same input, two connections, or the same connection declared twice
  are refused (`FMUContainerError`). The container used to write the input twice per step.
  Input clocks (LS-BUS) are not concerned.
- 🟠 **FIXED** the default time step (when none is given) is the exact least common multiple of the step
  sizes of the FMUs with a fixed step (`0.2` and `0.3` give `0.6`). A step size that is not
  1/n second was truncated (`0.3` gave `0.333`), a step size above 1 second was ignored, and a
  single FMU without `stepSize` made the container fall back to 0.1 second.
- 🟠 **FIXED** a JSON boolean (`true`, `false`) is accepted as the start value of a `Boolean` port in a
  description file; only the strings `"true"`, `"false"`, `"0"` and `"1"` were.
- 🟠 **FIXED** no more "should be divisible" warning for a time step that is an exact multiple of an FMU
  step size (`0.3` and `0.1`).
- 🟠 **FIXED** a connection feeding several inputs of the same converted type (e.g. a `Real` output to two
  `Boolean` inputs) produced an invalid `container.txt`.
- 🟠 **FIXED** the `modelDescription.xml` of the container is built with ElementTree: names and
  descriptions coming from the embedded FMUs are escaped (a `&`, `<` or `"` made the descriptor
  invalid), and the file is written in UTF-8 as required by FMI 2.0 and 3.0 (it declared
  ISO-8859-1 but was written with the encoding of the locale). In FMI-2 containers with
  profiling or `ts_multiplier`, `<ModelStructure>` listed local variables instead of the outputs.
- 🔵 **CHANGED** Python API: the container builder is a package, `fmu_manipulation_toolbox.container`
  (`builder`, `embedded`, `rules`, `layout`, `txt`, `types`, ...); every class is still
  importable from `fmu_manipulation_toolbox.container`, and the container types and conversions
  are defined in `fmu_manipulation_toolbox.container.types`. `FMUContainer.make_fmu` no longer
  modifies the container (the value references are allocated at each build by
  `ContainerLayout`), so it can be called several times. Removed: `ContainerPort.vr`,
  `ContainerInput.vr`, `Link.vr`, `FMUContainer.vr_table`, `ValueReferenceTable.set_link_vr`
  (replaced by `add_link`); `Link.vr_converted` becomes `Link.conversions`; `make_fmu_xml`,
  `make_fmu_txt` and `make_datalog` take the `ContainerLayout`; `Clock.container_vr`/
  `Clock.fmu_vr` become `Clock.fmu_vr`/`Clock.vr`. `EmbeddedFMU` removes the temporary directory
  of its FMU once analysed.
- 🟢 **ADDED** **Reset of embedded FMUs** during the simulation: with the option `reset_ports` (JSON key
  `reset_ports`, CLI `-reset-ports`, `FMUContainer(reset_ports=True)`, AI Assistant option), each embedded FMU
  gets a Boolean input `container.reset`, fed by a link or exposed as `container.<fmu>.reset`. When it is true,
  the container resets the FMU and initializes it again at the current time (start values, values set by the
  importer, current inputs), in every execution mode, for Co-Simulation and Model-Exchange FMUs and for
  sub-containers; the input goes back to false at the end of the step. `fmusplit` restores these links and inputs.
  `container.txt` format version 7. See [Reset of Embedded FMUs](docs/user-guide/fmucontainer/container-reset.md).
- 🟢 **ADDED** `fmi2Reset` / `fmi3Reset` of a container: every embedded FMU is reset and the container goes back to
  its state after instantiation. They returned an error ("not implemented").
- 🟠 **FIXED** an importer could crash when the configuration of a container failed (e.g. a damaged
  `container.txt`): the container freed buffers it had not allocated.
- 🟠 **FIXED** the runtime reads the lines of `container.txt` of any length: a line longer than 4095 characters
  (the start values of a large array, a string start value of more than 4095 characters) was cut and shifted the
  reading of the rest of the file, so that the container failed to instantiate.
- 🟠 **FIXED** Windows: an embedded FMU, or an FMU run by the remoting server, whose DLL depends on other DLLs
  shipped next to it in `binaries/win64` (or `win32`) failed to load. The dependencies of the DLL are now searched
  first in its own directory.
- 🔵 **CHANGED** the runtime checks the format version of `container.txt` and refuses, with an explicit error, a
  container whose `container.txt` does not come from the same version of the toolbox. See
  [Troubleshooting](docs/help/troubleshooting.md#fmu-container-fails-to-instantiate-format-version-of-containertxt).
- 🟠 **FIXED** the buffers of the Model-Exchange solver were allocated again, without being freed, at each
  initialization of the container.
- 🟠 **FIXED** an FMI-3 `Enumeration` of an embedded FMU is accessed as an `Int64`, as FMI 3.0 requires: the
  container handled it as an `Int32` and its `fmi3GetInt32`/`fmi3SetInt32` calls failed. Its container port is an
  `Int64`, a link to an `Int32` port is converted (lossy), and an FMI-2 container cannot expose it (error message).
  `fmusplit` and the link assistant of the GUI follow the same rule.
- 🔵 **CHANGED** the Model-Exchange solver exchanges only the couplings between Model-Exchange FMUs at each
  evaluation; the inputs fed by Co-Simulation FMUs or by the importer are set once per step. Same results; the
  simulation loop of Model-Exchange FMUs fed by Co-Simulation FMUs takes about a third less time (1.5 times
  faster), about 5 % less without coupling between them.

- 🟠 **FIXED** several instances of containers in one process: each instance has its own logger. They overwrote
  each other's logging callback and debug flag, and an instance could log through the name of an instance already
  freed. `fmi2SetDebugLogging` / `fmi3SetDebugLogging` only change their own instance. A `NULL` logging callback,
  allowed by FMI 3.0, no longer crashes.
- 🟠 **FIXED** a multi-thread container whose configuration fails (e.g. an embedded FMU that cannot be
  instantiated) crashed or hung when it was freed. The worker threads are started once all of them are launched,
  and stopped only if they were.
- 🟠 **FIXED** the container no longer changes the host process: the numeric locale of the importer is left
  unchanged (`container.txt` is read with a decimal dot on the thread of the instantiation only), and on Windows
  the priority class of the process is no longer raised (the worker threads keep a high priority).
- 🟠 **FIXED** the runtime checks the values read from `container.txt`: value references, FMU indexes, clocks and
  local variables out of range, malformed lines and too many start values are configuration errors instead of
  out-of-bounds accesses. An embedded FMU that cannot be loaded no longer leaks the FMUs loaded before it.
- 🟠 **FIXED** a container built on Windows could not load its embedded FMUs on Linux or macOS: the runtime kept the
  `\r` of the CRLF line endings of `container.txt` in the names it reads.
- 🟠 **FIXED** a start value refused by an embedded FMU went unnoticed: it is logged and makes the initialization
  (or the reset of the FMU) fail. The start value of an FMI-3 array was given with one value instead of all of them.
- 🟠 **FIXED** the instantiation returns `NULL` instead of crashing on an allocation failure or invalid arguments
  (`NULL` callbacks, GUID or resource location).
- 🟠 **FIXED** the `String` start values: an array of strings leaked all its values but the first one, and a
  `container.txt` cut in their section crashed the importer when the container was freed. `fmi2FreeInstance` /
  `fmi3FreeInstance` with a `NULL` instance are ignored, as FMI requires, instead of crashing.
- 🟠 **FIXED** a path of the directory of an embedded FMU too long for the runtime is a configuration error: it was
  cut without notice, and the FMU was looked for in a wrong directory.
- 🔵 **CHANGED** datalog: the time and the reals are written with every significant digit (`%.17g`, `%.9g`
  for `Float32`) instead of 7 and 6 decimals, always with a decimal dot; strings and column names with a comma, a
  double quote or a line break are quoted (RFC 4180). See
  [Container with datalog](docs/user-guide/fmucontainer/datalog.md#csv-format).

## fmutool and the Python API

- 🟢 **ADDED** compilation of the sources embedded in an FMU when the binary of the current platform is missing:
  `fmutool -compile-sources`, the **Compile sources** button of `fmutool-gui`, and `OperationCompileSources` /
  `SourceCompiler` (`fmu_manipulation_toolbox.compiler`) in the Python API. FMI 2.0 (`<SourceFiles>`) and FMI 3.0
  (`sources/buildDescription.xml`), C and C++, with the C compiler of the platform (Visual Studio on Windows, `cc`
  or `CC` elsewhere). The FMI headers are now part of the package (`resources/fmi/`). Additional compiler options,
  linker options and libraries can be given (`-compile-options`, `-link-options`, `-link-libraries`; in
  `fmutool-gui`, a dialog asks for them after a compilation failure). See
  [Compile Sources](docs/user-guide/fmutool/cli-usage.md#compile-sources).
- 🔵 **CHANGED** operations modify `modelDescription.xml` in place with ElementTree instead of
  re-generating it, so that everything an operation does not touch is kept as is. Fixes text and
  attribute values written unescaped or unescaped twice (which produced invalid XML, and made the
  second of two chained operations fail), and the loss of `<Annotations>` of FMI-2 variables,
  FMI-3 `<Alias>`, all but the first `<Start>` of FMI-3 `String` arrays, empty FMI-3
  `<Start value="">`, FMI-3 `<Dimension start="1">` (the array became a scalar), comments and
  the XML declaration (required by FMI 2.0 and 3.0). The descriptor is always written in UTF-8.
  Operations can reach the whole tree through their new `model_description` attribute.
  Namespaced attributes are still given to the callbacks as `prefix:name`, but the `xmlns:*`
  declarations are no longer listed (`-summary` no longer prints them).
- 🔴 **BREAKING** `FMUPort` is removed. The ports given to `OperationAbstract.port_attrs` are
  `ModelVariable` objects (`fmu_manipulation_toolbox.model_description`, also importable from
  `fmu_manipulation_toolbox.operations`), views on the descriptor tree with the same interface
  (`[]`, `get()`, `in`, `fmi_type`, `attrs_list`, `dimensions`): replace `FMUPort` by
  `ModelVariable` in the imports and annotations of custom operations and checkers. Ports can
  no longer be built by hand (`FMUPort()`, `push_attrs()`).
- 🔵 **CHANGED** an operation is refused with `OperationError`, leaving the FMU unchanged, if its result
  would break the FMI standard: removing every variable, removing a variable still referenced by
  a kept one (`derivative`, `previous`, `clocks`, `<Dimension valueReference>`), or giving the
  same name to several variables (or FMI-3 aliases).
- 🟠 **FIXED** removing ports from an FMI-2 FMU did not renumber the `derivative` attribute, which then
  pointed to the wrong variable.
- 🟠 **FIXED** `-remove-sources` also removes the `<SourceFiles>` elements of the descriptor, and works on
  Model Exchange-only FMUs.
- 🟢 **ADDED** `OperationSemanticCheck`, a built-in checker for the rules of FMI 2.0 and 3.0 that the XSD
  cannot express: unique names and value references, allowed `causality`/`variability`/`initial`
  combinations, `start` values, references between variables and in `<ModelStructure>`.
- 🟢 **ADDED** `fmutool -check` exits with status 7 when a checker reports an error, so that it can be used
  in CI. The XSD checker reports every violation instead of the first one only.
- 🟠 **FIXED** checkers: XSD validation errors were lost instead of being reported (malformed logging
  call); `get_checkers()` added the checkers registered through entry points again at each
  call; a custom checker that cannot be imported (from a file or an entry point) is reported and
  skipped instead of stopping `fmutool`, with a hint when it still imports `FMUPort`.
- 🔵 **CHANGED** an `FMU` parses its `modelDescription.xml` once for all the operations applied to it, and
  read-only operations (summary, CSV dump, checkers) no longer rewrite it. `FMU` can be used as
  a context manager (`with FMU(...) as fmu:`) and has a `close()` method; its temporary
  directory is also removed at interpreter exit, and when opening fails.
- 🟠 **FIXED** opening a file that is not a ZIP archive, or a directory, raised a raw exception instead of
  `FMUError`. `fmutool` reports these errors, and an unreadable `modelDescription.xml`, with a
  clear message instead of a traceback.

## Command line and files

- 🔴 **BREAKING** `fmutool`, `fmucontainer` and `fmusplit` exit with positive codes, shared by
  the three tools: 2 invalid command line, 3 input missing or unreadable, 4 invalid input,
  5 operation or build refused or failed, 6 output cannot be written, 7 `-check` found the FMU
  non-compliant (see the CLI guide). They used negative codes (`-1` to `-6`), with a different
  meaning for each tool. Scripts that test the exact value must be updated.
- 🟠 **FIXED** text files are written and read in UTF-8 on every platform: assembly descriptions (CSV, JSON),
  the port names CSV (`-dump-csv`, `-rename-from-csv`), `container.txt` and `datalog.txt`, and the
  log saved by `fmutool-gui`. They used the platform encoding, cp1252 on most Windows
  installations, so a non-ASCII name written on one platform was misread on another. A UTF-8 byte
  order mark (added by Excel) is accepted, and a file that is not UTF-8 is still read with the
  platform encoding, with a warning.
- 🟠 **FIXED** reading an SSP archive: the elements of `SystemStructure.ssd` are recognized by their namespace
  (SSP 1.0) instead of the literal `ssd:` prefix. A valid SSD using another prefix or a default
  namespace failed with `AttributeError`. An invalid SSD (other namespace, not well-formed,
  reference to an unknown element) raises `AssemblyError` with a clear message.
- 🟠 **FIXED** `fmusplit` failed with `KeyError` on an FMI-3 variable without `causality` attribute.

## Graphical User Interfaces

- 🔵 **CHANGED** `fmutool-gui`: the operation buttons are laid out in a 4 × 4 grid, one line per theme: analysis
  and export, binary interfaces (green), name changes (orange), removals (red). **Save port names**, **Save
  description.xml** and the new **Compile sources** are green; purple is kept for **Save log as** and **Save
  modified FMU as**. The **?** help icon is removed (the documentation is reachable from `fmutoolbox`). The
  wait cursor is shown while an operation runs or the FMU is saved, as in `fmucontainer-gui`.
- 🟢 **ADDED** `fmucontainer-gui` and `fmueditor`: the status bar shows the last log message (Info level and above)
  in the colour of its level; a click opens a log window with every message since the launch, a level filter, a
  search, **Save Logs…** and **Clear**. In `fmucontainer-gui`, the messages that were lost outside the progress
  dialog are now visible there, among them the `[AI] …` change journal and the token of the AI Assistant. See the
  [Container Builder GUI guide](docs/user-guide/fmucontainer/gui-usage.md#log).
- 🔵 **CHANGED** `fmucontainer-gui`: **Verbose Mode** sets the level of the log of its window (`DEBUG`) and copies
  its messages on the standard output; without it, nothing is written on the standard output (the tree view and the
  AI Assistant used to write their messages there in any case).
- 🟠 **FIXED** `fmutoolbox`: the windows opened from the launcher shared one log. Each window now has its own: an
  operation of an FMU Tool window, a build or a request of the AI Assistant of a Container Builder are only shown in
  that window (log area, status bar, log window), **Clear** only forgets the messages of its window, and opening a
  window no longer turns off the **Verbose Mode** of an open Container Builder. The few messages that do not come
  from a window are shown in all of them. See the [Launcher guide](docs/user-guide/launcher.md).
- 🟢 **ADDED** `fmucontainer-gui`: the `reset_ports` checkbox of a container (root included) adds a
  `<fmu>.reset` port per FMU, or sub-container, to the `configuration` node; a wire to it resets the FMU. Selecting
  the node lists its reset ports, to expose them as container inputs. See
  [The configuration Node](docs/user-guide/fmucontainer/gui-usage.md#the-configuration-node).
- 🟢 **ADDED** `fmucontainer-gui`: a second, read-only, column of the tree view shows the step size of each FMU and
  container; the step size of a container whose `step_size` is empty is the one deduced at build time, in italics.
  See [Step Size Column](docs/user-guide/fmucontainer/gui-usage.md#step-size-column).
- 🟠 **FIXED** `fmucontainer-gui`: the column headers of the **Link Assistant** (e.g. *Direction* of the staged links)
  were truncated on Windows; a column is never narrower than its header.
- 🟢 **ADDED** documentation: the criteria of the **Link Assistant** step by step, **Replace prefix / suffix** and
  **Regular expression** with examples, a syntax reminder and the pitfalls. See
  [Rules tab](docs/user-guide/fmucontainer/gui-usage.md#rules-tab).

# Version 1.9.4.2
* ADDED: Container thread synchronization on macOS now uses a semaphore instead of a barrier
         (macOS does not implement POSIX `pthread_barrier`).
* ADDED: GUI: `fmucontainer` FMU detail panel now offers a right-click **Select all** / **Select none**
         context menu on the *Input Ports* and *Output Ports* tables to expose ports in one click.
* FIXED: Container datalog: samples are now logged during event handling so the recorded outputs
         reflect the freshly updated discrete state.
* FIXED: Container now decodes the `fmuResourceLocation` URI following RFC 3986 (percent-encoded
         octets such as `%20` are decoded, drive letter handled), fixing resource paths that
         contain spaces or special characters.
* FIXED: FMI-3 model icon support: `fmutool`, `fmueditor` and `fmucontainer` builder now read the
         icon from `terminalsAndIcons/icon.png`, and generated FMI-3 containers store their icon there.
* FIXED: GUI: `fmucontainer` right-click on a node now first selects the pointed node; "Replace FMU" (Info)
         also refreshes the tree view.
* FIXED: Container Event Mode: each FMU is now driven `Set inputs -> fmi3UpdateDiscreteStates -> Get outputs`
         within the same Gauss-Seidel sweep, so read-back outputs reflect the freshly updated discrete state.

# Version 1.9.4.1
* FIXED: Minor regression on GUI-only virtual `configuration`

# Version 1.9.4 
* INFO : Linux builds are made on Ubuntu 2024.04
* ADDED: Change the way the threads are synchronized for container.
* ADDED: force locale LC_NUMERIC="C" during container runtime to avoid (rare) issue during configuration. 
* ADDED: GUI: `fmucontainer` builder now displays each FMU's icon (`model.png`) inside its node.
* ADDED: GUI: the progress dialog shown during **Load**, **Import**, **Export**, and **Save**
         operations now has a **Save Logs...** button to export the displayed execution logs
         to a `.txt` file.
* ADDED: GUI: `ts_multiplier` on a sub-container now materializes a GUI-only virtual `configuration`
         node on the canvas, exposing one input port per checked sub-container
         (`<container>.ts_multiplier`), wireable from any FMU. This node is purely a visual aid and
         is never exported to the assembly (JSON/FMU). Unchecking `ts_multiplier` keeps the wire but
         turns it (and the port) red until re-checked; the node is removed automatically once all
         its ports are inactive and no wire (including red ones) references it anymore. Checking
         `ts_multiplier` on the root container has no effect.
* ADDED: GUI: a wire is now drawn in **red** on the canvas as soon as one of its port mappings is
         invalid (broken port after "Replace FMU", or inactive `ts_multiplier` port on the
         `configuration` node) — matching the red text already shown for invalid ports in the
         *Wire Details* panel.
* ADDED: `Assembly.write_json()`: FMU paths referenced in the `fmu`, `link`, `input`, `output`,
         `start` and `drop` blocks are now made relative to the directory of the produced JSON
         file, so exported assemblies stay portable (e.g. GUI **Export as JSON**). A new
         `basenames_only` option references embedded FMUs by their bare filename instead
         (used for the documentation copy embedded inside built FMU containers).
* ADDED: GUI: new **Input Ports** tab in the FMU detail panel, symmetric to the existing
         **Output Ports** tab. Each input port can be explicitly marked as *exposed*, causing
         the generated assembly to declare it explicitly as a container input (via `add_input`)
         instead of relying solely on `auto_input`. Exposed inputs on FMUs nested inside
         sub-containers are automatically propagated up through parent containers.
* FIXED: `fmusplit`: correct handling of FMI-3 array port connections (arrays are now properly
         detected and linked in the generated assembly).
* ADDED: GUI: when a wire is selected, a yellow direction indicator is drawn on the wire to
         reflect the currently active tab of the *Wire Details* panel (A→B / B→A arrowhead at
         the corresponding extremity, or a divergent ◀▶ marker at the middle for *Terminals*).
* ADDED: `fmusplit`: detect terminal-to-terminal connections. Groups of port-to-port links whose
         endpoints belong to two compatible terminals (same `terminalKind` / `matchingRule`) are
         collapsed into a single terminal-level link in the produced JSON assembly. This lifts the
         previous "LS-BUS clocks connection are not supported in GUI" limitation for FMU containers
         where the peer FMU does not emit clocks (typical LS-BUS bus/node setups).
* FIXED: `fmusplit`: correct parsing of clocked inputs/outputs in container.txt file format 4
         (indexing bug that produced spurious cross-links between FMUs sharing a bus).
* ADDED: GUI: on import, links between terminals declared in an assembly JSON are correctly
         detected and routed to the wire's terminal mappings (visible in the `WireDetail` panel).
* ADDED: `fmucontainer`: extended type conversions between all numeric types and booleans. 
         Lossy conversions (narrowing, sign change, real↔integer, numeric→boolean) are applied with a warning.
* ADDED: `fmucontainer`: support links between FMI-2 array-like ports (notation `name[k]`) and
         FMI-3 array ports. FMI-2 element ports sharing a common `basename[]` are automatically
         aggregated into a virtual array port named `basename` (dimension = number of elements),
         which can be linked to an FMI-3 array port of the same dimension.
         Multi-dimensional arrays are also supported using the Modelica-style comma notation
         `name[i,j,...]` (conforming to FMI-2.0); elements are flattened in row-major order to
         match the FMI-3 array layout.

# Version 1.9.3.1
* FIXED: `fmucontainer`: correct `fmi3SetString` for array variables (dimension > 1) and `fmi2GetBooleanStatus`
* FIXED: `fmucontainer`: memory leaks and crashes under memory pressure; state machine improvements
* FIXED: `fmucontainer`: `auto_parameter` works even if `auto_input` is not set. 
* FIXED: `fmucontainer`: Clocks and Clocked variables management is made in Event Mode only
* ADDED: GUI: Ability to replace a FMU in a Container
* FIXED: `fmuplit` is able to parse conversion table
* ADDED: FMI-3: support next event time
* FIXED: GUI: Remove annoying Qt Runtime error message appearing during shutdown
* ADDED: GUI: Terminals are supported in link definitions
* ADDED: GUI: Contextual menu of FMUs to launch fmueditor, fmutool or FMPy (if installed)
* ADDED: GUI: Highlight FMUs nested in the selected container
* ADDED: GUI: Display tooltips for container parameters
* ADDED: GUI: Easier link creation when FMU contains many variables (parameters displayed in italic)
* ADDED: GUI: Import process now able to load SSP files
* ADDED: GUI: Import/Export link definitions as CSV files (4-column format: FMU From, Port From, FMU To, Port To)
* FIXED: FMU extraction of a container when using relative paths
* FIXED: GUI: Import of containers with multiple levels of nesting (FMU inside FMU)

# Version 1.9.3
* ADDED: Graphical User Interfaces for quick FMU variable edition and build FMU Container
* ADDED: Support of array variables
* CHANGE: refactor the documentation
* FIXED: `remoting` (rare) race condition when multiple instances share the same unzip directory
* ADDED: `OperationSummary` display defined Terminals (if any)

# Version 1.9.2.1
* FIXED: `fmucontainer` embed the _original_ modelDescription.xml of the nested FMU instead.

# Version 1.9.2
* ADDED: `fmucontainer` support of Terminals
* ADDED: support of Clock and Binary types
* ADDED: `fmucontainer` support of Event-Mode
* ADDED: `fmucontainer` support of LS-BUS. See [ls-bus.md](docs/user-guide/fmucontainer/ls-bus.md)
* ADDED: `fmucontainer` support of `-datalog` option to log values at each step. See [datalog.md](docs/user-guide/fmucontainer/datalog.md)
* ADDED: `datalog2pcap` command to convert datalog (csv file) into PCAP (binary file) to enable network analysis tools.
         This tool is experimental.
* FIXED: `fmucontainer` log correctly for FMU3 embedded inside FMU2 container
* FIXED: `fmucontainer` correctly set start values
* FIXED: `fmucontainer` correctly handle tolerance. See [issue 35](https://github.com/grouperenault/fmu_manipulation_toolbox/issues/35)
* FIXED: `remoting` fix for very long path on windows 

# Version 1.9.1.3
* FIXED: `remoting` code should allow multiple FMUs to be instanciated (in less than 1 second).
         There was a race condition in SHM name computation.
         See [issue 38](https://github.com/grouperenault/fmu_manipulation_toolbox/issues/38)
* FIXED: `fmucontainer` dynamic change of time_step: fix number of doStep() calls

# Version 1.9.1.2
* FIXED: Avoid usage of NULL pointer for category in logs. Despite this is legal, 
         some FMI importers don't support it.

# Version 1.9.1.1
* FIXED: command line interface for `fmucontainer`, `fmutool and `fmusplit`

# Version 1.9.1
* FIXED: `fmucontainer` handle correctly start/stop in <DefaultExperiment>
* ADDED: `fmucontainer` ability to dynamically change time_step. See [container-vr.md](docs/user-guide/fmucontainer/container-vr.md)

# Version 1.9
* CHANGE: `remoting` code rewrite to (drastically) improve performance
* ADDED: `fmusplit` command to split container into FMU's and provide a json file
* ADDED: `fmucontainer` support of `-sequential` mode
* ADDED: FMI-3.0 early support. Use `-fmi 3` option for `fmucontainer`
* FIXED: `fmucontainer` MT mode on Linux and Darwin
* FIXED: `fmutool` command line for various operations
* FIXED: `fmutool` handle correctly <ModelStructure>: remove empty tags
* CHANGE: (API) `fmu_operations` and `fmu_container` packages are renamed `operations` and `container`
* CHANGE: (API) Introduction of `FMUPort` and `port_attrs` method to replace `scalar_attrs` and `scalar_type`
* CHANGE: (API) `FMUException` and `OperationException`  classes are renamed `FMUError` and `OperationError`
* CHANGE: (CI/CT) Add some simulation steps

# Version 1.8.4.2
* FIXED: `fmucontainer` re-set start values for causality=input after fmi2EnterInitialization as workaround for some FMUs.

# Version 1.8.4.1
* FIXED: `fmucontainer` store embedded FMUs into shorter named directories to avoid windows-long-path-issue
* FIXED: `fmucontainer` can refer to FMU located in subdirectory
* FIXED: `fmucontainer` profiling reported incorrect values

# Version 1.8.4
* CHANGE: `fmucontainer` option `-dump` saves explicitly auto-wiring data. Auto-wiring is off for SSP format.

# Version 1.8.3
* FIXED: `fmucontainer` supports correctly auto-link for 1-to-n links

# Version 1.8.2.2
* ADDED: `fmucontainer` support fmi2Strings
* FIXED: `fmucontainer` freeInstance correctly frees memory

## Version 1.8.2.1
* FIXED: `fmucontainer` exposed parameters name (using fmu name instead of fmu's model identifier)
* FIXED: `fmucontainer` support for long path (on Windows)

## Version 1.8.2
* FIXED: `fmucontainer` identifier (for coSimulation) does not contain ".fmu" anymore
* ADDED: `fmucontainer` log more information when embedded FMU cannot be loaded
* ADDED: `fmucontainer` startTime and stopTime are deduced from the 1st embedded FMU
* ADDED: `fmucontainer` support `-auto-local` option to expose local variables of the embedded FMU
* ADDED: `fmucontainer` support new option `-auto-parameter` (parameters are not exposed by default)
* FIXED: `fmutool` support "apply on" filter correctly
* DEV: preliminary version of GUI for `fmucontainer`

## Version 1.8.1
* FIXED: `fmucontainer` read links from `.json` input files
* CHANGE: switch to PyQT6 and add minor GUI improvements

## Version 1.8
* CHANGE: Python Package in now known as `fmu-manipulation-toolbox`
* ADDED: `fmucontainer` support `canHandleVariableCommunicationStepSize`
* ADDED: `fmucontainer` support `.ssp` or `.json` as input files
* ADDED: `fmucontainer` new `-dump` option to save container description 

## Version 1.7.4
* ADDED: `fmucontainer` Linux support
* ADDED: `-fmu-directory` option defaults to "." if not set
* FIXED: `fmucontainer` ensures that FMUs are compliant with version 2.0 of FMU Standard
* FIXED: `fmucontainer` handles the lack of DefaultExperiment section in modelDescription.xml


## Version 1.7.3
* ADDED: `fmucontainer` supports `-profile` option to expose RT ratio of embedded FMUs during simulation
* ADDED: Ability to expose local variables of embedded FMUs at container level
* FIXED: `fmucontainer` handles missing causality and handle better variability

## Version 1.7.2
* FIXED: handle `<ModelStructure>` section for `fmucontainer`
* FIXED: brought back `-h` option to get help for `fmucontainer`
* CHANGED: make compatibility with python >= 3.9

## Version 1.7.1
* FIXED: add missing *.xsd file that prevented checker to work
* CHANGED: Checker use API instead of environment variable to declare custom checkers.

## Version 1.7
* ADDED: FMUContainer tool

## Version 1.6.2
* ADDED: Ability to add your own FMU Checker.
* ADDED: SaveNamesToCSV will dump scalar types and start values.
* CHANGED: Default (Generic) Checker checks the `modelDescription.xml` conformity against the XSD specification file.

## Version 1.6.1
* FIXED: publication workflow is fully automated.
* FIXED: `fmutool` script is now part of the distribution.
* CHANGED: minor enhancement in the README file

## Version 1.6
* First public release
