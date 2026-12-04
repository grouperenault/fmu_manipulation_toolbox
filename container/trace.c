/*
 * Trace of the FMI calls made to the embedded FMUs, enabled by the debug mode of the container.
 *
 * The FMI functions of each embedded FMU (fmu->fmi_functions) are replaced by wrappers once they are mapped. Each
 * wrapper sends a '>' line with the inputs, calls the real function, then sends a '<' line with the status and the
 * outputs, to the logger of the container (category "logFmiCalls"). The FMU is found from its instance (fmu->component),
 * or from the environment given to fmi*Instantiate.
 */
#include <inttypes.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef _WIN32
#   include <pthread.h>
#endif

#include "container.h"
#include "logger.h"
#include "trace.h"


/*----------------------------------------------------------------------------
                                R E G I S T R Y
----------------------------------------------------------------------------*/

typedef struct {
    fmu_t           *fmu;
    fmu_interface_t real;      /* the functions of the FMU */
} trace_entry_t;

static trace_entry_t    **trace_entries = NULL;
static size_t           trace_nb_entries = 0;

/* Protects the registry. */
#ifdef _WIN32
static SRWLOCK trace_lock = SRWLOCK_INIT;
#   define TRACE_LOCK()     AcquireSRWLockExclusive(&trace_lock)
#   define TRACE_UNLOCK()   ReleaseSRWLockExclusive(&trace_lock)
#else
static pthread_mutex_t trace_lock = PTHREAD_MUTEX_INITIALIZER;
#   define TRACE_LOCK()     pthread_mutex_lock(&trace_lock)
#   define TRACE_UNLOCK()   pthread_mutex_unlock(&trace_lock)
#endif

typedef fmi2Component trace_instance2_t;
typedef fmi3Instance  trace_instance3_t;


/* The registry is locked by the caller. */
static size_t trace_index(const fmu_t *fmu) {
    size_t i;

    for (i = 0; i < trace_nb_entries; i += 1) {
        if (trace_entries[i]->fmu == fmu)
            break;
    }
    return i;
}


/* The FMU whose instance is fmu->component: fmu.c calls the FMI functions of an embedded FMU with it only (rule of
   fmu_t.fmi_functions). Another instance cannot reach the function of its FMU. */
static trace_entry_t *trace_find(const void *instance) {
    trace_entry_t *entry = NULL;

    if (!instance)
        return NULL;
    TRACE_LOCK();
    for (size_t i = 0; i < trace_nb_entries; i += 1) {
        if (trace_entries[i]->fmu->component == instance) {
            entry = trace_entries[i];
            break;
        }
    }
    TRACE_UNLOCK();
    return entry;
}


static trace_entry_t *trace_find_fmu(const void *fmu) {
    trace_entry_t *entry = NULL;

    TRACE_LOCK();
    const size_t i = trace_index(fmu);
    if (i < trace_nb_entries)
        entry = trace_entries[i];
    TRACE_UNLOCK();
    return entry;
}


/*----------------------------------------------------------------------------
                                W R I T E R
----------------------------------------------------------------------------*/

/* One line of the trace, sent as one message: local to the wrapper, so that the threads do not share it. */
typedef struct {
    const trace_entry_t *entry;
    size_t              len;
    int                 full;       /* cut: the next appends are ignored */
    char                data[TRACE_LINE_MAX_LEN];
} trace_line_t;


static void trace_printf(trace_line_t *line, const char *format, ...) __attribute__((__format__(__printf__, 2, 3)));
static void trace_printf(trace_line_t *line, const char *format, ...) {
    if (line->full)
        return;

    const size_t room = sizeof(line->data) - line->len;
    va_list ap;
    va_start(ap, format);
    const int n = vsnprintf(line->data + line->len, room, format, ap);
    va_end(ap);
    if (n < 0)
        return;
    if ((size_t)n < room) {
        line->len += (size_t)n;
    } else {
        /* the line is cut: it ends with "..." */
        line->len = sizeof(line->data) - 1;
        memcpy(line->data + line->len - 3, "...", 4);
        line->full = 1;
    }
}

#define TRACE_PRINTF(...)   trace_printf(&line, __VA_ARGS__)


/* Starts a line: "t=<time of the container> '<fmu>' <direction> <function>" */
static void trace_line(trace_line_t *line, const trace_entry_t *entry, char direction, const char *function) {
    line->entry = entry;
    line->len = 0;
    line->full = 0;
    line->data[0] = '\0';
    trace_printf(line, "t=%.17g '%s' %c %s", entry->fmu->container->time, entry->fmu->name, direction, function);
}


/* Sends the line. */
static void trace_line_end(const trace_line_t *line) {
    logger_trace(&line->entry->fmu->container->logger, line->data);
}


/* Line before the call: the inputs are written between the parenthesis. */
static void trace_call(trace_line_t *line, const trace_entry_t *entry, const char *function) {
    trace_line(line, entry, '>', function);
    trace_printf(line, "(");
}


static void trace_call_end(trace_line_t *line) {
    trace_printf(line, ")");
    trace_line_end(line);
}


/* Line after the call: the status (if any), then the outputs. */
static void trace_return(trace_line_t *line, const trace_entry_t *entry, const char *function, const char *status) {
    trace_line(line, entry, '<', function);
    if (status)
        trace_printf(line, ": status=%s", status);
}


/* Call with an instance which is not registered: should not happen (the wrappers are removed by trace_unhook, and
   fmu.c follows the rule of fmu_t.fmi_functions). The wrapper cannot call the function of the FMU and returns a
   failure. There is no container, so no logger, to report it. */
static void trace_unknown(const char *function, const void *instance) {
    fprintf(stderr, "FMI trace: %s called with an unknown instance %p.\n", function, instance);
}


#define TRACE_ENTRY(instance, failure, function)                                                    \
    trace_line_t line;                                                                              \
    trace_entry_t *entry = trace_find(instance);                                                    \
    if (!entry) {                                                                                   \
        trace_unknown(function, instance);                                                          \
        return failure;                                                                             \
    }


