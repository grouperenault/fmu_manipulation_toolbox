#ifndef TEST_H
#   define TEST_H

#include <stdio.h>

/*
 * Minimal test harness of the native runtime: a test is a function that returns 0 on success. The assertions log
 * the failing expression and make the test return 1.
 */

#define TEST_ASSERT(expression)                                                                     \
    do {                                                                                            \
        if (!(expression)) {                                                                        \
            fprintf(stderr, "%s:%d: assertion failed: %s\n", __FILE__, __LINE__, #expression);      \
            return 1;                                                                               \
        }                                                                                           \
    } while (0)

#define TEST_ASSERT_EQUAL_INT(expected, actual)                                                     \
    do {                                                                                            \
        const long long _expected = (long long)(expected);                                          \
        const long long _actual = (long long)(actual);                                              \
        if (_expected != _actual) {                                                                 \
            fprintf(stderr, "%s:%d: %s: expected %lld, got %lld\n", __FILE__, __LINE__, #actual,    \
                    _expected, _actual);                                                            \
            return 1;                                                                               \
        }                                                                                           \
    } while (0)

typedef int (*test_function_t)(void);

/* Directory of the test fixtures (container/tests/data), set by CMake. */
#ifndef TEST_DATA_DIR
#   error "TEST_DATA_DIR must be defined"
#endif
/* Directory of the fixtures built with the stub FMU (tests/stub_fmu.c), set by CMake. */
#ifndef TEST_FIXTURES_DIR
#   error "TEST_FIXTURES_DIR must be defined"
#endif

/* Tests of each module, registered in test_main.c */
extern int test_file_lines(void);
extern int test_file_long_line(void);
extern int test_file_version(void);
extern int test_file_crlf(void);
extern int test_thread_barrier(void);
extern int test_thread_barrier_consecutive(void);
extern int test_profile_monotonic_clock(void);
extern int test_profile_toc(void);
extern int test_configure_empty(void);
extern int test_local_strings(void);
extern int test_terminate_simulation(void);
extern int test_free_without_local_binaries(void);
extern int test_path_from_uri(void);
extern int test_path_to_uri(void);
extern int test_path_join(void);
extern int test_path_is_directory(void);
extern int test_container_new_null(void);
extern int test_configure_one_fmu(void);
extern int test_configure_one_fmu_mt(void);
extern int test_configure_mt_instantiate_fails(void);
extern int test_mt_warmup_then_hybrid(void);
extern int test_mt_all_heavy(void);
extern int test_mt_no_heavy(void);
extern int test_mt_dispatch_kept_after_reset(void);
extern int test_logger_two_instances(void);
extern int test_logger_fmi3_null_callback(void);
extern int test_instantiate_invalid_arguments(void);
extern int test_locale_decimal_comma(void);
extern int test_locale_line_to_host_decimal_point(void);
extern int test_locale_long_decimal_point(void);
extern int test_malformed_container_txt(void);
extern int test_malformed_datalog_txt(void);
extern int test_start_value_refused(void);
extern int test_start_value_array(void);
extern int test_datalog_rows(void);
extern int test_datalog_flushed_at_each_step(void);
extern int test_datalog_decimal_comma(void);
extern int test_stub_xcp_fmi2(void);
extern int test_stub_xcp_fmi3(void);
extern int test_trace_off(void);
extern int test_trace_debug_mode(void);
extern int test_trace_set_debug_logging(void);
extern int test_trace_truncated_line(void);
extern int test_trace_relayed_category(void);
extern int test_xcp_configuration_mode(void);
extern int test_xcp_without_configuration_mode(void);
extern int test_xcp_fmi2_before_setup_experiment(void);
extern int test_cache_read_after_write(void);
extern int test_get_binary_array(void);
extern int test_cache_refused_value(void);
extern int test_cache_order_of_the_calls(void);
extern int test_cache_structural_warning(void);

/* Helper: writes content into a temporary file of the test directory. Returns 0 on success. */
extern int test_write_file(const char *dirname, const char *filename, const char *content);

#endif
