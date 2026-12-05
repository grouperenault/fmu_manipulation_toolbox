#include <stdarg.h>
#include <string.h>

#include "fmi2Functions.h"

#include "container.h"
#include "logger.h"
#include "test.h"
#include "trace.h"

/*
 * Trace of the FMI calls to the embedded FMUs: enabled by the debug mode of the container, at its instantiation or by
 * fmi2SetDebugLogging, and sent to the logger of the importer with the category "Trace".
 */

typedef struct {
    int             nb_trace;                       /* messages of the category Trace */
    int             nb_info;                        /* messages of the category Info */
    char            last_trace[2 * TRACE_LINE_MAX_LEN];
    char            last_call[2 * TRACE_LINE_MAX_LEN];     /* last '>' line */
} trace_environment_t;


static void test_trace_logger(fmi2ComponentEnvironment environment, fmi2String instanceName, fmi2Status status,
                              fmi2String category, fmi2String message, ...) {
    trace_environment_t *env = environment;
    (void)instanceName; (void)status;

    if (strcmp(category, LOGGER_CATEGORY_TRACE) == 0) {
        va_list ap;
        va_start(ap, message);
        vsnprintf(env->last_trace, sizeof(env->last_trace), message, ap);
        va_end(ap);
        if (strstr(env->last_trace, "' > "))
            strcpy(env->last_call, env->last_trace);
        env->nb_trace += 1;
    } else if (strcmp(category, "Info") == 0) {
        env->nb_info += 1;
    }
}


static container_t *instantiate(trace_environment_t *env, fmi2CallbackFunctions *functions, fmi2Boolean logging_on) {
    char location[4096];

    snprintf(location, sizeof(location), "file://%s/one_fmu", TEST_FIXTURES_DIR);
    memset(env, 0, sizeof(*env));
    memset(functions, 0, sizeof(*functions));
    functions->logger = test_trace_logger;
    functions->componentEnvironment = env;

    return fmi2Instantiate("trace", fmi2CoSimulation, "{uuid}", location, functions, fmi2False, logging_on);
}


static int starts_with(const char *string, const char *prefix) {
    return strncmp(string, prefix, strlen(prefix)) == 0;
}


/* Without the debug mode, nothing is traced and the functions of the FMU are not replaced. */
int test_trace_off(void) {
    trace_environment_t env;
    fmi2CallbackFunctions functions;

    container_t *container = instantiate(&env, &functions, fmi2False);
    TEST_ASSERT(container != NULL);
    const fmu_t *fmu = &container->fmu[0];
    const fmi2ValueReference vr = 0;
    fmi2Real value;
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetReal(fmu->component, &vr, 1, &value) == fmi2OK);
    TEST_ASSERT_EQUAL_INT(0, env.nb_trace);
    fmi2FreeInstance(container);
    TEST_ASSERT_EQUAL_INT(0, env.nb_trace);

    return 0;
}


/* In the debug mode, each call gives a '>' line before it and a '<' line after it. */
int test_trace_debug_mode(void) {
    trace_environment_t env;
    fmi2CallbackFunctions functions;

    container_t *container = instantiate(&env, &functions, fmi2True);
    TEST_ASSERT(container != NULL);
    TEST_ASSERT(env.nb_trace >= 2);                 /* fmi2Instantiate of the embedded FMU, at least */
    TEST_ASSERT(starts_with(env.last_trace, "t=0 'stub.fmu' < fmi2Instantiate: instance=0"));

    const fmu_t *fmu = &container->fmu[0];
    const fmi2ValueReference vr[2] = { 3, 5 };
    const fmi2Real values[2] = { 1.5, 2 };
    const int nb = env.nb_trace;
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2SetReal(fmu->component, vr, 2, values) == fmi2OK);
    TEST_ASSERT_EQUAL_INT(nb + 2, env.nb_trace);
    TEST_ASSERT(strcmp(env.last_trace, "t=0 'stub.fmu' < fmi2SetReal: status=fmi2OK") == 0);

    fmi2Real read[2];
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetReal(fmu->component, vr, 2, read) == fmi2OK);
    TEST_ASSERT(strcmp(env.last_trace, "t=0 'stub.fmu' < fmi2GetReal: status=fmi2OK, value=[1.5, 2]") == 0);

    /* the status and no output on a failure */
    const fmi2ValueReference wrong = 1000;
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetReal(fmu->component, &wrong, 1, read) == fmi2Error);
    TEST_ASSERT(strcmp(env.last_trace, "t=0 'stub.fmu' < fmi2GetReal: status=fmi2Error") == 0);

    /* the name of the status kind, or its value if it is unknown */
    fmi2Boolean terminated;
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetBooleanStatus(fmu->component, fmi2Terminated, &terminated)
                == fmi2OK);
    TEST_ASSERT(strcmp(env.last_call, "t=0 'stub.fmu' > fmi2GetBooleanStatus(s=fmi2Terminated)") == 0);
    TEST_ASSERT(strcmp(env.last_trace, "t=0 'stub.fmu' < fmi2GetBooleanStatus: status=fmi2OK, value=0") == 0);
    fmi2Real time;
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetRealStatus(fmu->component, (fmi2StatusKind)7, &time) == fmi2OK);
    TEST_ASSERT(strcmp(env.last_call, "t=0 'stub.fmu' > fmi2GetRealStatus(s=?(7))") == 0);

    /* a function without status: nothing after its name */
    fmi2FreeInstance(container);
    TEST_ASSERT(strcmp(env.last_trace, "t=0 'stub.fmu' < fmi2FreeInstance") == 0);

    return 0;
}


