#include <math.h>
#include <string.h>

#include "fmi3Functions.h"

#include "cache.h"
#include "config.h"
#include "container.h"
#include "datalog.h"
#include "logger.h"

/*
 * FMI-3 implementation
 */

/*----------------------------------------------------------------------------
                               U T I L I T I E S
----------------------------------------------------------------------------*/

/* unimplemented fmi3 functions */
#define __NOT_IMPLEMENTED__                                                  \
    logger_message(&((container_t *)instance)->logger, LOGGER_LEVEL_ERROR,   \
                   "Function '%s' is not implemented", __func__);            \
    return fmi3Error;

#define ASSERT_CONTAINER_STATE(_container, _state)                           \
    if (_container->state != _state) {                                       \
    	logger_message(&(_container)->logger, LOGGER_LEVEL_ERROR,            \
                       "Must be in state %s to call %s", #_state, __func__); \
        return fmi3Error;                                                    \
    }


/*----------------------------------------------------------------------------
               F M I 3   F U N C T I O N S   ( G E N E R A L )
----------------------------------------------------------------------------*/

const char* fmi3GetVersion(void) {
    return fmi3Version;
}


fmi3Status fmi3SetDebugLogging(fmi3Instance instance,
                              fmi3Boolean loggingOn,
                              size_t nCategories,
                              const fmi3String categories[]) {
    container_t* container = (container_t*)instance;

    (void)nCategories; /* unused parameter */
    (void)categories; /* unused parameter */

    if (!container_set_debug_logging(container, loggingOn != fmi3False))
        return fmi3Warning;

    return fmi3OK;
}

fmi3Instance fmi3InstantiateCoSimulation(
    fmi3String                     instanceName,
    fmi3String                     instantiationToken,
    fmi3String                     resourcePath,
    fmi3Boolean                    visible,
    fmi3Boolean                    loggingOn,
    fmi3Boolean                    eventModeUsed,
    fmi3Boolean                    earlyReturnAllowed,
    const fmi3ValueReference       requiredIntermediateVariables[],
    size_t                         nRequiredIntermediateVariables,
    fmi3InstanceEnvironment        instanceEnvironment,
    fmi3LogMessageCallback         logMessage,
    fmi3IntermediateUpdateCallback intermediateUpdate) {
    
    (void)instantiationToken; /* unused parameter */
    (void)visible; /* unused parameter */
    (void)eventModeUsed; /* unused parameter */
    (void)earlyReturnAllowed; /* unused parameter */
    (void)requiredIntermediateVariables; /* unused parameter */
    (void)nRequiredIntermediateVariables; /* unused parameter */
    (void)instanceEnvironment; /* unused parameter */
    (void)intermediateUpdate; /* unused parameter */    

    /* NULL on an allocation failure: no logger yet to report it */
    container_t* container = container_new(instanceName, instantiationToken, 3);
    if (!container)
        return NULL;

    const logger_t *logger = &container->logger;
    logger_function_t container_logger;
    container_logger.logger_fmi3 = logMessage;     /* may be NULL: no message is sent */
    logger_init(&container->logger, FMU_3, container_logger, instanceEnvironment, container->instance_name,
                loggingOn);
    /* logging is available starting this point ! */

    LOGGER_DEBUG("Loading the container model.");

    if (config_container(container, resourcePath)) {
        LOGGER_ERROR("Cannot read the configuration of the container.");
        container_free(container);
        return NULL;
    }
    LOGGER_DEBUG("Container configuration read.");

    container->state = CONTAINER_STATE_INSTANTIATED;

    return container;
}


void fmi3FreeInstance(fmi3Instance instance) {
    container_t* container = (container_t*)instance;
    if (!container)
        return;     /* FMI-3: the call is ignored */
    const logger_t *logger = &container->logger;

    LOGGER_DEBUG("Freeing the container instance '%s'.", container->instance_name);
    container_free(container);

    return;
}

fmi3Status fmi3EnterInitializationMode(fmi3Instance instance,
                                       fmi3Boolean toleranceDefined,
                                       fmi3Float64 tolerance,
                                       fmi3Float64 startTime,
                                       fmi3Boolean stopTimeDefined,
                                       fmi3Float64 stopTime) {
    container_t* container = (container_t*)instance;

    ASSERT_CONTAINER_STATE(container, CONTAINER_STATE_INSTANTIATED);

    if (container_setup_experiment(container, toleranceDefined, tolerance,  startTime, stopTimeDefined, stopTime) != FMU_STATUS_OK)
        return fmi3Error;
    
    if (container_enter_initialization_mode(container) != FMU_STATUS_OK) 
        return fmi3Error;

    container->state = CONTAINER_STATE_INITIALIZATION_MODE;
    
    return fmi3OK;
}


fmi3Status fmi3ExitInitializationMode(fmi3Instance instance){
    container_t* container = (container_t*)instance;

    ASSERT_CONTAINER_STATE(container, CONTAINER_STATE_INITIALIZATION_MODE);
    if (container_exit_initialization_mode(container) != FMU_STATUS_OK)
        return fmi3Error;

    container->state = CONTAINER_STATE_STEP_MODE; /* event mode is already handled */

    return fmi3OK;
}


fmi3Status fmi3EnterEventMode(fmi3Instance instance) {
   container_t* container = (container_t*)instance;

    ASSERT_CONTAINER_STATE(container, CONTAINER_STATE_STEP_MODE);

    if (container_enter_event_mode(container) != FMU_STATUS_OK)
        return fmi3Error;

    container->state = CONTAINER_STATE_EVENT_MODE;

    return fmi3OK;
}


fmi3Status fmi3Terminate(fmi3Instance instance) {
    container_t* container = (container_t*)instance;

    container->state = CONTAINER_STATE_TERMINATED;

    if (container_terminate(container) != FMU_STATUS_OK)
        return fmi3Error;

    return fmi3OK;
}


fmi3Status fmi3Reset(fmi3Instance instance) {
    container_t* container = (container_t*)instance;

    if (container_reset(container) != FMU_STATUS_OK)
        return fmi3Error;

    container->state = CONTAINER_STATE_INSTANTIATED;

    return fmi3OK;
}


/* Getting and setting variable values */
/* local: how a local variable gives its value (empty for the numbers, .data for the strings) */
#define FMI_GETTER(type, fmi_type, function_name, local)                                                            \
fmi3Status fmi3Get ## fmi_type (fmi3Instance instance, const fmi3ValueReference valueReferences[],                  \
    size_t nValueReferences, fmi3 ## fmi_type value[], size_t nValues) {                                            \
                                                                                                                    \
    container_t* container = (container_t*)instance;                                                                \
    const logger_t *logger = &container->logger;                                                                    \
    size_t value_index = 0;                                                                                         \
                                                                                                                    \
    for (size_t i = 0; i < nValueReferences; i += 1) {                                                              \
        const uint32_t vr = valueReferences[i] & 0xFFFFFF;                                                          \
        const container_port_t *port = &container-> type .ports [vr];                                               \
        const int fmu_id = port->links[0].fmu_id;                                                                   \
        const fmu_vr_t fmu_vr = port->links[0].fmu_vr;                                                              \
                                                                                                                    \
        if (fmu_id < 0) {                                                                                           \
            if (fmu_vr + port->dimension > container-> type .nb_locals) {                                           \
                LOGGER_ERROR("Container: cannot get the " #fmi_type " %d: out of bounds.", fmu_vr);                 \
                return fmi3Error;                                                                                   \
            }                                                                                                       \
            for(size_t j = 0; j < port->dimension; j += 1)                                                          \
                value[value_index + j] = container-> type .locals [fmu_vr + j] local;                               \
        } else if (!cache_read_ ## type(container, port, &value[value_index])) { /* else: set by the importer */    \
            if (cache_sync_fmu_now(container, (unsigned long)fmu_id, false) != FMU_STATUS_OK) /* read after write */\
                return fmi3Error;                                                                                   \
            const fmu_t *fmu = &container->fmu[fmu_id];                                                             \
                                                                                                                    \
            fmu_status_t status = function_name (fmu, &fmu_vr, 1, &value[value_index], port->dimension);            \
            if (status != FMU_STATUS_OK) {                                                                          \
                LOGGER_ERROR("Container: FMU '%s' failed to get the " #fmi_type " %d.", fmu->name, fmu_vr);         \
                return fmi3Error;                                                                                   \
            }                                                                                                       \
        }                                                                                                           \
                                                                                                                    \
        value_index += port->dimension;                                                                             \
    }                                                                                                               \
                                                                                                                    \
    if (value_index != nValues) {                                                                                   \
        LOGGER_ERROR("%s: %zu value(s) expected, called with nValues = %zu.",                                       \
            __func__, value_index, nValues);                                                                        \
        return fmi3Error;                                                                                           \
    }                                                                                                               \
    return fmi3OK;                                                                                                  \
}


FMI_GETTER(reals64,     Float64,    fmuGetReal64,          )
FMI_GETTER(reals32,     Float32,    fmuGetReal32,          )
FMI_GETTER(integers8,   Int8,       fmuGetInteger8,        )
FMI_GETTER(uintegers8,  UInt8,      fmuGetUInteger8,       )
FMI_GETTER(integers16,  Int16,      fmuGetInteger16,       )
FMI_GETTER(uintegers16, UInt16,     fmuGetUInteger16,      )
FMI_GETTER(integers32,  Int32,      fmuGetInteger32,       )
FMI_GETTER(uintegers32, UInt32,     fmuGetUInteger32,      )
FMI_GETTER(integers64,  Int64,      fmuGetInteger64,       )
FMI_GETTER(uintegers64, UInt64,     fmuGetUInteger64,      )
FMI_GETTER(booleans1,   Boolean,    fmuGetBoolean1,        )
FMI_GETTER(strings,     String,     fmuGetString,     .data)


fmi3Status fmi3GetBinary(fmi3Instance instance,
                         const fmi3ValueReference valueReferences[],
                         size_t nValueReferences,
                         size_t valueSizes[],
                         fmi3Binary values[],
                         size_t nValues) {
    container_t* container = (container_t*)instance;
    const logger_t *logger = &container->logger;
    size_t value_index = 0;

    for (size_t i = 0; i < nValueReferences; i += 1) {
        const uint32_t vr = valueReferences[i] & 0xFFFFFF;
        const container_port_t *port = &container->binaries.ports[vr];
        const int fmu_id = port->links[0].fmu_id;
        const fmu_vr_t fmu_vr = port->links[0].fmu_vr;

        if (fmu_id < 0) {
            for(size_t j = 0; j < port->dimension; j += 1) {
                values[value_index + j] = container->binaries.locals[fmu_vr + j].data;
                valueSizes[value_index + j] = container->binaries.locals[fmu_vr + j].size;
            }
        } else if (!cache_read_binaries(container, port, &valueSizes[value_index], &values[value_index])) {
            if (cache_sync_fmu_now(container, (unsigned long)fmu_id, false) != FMU_STATUS_OK) /* read after write */
                return fmi3Error;
            const fmu_t *fmu = &container->fmu[fmu_id];

            fmu_status_t status = fmuGetBinary(fmu, &fmu_vr, 1, &valueSizes[value_index], &values[value_index],
                                              port->dimension);

            if (status != FMU_STATUS_OK) {
                LOGGER_ERROR("Container: FMU '%s' failed to get the binary %d.", fmu->name, fmu_vr); 
                return fmi3Error;
            }
        }
        value_index += port->dimension;
    }

    if (value_index != nValues) {
        LOGGER_ERROR("%s: %zu value(s) expected, called with nValues = %zu.",
            __func__, value_index, nValues);
        return fmi3Error;
    }

    return fmi3OK;
}


fmi3Status fmi3GetClock(fmi3Instance instance,
                        const fmi3ValueReference valueReferences[],
                        size_t nValueReferences,
                        fmi3Clock values[]) {
    container_t* container = (container_t*)instance;
    const logger_t *logger = &container->logger;

    for (size_t i = 0; i < nValueReferences; i += 1) {
        const uint32_t vr = valueReferences[i] & 0xFFFFFF;
        const container_port_t *port = &container->clocks.ports[vr];
        const int fmu_id = port->links[0].fmu_id;
        const fmu_vr_t fmu_vr = port->links[0].fmu_vr;

        if (fmu_id < 0) {
            values[i] = container->clocks.locals[fmu_vr];
        } else {
            if (cache_sync_fmu_now(container, (unsigned long)fmu_id, false) != FMU_STATUS_OK) /* read after write */
                return fmi3Error;
            const fmu_t *fmu = &container->fmu[fmu_id];

            fmu_status_t status = fmuGetClock(fmu, &fmu_vr, 1, &values[i]);
            if (status != FMU_STATUS_OK) {
                LOGGER_ERROR("Container: FMU '%s' failed to get the clock %d.", fmu->name, fmu_vr);
                return fmi3Error;
            }
        }
    }

    return fmi3OK;
}

#undef FMI_GETTER


/* The values set by the importer go to the cache of the port: the embedded FMUs get them when they are synchronized
   (cache_sync_fmu); the local variables are written now, or after the pending step. */
#define FMI_SETTER(type, fmi_type)                                                                                      \
fmi3Status fmi3Set ## fmi_type (fmi3Instance instance, const fmi3ValueReference valueReferences[],                      \
    size_t nValueReferences, const fmi3 ## fmi_type value[], size_t nValues) {                                          \
                                                                                                                        \
    container_t* container = (container_t*)instance;                                                                    \
    const logger_t *logger = &container->logger;                                                                        \
    size_t value_index = 0;                                                                                             \
                                                                                                                        \
    for (size_t i = 0; i < nValueReferences; i += 1) {                                                                  \
        const uint32_t local_vr = valueReferences[i] & 0xFFFFFF;                                                        \
        container_port_t *port = &container-> type .ports [local_vr];                                                   \
        const int write_locals = cache_set_ ## type(container, port, &value[value_index], port->dimension);             \
        if (write_locals < 0)                                                                                           \
            return fmi3Error;                                                                                           \
        for(unsigned int j = 0; j < port->nb && write_locals > 0; j += 1) {                                             \
            const fmu_vr_t fmu_vr = port->links[j].fmu_vr;                                                              \
            if ((long)port->links[j].fmu_id >= 0)                                                                       \
                continue;                                                                                               \
            if (fmu_vr + port->dimension > container-> type .nb_locals) {                                               \
                LOGGER_ERROR("Container: cannot set the " #fmi_type " %d: out of bounds.", fmu_vr);                     \
                return fmi3Error;                                                                                       \
            }                                                                                                           \
            for(size_t k = 0; k < port->dimension; k += 1)                                                              \
                container-> type .locals [fmu_vr + k] = value[value_index + k];                                         \
        }                                                                                                               \
        value_index += port->dimension;                                                                                 \
    }                                                                                                                   \
                                                                                                                        \
    if (value_index != nValues) {                                                                                       \
        LOGGER_ERROR("%s: %zu value(s) expected, called with nValues = %zu.",                                           \
            __func__, value_index, nValues);                                                                            \
        return fmi3Error;                                                                                               \
    }                                                                                                                   \
    return fmi3OK;                                                                                                      \
}

FMI_SETTER(reals64,     Float64)
FMI_SETTER(reals32,     Float32)
FMI_SETTER(integers8,   Int8)
FMI_SETTER(uintegers8,  UInt8)
FMI_SETTER(integers16,  Int16)
FMI_SETTER(uintegers16, UInt16)
FMI_SETTER(integers32,  Int32)
FMI_SETTER(uintegers32, UInt32)
FMI_SETTER(integers64,  Int64)
FMI_SETTER(uintegers64, UInt64)
FMI_SETTER(booleans1,   Boolean)

fmi3Status fmi3SetString(fmi3Instance instance, const fmi3ValueReference valueReferences[],
    size_t nvr, const fmi3String value[], size_t nValues) {
    container_t* container = (container_t*)instance;
    const logger_t *logger = &container->logger;
    size_t value_index = 0;

    for (size_t i = 0; i < nvr; i += 1) {
        const uint32_t vr = valueReferences[i] & 0xFFFFFF;
        container_port_t* port = &container->strings.ports[vr];
        const int write_locals = cache_set_strings(container, port, &value[value_index], port->dimension);
        if (write_locals < 0)
            return fmi3Error;
        for (unsigned int j = 0; j < port->nb && write_locals > 0; j += 1) {
            const fmu_vr_t fmu_vr = port->links[j].fmu_vr;
            if ((long)port->links[j].fmu_id >= 0)
                continue;
            for(size_t k = 0; k < port->dimension; k += 1) {
                if (fmu_string_copy(&container->strings.locals[fmu_vr + k], value[value_index + k])) {
                    LOGGER_ERROR("Cannot allocate memory for SetString.");
                    return fmi3Error;
                }
            }
        }
        value_index += port->dimension;
    }

    if (value_index != nValues) {   
        LOGGER_ERROR("%s: %zu value(s) expected, called with nValues = %zu.",
            __func__, value_index, nValues);
        return fmi3Error;
    }  
    return fmi3OK;
}


fmi3Status fmi3SetBinary(fmi3Instance instance,
                         const fmi3ValueReference valueReferences[],
                         size_t nValueReferences,
                         const size_t valueSizes[],
                         const fmi3Binary values[],
                         size_t nValues) {
    container_t* container = (container_t*)instance;
    const logger_t *logger = &container->logger;
    size_t value_index = 0;

    for (size_t i = 0; i < nValueReferences; i += 1) {
        const uint32_t vr = valueReferences[i] & 0xFFFFFF;
        container_port_t *port = &container->binaries.ports[vr];
        const int write_locals = cache_set_binaries(container, port, &valueSizes[value_index], &values[value_index],
                                                    port->dimension);
        if (write_locals < 0)
            return fmi3Error;
        for (unsigned int j = 0; j < port->nb && write_locals > 0; j += 1) {
            const fmu_vr_t fmu_vr = port->links[j].fmu_vr;
            if ((long)port->links[j].fmu_id >= 0)
                continue;
            for(size_t k = 0; k < port->dimension; k += 1) {
                if (fmu_binary_copy(&container->binaries.locals[fmu_vr + k], values[value_index + k],
                                    valueSizes[value_index + k])) {
                    LOGGER_ERROR("Cannot allocate memory for SetBinary.");
                    return fmi3Error;
                }
            }
        }
        value_index += port->dimension;
    }

    if (value_index != nValues) {   
        LOGGER_ERROR("%s: %zu value(s) expected, called with nValues = %zu.",
            __func__, value_index, nValues);
        return fmi3Error;
    }  
    return fmi3OK;
}


fmi3Status fmi3SetClock(fmi3Instance instance,
                        const fmi3ValueReference valueReferences[],
                        size_t nValueReferences,
                        const fmi3Clock values[]) {
    container_t* container = (container_t*)instance;
    const logger_t *logger = &container->logger;

    for (size_t i = 0; i < nValueReferences; i += 1) {
        const uint32_t vr = valueReferences[i] & 0xFFFFFF;
        const container_port_t *port = &container->clocks.ports[vr];

        for (unsigned int j = 0; j < port->nb; j += 1) {
            const int fmu_id = port->links[j].fmu_id;

            if (fmu_id < 0) {
                container->clocks.locals[vr] = values[i];
            } else {
                const fmu_vr_t fmu_vr = port->links[j].fmu_vr;
                const fmu_t *fmu = &container->fmu[fmu_id];

                fmu_status_t status = fmuSetClock(fmu, &fmu_vr, 1, &values[i]);
                if (status != FMU_STATUS_OK) {
                    LOGGER_ERROR("Container: FMU '%s' failed to set the clock %d.", fmu->name, fmu_vr);
                    return fmi3Error;
                }
            }
        }
    }

    return fmi3OK;
}

#undef FMI_SETTER


fmi3Status fmi3GetNumberOfVariableDependencies(fmi3Instance instance,
                                               fmi3ValueReference valueReference,
                                               size_t* nDependencies) {
    (void)instance; /* unused parameter */
    (void)valueReference; /* unused parameter */
    (void)nDependencies; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetVariableDependencies(fmi3Instance instance,
                                       fmi3ValueReference dependent,
                                       size_t elementIndicesOfDependent[],
                                       fmi3ValueReference independents[],
                                       size_t elementIndicesOfIndependents[],
                                       fmi3DependencyKind dependencyKinds[],
                                       size_t nDependencies) {
    (void)instance; /* unused parameter */
    (void)dependent; /* unused parameter */
    (void)elementIndicesOfDependent; /* unused parameter */
    (void)independents; /* unused parameter */
    (void)elementIndicesOfIndependents; /* unused parameter */
    (void)dependencyKinds; /* unused parameter */
    (void)nDependencies; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetFMUState(fmi3Instance instance, fmi3FMUState* FMUState) {
    (void)instance; /* unused parameter */
    (void)FMUState; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SetFMUState(fmi3Instance instance, fmi3FMUState  FMUState) {
    (void)instance; /* unused parameter */
    (void)FMUState; /* unused parameter */

    __NOT_IMPLEMENTED__
}

fmi3Status fmi3FreeFMUState(fmi3Instance instance, fmi3FMUState* FMUState) {
    (void)instance; /* unused parameter */
    (void)FMUState; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SerializedFMUStateSize(fmi3Instance instance,
                                      fmi3FMUState FMUState,
                                      size_t* size) {
    (void)instance; /* unused parameter */
    (void)FMUState; /* unused parameter */
    (void)size; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SerializeFMUState(fmi3Instance instance,
                                 fmi3FMUState FMUState,
                                 fmi3Byte serializedState[],
                                 size_t size) {
    (void)instance; /* unused parameter */
    (void)FMUState; /* unused parameter */
    (void)serializedState; /* unused parameter */
    (void)size; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3DeserializeFMUState(fmi3Instance instance,
                                   const fmi3Byte serializedState[],
                                   size_t size,
                                   fmi3FMUState* FMUState) {
    (void)instance; /* unused parameter */
    (void)serializedState; /* unused parameter */
    (void)size; /* unused parameter */
    (void)FMUState; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetDirectionalDerivative(fmi3Instance instance,
                                        const fmi3ValueReference unknowns[],
                                        size_t nUnknowns,
                                        const fmi3ValueReference knowns[],
                                        size_t nKnowns,
                                        const fmi3Float64 seed[],
                                        size_t nSeed,
                                        fmi3Float64 sensitivity[],
                                        size_t nSensitivity) {
    (void)instance; /* unused parameter */
    (void)unknowns; /* unused parameter */
    (void)nUnknowns; /* unused parameter */
    (void)knowns; /* unused parameter */
    (void)nKnowns; /* unused parameter */
    (void)seed; /* unused parameter */
    (void)nSeed; /* unused parameter */
    (void)sensitivity; /* unused parameter */
    (void)nSensitivity; /* unused parameter */  
    
    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetAdjointDerivative(fmi3Instance instance,
                                    const fmi3ValueReference unknowns[],
                                    size_t nUnknowns,
                                    const fmi3ValueReference knowns[],
                                    size_t nKnowns,
                                    const fmi3Float64 seed[],
                                    size_t nSeed,
                                    fmi3Float64 sensitivity[],
                                    size_t nSensitivity) {
    (void)instance; /* unused parameter */
    (void)unknowns; /* unused parameter */
    (void)nUnknowns; /* unused parameter */
    (void)knowns; /* unused parameter */
    (void)nKnowns; /* unused parameter */
    (void)seed; /* unused parameter */
    (void)nSeed; /* unused parameter */
    (void)sensitivity; /* unused parameter */
    (void)nSensitivity; /* unused parameter */

    __NOT_IMPLEMENTED__
}


/* The embedded FMUs with structural parameters set by the container follow its Configuration Mode. */
fmi3Status fmi3EnterConfigurationMode(fmi3Instance instance) {
    container_t* container = (container_t*)instance;

    ASSERT_CONTAINER_STATE(container, CONTAINER_STATE_INSTANTIATED);

    if (container_enter_configuration_mode(container) != FMU_STATUS_OK)
        return fmi3Error;

    container->state = CONTAINER_STATE_CONFIGURATION_MODE;

    return fmi3OK;
}


fmi3Status fmi3ExitConfigurationMode(fmi3Instance instance) {
    container_t* container = (container_t*)instance;

    ASSERT_CONTAINER_STATE(container, CONTAINER_STATE_CONFIGURATION_MODE);

    if (container_exit_configuration_mode(container) != FMU_STATUS_OK)
        return fmi3Error;

    container->state = CONTAINER_STATE_INSTANTIATED;

    return fmi3OK;
}


fmi3Status fmi3GetIntervalDecimal(fmi3Instance instance,
                                  const fmi3ValueReference valueReferences[],
                                  size_t nValueReferences,
                                  fmi3Float64 intervals[],
                                  fmi3IntervalQualifier qualifiers[]) {
    container_t* container = (container_t*)instance;
    const logger_t *logger = &container->logger;
    fmu_status_t status;

    for (size_t i = 0; i < nValueReferences; i += 1) {
        const uint32_t vr = valueReferences[i] & 0xFFFFFF;
        const container_port_t* port = &container->clocks.ports[vr];
        const int fmu_id = port->links[0].fmu_id;

        if (fmu_id < 0) {
            LOGGER_ERROR("GetIntervalDecimal is not available for the clock %d.", valueReferences[i]);
            return fmi3Error;
        }
        else {
            const fmu_vr_t fmu_vr = port->links[0].fmu_vr;
            const fmu_t* fmu = &container->fmu[fmu_id];

            status = fmuGetIntervalDecimal(fmu, &fmu_vr, 1, &intervals[i], (int *)&qualifiers[i]);
            if (status != FMU_STATUS_OK)
                return fmi3Error;
        }
    }

    return fmi3OK;
}


fmi3Status fmi3GetIntervalFraction(fmi3Instance instance,
                                   const fmi3ValueReference valueReferences[],
                                   size_t nValueReferences,
                                   fmi3UInt64 counters[],
                                   fmi3UInt64 resolutions[],
                                   fmi3IntervalQualifier qualifiers[]) {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)counters; /* unused parameter */
    (void)resolutions; /* unused parameter */
    (void)qualifiers; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetShiftDecimal(fmi3Instance instance,
                               const fmi3ValueReference valueReferences[],
                               size_t nValueReferences,
                               fmi3Float64 shifts[]) {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)shifts; /* unused parameter */
    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetShiftFraction(fmi3Instance instance,
                                const fmi3ValueReference valueReferences[],
                                size_t nValueReferences,
                                fmi3UInt64 counters[],
                                fmi3UInt64 resolutions[]) {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)counters; /* unused parameter */
    (void)resolutions; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SetIntervalDecimal(fmi3Instance instance,
                                  const fmi3ValueReference valueReferences[],
                                  size_t nValueReferences,
                                  const fmi3Float64 intervals[]) {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)intervals; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SetIntervalFraction(fmi3Instance instance,
                                   const fmi3ValueReference valueReferences[],
                                   size_t nValueReferences,
                                   const fmi3UInt64 counters[],
                                   const fmi3UInt64 resolutions[]) {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)counters; /* unused parameter */
    (void)resolutions; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SetShiftDecimal(fmi3Instance instance,
                               const fmi3ValueReference valueReferences[],
                               size_t nValueReferences,
                               const fmi3Float64 shifts[]) {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)shifts; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SetShiftFraction(fmi3Instance instance,
                                const fmi3ValueReference valueReferences[],
                                size_t nValueReferences,
                                const fmi3UInt64 counters[],
                                const fmi3UInt64 resolutions[]) {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)counters; /* unused parameter */
    (void)resolutions; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3EvaluateDiscreteStates(fmi3Instance instance) {
    (void)instance; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3UpdateDiscreteStates(fmi3Instance instance,
                                    fmi3Boolean* discreteStatesNeedUpdate,
                                    fmi3Boolean* terminateSimulation,
                                    fmi3Boolean* nominalsOfContinuousStatesChanged,
                                    fmi3Boolean* valuesOfContinuousStatesChanged,
                                    fmi3Boolean* nextEventTimeDefined,
                                    fmi3Float64* nextEventTime) {
    (void)discreteStatesNeedUpdate; /* unused parameter */
    (void)nominalsOfContinuousStatesChanged; /* unused parameter */
    (void)valuesOfContinuousStatesChanged; /* unused parameter */
    (void)nextEventTimeDefined; /* unused parameter */
    (void)nextEventTime; /* unused parameter */
    
    /* Container has no discrete mode */
    container_t* container = (container_t*)instance;
    *discreteStatesNeedUpdate = false;
    *terminateSimulation = container->terminate_requested;
    *nominalsOfContinuousStatesChanged = false;
    *valuesOfContinuousStatesChanged = false;
    *nextEventTimeDefined = false;
    *nextEventTime = 0.0;

    return fmi3OK;
}

/*----------------------------------------------------------------------------
          F M I 3   F U N C T I O N S   ( C O S I M U L A T I O N )
----------------------------------------------------------------------------*/
 
fmi3Status fmi3EnterStepMode(fmi3Instance instance)  {
    container_t* container = (container_t*)instance;

    ASSERT_CONTAINER_STATE(container, CONTAINER_STATE_EVENT_MODE);
    
    if (container_enter_step_mode(container) != FMU_STATUS_OK)
       return fmi3Error;
    
    container->state = CONTAINER_STATE_STEP_MODE;

    return fmi3OK;
}


fmi3Status fmi3GetOutputDerivatives(fmi3Instance instance,
                                    const fmi3ValueReference valueReferences[],
                                    size_t nValueReferences,
                                    const fmi3Int32 orders[],
                                    fmi3Float64 values[],
                                    size_t nValues)  {
    (void)instance; /* unused parameter */
    (void)valueReferences; /* unused parameter */
    (void)nValueReferences; /* unused parameter */
    (void)orders; /* unused parameter */
    (void)values; /* unused parameter */
    (void)nValues; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3DoStep(fmi3Instance instance,
                      fmi3Float64 currentCommunicationPoint,
                      fmi3Float64 communicationStepSize,
                      fmi3Boolean noSetFMUStatePriorToCurrentPoint,
                      fmi3Boolean* eventHandlingNeeded,
                      fmi3Boolean* terminateSimulation,
                      fmi3Boolean* earlyReturn,
                      fmi3Float64* lastSuccessfulTime) {
    (void)noSetFMUStatePriorToCurrentPoint; /* unused parameter */

    container_t* container = (container_t*)instance;


    *earlyReturn = false;
    *eventHandlingNeeded = false;   /* Events cannot pass through container boundary */

    ASSERT_CONTAINER_STATE(container, CONTAINER_STATE_STEP_MODE);

    const fmu_status_t status = container_do_step(container, currentCommunicationPoint, communicationStepSize);
    datalog_flush(container->datalog);                  /* the rows before an error too */
    if (status != FMU_STATUS_OK)
        return fmi3Error;

    *lastSuccessfulTime = container->reals64.locals[0];
    *terminateSimulation = container->terminate_requested;

    return fmi3OK;
}


/*----------------------------------------------------------------------------
          F M I 3   F U N C T I O N S   ( M O D E L E X C H A N G E )
----------------------------------------------------------------------------*/

fmi3Instance fmi3InstantiateModelExchange(
    fmi3String                 instanceName,
    fmi3String                 instantiationToken,
    fmi3String                 resourcePath,
    fmi3Boolean                visible,
    fmi3Boolean                loggingOn,
    fmi3InstanceEnvironment    instanceEnvironment,
    fmi3LogMessageCallback     logMessage) {
    (void)instanceName; /* unused parameter */
    (void)instantiationToken; /* unused parameter */
    (void)resourcePath; /* unused parameter */
    (void)visible; /* unused parameter */
    (void)loggingOn; /* unused parameter */
    (void)instanceEnvironment; /* unused parameter */
    (void)logMessage; /* unused parameter */

    return NULL;
}


fmi3Status fmi3EnterContinuousTimeMode(fmi3Instance instance) {
    (void)instance; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3CompletedIntegratorStep(fmi3Instance instance,
                                       fmi3Boolean  noSetFMUStatePriorToCurrentPoint,
                                       fmi3Boolean* enterEventMode,
                                       fmi3Boolean* terminateSimulation) {
    (void)instance; /* unused parameter */
    (void)noSetFMUStatePriorToCurrentPoint; /* unused parameter */
    (void)enterEventMode; /* unused parameter */
    (void)terminateSimulation; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SetTime(fmi3Instance instance, fmi3Float64 time) {
    (void)instance; /* unused parameter */
    (void)time; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3SetContinuousStates(fmi3Instance instance,
                                   const fmi3Float64 continuousStates[],
                                   size_t nContinuousStates) {
    (void)instance; /* unused parameter */
    (void)continuousStates; /* unused parameter */
    (void)nContinuousStates; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetContinuousStateDerivatives(fmi3Instance instance,
                                             fmi3Float64 derivatives[],
                                            size_t nContinuousStates) {
    (void)instance; /* unused parameter */
    (void)derivatives; /* unused parameter */
    (void)nContinuousStates; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetEventIndicators(fmi3Instance instance,
                                  fmi3Float64 eventIndicators[],
                                  size_t nEventIndicators) {
    (void)instance; /* unused parameter */
    (void)eventIndicators; /* unused parameter */
    (void)nEventIndicators; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetContinuousStates(fmi3Instance instance,
                                   fmi3Float64 continuousStates[],
                                   size_t nContinuousStates)  {
    (void)instance; /* unused parameter */
    (void)continuousStates; /* unused parameter */
    (void)nContinuousStates; /* unused parameter */

    __NOT_IMPLEMENTED__
}


fmi3Status fmi3GetNominalsOfContinuousStates(fmi3Instance instance,
                                             fmi3Float64 nominals[],
                                             size_t nContinuousStates) {
    (void)instance; /* unused parameter */
    (void)nominals; /* unused parameter */
    (void)nContinuousStates; /* unused parameter */

    __NOT_IMPLEMENTED__
}



fmi3Status fmi3GetNumberOfEventIndicators(fmi3Instance instance,
                                          size_t* nEventIndicators)  {
    (void)instance; /* unused parameter */
    (void)nEventIndicators; /* unused parameter */

    __NOT_IMPLEMENTED__
}



fmi3Status fmi3GetNumberOfContinuousStates(fmi3Instance instance,
                                           size_t* nContinuousStates) {
    (void)instance; /* unused parameter */
    (void)nContinuousStates; /* unused parameter */

    __NOT_IMPLEMENTED__
}


/*----------------------------------------------------------------------------
    F M I 3   F U N C T I O N S   ( S C H E D U L E D   E X E C U T I O N )
----------------------------------------------------------------------------*/

fmi3Instance fmi3InstantiateScheduledExecution(
    fmi3String                     instanceName,
    fmi3String                     instantiationToken,
    fmi3String                     resourcePath,
    fmi3Boolean                    visible,
    fmi3Boolean                    loggingOn,
    fmi3InstanceEnvironment        instanceEnvironment,
    fmi3LogMessageCallback         logMessage,
    fmi3ClockUpdateCallback        clockUpdate,
    fmi3LockPreemptionCallback     lockPreemption,
    fmi3UnlockPreemptionCallback   unlockPreemption) {
    (void)instanceName; /* unused parameter */
    (void)instantiationToken; /* unused parameter */
    (void)resourcePath; /* unused parameter */
    (void)visible; /* unused parameter */
    (void)loggingOn; /* unused parameter */
    (void)instanceEnvironment; /* unused parameter */
    (void)logMessage; /* unused parameter */
    (void)clockUpdate; /* unused parameter */
    (void)lockPreemption; /* unused parameter */
    (void)unlockPreemption; /* unused parameter */
    return NULL;
}

fmi3Status fmi3ActivateModelPartition(fmi3Instance instance,
                                      fmi3ValueReference clockReference,
                                      fmi3Float64 activationTime) {
    (void)instance; /* unused parameter */
    (void)clockReference; /* unused parameter */
    (void)activationTime; /* unused parameter */
    
    __NOT_IMPLEMENTED__
}