static const char *trace_status2(fmi2Status status) {
    switch (status) {
        case fmi2OK:        return "fmi2OK";
        case fmi2Warning:   return "fmi2Warning";
        case fmi2Discard:   return "fmi2Discard";
        case fmi2Error:     return "fmi2Error";
        case fmi2Fatal:     return "fmi2Fatal";
        case fmi2Pending:   return "fmi2Pending";
    }
    return "?";
}


static const char *trace_status3(fmi3Status status) {
    switch (status) {
        case fmi3OK:        return "fmi3OK";
        case fmi3Warning:   return "fmi3Warning";
        case fmi3Discard:   return "fmi3Discard";
        case fmi3Error:     return "fmi3Error";
        case fmi3Fatal:     return "fmi3Fatal";
    }
    return "?";
}


/* NULL for an unknown value */
static const char *trace_status_kind2(fmi2StatusKind s) {
    switch (s) {
        case fmi2DoStepStatus:          return "fmi2DoStepStatus";
        case fmi2PendingStatus:         return "fmi2PendingStatus";
        case fmi2LastSuccessfulTime:    return "fmi2LastSuccessfulTime";
        case fmi2Terminated:            return "fmi2Terminated";
    }
    return NULL;
}


/* "s=<name of the status kind>", or "s=?(<value>)" */
static void trace_status_kind_argument2(trace_line_t *line, fmi2StatusKind s) {
    const char *name = trace_status_kind2(s);
    if (name)
        trace_printf(line, "s=%s", name);
    else
        trace_printf(line, "s=?(%d)", (int)s);
}


static const char *trace_string(const char *value) {
    return value ? value : "(null)";
}


/* ", <label>=[v0, v1, ...]" */
#define TRACE_ARRAY_FUNCTION(suffix, type, format, cast)                                            \
static void trace_array_ ## suffix(trace_line_t *line, const char *label, const type *values, size_t n) { \
    trace_printf(line, ", %s=[", label);                                                            \
    for (size_t i = 0; values && (i < n) && !line->full; i += 1)                                    \
        trace_printf(line, (i > 0) ? ", " format : format, (cast)values[i]);                        \
    trace_printf(line, "]");                                                                        \
}

TRACE_ARRAY_FUNCTION(vr2,    fmi2ValueReference,    "%u",           unsigned int)
TRACE_ARRAY_FUNCTION(vr3,    fmi3ValueReference,    "%u",           unsigned int)
TRACE_ARRAY_FUNCTION(real2,  fmi2Real,              "%.17g",        double)
TRACE_ARRAY_FUNCTION(int2,   fmi2Integer,           "%d",           int)
TRACE_ARRAY_FUNCTION(bool2,  fmi2Boolean,           "%d",           int)
TRACE_ARRAY_FUNCTION(f64,    fmi3Float64,           "%.17g",        double)
TRACE_ARRAY_FUNCTION(f32,    fmi3Float32,           "%.9g",         double)
TRACE_ARRAY_FUNCTION(i8,     fmi3Int8,              "%d",           int)
TRACE_ARRAY_FUNCTION(u8,     fmi3UInt8,             "%u",           unsigned int)
TRACE_ARRAY_FUNCTION(i16,    fmi3Int16,             "%d",           int)
TRACE_ARRAY_FUNCTION(u16,    fmi3UInt16,            "%u",           unsigned int)
TRACE_ARRAY_FUNCTION(i32,    fmi3Int32,             "%" PRId32,     int32_t)
TRACE_ARRAY_FUNCTION(u32,    fmi3UInt32,            "%" PRIu32,     uint32_t)
TRACE_ARRAY_FUNCTION(i64,    fmi3Int64,             "%" PRId64,     int64_t)
TRACE_ARRAY_FUNCTION(u64,    fmi3UInt64,            "%" PRIu64,     uint64_t)
TRACE_ARRAY_FUNCTION(bool3,  fmi3Boolean,           "%d",           int)
TRACE_ARRAY_FUNCTION(clock3, fmi3Clock,             "%d",           int)
TRACE_ARRAY_FUNCTION(qual3,  fmi3IntervalQualifier, "%d",           int)

#undef TRACE_ARRAY_FUNCTION


static void trace_array_string(trace_line_t *line, const char *label, const char *const *values, size_t n) {
    trace_printf(line, ", %s=[", label);
    for (size_t i = 0; values && (i < n) && !line->full; i += 1) {
        if (values[i])
            trace_printf(line, (i > 0) ? ", \"%s\"" : "\"%s\"", values[i]);
        else
            trace_printf(line, (i > 0) ? ", (null)" : "(null)");
    }
    trace_printf(line, "]");
}


/* ", value=[<size>:<hex>, ...]" */
static void trace_array_binary(trace_line_t *line, const size_t sizes[], const fmi3Binary values[], size_t n) {
    trace_printf(line, ", value=[");
    for (size_t i = 0; values && sizes && (i < n) && !line->full; i += 1) {
        trace_printf(line, (i > 0) ? ", %zu:" : "%zu:", sizes[i]);
        for (size_t j = 0; values[i] && (j < sizes[i]) && !line->full; j += 1)
            trace_printf(line, "%02x", (unsigned int)values[i][j]);
    }
    trace_printf(line, "]");
}


/*----------------------------------------------------------------------------
                    W R A P P E R S :   C O M M O N
----------------------------------------------------------------------------*/

/* V: FMI version (2 or 3) */

