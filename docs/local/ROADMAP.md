# Version 2.0
- [X] switch to ElementsTree to parse XML
- [X] suppress FMUPort (API break)
- [X] modern packaging
- [X] MCP server
- [X] Support ModelExchange
- [X] support multiple instances of an FMU into an Assembly (GUI)
- [X] Harmonize CMakeList.txt from `container` and `remoting` (C23)
- [X] refactor container.py
- [X] Drop python 3.9 support (which is end-of-life)
- [X] Support python 3.14
- [X] Efficient assistant to connect 2 FMUs
- [X] Reset of embedded FMUs during the simulation (`reset_ports`)

# Version 2.1
- [X] Agent skills: Claude Code plugin, `fmutool-agent`, filters by type and variability, `describe_port`
- [X] FMI-LS-BUS up to 1.3.0-rc.1: LIN, FlexRay, Ethernet, all the time-based clocks
- [X] FMI-LS-XCP 1.0.0: checker, XCP services of the embedded FMUs forwarded by the container
- [X] log consistency: one convention for the messages (docs/developer/logging.md), FMI-2 / FMI-3
- [X] Simulink export
- [X] Container Builder: keep the names of the exposed ports of an imported assembly (two instances of an FMU
  exposing one port under two names, the inputs exposed by a sub-container, the outputs of a sub-container exposed up
  to the root): **Save** as JSON, FMU and SSP of `brakes.json` (capsule 28) and `scheduled.json` (capsule 29) of
  fmu_manipulation_demo give the names of the CLI and the same simulation. Plan `exposed_ports_fixes`, steps 3-4
- [X] SSP export of a sub-container with `ts_multiplier`: the interface of the sub-container has its input
  `container.ts_multiplier`, so a link of the parent to it is written and read back. Plan `exposed_ports_fixes`,
  step 1
- [X] `auto_output` / `auto_input`: the name given to a port of an instance whose name is already used is
  `<fmu id>.<port>`, with the FMU name in lowercase (`brakerear.Disc.MaxTemperature` for `BrakeRear.fmu`), as for
  `auto_local` / `auto_parameter`: kept by decision and documented (plan `exposed_ports_fixes`, D1 revised)
- [X] Documentation of the Model-Exchange support (done by the option `me_solver`, plan `me_solver_option`): the
  solver of the container was "forward Euler" in
  `container.md`, but `container/solver.c` also has RK4, selected by the input `container.solver` (`0`: Euler, `1`:
  RK4) that a container with ME FMUs always has. Document the input, how to set it (start value at the importer, or a
  link from an FMU, as `ts_multiplier`), and when RK4 matters: at 1 ms and below the error of the demo vehicle comes
  from its coupling with Co-Simulation FMUs, at 5 and 10 ms RK4 drifts half as much as Euler for a cost close to it
  (found with the capsule 23 of fmu_manipulation_demo)
- [X] Container: choice of the solver of the Model-Exchange FMUs, option `me_solver` (`euler`, `rk4`) of each
  container in the JSON, SSP, Container Builder, AI Assistant, CLI and Simulink export; `container.solver` a fixed
  parameter, its default in `container.txt` version 11. Plan `me_solver_option`
- [ ] AI Assistant (GUI flavour): `add_fmu` puts every FMU at the same place of the canvas (0, 0): after three
  `add_fmu`, the nodes are piled up and their wires hidden until the user moves them. Place a new node at a free spot
  (found with the capsule 51 of fmu_manipulation_demo, whose scripted rush moves the nodes itself)