/* fmi2SetDebugLogging hooks or unhooks the FMUs, and is propagated to them (the propagation is traced). */
int test_trace_set_debug_logging(void) {
    trace_environment_t env;
    fmi2CallbackFunctions functions;

    container_t *container = instantiate(&env, &functions, fmi2False);
    TEST_ASSERT(container != NULL);
    const fmu_t *fmu = &container->fmu[0];
    const void *real = (const void *)fmu->fmi_functions.version_2.fmi2GetReal;
    const fmi2ValueReference vr = 0;
    fmi2Real value;

    TEST_ASSERT(fmi2SetDebugLogging(container, fmi2True, 0, NULL) == fmi2OK);
    TEST_ASSERT((const void *)fmu->fmi_functions.version_2.fmi2GetReal != real);
    TEST_ASSERT_EQUAL_INT(2, env.nb_trace);
    TEST_ASSERT(strcmp(env.last_trace, "t=0 'stub.fmu' < fmi2SetDebugLogging: status=fmi2OK") == 0);
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetReal(fmu->component, &vr, 1, &value) == fmi2OK);
    TEST_ASSERT_EQUAL_INT(4, env.nb_trace);

    fmi2SetDebugLogging(container, fmi2True, 0, NULL);  /* already hooked: hooked once */
    TEST_ASSERT_EQUAL_INT(6, env.nb_trace);
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetReal(fmu->component, &vr, 1, &value) == fmi2OK);
    TEST_ASSERT_EQUAL_INT(8, env.nb_trace);

    TEST_ASSERT(fmi2SetDebugLogging(container, fmi2False, 0, NULL) == fmi2OK);
    TEST_ASSERT_EQUAL_INT(10, env.nb_trace);             /* the propagation is still traced */
    TEST_ASSERT(starts_with(env.last_trace, "t=0 'stub.fmu' < fmi2SetDebugLogging"));
    TEST_ASSERT((const void *)fmu->fmi_functions.version_2.fmi2GetReal == real);
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetReal(fmu->component, &vr, 1, &value) == fmi2OK);
    TEST_ASSERT_EQUAL_INT(10, env.nb_trace);

    fmi2FreeInstance(container);
    TEST_ASSERT_EQUAL_INT(10, env.nb_trace);

    return 0;
}


/* A line longer than a message is cut and ends with "...". */
int test_trace_truncated_line(void) {
    trace_environment_t env;
    fmi2CallbackFunctions functions;
    static char long_string[2 * TRACE_LINE_MAX_LEN];

    container_t *container = instantiate(&env, &functions, fmi2True);
    TEST_ASSERT(container != NULL);
    const fmu_t *fmu = &container->fmu[0];
    memset(long_string, 'a', sizeof(long_string) - 1);
    long_string[sizeof(long_string) - 1] = '\0';
    const fmi2ValueReference vr = 0;
    const fmi2String value = long_string;

    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2SetString(fmu->component, &vr, 1, &value) == fmi2OK);
    TEST_ASSERT(strcmp(env.last_trace, "t=0 'stub.fmu' < fmi2SetString: status=fmi2OK") == 0);

    fmi2String read;
    TEST_ASSERT(fmu->fmi_functions.version_2.fmi2GetString(fmu->component, &vr, 1, &read) == fmi2OK);
    TEST_ASSERT_EQUAL_INT(TRACE_LINE_MAX_LEN - 1, strlen(env.last_trace));
    TEST_ASSERT(starts_with(env.last_trace, "t=0 'stub.fmu' < fmi2GetString: status=fmi2OK, value=[\"aaa"));
    TEST_ASSERT(strcmp(env.last_trace + TRACE_LINE_MAX_LEN - 5, "a...") == 0);

    fmi2FreeInstance(container);

    return 0;
}


/* A parent container relays the category Trace of a nested container, and only this one. */
int test_trace_relayed_category(void) {
    trace_environment_t env;
    fmi2CallbackFunctions functions;

    container_t *container = instantiate(&env, &functions, fmi2True);
    TEST_ASSERT(container != NULL);
    const int nb_trace = env.nb_trace;
    const int nb_info = env.nb_info;

    logger_embedded_fmu2(&container->fmu[0], "nested", fmi2OK, LOGGER_CATEGORY_TRACE, "%s", "t=0 'leaf' > fmi2Reset()");
    TEST_ASSERT_EQUAL_INT(nb_trace + 1, env.nb_trace);
    TEST_ASSERT(strcmp(env.last_trace, "stub.fmu: t=0 'leaf' > fmi2Reset()") == 0);
    logger_embedded_fmu2(&container->fmu[0], "nested", fmi2OK, "logStatusOK", "%s", "other");
    TEST_ASSERT_EQUAL_INT(nb_trace + 1, env.nb_trace);
    TEST_ASSERT_EQUAL_INT(nb_info + 1, env.nb_info);

    fmi2FreeInstance(container);

    return 0;
}
