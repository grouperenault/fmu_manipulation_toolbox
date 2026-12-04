#ifndef TRACE_H
#   define TRACE_H

/*
 * Instrumented build of the container: when FMI_TRACE is defined, every FMI call made to the embedded FMUs is
 * written in the file TRACE_FILENAME (working directory of the process). Uncomment the line below and rebuild.
 * The binaries shipped with fmu_manipulation_toolbox must be built without it.
 */
#define FMI_TRACE

#   define TRACE_FILENAME "container_trace.log"

#	ifdef __cplusplus
extern "C" {
#	endif

#   ifdef FMI_TRACE
#       include "fmu.h"
/* Replaces the FMI functions of the FMU with tracing wrappers (once its API is mapped). */
extern void trace_hook(fmu_t *fmu);
/* Restores the FMI functions of the FMU (before its unload). */
extern void trace_unhook(fmu_t *fmu);
#       define TRACE_HOOK(fmu)     trace_hook(fmu)
#       define TRACE_UNHOOK(fmu)   trace_unhook(fmu)
#   else
#       define TRACE_HOOK(fmu)     ((void)0)
#       define TRACE_UNHOOK(fmu)   ((void)0)
#   endif

#	ifdef __cplusplus
}
#	endif
#endif
