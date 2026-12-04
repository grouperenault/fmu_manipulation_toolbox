#ifndef FMU_H
#   define FMU_H

#	ifdef __cplusplus
extern "C" {
#	endif

#   include "fmi2Functions.h"
#   include "fmi3Functions.h"
#   include "library.h"
#   include "profile.h"
#   include "thread.h"


/*----------------------------------------------------------------------------
                     F O R _ A L L _ N U M E R I C _ T Y P E S
----------------------------------------------------------------------------*/

/*
 * X-macro: lists all numeric types (field name, FMI type suffix, C type).
 * Expand with: FOR_ALL_NUMERIC_TYPES(MACRO) where MACRO(variable, fmi_type, c_type)
 * Each expansion of MACRO must be a complete statement or declaration: no
 * separator is inserted between the expansions.
 */
#define FOR_ALL_NUMERIC_TYPES(X)                                                                    \
    X(reals64,     Real64,     double)                                                              \
    X(reals32,     Real32,     float)                                                               \
    X(integers8,   Integer8,   int8_t)                                                              \
    X(uintegers8,  UInteger8,  uint8_t)                                                             \
    X(integers16,  Integer16,  int16_t)                                                             \
    X(uintegers16, UInteger16, uint16_t)                                                            \
    X(integers32,  Integer32,  int32_t)                                                             \
    X(uintegers32, UInteger32, uint32_t)                                                            \
    X(integers64,  Integer64,  int64_t)                                                             \
    X(uintegers64, UInteger64, uint64_t)                                                            \
    X(booleans,    Boolean,    int)                                                                 \
    X(booleans1,   Boolean1,   bool)


/*----------------------------------------------------------------------------
                            F M U _ V R _ T
----------------------------------------------------------------------------*/

typedef unsigned int fmu_vr_t;


/*----------------------------------------------------------------------------
                   F M U _ T R A N S L A T I O N _ T
----------------------------------------------------------------------------*/

typedef struct {
	fmu_vr_t                    vr;
	fmu_vr_t                    fmu_vr;
    unsigned int                dimension;
} fmu_translation_t;


/*----------------------------------------------------------------------------
              F M U _ T R A N S L A T I O N _ L I S T _ T
----------------------------------------------------------------------------*/

typedef struct {
	unsigned long               nb;
	fmu_translation_t			*translations;
} fmu_translation_list_t;


/*----------------------------------------------------------------------------
                F M U _ T R A N S L A T I O N _ P O R T _ T
----------------------------------------------------------------------------*/

typedef struct {
	fmu_translation_list_t		in;
	fmu_translation_list_t		out;
} fmu_translation_port_t;


/*----------------------------------------------------------------------------
                      F M U _ C L O C K E D _ P O R T _ T
----------------------------------------------------------------------------*/

typedef struct {
    fmu_vr_t                    clock_vr;   /* local */
    fmu_translation_list_t      translations_list;
} fmu_clocked_port_t;


/*----------------------------------------------------------------------------
                 F M U _ C L O C K E D _ P O R T _ L I S T _ T
----------------------------------------------------------------------------*/

typedef struct {
    unsigned long               nb_in;
    fmu_clocked_port_t          *in;
    unsigned long               nb_out;
    fmu_clocked_port_t          *out;
} fmu_clocked_port_list_t;


/*----------------------------------------------------------------------------
                          F M U _ S T A R T _ xxx _ T
----------------------------------------------------------------------------*/

#define DECLARE_START_TYPE(variable, fmi_type, c_type)                     \
typedef struct {                                                           \
    unsigned long               nb;                                        \
    struct {                                                               \
        fmu_vr_t                vr;                                        \
        unsigned int            dimension;  /* number of values (array) */ \
        int                     reset;                                     \
        c_type                  *value;                                    \
    } *start_values;                                                       \
} fmu_start_ ## variable ## _t;

FOR_ALL_NUMERIC_TYPES(DECLARE_START_TYPE)
DECLARE_START_TYPE(strings, String, const char *)

#undef DECLARE_START_TYPE


/*----------------------------------------------------------------------------
                              F M U _ I O _ T
----------------------------------------------------------------------------*/

typedef struct {
	fmu_translation_port_t		reals64;
    fmu_translation_port_t		reals32;
    fmu_translation_port_t		integers8;
	fmu_translation_port_t		uintegers8;
    fmu_translation_port_t		integers16;
	fmu_translation_port_t		uintegers16;
    fmu_translation_port_t		integers32;
	fmu_translation_port_t		uintegers32;
    fmu_translation_port_t		integers64;
	fmu_translation_port_t		uintegers64;
	fmu_translation_port_t		booleans;
	fmu_translation_port_t		booleans1;
	fmu_translation_port_t		strings;
    fmu_translation_port_t		binaries;
    fmu_translation_port_t		clocks;

    fmu_clocked_port_list_t     clocked_reals64;
    fmu_clocked_port_list_t		clocked_reals32;
    fmu_clocked_port_list_t		clocked_integers8;
	fmu_clocked_port_list_t		clocked_uintegers8;
    fmu_clocked_port_list_t		clocked_integers16;
	fmu_clocked_port_list_t		clocked_uintegers16;
    fmu_clocked_port_list_t		clocked_integers32;
	fmu_clocked_port_list_t		clocked_uintegers32;
    fmu_clocked_port_list_t		clocked_integers64;
	fmu_clocked_port_list_t		clocked_uintegers64;
	fmu_clocked_port_list_t		clocked_booleans;
	fmu_clocked_port_list_t		clocked_booleans1;
	fmu_clocked_port_list_t		clocked_strings;
    fmu_clocked_port_list_t		clocked_binaries;

    double                      *start_values_reals64;
    float                       *start_values_reals32;
    int8_t                      *start_values_integers8;
    uint8_t                     *start_values_uintegers8;
    int16_t                     *start_values_integers16;
    uint16_t                    *start_values_uintegers16;
    int32_t                     *start_values_integers32;
    uint32_t                    *start_values_uintegers32;
    int64_t                     *start_values_integers64;
    uint64_t                    *start_values_uintegers64;
    int                         *start_values_booleans;
    bool                        *start_values_booleans1;
    const char                  **start_values_strings;
    unsigned long               nb_start_values_strings;    /* size of start_values_strings */
    fmu_start_reals64_t         start_reals64;
    fmu_start_reals32_t         start_reals32;
    fmu_start_integers8_t       start_integers8;
    fmu_start_uintegers8_t      start_uintegers8;
    fmu_start_integers16_t      start_integers16;
    fmu_start_uintegers16_t     start_uintegers16;
    fmu_start_integers32_t      start_integers32;
    fmu_start_uintegers32_t     start_uintegers32;
    fmu_start_integers64_t      start_integers64;
    fmu_start_uintegers64_t     start_uintegers64;
    fmu_start_booleans_t        start_booleans;
    fmu_start_booleans1_t       start_booleans1;
    fmu_start_strings_t         start_strings;
} fmu_io_t;


/*----------------------------------------------------------------------------
                            F M U _ B I N A R Y _ T
----------------------------------------------------------------------------*/

/* A binary and a string keep their capacity (max_size): a new value that fits is copied without allocation (see
   fmu_binary_copy, fmu_string_copy). */
typedef struct {
    uint8_t     *data;
    size_t      size;
    size_t      max_size;
} fmu_binary_t;


/*----------------------------------------------------------------------------
                            F M U _ S T R I N G _ T
----------------------------------------------------------------------------*/

typedef struct {
    char        *data;      /* never NULL once set */
    size_t      max_size;
} fmu_string_t;


/*----------------------------------------------------------------------------
                             F M U _ K I N D _ T
----------------------------------------------------------------------------*/
typedef enum {
    FMU_KIND_CS = 0,
    FMU_KIND_ME = 1
} fmu_kind_t;


/*----------------------------------------------------------------------------
                         F M U _ I N T E R F A C E _ T
----------------------------------------------------------------------------*/
typedef union {
#	define DECLARE_FMI_FUNCTION(x) x ## TYPE *x
    struct {
        DECLARE_FMI_FUNCTION(fmi2GetTypesPlatform);
        DECLARE_FMI_FUNCTION(fmi2GetVersion);
        DECLARE_FMI_FUNCTION(fmi2SetDebugLogging);
        DECLARE_FMI_FUNCTION(fmi2Instantiate);
        DECLARE_FMI_FUNCTION(fmi2FreeInstance);
        DECLARE_FMI_FUNCTION(fmi2SetupExperiment);
        DECLARE_FMI_FUNCTION(fmi2EnterInitializationMode);
        DECLARE_FMI_FUNCTION(fmi2ExitInitializationMode);
        DECLARE_FMI_FUNCTION(fmi2Terminate);
        DECLARE_FMI_FUNCTION(fmi2Reset);
        DECLARE_FMI_FUNCTION(fmi2GetReal);
        DECLARE_FMI_FUNCTION(fmi2GetInteger);
        DECLARE_FMI_FUNCTION(fmi2GetBoolean);
        DECLARE_FMI_FUNCTION(fmi2GetString);
        DECLARE_FMI_FUNCTION(fmi2SetReal);
        DECLARE_FMI_FUNCTION(fmi2SetInteger);
        DECLARE_FMI_FUNCTION(fmi2SetBoolean);
        DECLARE_FMI_FUNCTION(fmi2SetString);
        DECLARE_FMI_FUNCTION(fmi2GetFMUstate);
        DECLARE_FMI_FUNCTION(fmi2SetFMUstate);
        DECLARE_FMI_FUNCTION(fmi2FreeFMUstate);
        DECLARE_FMI_FUNCTION(fmi2SerializedFMUstateSize);
        DECLARE_FMI_FUNCTION(fmi2SerializeFMUstate);
        DECLARE_FMI_FUNCTION(fmi2DeSerializeFMUstate);
        DECLARE_FMI_FUNCTION(fmi2GetDirectionalDerivative);
        /* Co-Simulation */
        DECLARE_FMI_FUNCTION(fmi2SetRealInputDerivatives);
        DECLARE_FMI_FUNCTION(fmi2GetRealOutputDerivatives);
        DECLARE_FMI_FUNCTION(fmi2DoStep);
        DECLARE_FMI_FUNCTION(fmi2CancelStep);
        DECLARE_FMI_FUNCTION(fmi2GetStatus);
        DECLARE_FMI_FUNCTION(fmi2GetRealStatus);
        DECLARE_FMI_FUNCTION(fmi2GetIntegerStatus);
        DECLARE_FMI_FUNCTION(fmi2GetBooleanStatus);
        DECLARE_FMI_FUNCTION(fmi2GetStringStatus);
        /* Model Exchange */
        DECLARE_FMI_FUNCTION(fmi2EnterEventMode);
        DECLARE_FMI_FUNCTION(fmi2NewDiscreteStates);
        DECLARE_FMI_FUNCTION(fmi2EnterContinuousTimeMode);
        DECLARE_FMI_FUNCTION(fmi2CompletedIntegratorStep);
        DECLARE_FMI_FUNCTION(fmi2SetTime);
        DECLARE_FMI_FUNCTION(fmi2SetContinuousStates);
        DECLARE_FMI_FUNCTION(fmi2GetDerivatives);
        DECLARE_FMI_FUNCTION(fmi2GetEventIndicators);
        DECLARE_FMI_FUNCTION(fmi2GetContinuousStates);
        DECLARE_FMI_FUNCTION(fmi2GetNominalsOfContinuousStates);
    } version_2;
    struct {
        DECLARE_FMI_FUNCTION(fmi3GetVersion);
        DECLARE_FMI_FUNCTION(fmi3SetDebugLogging);
        DECLARE_FMI_FUNCTION(fmi3FreeInstance);
        DECLARE_FMI_FUNCTION(fmi3EnterInitializationMode);
        DECLARE_FMI_FUNCTION(fmi3ExitInitializationMode);
        DECLARE_FMI_FUNCTION(fmi3EnterEventMode);
        DECLARE_FMI_FUNCTION(fmi3Terminate);
        DECLARE_FMI_FUNCTION(fmi3Reset);
        DECLARE_FMI_FUNCTION(fmi3GetFloat32);
        DECLARE_FMI_FUNCTION(fmi3GetFloat64);
        DECLARE_FMI_FUNCTION(fmi3GetInt8);
        DECLARE_FMI_FUNCTION(fmi3GetUInt8);
        DECLARE_FMI_FUNCTION(fmi3GetInt16);        
        DECLARE_FMI_FUNCTION(fmi3GetUInt16);
        DECLARE_FMI_FUNCTION(fmi3GetInt32);
        DECLARE_FMI_FUNCTION(fmi3GetUInt32);
        DECLARE_FMI_FUNCTION(fmi3GetInt64);        
        DECLARE_FMI_FUNCTION(fmi3GetUInt64);
        DECLARE_FMI_FUNCTION(fmi3GetBoolean);
        DECLARE_FMI_FUNCTION(fmi3GetString);
        DECLARE_FMI_FUNCTION(fmi3GetBinary);
        DECLARE_FMI_FUNCTION(fmi3GetClock);
        DECLARE_FMI_FUNCTION(fmi3SetFloat32);
        DECLARE_FMI_FUNCTION(fmi3SetFloat64);
        DECLARE_FMI_FUNCTION(fmi3SetInt8);
        DECLARE_FMI_FUNCTION(fmi3SetUInt8);
        DECLARE_FMI_FUNCTION(fmi3SetInt16);        
        DECLARE_FMI_FUNCTION(fmi3SetUInt16);
        DECLARE_FMI_FUNCTION(fmi3SetInt32);
        DECLARE_FMI_FUNCTION(fmi3SetUInt32);
        DECLARE_FMI_FUNCTION(fmi3SetInt64);        
        DECLARE_FMI_FUNCTION(fmi3SetUInt64);
        DECLARE_FMI_FUNCTION(fmi3SetBoolean);
        DECLARE_FMI_FUNCTION(fmi3SetString);
        DECLARE_FMI_FUNCTION(fmi3SetBinary);
        DECLARE_FMI_FUNCTION(fmi3SetClock);
        DECLARE_FMI_FUNCTION(fmi3GetNumberOfVariableDependencies);
        DECLARE_FMI_FUNCTION(fmi3GetVariableDependencies);
        DECLARE_FMI_FUNCTION(fmi3GetFMUState);
        DECLARE_FMI_FUNCTION(fmi3SetFMUState);
        DECLARE_FMI_FUNCTION(fmi3FreeFMUState);
        DECLARE_FMI_FUNCTION(fmi3SerializedFMUStateSize);
        DECLARE_FMI_FUNCTION(fmi3SerializeFMUState);
        DECLARE_FMI_FUNCTION(fmi3DeserializeFMUState);
        DECLARE_FMI_FUNCTION(fmi3GetDirectionalDerivative);
        DECLARE_FMI_FUNCTION(fmi3GetAdjointDerivative);
        DECLARE_FMI_FUNCTION(fmi3EnterConfigurationMode);
        DECLARE_FMI_FUNCTION(fmi3ExitConfigurationMode);
        DECLARE_FMI_FUNCTION(fmi3GetIntervalDecimal);
        DECLARE_FMI_FUNCTION(fmi3GetIntervalFraction);
        DECLARE_FMI_FUNCTION(fmi3GetShiftDecimal);
        DECLARE_FMI_FUNCTION(fmi3GetShiftFraction);
        DECLARE_FMI_FUNCTION(fmi3SetIntervalDecimal);
        DECLARE_FMI_FUNCTION(fmi3SetIntervalFraction);
        DECLARE_FMI_FUNCTION(fmi3SetShiftDecimal);
        DECLARE_FMI_FUNCTION(fmi3SetShiftFraction);
        DECLARE_FMI_FUNCTION(fmi3EvaluateDiscreteStates);
        DECLARE_FMI_FUNCTION(fmi3UpdateDiscreteStates);
        /* Co-Simulation */
        DECLARE_FMI_FUNCTION(fmi3InstantiateCoSimulation);
        DECLARE_FMI_FUNCTION(fmi3EnterStepMode);
        DECLARE_FMI_FUNCTION(fmi3GetOutputDerivatives);
        DECLARE_FMI_FUNCTION(fmi3DoStep);
        /* Scheduled Execution */
        DECLARE_FMI_FUNCTION(fmi3InstantiateScheduledExecution);
        DECLARE_FMI_FUNCTION(fmi3ActivateModelPartition);
        /* Model Exchange */
        DECLARE_FMI_FUNCTION(fmi3InstantiateModelExchange);
        DECLARE_FMI_FUNCTION(fmi3EnterContinuousTimeMode);
        DECLARE_FMI_FUNCTION(fmi3CompletedIntegratorStep);
        DECLARE_FMI_FUNCTION(fmi3SetTime);
        DECLARE_FMI_FUNCTION(fmi3SetContinuousStates);
        DECLARE_FMI_FUNCTION(fmi3GetContinuousStateDerivatives);
        DECLARE_FMI_FUNCTION(fmi3GetEventIndicators);
        DECLARE_FMI_FUNCTION(fmi3GetContinuousStates);
        DECLARE_FMI_FUNCTION(fmi3GetNominalsOfContinuousStates);
        DECLARE_FMI_FUNCTION(fmi3GetNumberOfContinuousStates);
        DECLARE_FMI_FUNCTION(fmi3GetNumberOfEventIndicators);
    } version_3;
} fmu_interface_t;
#	undef DECLARE_FMI_FUNCTION


/*----------------------------------------------------------------------------
                           F M U _ S T A T U S _ T
----------------------------------------------------------------------------*/

typedef enum {
    FMU_STATUS_OK = 0,
    FMU_STATUS_ERROR = 2
} fmu_status_t;


/*----------------------------------------------------------------------------
                           F M U _ V E R S I O N _ T
----------------------------------------------------------------------------*/

typedef enum {
        FMU_2 = 2,
        FMU_3 = 3
} fmu_version_t;


/*----------------------------------------------------------------------------
                                F M U _ T
----------------------------------------------------------------------------*/

#   define FMU_PATH_MAX_LEN 4096
#ifdef __linux__
#   define FMU2_BINDIR      "linux64"
#   define FMU3_BINDIR      "x86_64-linux"
#   define FMU_BIN_SUFFIXE  ".so"
#endif
#ifdef __APPLE__
#   define FMU2_BINDIR      "darwin64"
#   ifdef __aarch64__
#       define FMU3_BINDIR      "aarch64-darwin"
#   else
#       define FMU3_BINDIR      "x86_64-darwin"
#   endif
#   define FMU_BIN_SUFFIXE  ".dylib"
#endif
#ifdef _WIN32
#   if defined(_WIN64) || defined(__amd64__)
#       define FMU2_BINDIR  "win64"
#       define FMU3_BINDIR  "x86_64-windows"
#   else
#       define FMU2_BINDIR  "win32"
#       define FMU3_BINDIR  "x86-windows"
#   endif
#   define FMU_BIN_SUFFIXE  ".dll"
#endif

typedef struct {
    char                        *name; /* based on directory */
    char                        *instance_name; /* <container instance>.<name>: given to fmi*Instantiate() */
    int                         index; /* index of this FMU in container */
	library_t                   library;
	char						resource_dir[FMU_PATH_MAX_LEN];
	char						*guid;
    fmu_version_t               fmi_version;
    void                        *component; /* fmi2Component or fmi3Instance */

	/* Called with fmu->component only (except fmi*Instantiate, which sets it): in the debug mode, the wrappers of the
	   FMI call trace find the FMU from this instance (trace.c), and fail on any other one. */
	fmu_interface_t				fmi_functions;

	fmu_io_t					fmu_io;
	
	fmu_status_t		        status;     /* of the last fmuDoStep (multi-thread mode) */
	profile_t					warmup;		/* fmuDoStep during the warm-up of the multi-thread mode */

    bool                        support_event;
    bool                        need_event_update;

    /* FMI-3 FMU with structural parameters set by the container (<has_configuration_mode> of container.txt):
       they are set in Configuration Mode only, once after each instantiation or reset. */
    bool                        has_configuration_mode;
    bool                        in_configuration_mode;
    bool                        configured;

    /* Next event time announced by the last UpdateDiscreteStates. */
    bool                        have_next_event_time;
    double                      next_event_time;

    fmu_kind_t                  kind;

    /* Offset of `container.<fmu>.reset` in the local storage of booleans (FMI-2 container) or booleans1 (FMI-3
       container), -1 if the FMU is never reset. */
    long                        reset_trigger;
    bool                        reset_pending;  /* reset at the start of the step: trigger cleared at its end */

    profile_t                   *profile;

    struct convert_table_s      *conversions;

	struct container_s			*container;

    /* despite the FMI spec, simulink expects this fmi2CallbackFunctions to live 
     * during all the simulation ! Keep track this structure here.
     */
    fmi2CallbackFunctions       fmi2_callback_functions;
} fmu_t;


/*----------------------------------------------------------------------------
                            P R O T O T Y P E S
----------------------------------------------------------------------------*/

extern fmu_status_t fmu_set_inputs(const fmu_t *fmu);
extern fmu_status_t fmu_set_continuous_inputs(const fmu_t *fmu);
extern fmu_status_t fmu_set_clocks(const fmu_t* fmu);
extern bool fmu_clock_has_inputs(const fmu_t* fmu, unsigned long clock_vr);
extern fmu_status_t fmu_set_clocks_before_outputs(const fmu_t* fmu);
extern fmu_status_t fmu_set_clocks_after_outputs(const fmu_t* fmu);
extern fmu_status_t fmu_set_clocked_inputs(const fmu_t* fmu);
extern fmu_status_t fmu_get_outputs(const fmu_t* fmu);
extern fmu_status_t fmu_get_continuous_outputs(const fmu_t* fmu);
extern fmu_status_t fmu_get_clocked_outputs(const fmu_t* fmu);
/* Copies a value in a string or a binary, reallocated only when it does not fit. 0, or -1 on an allocation failure. */
extern int fmu_string_copy(fmu_string_t *string, const char *value);
extern int fmu_binary_copy(fmu_binary_t *binary, const uint8_t *data, size_t size);
extern fmu_status_t fmuEnterConfigurationMode(fmu_t *fmu);
extern fmu_status_t fmuExitConfigurationMode(fmu_t *fmu);

/* fmu_start_reset_<variable>(fmu, vr): <RESET> of the start value of vr in container.txt (2: structural parameter,
   set in Configuration Mode; 1: set again in Initialization Mode; 0), -1 if vr has no start value. */
#define DECLARE_START_RESET(variable, fmi_type, c_type) \
extern int fmu_start_reset_ ## variable(const fmu_t *fmu, fmu_vr_t vr);
FOR_ALL_NUMERIC_TYPES(DECLARE_START_RESET)
DECLARE_START_RESET(strings, String, const char *)
#undef DECLARE_START_RESET
extern fmu_status_t fmuUpdateDiscreteStates(fmu_t *fmu, bool *discreteStatesNeedUpdate);
extern int fmu_load_from_directory(struct container_s *container, int i,
                                   const char *directory, const char *name,
                                   const char *identifier, const char *guid,
                                   fmu_version_t fmi_version, int support_event,
                                   fmu_kind_t kind);
extern void fmu_unload(fmu_t *fmu);

/* Thin FMI-2/FMI-3 dispatchers for the Model Exchange primitives (used by
   the collective Euler solver in solver.c). They are stateless: state buffers
   are passed in by the solver. */
extern fmu_status_t fmuSetTime(fmu_t *fmu, double t);
extern fmu_status_t fmuSetContinuousStates(fmu_t *fmu, const double *x, size_t nx);
extern fmu_status_t fmuGetContinuousStates(fmu_t *fmu, double *x, size_t nx);
extern fmu_status_t fmuGetContinuousStateDerivatives(fmu_t *fmu, double *dx, size_t nx);
extern fmu_status_t fmuGetEventIndicators(fmu_t *fmu, double *z, size_t nz);
extern fmu_status_t fmuCompletedIntegratorStep(fmu_t *fmu, bool *enter_event_mode);
extern fmu_status_t fmuEnterContinuousTimeMode(fmu_t *fmu);

extern fmu_status_t fmuGetReal64(const fmu_t *fmu, const fmu_vr_t vr[],
                                 size_t nvr, double value[], size_t nvalues);
extern fmu_status_t fmuGetReal32(const fmu_t *fmu, const fmu_vr_t vr[],
                                 size_t nvr, float value[], size_t nvalues);
extern fmu_status_t fmuGetInteger8(const fmu_t *fmu, const fmu_vr_t vr[],
                                   size_t nvr, int8_t value[], size_t nvalues);
extern fmu_status_t fmuGetUInteger8(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, uint8_t value[], size_t nvalues);
extern fmu_status_t fmuGetInteger16(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, int16_t value[], size_t nvalues);
extern fmu_status_t fmuGetUInteger16(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, uint16_t value[], size_t nvalues);
extern fmu_status_t fmuGetInteger32(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, int32_t value[], size_t nvalues);
extern fmu_status_t fmuGetUInteger32(const fmu_t *fmu, const fmu_vr_t vr[],
                                     size_t nvr, uint32_t value[], size_t nvalues);
extern fmu_status_t fmuGetInteger64(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, int64_t value[], size_t nvalues);
extern fmu_status_t fmuGetUInteger64(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, uint64_t value[], size_t nvalues);
extern fmu_status_t fmuGetBoolean(const fmu_t *fmu, const fmu_vr_t vr[],
                                  size_t nvr, int value[], size_t nvalues);
extern fmu_status_t fmuGetBoolean1(const fmu_t *fmu, const fmu_vr_t vr[],
                                  size_t nvr, bool value[], size_t nvalues);
extern fmu_status_t fmuGetString(const fmu_t* fmu, const fmu_vr_t vr[],
                                 size_t nvr, const char *value[], size_t nvalues);
extern fmu_status_t fmuGetBinary(const fmu_t *fmu, const fmu_vr_t vr[],
                                 size_t nvr, size_t size[], const uint8_t *value[], size_t nvalues);
extern fmu_status_t fmuGetClock(const fmu_t* fmu, const fmu_vr_t vr[],
                                 size_t nvr, bool value[]);

extern fmu_status_t fmuSetReal64(const fmu_t *fmu, const fmu_vr_t vr[],
                                 size_t nvr, const double value[], size_t nvalues);
extern fmu_status_t fmuSetReal32(const fmu_t *fmu, const fmu_vr_t vr[],
                                 size_t nvr, const float value[], size_t nvalues);
extern fmu_status_t fmuSetInteger8(const fmu_t *fmu, const fmu_vr_t vr[],
                                   size_t nvr, const int8_t value[], size_t nvalues);
extern fmu_status_t fmuSetUInteger8(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, const uint8_t value[], size_t nvalues);
extern fmu_status_t fmuSetInteger16(const fmu_t *fmu, const fmu_vr_t vr[],
                                   size_t nvr, const int16_t value[], size_t nvalues);
extern fmu_status_t fmuSetUInteger16(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, const uint16_t value[], size_t nvalues);
extern fmu_status_t fmuSetInteger32(const fmu_t *fmu, const fmu_vr_t vr[],
                                   size_t nvr, const int32_t value[], size_t nvalues);
extern fmu_status_t fmuSetUInteger32(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, const uint32_t value[], size_t nvalues);
extern fmu_status_t fmuSetInteger64(const fmu_t *fmu, const fmu_vr_t vr[],
                                   size_t nvr, const int64_t value[], size_t nvalues);
extern fmu_status_t fmuSetUInteger64(const fmu_t *fmu, const fmu_vr_t vr[],
                                    size_t nvr, const uint64_t value[], size_t nvalues);
extern fmu_status_t fmuSetBoolean(const fmu_t *fmu, const fmu_vr_t vr[],
                                  size_t nvr, const int value[], size_t nvalues);
extern fmu_status_t fmuSetBoolean1(const fmu_t *fmu, const fmu_vr_t vr[],
                                  size_t nvr, const bool value[], size_t nvalues);
extern fmu_status_t fmuSetString(const fmu_t* fmu, const fmu_vr_t vr[],
                                 size_t nvr, const char * const value[], size_t nvalues);
extern fmu_status_t fmuSetBinary(const fmu_t* fmu, const fmu_vr_t vr[],
                                 size_t nvr, const size_t size[], const uint8_t * const value[], size_t nvalues);
extern fmu_status_t fmuSetClock(const fmu_t* fmu, const fmu_vr_t vr[],
                                size_t nvr, const bool value[]);
extern fmu_status_t fmuDoStep(fmu_t *fmu, 
                              fmi2Real currentCommunicationPoint, 
                              fmi2Real communicationStepSize);
extern fmu_status_t fmuEnterInitializationMode(const fmu_t *fmu, double start_time);
extern fmu_status_t fmuExitInitializationMode(const fmu_t *fmu);
extern fmu_status_t fmuSetupExperiment(const fmu_t *fmu, double start_time);
extern fmu_status_t fmuInstantiateCoSimulation(fmu_t *fmu, fmi2String instanceName);
extern fmu_status_t fmuInstantiateModelExchange(fmu_t *fmu, fmi2String instanceName);
extern void fmuFreeInstance(const fmu_t *fmu);
extern fmu_status_t fmuTerminate(const fmu_t *fmu);
extern fmu_status_t fmuReset(const fmu_t *fmu);
extern fmu_status_t fmuSetDebugLogging(const fmu_t *fmu, bool on);
extern fmu_status_t fmuGetBooleanStatus(const fmu_t *fmu, const fmi2StatusKind s, fmi2Boolean* value);
extern fmu_status_t fmuGetRealStatus(const fmu_t *fmu, const fmi2StatusKind s, fmi2Real* value);
extern fmu_status_t fmuEnterEventMode(const fmu_t *fmu);
extern fmu_status_t fmuEnterStepMode(const fmu_t *fmu);
extern fmu_status_t fmuGetIntervalDecimal(const fmu_t *fmu, const fmu_vr_t vr[], size_t nvr, 
                                          double *interval, int *qualifier);
extern fmu_status_t fmuGetShiftDecimal(const fmu_t *fmu, const fmu_vr_t vr[], size_t nvr, double *shift);

#	ifdef __cplusplus
}
#	endif
#endif
