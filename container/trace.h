#ifndef TRACE_H
#   define TRACE_H

/*
 * Trace of the FMI calls made to the embedded FMUs, enabled by the debug mode of the container (loggingOn of
 * fmi*Instantiate). Each call gives two messages of the category "logFmiCalls" to the logger of the importer.
 */

#	ifdef __cplusplus
extern "C" {
#	endif

#include "fmu.h"

/* Length of a trace message, '\0' included: a longer line is cut and ends with "..." */
#   define TRACE_LINE_MAX_LEN   4096

/* Replaces the FMI functions of the FMU with tracing wrappers (once its API is mapped). Does nothing if they are. */
extern void trace_hook(fmu_t *fmu);
/* Restores the FMI functions of the FMU (before its unload). Does nothing if they are not hooked. */
extern void trace_unhook(fmu_t *fmu);

#	ifdef __cplusplus
}
#	endif
#endif
