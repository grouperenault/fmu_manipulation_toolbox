# FMI API Call Sequence during `container_do_step()`

> **Audience**: Developers working on the FMU Container C runtime.

This page documents the sequence of [FMI API](https://www.fmi-standard.org) calls that the
container performs on each embedded FMU during a single call to `container_do_step()`.

!!! info "Prerequisite"
    This page covers the **simulation loop**. For the sequence that brings the container up to
    `STEP_MODE` (instantiation and initialization), see the
    [Initialization FMI Sequence](init-fmi-sequence.md).

The container alternates between **STEP MODE** (continuous-time advancement via `fmi*DoStep` and the solver of
the Model-Exchange FMUs) and **EVENT MODE** (discrete state updates and clock handling). Two diagrams follow: an
[overview](#overview) of a call of the importer, and the [complete sequence](#complete-sequence) of one step of the
container. They show the **sequential** execution mode, where the Co-Simulation FMUs are stepped one after the other
(Gauss-Seidel). The parallel modes (mono-thread and multi-thread) differ by the Co-Simulation part only: all the
inputs are set, then all the FMUs make their `fmi*DoStep`, then all the outputs are read (Jacobi).

!!! note "Event Mode of the embedded FMUs"
    The calls of the Event Mode (`fmi*EnterEventMode`, `fmi3UpdateDiscreteStates`, `fmi3SetClock`,
    `fmi3EnterStepMode`...) reach the Co-Simulation FMUs that use it (FMI-3, `eventModeUsed`) and the
    Model-Exchange FMUs (FMI-2: `fmi2NewDiscreteStates`). They are no-ops for the other Co-Simulation FMUs.

## Overview

```mermaid
sequenceDiagram
    autonumber
    participant I as Importer
    participant C as Container
    participant F as Embedded FMUs

    I->>C: fmi*DoStep(t, h)
    loop Steps of the container until t + h (a step may be shortened by an event)
        opt Reset requested by the trigger of an FMU
            C->>F: fmi*Reset(), then the initialization of this FMU again
        end
        Note over C, F: [STEP MODE]
        C->>F: CS FMUs, one after the other:<br/>inputs, fmi*DoStep(), outputs
        C->>F: ME FMUs, together: continuous inputs,<br/>solver_do_step() (integration, time and state events), outputs
        C->>C: time += next_step
        opt An FMU reported an event, or clocks are declared
            Note over C, F: [EVENT MODE]
            C->>F: fmi*EnterEventMode()
            C->>F: clocks due: fmi3SetClock(),<br/>clocked outputs, then clocked inputs
            C->>F: event iteration<br/>(fmi*UpdateDiscreteStates() until no more event)
            C->>F: fmi3GetIntervalDecimal()<br/>(next scheduled event)
            C->>F: fmi*EnterContinuousTimeMode() (ME FMUs)<br/>fmi3EnterStepMode() (CS FMUs)
        end
    end
    C-->>I: fmi*OK (container at t + h)
```

## Complete sequence

One step of the container, of `next_step` (iteration of the loop of the overview):

```mermaid
sequenceDiagram
    autonumber
    participant C as Container
    participant F1 as FMU #1
    participant F2 as other FMU #2 (… #N)

    Note over C, F2: container_reset_fmus(): FMUs whose reset trigger is true
    opt Reset of FMU #1 requested
        C->>C: datalog_log()
        C->>F1: fmi*Reset()
        C->>F1: start values, values set by the importer, fmi2SetupExperiment()<br/>(container_prepare_fmu(), as at the initialization)
        C->>F1: fmi*EnterInitializationMode() + start values RESET=1
        C->>F1: fmi*SetReal/Int/Bool/...<br/>(values set by the importer, linked and clocked inputs)
        C->>F1: fmi*ExitInitializationMode()
        loop until no more event
            C->>F1: fmi3SetClock + inputs + clocked inputs
            C->>F1: fmi*UpdateDiscreteStates()
            C->>F1: fmi*GetReal/Int/Bool/... + fmi3GetClock<br/>(outputs + clocked outputs)
        end
        C->>F1: fmi*EnterContinuousTimeMode() (ME)<br/>or fmi3EnterStepMode() (CS)
    end

    Note over C, F2: [STEP MODE] container_do_one_step_sequential(): CS FMUs, one after the other
    C->>F1: fmi*SetReal/Int/Bool/...<br/>(values set by the importer, then linked inputs)
    C->>F1: fmi*DoStep(time, next_step)
    F1-->>C: status + need_event_update
    C->>F1: fmi*GetReal/Int/Bool/...<br/>(outputs)
    C->>F2: fmi*SetReal/Int/Bool/...<br/>(values set by the importer, then linked inputs, from the outputs of F1)
    C->>F2: fmi*DoStep(time, next_step)
    F2-->>C: status + need_event_update
    C->>F2: fmi*GetReal/Int/Bool/...<br/>(outputs)

    Note over C, F2: container_step_me(): ME FMUs, together
    C->>F1: fmi*SetReal<br/>(continuous inputs)
    C->>C: solver_do_step(time, next_step)
    loop Sub-steps of the solver (bounded by time_step and the time events)
        C->>F1: fmi*SetTime + fmi*SetContinuousStates<br/>+ fmi*GetContinuousStateDerivatives (integrator)
        C->>F1: fmi*GetEventIndicators()<br/>(state event located by bisection)
        C->>F1: fmi*CompletedIntegratorStep()
        opt Time or state event
            C->>F1: fmi*EnterEventMode()
            C->>F1: event iteration of the ME FMUs<br/>(inputs, fmi*UpdateDiscreteStates(), outputs)
            C->>F1: fmi*EnterContinuousTimeMode()
            Note over C, F1: need_event_update: the container replays the event
        end
    end
    C->>F1: fmi*GetReal/Int/Bool/...<br/>(outputs)
    C->>C: reset triggers cleared, time += next_step

    alt No event reported and no clock declared
        C->>C: next_step = nominal step, datalog_log()
    else
        Note over C, F2: [EVENT MODE] container_handle_events()
        C->>F1: fmi*EnterEventMode()
        C->>F2: fmi*EnterEventMode()

        Note over C, F2: container_proceed_event(), first instant: the outputs
        C->>F1: fmi3SetClock(vr, true)<br/>(due time-based clocks without clocked input)
        C->>F1: fmi3GetClock + clocked outputs
        C->>F2: fmi3GetClock + clocked outputs
        C->>F1: fmi3UpdateDiscreteStates()<br/>(CS FMUs: closing the instant)
        C->>F2: fmi3UpdateDiscreteStates()<br/>(CS FMUs: closing the instant)
        Note over C, F2: Second instant: the inputs, with their clocks
        C->>F1: fmi3SetClock(vr, true) + clocked inputs<br/>(due clocks with clocked inputs, clocks read above)
        C->>F2: fmi3SetClock(vr, true) + clocked inputs<br/>(due clocks with clocked inputs, clocks read above)
        C->>C: datalog_log()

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
            C->>F1: container_proceed_event() (as above)
            C->>C: event iteration (as above)
        end

        Note over C, F2: solver_leave_event_mode(): ME FMUs
        C->>F1: fmi*EnterContinuousTimeMode()
        C->>F1: fmi*GetContinuousStates() + fmi*GetEventIndicators()
        C->>F1: fmi3EnterStepMode()<br/>(CS FMUs)
        C->>F2: fmi3EnterStepMode()<br/>(CS FMUs)
    end
```

## Internal steps and communication step

`container_do_step(t, h)` makes every internal step `[T, T + H]` (`H` = `time_step` × `TS_MULTIPLIER`, the
multiplier read before each step) that ends before `t + h`, each one as in the diagram above. When an internal step
does not fit (communication step not a multiple of the internal step), it stays **pending**
(`container->step_pending`):

- when it becomes pending, every embedded FMU is synchronized with the values set until then (the inputs of `T`);
- while it is pending, nothing is synchronized: the values set by the importer stay in the cache (they are for the
  steps after it), the ports linked to local variables join the sets of the deferred ports of the cache (one per type,
  with a mask of the non-empty ones); the outputs of the embedded FMU's, read by the getters, are those of `T`;
- the call of the importer that reaches `T + H` makes the step, then writes the local variables of the deferred ports
  (`cache_end_pending_step()`: `TS_MULTIPLIER`, reset triggers); the embedded FMU's get their values at their
  next synchronization, for the following steps.

The container is at `t + h` after every call (`reals64[0]`, its time output).

## Values set by the importer

The setters of the container (`fmi2Set*`, `fmi3Set*`, except `fmi3SetClock`) do not call the embedded FMU's: one call
of `cache_set_<type>()` per port writes the **cache** (module `cache.c`), the state to come: the values of the port,
and its links added to the **sets** of their FMU, one per category (variables, structural parameters) and per type (a
link is in a set once, `container_vr_t.cache.in_set`). It tells
the setter whether to write the local variables of the port at once: the port has some
(`container_port_t.cache.has_local`, known when the container is loaded) and no step is pending. An FMU gets the
values of its sets when it is **synchronized** (`cache_sync_fmu()`, one `fmi*Set` per link, from the cache, type by
type: the order of the calls of the importer is not kept):

- before each of its steps, at the exit of the Initialization Mode and at the event iterations (`fmu_set_inputs`);
  in Continuous Time Mode, its real values only (`fmu_set_continuous_inputs`), as its links;
- before it is read by a getter of the container (read after write). A getter on a port set by the importer returns
  the value of the cache (`cache_read_<type>()`), without calling the FMU;
- in its Configuration Mode (its structural parameters only: `container_vr_t.cache.start_reset` is 2), before its
  `fmi2SetupExperiment` and after its reset, where its cached values join its sets again (they prevail over the
  start values; this goes through all the ports, once per phase), but its structural parameters once it is configured
  (they got their values at its configuration).

The sets are allocated when the container is loaded, for all the entries they may hold: a synchronization goes
through the non-empty sets of the FMU only (a mask per category, `cache_fmu_t.types`), and costs nothing when they are
all empty. The category and the type of an entry are those of its set: in Configuration Mode, the structural
parameters only; out of it, the variables (a structural parameter set after the configuration of its FMU leaves its
set, with a warning: it is set at its next configuration); in Continuous Time Mode, the real sets only. Each entry is
set without being examined.

A value refused by an FMU is reported by the call that synchronizes it (`fmi*DoStep`, `fmi*ExitInitializationMode`,
`fmi*Get*`...), not by `fmi*Set*`. In the multi-thread mode, the synchronization runs in the main thread
(`fmu_set_inputs`): the worker threads only run `fmi*DoStep`.

## Notes

- `fmu_set_inputs` / `fmu_get_outputs` in the C runtime expand into a series of typed FMI calls
  (`fmi2SetReal`, `fmi3SetFloat64`, `fmi3SetBoolean`, …) according to the ports declared in
  `fmu_io`.
- In the **multi-thread** mode, the first `MT_WARMUP` (20) internal steps run as the mono-thread parallel mode
  (`container_do_one_step_warmup()`), timing `fmi*DoStep` of each CS FMU. Then `container_dispatch()` gives the
  heavy FMUs (mean step at least `<MT_THRESHOLD_US>` of `container.txt`) to a pool of worker threads; at each step
  (`container_do_one_step_hybrid()`), the main thread sets the inputs of every CS FMU, releases the workers
  (`barrier_start`), steps the light FMUs, waits for the workers (`barrier_end`) and gets the outputs of every CS
  FMU. Without heavy FMU, the mono-thread parallel mode goes on.
- The modes (`container_do_one_step_sequential()`, `_parallel()`, `_hybrid()` of `container.c`)
  differ by their Co-Simulation part only. The Model-Exchange part, `container_step_me()`, is common: once the
  CS FMUs are stepped (so that their discrete outputs are fresh), the continuous inputs of the ME FMUs are set,
  `solver_do_step()` integrates them together, and their outputs are read.
- The EVENT MODE phase is entered only when at least one FMU has reported
  `need_event_update` (a CS FMU in its `fmi*DoStep`, or the solver after an event of an ME FMU), or when clocks are
  declared in `clocks_list`.
- The reset of an embedded FMU (`container_reset_fmus()`, at the start of each step, see
  [container.txt](container-txt-format.md#75-reset-trigger-version-7)) initializes it again at the current time, alone: an FMU with scheduled
  clocks cannot be reset. The triggers are cleared at the end of the step. A reset FMU may announce a time event
  that shortens the step.
- Inside the `more_event` loop, FMUs are updated with a **Gauss-Seidel sweep** in configuration
  order: each FMU is driven `Set inputs → fmi*UpdateDiscreteStates → Get outputs` before moving to
  the next one, so a value produced by FMU *i* reaches FMU *i+1* within the same pass and the
  outputs read back reflect the freshly updated discrete state.
- `fmi3GetIntervalDecimal()` is invoked only for FMUs that own scheduled clocks: the tunable and countdown clocks,
  and the changing clocks that ticked.
- The clocks of an input reach the FMU in the second instant of `container_proceed_event()`, with the input they
  clock, after the clocked outputs are read and the instant is closed (`fmi3UpdateDiscreteStates()`).
