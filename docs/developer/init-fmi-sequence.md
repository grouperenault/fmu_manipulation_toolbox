# FMI API Call Sequence during Container Initialization

> **Audience**: Developers working on the FMU Container C runtime.

This page documents the sequence of [FMI API](https://www.fmi-standard.org) calls that the
container performs on each embedded FMU while the container itself is being initialized by the
importer (co-simulation master).

The container goes through the standard FMI lifecycle states
(`INSTANTIATED` → `INITIALIZATION_MODE` → `STEP_MODE`) and propagates every transition to all
embedded FMUs. Two diagrams follow: an [overview](#overview) with the key steps, and the
[complete sequence](#complete-sequence) of the calls. They show the **sequential** execution mode; the
parallel modes follow the same logical order.

!!! note "FMI-2 vs FMI-3"
    In **FMI-2** the importer calls `fmi2SetupExperiment()` and then
    `fmi2EnterInitializationMode()` as two separate calls. In **FMI-3** there is no
    `SetupExperiment`: the tolerance and time information is passed directly to
    `fmi3EnterInitializationMode()`. Internally the container routes both flavors through the
    same `container_setup_experiment()` / `container_enter_initialization_mode()` helpers, so the
    sequence below applies to both versions.

!!! note "Event Mode of the embedded FMUs"
    The calls of the Event Mode (`fmi3UpdateDiscreteStates`, `fmi3SetClock`, `fmi3EnterStepMode`...) reach the
    Co-Simulation FMUs that use it (FMI-3, `eventModeUsed`) and the Model-Exchange FMUs (FMI-2:
    `fmi2NewDiscreteStates`). They are no-ops for the other Co-Simulation FMUs.

## Overview

```mermaid
sequenceDiagram
    autonumber
    participant I as Importer
    participant C as Container
    participant F as Embedded FMUs

    Note over I, F: [INSTANTIATED]
    I->>C: fmi*Instantiate()
    C->>C: config_container()<br/>(read container.txt)
    C->>F: fmi*Instantiate()<br/>(CoSimulation or ModelExchange)

    opt FMI-3 container: Configuration Mode of the importer
        I->>C: fmi3EnterConfigurationMode() ... fmi3ExitConfigurationMode()
        C->>F: fmi3Enter/ExitConfigurationMode()<br/>(FMUs with structural parameters only)
    end

    Note over I, F: Setup experiment
    I->>C: fmi2SetupExperiment() (FMI-2)
    C->>F: start values, values set by the importer,<br/>then fmi2SetupExperiment() (FMI-2 FMUs)

    Note over I, F: [INITIALIZATION MODE]
    I->>C: fmi*EnterInitializationMode()
    C->>F: fmi*EnterInitializationMode()<br/>then start values RESET=1
    I->>C: fmi*ExitInitializationMode()
    C->>F: fmi3GetIntervalDecimal()<br/>(schedule of the clocks)
    C->>F: FMU after FMU, in initialization order:<br/>linked inputs, fmi*ExitInitializationMode(), outputs

    Note over C, F: [EVENT MODE]
    C->>F: event iteration<br/>(fmi*UpdateDiscreteStates() until no more event)
    C->>F: fmi*EnterContinuousTimeMode()<br/>(ME FMUs)

    Note over I, F: [STEP MODE]
    C->>F: fmi3EnterStepMode()<br/>(CS FMUs)
    C-->>I: fmi*OK (ready for container_do_step)
```

## Complete sequence

```mermaid
sequenceDiagram
    autonumber
    participant I as Importer
    participant C as Container
    participant F1 as FMU #1
    participant F2 as other FMU #2 (… #N)

    Note over I, F2: [INSTANTIATED]
    I->>C: fmi2Instantiate() / fmi3InstantiateCoSimulation()
    C->>C: container_new()
    C->>C: config_container()<br/>(read container.txt)
    C->>F1: fmi*Instantiate()<br/>(CoSimulation or ModelExchange)
    C->>F2: fmi*Instantiate()<br/>(CoSimulation or ModelExchange)

    opt FMI-3 container: Configuration Mode of the importer
        I->>C: fmi3EnterConfigurationMode()
        Note over C, F2: FMUs with structural parameters only
        C->>F1: fmi3EnterConfigurationMode()
        C->>F1: fmi3SetXXX<br/>(start values RESET=2, then the values set by the importer)
        I->>C: fmi3SetXXX (structural parameters)
        I->>C: fmi3ExitConfigurationMode()
        C->>F1: fmi3SetXXX<br/>(values set by the importer meanwhile, from the cache)
        C->>F1: fmi3ExitConfigurationMode()
    end

    Note over I, F2: Setup experiment (FMI-2: fmi2SetupExperiment, FMI-3: start of fmi3EnterInitializationMode)
    I->>C: fmi2SetupExperiment(tolerance, startTime, stopTime)
    C->>C: container_setup_experiment()<br/>(store tolerance / start_time / stop_time)
    Note over C, F2: container_prepare_fmu(), FMU after FMU
    opt FMU with structural parameters, not configured yet
        C->>F1: fmi3EnterConfigurationMode()
        C->>F1: fmi3SetXXX<br/>(start values RESET=2, then the values set by the importer)
        C->>F1: fmi3ExitConfigurationMode()
    end
    C->>F1: fmi*SetReal/Int/Bool/...<br/>(early start values RESET=0 or 1, then the values set by the importer)
    C->>F1: fmi2SetupExperiment()<br/>(FMI-2 only — no-op in FMI-3)
    C->>F2: (same sequence)

    Note over I, F2: [INITIALIZATION MODE]
    I->>C: fmi*EnterInitializationMode()
    C->>F1: fmi*EnterInitializationMode()
    C->>F2: fmi*EnterInitializationMode()
    C->>F1: fmi*SetReal/Int/Bool/...<br/>(start values RESET=1)
    C->>F2: fmi*SetReal/Int/Bool/...<br/>(start values RESET=1)
    Note over C, F2: The values set by the importer on these variables prevail:<br/>they are set at the next synchronization of each FMU
    Note over I, C: The importer sets the inputs of the container (cache)

    I->>C: fmi*ExitInitializationMode()
    C->>C: solver_configure()<br/>(buffers of the ME solver)
    Note over C, F2: container_clocks_init_schedule(): clocks without declared interval
    C->>F1: fmi3GetIntervalDecimal() / fmi3GetShiftDecimal()
    C->>F2: fmi3GetIntervalDecimal() / fmi3GetShiftDecimal()

    Note over C, F2: container_exit_fmus_initialization(), FMU after FMU (initialization order of container.txt)
    C->>F1: fmi*SetReal/Int/Bool/...<br/>(values set by the importer, then linked inputs)
    C->>F1: fmi*ExitInitializationMode()
    opt ME FMU
        loop until no more event
            C->>F1: fmi*SetReal/Int/Bool/...<br/>(inputs)
            C->>F1: fmi*UpdateDiscreteStates()
        end
    end
    C->>F1: fmi*GetReal/Int/Bool/...<br/>(outputs)
    C->>F2: (same sequence, linked inputs from the outputs of F1)
    Note over C, F2: FMUs are now in EVENT MODE

    Note over C, F2: container_init_values(): CS FMUs only
    C->>F1: fmi*GetReal/Int/Bool/... + fmi3GetClock<br/>(outputs + clocked outputs)
    C->>F2: fmi*GetReal/Int/Bool/... + fmi3GetClock<br/>(outputs + clocked outputs)
    C->>C: datalog_log()

    Note over C, F2: Outputs and inputs go in two super-dense time instants (CS FMUs)
    C->>F1: fmi3UpdateDiscreteStates()
    C->>F2: fmi3UpdateDiscreteStates()
    C->>F1: fmi3SetClock(vr, true) + clocked inputs
    C->>F2: fmi3SetClock(vr, true) + clocked inputs

    Note over C, F2: container_update_discrete_state(): event iteration
    loop Do While more_event or a clock is active
        opt From the second pass
            C->>F1: fmi3UpdateDiscreteStates()<br/>(CS FMUs: closing the instant)
            C->>F2: fmi3UpdateDiscreteStates()<br/>(CS FMUs: closing the instant)
            C->>F1: fmi3SetClock(vr, true) + clocked inputs<br/>(clocks read by the previous pass)
            C->>F2: fmi3SetClock(vr, true) + clocked inputs<br/>(clocks read by the previous pass)
        end
        Note over C, F2: Gauss-Seidel sweep in configuration order
        C->>F1: fmi*SetReal/Int/Bool/...<br/>(inputs)
        C->>F1: fmi*UpdateDiscreteStates()
        F1-->>C: nextEventTime, more_event
        C->>F1: fmi*GetReal/Int/Bool/... + fmi3GetClock<br/>(outputs + clocked outputs)
        C->>F2: fmi*SetReal/Int/Bool/...<br/>(inputs)
        C->>F2: fmi*UpdateDiscreteStates()
        F2-->>C: nextEventTime, more_event
        C->>F2: fmi*GetReal/Int/Bool/... + fmi3GetClock<br/>(outputs + clocked outputs)
        C->>C: datalog_log()
    end
    Note over C, F2: container_set_next_event_time(): tunable, countdown and ticked changing clocks
    C->>F1: fmi3GetIntervalDecimal()
    C->>F2: fmi3GetIntervalDecimal()
    C->>C: compute next_step

    opt Clocks due at the current time: container_handle_due_clocks()
        C->>F1: fmi3UpdateDiscreteStates()<br/>(CS FMUs: closing the instant)
        C->>F1: fmi3SetClock(vr, true), clocked outputs, then clocked inputs<br/>(container_proceed_event(), as in DoStep)
        C->>C: event iteration (as above)
    end

    Note over C, F2: solver_leave_event_mode(): ME FMUs
    C->>F1: fmi*EnterContinuousTimeMode()
    C->>F1: fmi*GetContinuousStates() + fmi*GetEventIndicators()

    Note over I, F2: [STEP MODE]
    C->>F1: fmi3EnterStepMode()<br/>(CS FMUs)
    C->>F2: fmi3EnterStepMode()<br/>(CS FMUs)
    C-->>I: fmi*OK (ready for container_do_step)
```

## Notes

- `fmi*Instantiate` of the **embedded** FMUs happens inside `config_container()`, which is
  itself called from `fmi2Instantiate` / `fmi3InstantiateCoSimulation`. By the time the importer
  receives the container instance, all embedded FMUs are already instantiated: in Co-Simulation, or in
  Model-Exchange for the FMUs integrated by the solver of the container.
- `fmuSetupExperiment()` only emits an FMI call for **FMI-2** FMUs
  (`fmi2SetupExperiment`); for **FMI-3** FMUs it is a no-op since the equivalent parameters are
  forwarded through `fmi3EnterInitializationMode()`.
- Start values declared in `container.txt` are applied in **three phases** (`<RESET>` of
  [container.txt](container-txt-format.md#72-start-values)): the structural parameters (`<RESET>=2`) in
  *Configuration Mode*, the *early* values (`<RESET>` 0 and 1) **before** `fmi2SetupExperiment` (an FMU may use its
  parameters there, e.g. to start the XCP service of FMI-LS-XCP), and the values flagged `<RESET>=1` again once the
  FMUs are in *Initialization Mode*. After each phase, the values set by the importer on the same variables (the
  cache of the container) are set again: they prevail over the start values.
- The setters of the container only write its cache: an embedded FMU gets the values set by the importer when it is
  synchronized (see [DoStep FMI Sequence](dostep-fmi-sequence.md#values-set-by-the-importer)); in the diagram, they
  are set before its `fmi2SetupExperiment`, then when it is read or leaves its *Initialization Mode*.
- The FMUs with structural parameters set by the container (`<has_configuration_mode>`) go through their
  *Configuration Mode* once after their instantiation and after each reset: with the *Configuration Mode* of the
  container when its importer uses it (FMI-3), otherwise right before their early start values. A value set on a
  structural parameter outside of *Configuration Mode* is kept until then.
- The links between the embedded FMUs are **propagated during the initialization**, as Simulink does
  (`container_exit_fmus_initialization()`, run by `fmi*ExitInitializationMode()` of the container): in the
  *initialization order* written by the builder in `container.txt` (a topological sort of the FMUs by
  their links, see [container.txt Format](container-txt-format.md#4b-initialization-order)), each FMU gets
  its linked inputs, leaves its *Initialization Mode*, then its outputs are read for the FMUs after it.
  An ME FMU is read after its own event iteration (`fmi*UpdateDiscreteStates()` until no more event), never
  before its first update of the discrete states.
- **No output is read in Initialization Mode**: some FMUs (e.g. generated by Simulink) compute their
  outputs only when they leave it. Consequences: an output of the container read by its importer before
  `fmi*ExitInitializationMode()` is not propagated yet; in a loop of links, the first FMU of the loop in
  the configuration is initialized with the value the link has before the propagation (the builder logs a
  warning). Clocks and clocked variables are not propagated. A nested container propagates its own links
  when its parent makes it leave its Initialization Mode.
- After `fmi*ExitInitializationMode()`, the FMUs are in **EVENT MODE**. The container therefore
  runs one full `container_update_discrete_state()` loop (the same loop used during
  `container_do_step()`) to settle clocks and discrete states before computing the first
  `next_step`.
- `fmi3GetIntervalDecimal()` is invoked only for FMUs that own scheduled clocks: at the beginning of
  `fmi*ExitInitializationMode()` for the clocks whose interval is not declared in the `modelDescription.xml`
  (`container_clocks_init_schedule()`), then after each event iteration for the tunable, countdown and changing
  clocks (`container_set_next_event_time()`; a changing clock only if it ticked).
- The ME FMUs are not read by `container_init_values()`: their outputs are read after their event iteration
  only. A tick due at the current time (a clock with no shift) is handled before the container leaves the Event
  Mode (`container_handle_due_clocks()`). Then `solver_leave_event_mode()` brings the ME FMUs back to Continuous
  Time Mode and refreshes the states and event indicators of the solver.
- Once `fmi*EnterStepMode()` returns, the container is in `STEP_MODE` and ready for the first
  call to `container_do_step()` (see [DoStep FMI Sequence](dostep-fmi-sequence.md)).

