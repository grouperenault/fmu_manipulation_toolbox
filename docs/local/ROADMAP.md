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
- [ ] FMI-LS-BUS 1.3.0 final
- [X] FMI-LS-XCP 1.0.0: checker, XCP services of the embedded FMUs forwarded by the container
- [X] log consistency: one convention for the messages (docs/developer/logging.md), FMI-2 / FMI-3
- [ ] SSP transformations
- [ ] Audit
- [X] Simulink export
- [ ] GUI Model-View layer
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
- [ ] Container Builder: show and edit the name under which a port is exposed, in the ports table of the detail panel
  of the FMU (the name of a loaded assembly is kept, but cannot be changed in the GUI)
- [X] Container: choice of the solver of the Model-Exchange FMUs, option `me_solver` (`euler`, `rk4`) of each
  container in the JSON, SSP, Container Builder, AI Assistant, CLI and Simulink export; `container.solver` a fixed
  parameter, its default in `container.txt` version 11. Plan `me_solver_option`
