#ifndef CONTAINER_H
#define CONTAINER_H

#	ifdef __cplusplus
extern "C" {
#	endif

#include "convert.h"
#include "fmu.h"
#include "library.h"
#include "logger.h"

/* Format version of container.txt: the only one read by the runtime. Must be equal to CONTAINER_TXT_VERSION of
 * fmu_manipulation_toolbox/container/types.py. */
#define CONTAINER_TXT_VERSION		11

/* Multi-thread mode: internal steps of the warm-up, run in the mono-thread parallel mode while the fmuDoStep of each
 * Co-Simulation FMU is timed; then the FMUs whose mean is at least the threshold (<MT_THRESHOLD_US> of container.txt) are
 * stepped by worker threads. */
#define MT_WARMUP					20

/*----------------------------------------------------------------------------
                      C O N T A I N E R _ V R _ T
----------------------------------------------------------------------------*/

typedef struct {
	fmu_vr_t					fmu_vr;
	unsigned long				fmu_id;
	struct  {				                  /* links to an embedded FMU (see cache.h) */
		bool					in_set;		  /* in the set of its FMU */
		int						start_reset;  /* <RESET> of the start value of the variable, -1 if none */
	} cache;
} container_vr_t;


/*----------------------------------------------------------------------------
                      C O N T A I N E R _ P O R T _ T
----------------------------------------------------------------------------*/

/* Port of the container: its interface (dimension, links to the embedded FMUs or to local variables), used by the
   setters, the getters and the clocks, and its cache (values set by the importer, see cache.h). */
typedef struct {
	unsigned long				dimension; /* dimension of variable */
	unsigned long               nb;	 /* number of connected FMU from a container port */
    container_vr_t              *links;
	struct {
		unsigned long			offset;		/* of its values in the cache, CACHE_NONE if no link */
		unsigned long			nb;			/* number of values set by the importer, 0 if none yet */
		bool					has_local;	/* linked to local variables (set by cache_new) */
		bool					deferred;	/* in the set of the ports whose local variables are written after the
											   pending step */
	} cache;
} container_port_t;


/*----------------------------------------------------------------------------
                  C O N T A I N E R _ < T Y P E > _ T
----------------------------------------------------------------------------*/

/* Storages of one type in the container (container-><type>): the local variables (values conveyed from one FMU to
   another, and the variables of the container), and the ports of the container with their links. */
#define DECLARE_STORAGE_TYPE(variable, fmi_type, c_type)                                                            \
typedef struct {                                                                                                    \
	unsigned long				nb_locals;                                                                          \
	c_type						*locals;	/* local variables */                                                   \
	unsigned long				nb_ports;                                                                           \
	container_port_t			*ports;		/* ports of the container, by value reference (masked) */               \
	container_vr_t				*links;		/* storage of the links of all the ports */                             \
} container_ ## variable ## _t;

FOR_ALL_NUMERIC_TYPES(DECLARE_STORAGE_TYPE)
DECLARE_STORAGE_TYPE(strings, String, fmu_string_t)
DECLARE_STORAGE_TYPE(binaries, Binary, fmu_binary_t)
DECLARE_STORAGE_TYPE(clocks, Clock, bool)
#undef DECLARE_STORAGE_TYPE


/*----------------------------------------------------------------------------
                       C O N T A I N E R _ C L O C K _ T
----------------------------------------------------------------------------*/

typedef enum {
	CONTAINER_CLOCK_CONSTANT,
	CONTAINER_CLOCK_FIXED,
	CONTAINER_CLOCK_TUNABLE,
	CONTAINER_CLOCK_CHANGING,
	CONTAINER_CLOCK_COUNTDOWN
} container_clock_kind_t;

typedef struct {
	unsigned long				fmu_id;
	fmu_vr_t					fmu_vr;
	unsigned long				local_vr;
	container_clock_kind_t		kind;
	double						declared_interval;	/* from modelDescription.xml, negative if not declared */
	double						declared_shift;		/* from modelDescription.xml, negative if not declared */
	double						origin;				/* periodic: time from which the ticks are counted */
	double						period;				/* periodic: interval between two ticks */
	unsigned long				nb_ticks;			/* periodic: number of periods since origin */
	double						next_tick;			/* time of the next tick, if next_known */
	bool						next_known;
	bool						ticked;				/* since the last reading of its schedule */
	bool						tick_to_log;		/* since the last row of the datalog */
	double						last_tick;			/* time of its last tick, if has_ticked */
	bool						has_ticked;
} container_clock_t;


/*----------------------------------------------------------------------------
                C O N T A I N E R _ C L O C K _ L I S T _ T
----------------------------------------------------------------------------*/

typedef struct {
	unsigned long				nb_fmu;
	unsigned long				nb_local_clocks;
	container_clock_t			*clocks;
	bool						*active;            /* local clocks activated by the schedule */
} container_clock_list_t;


/*----------------------------------------------------------------------------
            C O N T A I N E R _ D O _ S T E P _ F U N C T I O N _ T
----------------------------------------------------------------------------*/

typedef fmu_status_t (*container_do_step_function_t)(struct container_s *container);


typedef enum {
	CONTAINER_STATE_INSTANTIATED,
    CONTAINER_STATE_INITIALIZATION_MODE,
    CONTAINER_STATE_CONFIGURATION_MODE,
    CONTAINER_STATE_STEP_MODE,
    CONTAINER_STATE_EVENT_MODE,
    CONTAINER_STATE_TERMINATED
} container_state_t;

/*----------------------------------------------------------------------------
                    C O N T A I N E R _ W O R K E R _ T
----------------------------------------------------------------------------*/

/* A worker thread of the multi-thread mode: steps its heavy FMUs one after the other at each internal step. */
typedef struct container_worker_s {
	struct container_s			*container;
	thread_t					thread;
	fmu_t						**fmu;
	unsigned int				nb_fmu;
	double						load;					/* s: sum of the mean fmuDoStep of its FMUs */
} container_worker_t;


/*----------------------------------------------------------------------------
                            C O N T A I N E R _ T
----------------------------------------------------------------------------*/

typedef struct container_s {
	logger_t					logger;		/* logger of this instance, given by its importer */

	/* configuration */
	int							profiling;
	int							nb_fmu;
	fmu_t						*fmu;		/* embedded FMUs (master registry) */

	/* CS working set: pointers to the CS FMUs of fmu[]. Avoids testing 'kind'
	   in the hot loops. Sized to feed thread_barrier_init() directly. */
	unsigned int				nb_cs;
	fmu_t						**cs_fmu;

	/* Indexes of fmu[] in the order of the propagation of the links during the initialization (nb_fmu entries). */
	int							*init_order;

	/* An internal step of the container started before the end of the last communication step and is not done
	   yet (communication step not a multiple of the internal step): the values set by the importer meanwhile are
	   deferred, the step uses the inputs of its beginning. */
	bool						step_pending;

	/* An embedded FMU asked to terminate the simulation (terminateSimulation): the container stops at the time reached
	   and tells its importer, which may not step any further. */
	bool						terminate_requested;

	/* ME working set (states, derivatives, event indicators, flat buffers). */
	struct solver_s				*solver;

	char						*instance_name;
	char						*uuid;
	int							fmi_version;	/* 2 or 3: API used to instantiate the container */
	container_state_t			state;		/* managed in fmi2.c and fmi3.c */

	/* storages of each type: local variables, ports and their links (see container_<type>_t) */
#define DECLARE_STORAGE(variable, fmi_type, c_type) \
	container_ ## variable ## _t	variable;

	FOR_ALL_NUMERIC_TYPES(DECLARE_STORAGE)
	DECLARE_STORAGE(strings, String, fmu_string_t)
	DECLARE_STORAGE(binaries, Binary, fmu_binary_t)
	DECLARE_STORAGE(clocks, Clock, bool)
#undef DECLARE_STORAGE

	/* buffers of fmu_get_outputs() and fmu_set_inputs() for the arrays of strings and of binaries */
	const uint8_t 				**binaries_tmp;
	size_t 						*binaries_size_tmp;
	const char					**strings_tmp;

	/* values set by the importer (see cache.h) */
	struct cache_s				*cache;

	convert_table_t				conversions;

	/* Simulation */
	container_do_step_function_t do_step;
	double						time_step;				/* fundamental timestep */
	double						next_step;				/* in case of event */
	long long					nb_steps;				/* incremental counter */
	double						start_time;				/* used for initialization */
	double						time;					/* used internally during simulation */
	bool						stop_time_defined;	
	double						stop_time;				/* used for initialization */
	bool						tolerance_defined;
	double						tolerance;				/* used for comparisons */
	container_clock_list_t		clocks_list;
	bool						need_event_update;

	bool						mt;						/* true if FMUs are executed in parallel */
	unsigned long				mt_threshold_us;		/* us: a CS FMU whose mean fmuDoStep is at least this is heavy */
	int							me_solver;				/* default of container.solver: 0 Euler, 1 RK4 (ME FMUs) */
	unsigned int				mt_warmup;				/* internal steps of the warm-up left (mt) */
	bool						cancel;					/* set once to stop all FMU worker threads */

	thread_barrier_t			barrier_start;			/* used for parallel execution of FMUs */
	thread_barrier_t			barrier_end;			/* used for parallel execution of FMUs */
	bool						barriers_ready;			/* barrier_start and barrier_end are initialized */
	thread_gate_t				threads_gate;			/* opened once every worker thread is launched */
	bool						threads_gate_ready;		/* threads_gate is initialized */
	struct container_worker_s	*workers;				/* worker threads of the heavy FMUs (mt, after the warm-up) */
	unsigned int				nb_workers;				/* allocated */
	unsigned int				nb_threads;				/* launched: workers[0 .. nb_threads-1] */
	fmu_t						**light_fmu;			/* CS FMUs stepped by the main thread while the workers run */
	unsigned int				nb_light;

	struct datalog_s			*datalog;

	fmi2CallbackAllocateMemory	allocate_memory;		/* used to embed FMU-2.0 */
	fmi2CallbackFreeMemory      free_memory;			/* used to embed FMU-2.0 */
} container_t;


/*----------------------------------------------------------------------------
                            P R O T O T Y P E S
----------------------------------------------------------------------------*/

extern container_t *container_new(const char *instance_name, const char *fmu_uuid, int fmi_version);
extern void container_set_mode(container_t *container, bool sequential, bool mt);
extern void container_free(container_t *container);
extern fmu_status_t container_setup_experiment(container_t* container, bool toleranceDefined, double tolerance,
                                               double startTime, bool stopTimeDefined, double stopTime);
extern fmu_status_t container_enter_configuration_mode(container_t* container);
extern fmu_status_t container_exit_configuration_mode(container_t* container);
extern fmu_status_t container_enter_initialization_mode(container_t* container);
extern fmu_status_t container_exit_initialization_mode(container_t* container);
extern bool container_set_debug_logging(container_t *container, bool on);
extern fmu_status_t container_terminate(container_t* container);
extern fmu_status_t container_reset(container_t* container);
extern fmu_status_t container_enter_event_mode(container_t *container);
extern fmu_status_t container_enter_step_mode(container_t *container);
extern fmu_status_t container_do_step(container_t* container, double currentCommunicationPoint, double communicationStepSize);

/* for datalog facilities. */
extern void container_clocks_activate_ticked(container_t *container);
extern void container_clocks_logged(container_t *container);

#	ifdef __cplusplus
}
#	endif
#endif