#define TRACE_NO_ARGUMENT(V, name)                                                                  \
static fmi ## V ## Status trace_ ## name(trace_instance ## V ## _t instance) {                      \
    TRACE_ENTRY(instance, fmi ## V ## Fatal, #name)                                                 \
    trace_call(&line, entry, #name);                                                                       \
    trace_call_end(&line);                                                                               \
    const fmi ## V ## Status status = entry->real.version_ ## V . name(instance);                   \
    trace_return(&line, entry, #name, trace_status ## V(status));                                          \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}


#define TRACE_FREE_INSTANCE(V, name)                                                                \
static void trace_ ## name(trace_instance ## V ## _t instance) {                                    \
    TRACE_ENTRY(instance, , #name)                                                                  \
    trace_call(&line, entry, #name);                                                                       \
    trace_call_end(&line);                                                                               \
    entry->real.version_ ## V . name(instance);                                                     \
    trace_return(&line, entry, #name, NULL);                                                               \
    trace_line_end(&line);                                                                               \
}


#define TRACE_SET_DEBUG_LOGGING(V, name)                                                            \
static fmi ## V ## Status trace_ ## name(trace_instance ## V ## _t instance, fmi ## V ## Boolean loggingOn, \
                                         size_t nCategories, const char *const categories[]) {        \
    TRACE_ENTRY(instance, fmi ## V ## Fatal, #name)                                                 \
    trace_call(&line, entry, #name);                                                                \
    TRACE_PRINTF("loggingOn=%d, nCategories=%zu", (int)loggingOn, nCategories);                     \
    trace_array_string(&line, "categories", categories, nCategories);                               \
    trace_call_end(&line);                                                                          \
    const fmi ## V ## Status status = entry->real.version_ ## V . name(instance, loggingOn, nCategories, categories); \
    trace_return(&line, entry, #name, trace_status ## V(status));                                   \
    trace_line_end(&line);                                                                          \
    return status;                                                                                  \
}


#define TRACE_SET_TIME(V, name)                                                                     \
static fmi ## V ## Status trace_ ## name(trace_instance ## V ## _t instance, double time) {         \
    TRACE_ENTRY(instance, fmi ## V ## Fatal, #name)                                                 \
    trace_call(&line, entry, #name);                                                                       \
    TRACE_PRINTF("time=%.17g", time);                                                               \
    trace_call_end(&line);                                                                               \
    const fmi ## V ## Status status = entry->real.version_ ## V . name(instance, time);             \
    trace_return(&line, entry, #name, trace_status ## V(status));                                          \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}


/* (instance, const double x[], size_t n) */
#define TRACE_SET_REALS(V, name, label)                                                             \
static fmi ## V ## Status trace_ ## name(trace_instance ## V ## _t instance, const double x[], size_t n) { \
    TRACE_ENTRY(instance, fmi ## V ## Fatal, #name)                                                 \
    trace_call(&line, entry, #name);                                                                       \
    TRACE_PRINTF("n=%zu", n);                                                                       \
    trace_array_f64(&line, label, x, n);                                                                   \
    trace_call_end(&line);                                                                               \
    const fmi ## V ## Status status = entry->real.version_ ## V . name(instance, x, n);             \
    trace_return(&line, entry, #name, trace_status ## V(status));                                          \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}


/* (instance, double x[], size_t n) */
#define TRACE_GET_REALS(V, name, label)                                                             \
static fmi ## V ## Status trace_ ## name(trace_instance ## V ## _t instance, double x[], size_t n) {   \
    TRACE_ENTRY(instance, fmi ## V ## Fatal, #name)                                                 \
    trace_call(&line, entry, #name);                                                                       \
    TRACE_PRINTF("n=%zu", n);                                                                       \
    trace_call_end(&line);                                                                               \
    const fmi ## V ## Status status = entry->real.version_ ## V . name(instance, x, n);             \
    trace_return(&line, entry, #name, trace_status ## V(status));                                          \
    if (status <= fmi ## V ## Warning)                                                              \
        trace_array_f64(&line, label, x, n);                                                               \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}


/*----------------------------------------------------------------------------
                        W R A P P E R S :   F M I - 2
----------------------------------------------------------------------------*/

static fmi2Component trace_fmi2Instantiate(fmi2String instanceName, fmi2Type fmuType, fmi2String fmuGUID,
                                           fmi2String fmuResourceLocation, const fmi2CallbackFunctions *functions,
                                           fmi2Boolean visible, fmi2Boolean loggingOn) {
    /* no instance yet: the FMU is the environment of the callbacks (see fmu_setup_fmi2_callbacks()) */
    trace_line_t line;
    trace_entry_t *entry = trace_find_fmu(functions ? functions->componentEnvironment : NULL);
    if (!entry) {
        trace_unknown("fmi2Instantiate", NULL);
        return NULL;
    }
    trace_call(&line, entry, "fmi2Instantiate");
    TRACE_PRINTF("instanceName=\"%s\", fmuType=%s, fmuGUID=\"%s\", fmuResourceLocation=\"%s\", visible=%d, "
                 "loggingOn=%d", trace_string(instanceName),
                 (fmuType == fmi2ModelExchange) ? "fmi2ModelExchange" : "fmi2CoSimulation",
                 trace_string(fmuGUID), trace_string(fmuResourceLocation), visible, loggingOn);
    trace_call_end(&line);
    fmi2Component component = entry->real.version_2.fmi2Instantiate(instanceName, fmuType, fmuGUID,
                                                                    fmuResourceLocation, functions, visible,
                                                                    loggingOn);
    trace_return(&line, entry, "fmi2Instantiate", NULL);
    TRACE_PRINTF(": instance=%p", component);
    trace_line_end(&line);
    return component;
}

TRACE_FREE_INSTANCE(2, fmi2FreeInstance)
TRACE_SET_DEBUG_LOGGING(2, fmi2SetDebugLogging)


static fmi2Status trace_fmi2SetupExperiment(fmi2Component c, fmi2Boolean toleranceDefined, fmi2Real tolerance,
                                            fmi2Real startTime, fmi2Boolean stopTimeDefined, fmi2Real stopTime) {
    TRACE_ENTRY(c, fmi2Fatal, "fmi2SetupExperiment")
    trace_call(&line, entry, "fmi2SetupExperiment");
    TRACE_PRINTF("toleranceDefined=%d, tolerance=%.17g, startTime=%.17g, stopTimeDefined=%d, stopTime=%.17g",
                 toleranceDefined, tolerance, startTime, stopTimeDefined, stopTime);
    trace_call_end(&line);
    const fmi2Status status = entry->real.version_2.fmi2SetupExperiment(c, toleranceDefined, tolerance, startTime,
                                                                        stopTimeDefined, stopTime);
    trace_return(&line, entry, "fmi2SetupExperiment", trace_status2(status));
    trace_line_end(&line);
    return status;
}

TRACE_NO_ARGUMENT(2, fmi2EnterInitializationMode)
TRACE_NO_ARGUMENT(2, fmi2ExitInitializationMode)
TRACE_NO_ARGUMENT(2, fmi2Terminate)
TRACE_NO_ARGUMENT(2, fmi2Reset)
TRACE_NO_ARGUMENT(2, fmi2EnterEventMode)
TRACE_NO_ARGUMENT(2, fmi2EnterContinuousTimeMode)


#define TRACE2_GETTER(name, type, suffix, cast)                                                     \
static fmi2Status trace_ ## name(fmi2Component c, const fmi2ValueReference vr[], size_t nvr, type value[]) { \
    TRACE_ENTRY(c, fmi2Fatal, #name)                                                                \
    trace_call(&line, entry, #name);                                                                       \
    TRACE_PRINTF("nvr=%zu", nvr);                                                                   \
    trace_array_vr2(&line, "vr", vr, nvr);                                                                 \
    trace_call_end(&line);                                                                               \
    const fmi2Status status = entry->real.version_2. name(c, vr, nvr, value);                       \
    trace_return(&line, entry, #name, trace_status2(status));                                              \
    if (status <= fmi2Warning)                                                                      \
        trace_array_ ## suffix(&line, "value", (cast)value, nvr);                                          \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}

#define TRACE2_SETTER(name, type, suffix, cast)                                                     \
static fmi2Status trace_ ## name(fmi2Component c, const fmi2ValueReference vr[], size_t nvr, const type value[]) { \
    TRACE_ENTRY(c, fmi2Fatal, #name)                                                                \
    trace_call(&line, entry, #name);                                                                       \
    TRACE_PRINTF("nvr=%zu", nvr);                                                                   \
    trace_array_vr2(&line, "vr", vr, nvr);                                                                 \
    trace_array_ ## suffix(&line, "value", (cast)value, nvr);                                              \
    trace_call_end(&line);                                                                               \
    const fmi2Status status = entry->real.version_2. name(c, vr, nvr, value);                       \
    trace_return(&line, entry, #name, trace_status2(status));                                              \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}

TRACE2_GETTER(fmi2GetReal,    fmi2Real,    real2,  const fmi2Real *)
TRACE2_GETTER(fmi2GetInteger, fmi2Integer, int2,   const fmi2Integer *)
TRACE2_GETTER(fmi2GetBoolean, fmi2Boolean, bool2,  const fmi2Boolean *)
TRACE2_GETTER(fmi2GetString,  fmi2String,  string, const char *const *)
TRACE2_SETTER(fmi2SetReal,    fmi2Real,    real2,  const fmi2Real *)
TRACE2_SETTER(fmi2SetInteger, fmi2Integer, int2,   const fmi2Integer *)
TRACE2_SETTER(fmi2SetBoolean, fmi2Boolean, bool2,  const fmi2Boolean *)
TRACE2_SETTER(fmi2SetString,  fmi2String,  string, const char *const *)

#undef TRACE2_GETTER
#undef TRACE2_SETTER


static fmi2Status trace_fmi2DoStep(fmi2Component c, fmi2Real currentCommunicationPoint,
                                   fmi2Real communicationStepSize, fmi2Boolean noSetFMUStatePriorToCurrentPoint) {
    TRACE_ENTRY(c, fmi2Fatal, "fmi2DoStep")
    trace_call(&line, entry, "fmi2DoStep");
    TRACE_PRINTF("currentCommunicationPoint=%.17g, communicationStepSize=%.17g, noSetFMUStatePriorToCurrentPoint=%d",
                 currentCommunicationPoint, communicationStepSize, noSetFMUStatePriorToCurrentPoint);
    trace_call_end(&line);
    const fmi2Status status = entry->real.version_2.fmi2DoStep(c, currentCommunicationPoint, communicationStepSize,
                                                               noSetFMUStatePriorToCurrentPoint);
    trace_return(&line, entry, "fmi2DoStep", trace_status2(status));
    trace_line_end(&line);
    return status;
}


static fmi2Status trace_fmi2GetBooleanStatus(fmi2Component c, const fmi2StatusKind s, fmi2Boolean *value) {
    TRACE_ENTRY(c, fmi2Fatal, "fmi2GetBooleanStatus")
    trace_call(&line, entry, "fmi2GetBooleanStatus");
    trace_status_kind_argument2(&line, s);
    trace_call_end(&line);
    const fmi2Status status = entry->real.version_2.fmi2GetBooleanStatus(c, s, value);
    trace_return(&line, entry, "fmi2GetBooleanStatus", trace_status2(status));
    if (status <= fmi2Warning)
        TRACE_PRINTF(", value=%d", *value);
    trace_line_end(&line);
    return status;
}


static fmi2Status trace_fmi2GetRealStatus(fmi2Component c, const fmi2StatusKind s, fmi2Real *value) {
    TRACE_ENTRY(c, fmi2Fatal, "fmi2GetRealStatus")
    trace_call(&line, entry, "fmi2GetRealStatus");
    trace_status_kind_argument2(&line, s);
    trace_call_end(&line);
    const fmi2Status status = entry->real.version_2.fmi2GetRealStatus(c, s, value);
    trace_return(&line, entry, "fmi2GetRealStatus", trace_status2(status));
    if (status <= fmi2Warning)
        TRACE_PRINTF(", value=%.17g", *value);
    trace_line_end(&line);
    return status;
}


static fmi2Status trace_fmi2NewDiscreteStates(fmi2Component c, fmi2EventInfo *info) {
    TRACE_ENTRY(c, fmi2Fatal, "fmi2NewDiscreteStates")
    trace_call(&line, entry, "fmi2NewDiscreteStates");
    trace_call_end(&line);
    const fmi2Status status = entry->real.version_2.fmi2NewDiscreteStates(c, info);
    trace_return(&line, entry, "fmi2NewDiscreteStates", trace_status2(status));
    if (status <= fmi2Warning)
        TRACE_PRINTF(", newDiscreteStatesNeeded=%d, terminateSimulation=%d, nominalsOfContinuousStatesChanged=%d, "
                     "valuesOfContinuousStatesChanged=%d, nextEventTimeDefined=%d, nextEventTime=%.17g",
                     info->newDiscreteStatesNeeded, info->terminateSimulation,
                     info->nominalsOfContinuousStatesChanged, info->valuesOfContinuousStatesChanged,
                     info->nextEventTimeDefined, info->nextEventTime);
    trace_line_end(&line);
    return status;
}


static fmi2Status trace_fmi2CompletedIntegratorStep(fmi2Component c, fmi2Boolean noSetFMUStatePriorToCurrentPoint,
                                                    fmi2Boolean *enterEventMode, fmi2Boolean *terminateSimulation) {
    TRACE_ENTRY(c, fmi2Fatal, "fmi2CompletedIntegratorStep")
    trace_call(&line, entry, "fmi2CompletedIntegratorStep");
    TRACE_PRINTF("noSetFMUStatePriorToCurrentPoint=%d", noSetFMUStatePriorToCurrentPoint);
    trace_call_end(&line);
    const fmi2Status status = entry->real.version_2.fmi2CompletedIntegratorStep(c, noSetFMUStatePriorToCurrentPoint,
                                                                                enterEventMode, terminateSimulation);
    trace_return(&line, entry, "fmi2CompletedIntegratorStep", trace_status2(status));
    if (status <= fmi2Warning)
        TRACE_PRINTF(", enterEventMode=%d, terminateSimulation=%d", *enterEventMode, *terminateSimulation);
    trace_line_end(&line);
    return status;
}

TRACE_SET_TIME (2, fmi2SetTime)
TRACE_SET_REALS(2, fmi2SetContinuousStates, "x")
TRACE_GET_REALS(2, fmi2GetDerivatives,      "derivatives")
TRACE_GET_REALS(2, fmi2GetEventIndicators,  "eventIndicators")
TRACE_GET_REALS(2, fmi2GetContinuousStates, "x")


/* The FMI-2 functions called by fmu.c */
#define TRACE_FMI2_FUNCTIONS(X)         \
    X(fmi2SetDebugLogging)              \
    X(fmi2Instantiate)                  \
    X(fmi2FreeInstance)                 \
    X(fmi2SetupExperiment)              \
    X(fmi2EnterInitializationMode)      \
    X(fmi2ExitInitializationMode)       \
    X(fmi2Terminate)                    \
    X(fmi2Reset)                        \
    X(fmi2GetReal)                      \
    X(fmi2GetInteger)                   \
    X(fmi2GetBoolean)                   \
    X(fmi2GetString)                    \
    X(fmi2SetReal)                      \
    X(fmi2SetInteger)                   \
    X(fmi2SetBoolean)                   \
    X(fmi2SetString)                    \
    X(fmi2DoStep)                       \
    X(fmi2GetBooleanStatus)             \
    X(fmi2GetRealStatus)                \
    X(fmi2EnterEventMode)               \
    X(fmi2NewDiscreteStates)            \
    X(fmi2EnterContinuousTimeMode)      \
    X(fmi2CompletedIntegratorStep)      \
    X(fmi2SetTime)                      \
    X(fmi2SetContinuousStates)          \
    X(fmi2GetDerivatives)               \
    X(fmi2GetEventIndicators)           \
    X(fmi2GetContinuousStates)


/*----------------------------------------------------------------------------
                        W R A P P E R S :   F M I - 3
----------------------------------------------------------------------------*/

static fmi3Instance trace_fmi3InstantiateCoSimulation(fmi3String instanceName, fmi3String instantiationToken,
                                                      fmi3String resourcePath, fmi3Boolean visible,
                                                      fmi3Boolean loggingOn, fmi3Boolean eventModeUsed,
                                                      fmi3Boolean earlyReturnAllowed,
                                                      const fmi3ValueReference requiredIntermediateVariables[],
                                                      size_t nRequiredIntermediateVariables,
                                                      fmi3InstanceEnvironment instanceEnvironment,
                                                      fmi3LogMessageCallback logMessage,
                                                      fmi3IntermediateUpdateCallback intermediateUpdate) {
    /* no instance yet: the FMU is its environment */
    trace_line_t line;
    trace_entry_t *entry = trace_find_fmu(instanceEnvironment);
    if (!entry) {
        trace_unknown("fmi3InstantiateCoSimulation", NULL);
        return NULL;
    }
    trace_call(&line, entry, "fmi3InstantiateCoSimulation");
    TRACE_PRINTF("instanceName=\"%s\", instantiationToken=\"%s\", resourcePath=\"%s\", visible=%d, loggingOn=%d, "
                 "eventModeUsed=%d, earlyReturnAllowed=%d, nRequiredIntermediateVariables=%zu",
                 trace_string(instanceName), trace_string(instantiationToken), trace_string(resourcePath),
                 visible, loggingOn, eventModeUsed, earlyReturnAllowed, nRequiredIntermediateVariables);
    trace_array_vr3(&line, "requiredIntermediateVariables", requiredIntermediateVariables, nRequiredIntermediateVariables);
    trace_call_end(&line);
    fmi3Instance instance = entry->real.version_3.fmi3InstantiateCoSimulation(
        instanceName, instantiationToken, resourcePath, visible, loggingOn, eventModeUsed, earlyReturnAllowed,
        requiredIntermediateVariables, nRequiredIntermediateVariables, instanceEnvironment, logMessage,
        intermediateUpdate);
    trace_return(&line, entry, "fmi3InstantiateCoSimulation", NULL);
    TRACE_PRINTF(": instance=%p", instance);
    trace_line_end(&line);
    return instance;
}


static fmi3Instance trace_fmi3InstantiateModelExchange(fmi3String instanceName, fmi3String instantiationToken,
                                                       fmi3String resourcePath, fmi3Boolean visible,
                                                       fmi3Boolean loggingOn,
                                                       fmi3InstanceEnvironment instanceEnvironment,
                                                       fmi3LogMessageCallback logMessage) {
    /* no instance yet: the FMU is its environment */
    trace_line_t line;
    trace_entry_t *entry = trace_find_fmu(instanceEnvironment);
    if (!entry) {
        trace_unknown("fmi3InstantiateModelExchange", NULL);
        return NULL;
    }
    trace_call(&line, entry, "fmi3InstantiateModelExchange");
    TRACE_PRINTF("instanceName=\"%s\", instantiationToken=\"%s\", resourcePath=\"%s\", visible=%d, loggingOn=%d",
                 trace_string(instanceName), trace_string(instantiationToken), trace_string(resourcePath),
                 visible, loggingOn);
    trace_call_end(&line);
    fmi3Instance instance = entry->real.version_3.fmi3InstantiateModelExchange(
        instanceName, instantiationToken, resourcePath, visible, loggingOn, instanceEnvironment, logMessage);
    trace_return(&line, entry, "fmi3InstantiateModelExchange", NULL);
    TRACE_PRINTF(": instance=%p", instance);
    trace_line_end(&line);
    return instance;
}

TRACE_FREE_INSTANCE(3, fmi3FreeInstance)
TRACE_SET_DEBUG_LOGGING(3, fmi3SetDebugLogging)


static fmi3Status trace_fmi3EnterInitializationMode(fmi3Instance instance, fmi3Boolean toleranceDefined,
                                                    fmi3Float64 tolerance, fmi3Float64 startTime,
                                                    fmi3Boolean stopTimeDefined, fmi3Float64 stopTime) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3EnterInitializationMode")
    trace_call(&line, entry, "fmi3EnterInitializationMode");
    TRACE_PRINTF("toleranceDefined=%d, tolerance=%.17g, startTime=%.17g, stopTimeDefined=%d, stopTime=%.17g",
                 toleranceDefined, tolerance, startTime, stopTimeDefined, stopTime);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3EnterInitializationMode(instance, toleranceDefined, tolerance,
                                                                                startTime, stopTimeDefined, stopTime);
    trace_return(&line, entry, "fmi3EnterInitializationMode", trace_status3(status));
    trace_line_end(&line);
    return status;
}

TRACE_NO_ARGUMENT(3, fmi3ExitInitializationMode)
TRACE_NO_ARGUMENT(3, fmi3EnterEventMode)
TRACE_NO_ARGUMENT(3, fmi3Terminate)
TRACE_NO_ARGUMENT(3, fmi3Reset)
TRACE_NO_ARGUMENT(3, fmi3EnterConfigurationMode)
TRACE_NO_ARGUMENT(3, fmi3ExitConfigurationMode)
TRACE_NO_ARGUMENT(3, fmi3EnterStepMode)
TRACE_NO_ARGUMENT(3, fmi3EnterContinuousTimeMode)


#define TRACE3_GETTER(name, type, suffix, cast)                                                     \
static fmi3Status trace_ ## name(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,  \
                                 type values[], size_t nValues) {                                   \
    TRACE_ENTRY(instance, fmi3Fatal, #name)                                                         \
    trace_call(&line, entry, #name);                                                                       \
    TRACE_PRINTF("nvr=%zu", nvr);                                                                   \
    trace_array_vr3(&line, "vr", vr, nvr);                                                                 \
    TRACE_PRINTF(", nValues=%zu", nValues);                                                         \
    trace_call_end(&line);                                                                               \
    const fmi3Status status = entry->real.version_3. name(instance, vr, nvr, values, nValues);      \
    trace_return(&line, entry, #name, trace_status3(status));                                              \
    if (status <= fmi3Warning)                                                                      \
        trace_array_ ## suffix(&line, "value", (cast)values, nValues);                                     \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}

#define TRACE3_SETTER(name, type, suffix, cast)                                                     \
static fmi3Status trace_ ## name(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,  \
                                 const type values[], size_t nValues) {                             \
    TRACE_ENTRY(instance, fmi3Fatal, #name)                                                         \
    trace_call(&line, entry, #name);                                                                       \
    TRACE_PRINTF("nvr=%zu", nvr);                                                                   \
    trace_array_vr3(&line, "vr", vr, nvr);                                                                 \
    TRACE_PRINTF(", nValues=%zu", nValues);                                                         \
    trace_array_ ## suffix(&line, "value", (cast)values, nValues);                                         \
    trace_call_end(&line);                                                                               \
    const fmi3Status status = entry->real.version_3. name(instance, vr, nvr, values, nValues);      \
    trace_return(&line, entry, #name, trace_status3(status));                                              \
    trace_line_end(&line);                                                                               \
    return status;                                                                                  \
}

#define TRACE3_ACCESSORS(type_name, type, suffix)                                                   \
    TRACE3_GETTER(fmi3Get ## type_name, type, suffix, const type *)                                 \
    TRACE3_SETTER(fmi3Set ## type_name, type, suffix, const type *)

TRACE3_ACCESSORS(Float32, fmi3Float32, f32)
TRACE3_ACCESSORS(Float64, fmi3Float64, f64)
TRACE3_ACCESSORS(Int8,    fmi3Int8,    i8)
TRACE3_ACCESSORS(UInt8,   fmi3UInt8,   u8)
TRACE3_ACCESSORS(Int16,   fmi3Int16,   i16)
TRACE3_ACCESSORS(UInt16,  fmi3UInt16,  u16)
TRACE3_ACCESSORS(Int32,   fmi3Int32,   i32)
TRACE3_ACCESSORS(UInt32,  fmi3UInt32,  u32)
TRACE3_ACCESSORS(Int64,   fmi3Int64,   i64)
TRACE3_ACCESSORS(UInt64,  fmi3UInt64,  u64)
TRACE3_ACCESSORS(Boolean, fmi3Boolean, bool3)
TRACE3_GETTER(fmi3GetString, fmi3String, string, const char *const *)
TRACE3_SETTER(fmi3SetString, fmi3String, string, const char *const *)

#undef TRACE3_ACCESSORS
#undef TRACE3_GETTER
#undef TRACE3_SETTER


static fmi3Status trace_fmi3GetBinary(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,
                                      size_t valueSizes[], fmi3Binary values[], size_t nValues) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3GetBinary")
    trace_call(&line, entry, "fmi3GetBinary");
    TRACE_PRINTF("nvr=%zu", nvr);
    trace_array_vr3(&line, "vr", vr, nvr);
    TRACE_PRINTF(", nValues=%zu", nValues);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3GetBinary(instance, vr, nvr, valueSizes, values, nValues);
    trace_return(&line, entry, "fmi3GetBinary", trace_status3(status));
    if (status <= fmi3Warning)
        trace_array_binary(&line, valueSizes, values, nValues);
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3SetBinary(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,
                                      const size_t valueSizes[], const fmi3Binary values[], size_t nValues) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3SetBinary")
    trace_call(&line, entry, "fmi3SetBinary");
    TRACE_PRINTF("nvr=%zu", nvr);
    trace_array_vr3(&line, "vr", vr, nvr);
    TRACE_PRINTF(", nValues=%zu", nValues);
    trace_array_binary(&line, valueSizes, values, nValues);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3SetBinary(instance, vr, nvr, valueSizes, values, nValues);
    trace_return(&line, entry, "fmi3SetBinary", trace_status3(status));
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3GetClock(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,
                                     fmi3Clock values[]) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3GetClock")
    trace_call(&line, entry, "fmi3GetClock");
    TRACE_PRINTF("nvr=%zu", nvr);
    trace_array_vr3(&line, "vr", vr, nvr);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3GetClock(instance, vr, nvr, values);
    trace_return(&line, entry, "fmi3GetClock", trace_status3(status));
    if (status <= fmi3Warning)
        trace_array_clock3(&line, "value", values, nvr);
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3SetClock(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,
                                     const fmi3Clock values[]) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3SetClock")
    trace_call(&line, entry, "fmi3SetClock");
    TRACE_PRINTF("nvr=%zu", nvr);
    trace_array_vr3(&line, "vr", vr, nvr);
    trace_array_clock3(&line, "value", values, nvr);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3SetClock(instance, vr, nvr, values);
    trace_return(&line, entry, "fmi3SetClock", trace_status3(status));
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3GetIntervalDecimal(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,
                                               fmi3Float64 intervals[], fmi3IntervalQualifier qualifiers[]) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3GetIntervalDecimal")
    trace_call(&line, entry, "fmi3GetIntervalDecimal");
    TRACE_PRINTF("nvr=%zu", nvr);
    trace_array_vr3(&line, "vr", vr, nvr);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3GetIntervalDecimal(instance, vr, nvr, intervals, qualifiers);
    trace_return(&line, entry, "fmi3GetIntervalDecimal", trace_status3(status));
    if (status <= fmi3Warning) {
        trace_array_f64(&line, "intervals", intervals, nvr);
        trace_array_qual3(&line, "qualifiers", qualifiers, nvr);
    }
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3GetShiftDecimal(fmi3Instance instance, const fmi3ValueReference vr[], size_t nvr,
                                            fmi3Float64 shifts[]) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3GetShiftDecimal")
    trace_call(&line, entry, "fmi3GetShiftDecimal");
    TRACE_PRINTF("nvr=%zu", nvr);
    trace_array_vr3(&line, "vr", vr, nvr);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3GetShiftDecimal(instance, vr, nvr, shifts);
    trace_return(&line, entry, "fmi3GetShiftDecimal", trace_status3(status));
    if (status <= fmi3Warning)
        trace_array_f64(&line, "shifts", shifts, nvr);
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3UpdateDiscreteStates(fmi3Instance instance, fmi3Boolean *discreteStatesNeedUpdate,
                                                 fmi3Boolean *terminateSimulation,
                                                 fmi3Boolean *nominalsOfContinuousStatesChanged,
                                                 fmi3Boolean *valuesOfContinuousStatesChanged,
                                                 fmi3Boolean *nextEventTimeDefined, fmi3Float64 *nextEventTime) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3UpdateDiscreteStates")
    trace_call(&line, entry, "fmi3UpdateDiscreteStates");
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3UpdateDiscreteStates(instance, discreteStatesNeedUpdate,
                                                                             terminateSimulation,
                                                                             nominalsOfContinuousStatesChanged,
                                                                             valuesOfContinuousStatesChanged,
                                                                             nextEventTimeDefined, nextEventTime);
    trace_return(&line, entry, "fmi3UpdateDiscreteStates", trace_status3(status));
    if (status <= fmi3Warning)
        TRACE_PRINTF(", discreteStatesNeedUpdate=%d, terminateSimulation=%d, nominalsOfContinuousStatesChanged=%d, "
                     "valuesOfContinuousStatesChanged=%d, nextEventTimeDefined=%d, nextEventTime=%.17g",
                     (int)*discreteStatesNeedUpdate, (int)*terminateSimulation,
                     (int)*nominalsOfContinuousStatesChanged, (int)*valuesOfContinuousStatesChanged,
                     (int)*nextEventTimeDefined, *nextEventTime);
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3DoStep(fmi3Instance instance, fmi3Float64 currentCommunicationPoint,
                                   fmi3Float64 communicationStepSize, fmi3Boolean noSetFMUStatePriorToCurrentPoint,
                                   fmi3Boolean *eventHandlingNeeded, fmi3Boolean *terminateSimulation,
                                   fmi3Boolean *earlyReturn, fmi3Float64 *lastSuccessfulTime) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3DoStep")
    trace_call(&line, entry, "fmi3DoStep");
    TRACE_PRINTF("currentCommunicationPoint=%.17g, communicationStepSize=%.17g, noSetFMUStatePriorToCurrentPoint=%d",
                 currentCommunicationPoint, communicationStepSize, (int)noSetFMUStatePriorToCurrentPoint);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3DoStep(instance, currentCommunicationPoint,
                                                               communicationStepSize, noSetFMUStatePriorToCurrentPoint,
                                                               eventHandlingNeeded, terminateSimulation, earlyReturn,
                                                               lastSuccessfulTime);
    trace_return(&line, entry, "fmi3DoStep", trace_status3(status));
    if (status <= fmi3Warning)
        TRACE_PRINTF(", eventHandlingNeeded=%d, terminateSimulation=%d, earlyReturn=%d, lastSuccessfulTime=%.17g",
                     (int)*eventHandlingNeeded, (int)*terminateSimulation, (int)*earlyReturn, *lastSuccessfulTime);
    trace_line_end(&line);
    return status;
}


static fmi3Status trace_fmi3CompletedIntegratorStep(fmi3Instance instance,
                                                    fmi3Boolean noSetFMUStatePriorToCurrentPoint,
                                                    fmi3Boolean *enterEventMode, fmi3Boolean *terminateSimulation) {
    TRACE_ENTRY(instance, fmi3Fatal, "fmi3CompletedIntegratorStep")
    trace_call(&line, entry, "fmi3CompletedIntegratorStep");
    TRACE_PRINTF("noSetFMUStatePriorToCurrentPoint=%d", (int)noSetFMUStatePriorToCurrentPoint);
    trace_call_end(&line);
    const fmi3Status status = entry->real.version_3.fmi3CompletedIntegratorStep(
        instance, noSetFMUStatePriorToCurrentPoint, enterEventMode, terminateSimulation);
    trace_return(&line, entry, "fmi3CompletedIntegratorStep", trace_status3(status));
    if (status <= fmi3Warning)
        TRACE_PRINTF(", enterEventMode=%d, terminateSimulation=%d", (int)*enterEventMode, (int)*terminateSimulation);
    trace_line_end(&line);
    return status;
}

TRACE_SET_TIME (3, fmi3SetTime)
TRACE_SET_REALS(3, fmi3SetContinuousStates,            "x")
TRACE_GET_REALS(3, fmi3GetContinuousStateDerivatives,  "derivatives")
TRACE_GET_REALS(3, fmi3GetEventIndicators,             "eventIndicators")
TRACE_GET_REALS(3, fmi3GetContinuousStates,            "x")


/* The FMI-3 functions called by fmu.c */
#define TRACE_FMI3_FUNCTIONS(X)             \
    X(fmi3SetDebugLogging)                  \
    X(fmi3InstantiateCoSimulation)          \
    X(fmi3InstantiateModelExchange)         \
    X(fmi3FreeInstance)                     \
    X(fmi3EnterInitializationMode)          \
    X(fmi3ExitInitializationMode)           \
    X(fmi3EnterEventMode)                   \
    X(fmi3Terminate)                        \
    X(fmi3Reset)                            \
    X(fmi3EnterConfigurationMode)           \
    X(fmi3ExitConfigurationMode)            \
    X(fmi3GetFloat32)                       \
    X(fmi3GetFloat64)                       \
    X(fmi3GetInt8)                          \
    X(fmi3GetUInt8)                         \
    X(fmi3GetInt16)                         \
    X(fmi3GetUInt16)                        \
    X(fmi3GetInt32)                         \
    X(fmi3GetUInt32)                        \
    X(fmi3GetInt64)                         \
    X(fmi3GetUInt64)                        \
    X(fmi3GetBoolean)                       \
    X(fmi3GetString)                        \
    X(fmi3GetBinary)                        \
    X(fmi3GetClock)                         \
    X(fmi3SetFloat32)                       \
    X(fmi3SetFloat64)                       \
    X(fmi3SetInt8)                          \
    X(fmi3SetUInt8)                         \
    X(fmi3SetInt16)                         \
    X(fmi3SetUInt16)                        \
    X(fmi3SetInt32)                         \
    X(fmi3SetUInt32)                        \
    X(fmi3SetInt64)                         \
    X(fmi3SetUInt64)                        \
    X(fmi3SetBoolean)                       \
    X(fmi3SetString)                        \
    X(fmi3SetBinary)                        \
    X(fmi3SetClock)                         \
    X(fmi3GetIntervalDecimal)               \
    X(fmi3GetShiftDecimal)                  \
    X(fmi3UpdateDiscreteStates)             \
    X(fmi3EnterStepMode)                    \
    X(fmi3DoStep)                           \
    X(fmi3EnterContinuousTimeMode)          \
    X(fmi3CompletedIntegratorStep)          \
    X(fmi3SetTime)                          \
    X(fmi3SetContinuousStates)              \
    X(fmi3GetContinuousStateDerivatives)    \
    X(fmi3GetEventIndicators)               \
    X(fmi3GetContinuousStates)

#undef TRACE_NO_ARGUMENT
#undef TRACE_FREE_INSTANCE
#undef TRACE_SET_DEBUG_LOGGING
#undef TRACE_SET_TIME
#undef TRACE_SET_REALS
#undef TRACE_GET_REALS


/*----------------------------------------------------------------------------
                            H O O K   /   U N H O O K
----------------------------------------------------------------------------*/

void trace_hook(fmu_t *fmu) {
    const logger_t *logger = &fmu->container->logger;

    TRACE_LOCK();
    const int hooked = trace_index(fmu) < trace_nb_entries;
    TRACE_UNLOCK();
    if (hooked)
        return;

    trace_entry_t *entry = malloc(sizeof(*entry));
    trace_entry_t **entries = NULL;
    if (entry) {
        entry->fmu = fmu;
        entry->real = fmu->fmi_functions;
        TRACE_LOCK();
        entries = realloc(trace_entries, (trace_nb_entries + 1) * sizeof(*entries));
        if (entries) {
            trace_entries = entries;
            trace_entries[trace_nb_entries++] = entry;
        }
        TRACE_UNLOCK();
    }
    if (!entries) {
        free(entry);
        LOGGER_WARNING("Cannot trace the FMI calls of FMU '%s': allocation failed.", fmu->name);
        return;
    }

    /* the optional functions that the FMU does not export remain NULL */
#define TRACE_HOOK2(name) if (fmu->fmi_functions.version_2.name) fmu->fmi_functions.version_2.name = trace_ ## name;
#define TRACE_HOOK3(name) if (fmu->fmi_functions.version_3.name) fmu->fmi_functions.version_3.name = trace_ ## name;
    if (fmu->fmi_version == FMU_2) {
        TRACE_FMI2_FUNCTIONS(TRACE_HOOK2)
    } else {
        TRACE_FMI3_FUNCTIONS(TRACE_HOOK3)
    }
#undef TRACE_HOOK2
#undef TRACE_HOOK3
}


void trace_unhook(fmu_t *fmu) {
    TRACE_LOCK();
    const size_t i = trace_index(fmu);
    if (i < trace_nb_entries) {
        fmu->fmi_functions = trace_entries[i]->real;
        free(trace_entries[i]);
        trace_entries[i] = trace_entries[--trace_nb_entries];
        if (trace_nb_entries == 0) {
            free(trace_entries);
            trace_entries = NULL;
        }
    }
    TRACE_UNLOCK();
}