- [ ] Agent skills: `fmu-edit` and `fmu-container` say to confirm the change with the user before applying it, but
  Claude Code (Opus 5.5) applied `rename_ports` and `save_as_fmu` at once when the request named the output file
  ("Make a copy of ABS.fmu, ABS-renamed.fmu, whose…", "…into a container demo-vehicle.fmu…"), in both languages. Say
  whether a request that names the output counts as the confirmation, or make the confirmation explicit (e.g. "even
  when the output is named, show the mapping and wait") (found with the capsule 52 of fmu_manipulation_demo)
- [ ] Remoting on a development install (macOS): `resources/win32` and `resources/win64` hold no `client_sm.dll` /
  `server_sm.exe` (the package 2.0 of PyPI has them), so **Add Win32/Win64 remoting** fails with "Cannot add the
  remoting client". The operation itself only copies files and could run on any OS: document where the Windows
  binaries come from (built on Windows, or taken from a released package) and say so in the error message; the help of
  `-add-remoting-win32/64` reads "windows specific" while the operation is not (found with the capsule 15 of
  fmu_manipulation_demo, made on macOS with the binaries of the package 2.0). Also: `resources/darwin64/client_sm.dylib`
  and `server_sm` are built but used by no operation ("different OS interface, under study")
- [ ] PySide6 6.12.0 on macOS 27: the native style draws no check box in the item views (O1 of
  `release-2.1.md`); say whether the images of the check boxes (`00d12df9`) are enough, else exclude the
  version

# Version 2.2
- [ ] FMI-LS-BUS 1.3.0 final: 2.1 supports `v1.3.0-rc.1`, as the documentation says; step 10 of
  `ls_bus_1_3.md` once the final release is out
- [ ] SSP transformations
- [ ] Audit
- [ ] GUI Model-View layer
- [ ] Container: carry the units of the embedded FMUs to the ports of the container (`unit` attribute and
  `UnitDefinitions`, FMI-2 and FMI-3); only the descriptions are carried today (found with the demo FMUs of
  fmu_manipulation_demo); the units in the FMU Editor too
- [ ] `-compile-sources`: put the FMI headers of the toolbox after the include directories of the FMU and of
  `-compile-options`, and check that the built binary exports the FMI functions. The FMI-2 source FMUs of OpenModelica
  define `FMI2_FUNCTION_PREFIX` and cancel it with `FMI2_OVERRIDE_FUNCTION_PREFIX`, known only by their own
  `sources/fmi/fmi2Functions.h`: compiled with the standard headers, the binary exports `Vehicle_fmi2DoStep`…, loaded
  by no importer, without any error (found with the demo FMUs of fmu_manipulation_demo). Plan
  `compile_sources_headers`
- [ ] Container Builder: show and edit the name under which a port is exposed, in the ports table of the detail panel
  of the FMU (the name of a loaded assembly is kept, but cannot be changed in the GUI)
- [ ] Container Builder: an imported SSP names the root of the tree after the file (`architecture-fr.fmu` for
  `architecture-fr.ssp`), while the status bar reports the options of the container named in the SSP
  (`demo-vehicle.fmu`), and a save as SSP then names the system after the file: keep the name of the container read
  from the SSP (found with the capsule 32 of fmu_manipulation_demo)
- [ ] Container Builder: show the FMUs of LS-XCP. Nothing marks an FMU with an XCP service on the canvas or in its
  detail panel (as the green title bar marks a Model-Exchange FMU), and the variables of its service exposed by the
  container (`<fmu id>.XCP.TCP.Enable`, `.Port`, `.ListenAddress`) and the forwarded service only appear in the log of
  **Save**; their port cannot be seen or changed before the build, where a conflict is refused (found with the
  capsule 42 of fmu_manipulation_demo)
- [ ] LS-XCP: a runtime test with a real XCP service. The tests use a stub FMU without XCP slave; fmu_manipulation_demo
  has `ABSXCP.fmu` (`models/ABSXCP/`: C, BSD sources, XCP on TCP with calibration and dynamic DAQ, A2L file, FMI-2
  and FMI-3), checked with pyxcp through a container (`models/ABSXCP/check_xcp.py`): a candidate for an example or a
  test of the toolbox (found with the capsule 42 of fmu_manipulation_demo)
