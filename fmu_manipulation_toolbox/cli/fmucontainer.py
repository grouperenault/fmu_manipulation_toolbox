import argparse
import logging
import sys
from pathlib import Path

from ..assembly import Assembly, AssemblyError
from ..container import FMUContainerError
from ..container.types import ME_SOLVER, ME_SOLVERS, MT_THRESHOLD
from ..version import __version__ as version
from .utils import ExitCode, close_logger, make_wide, setup_logger


def fmucontainer():
    logger = setup_logger()

    logger.info(f"FMUContainer version {version}.")
    parser = argparse.ArgumentParser(prog="fmucontainer", description="Generate FMU from FMU's",
                                     formatter_class=make_wide(argparse.ArgumentDefaultsHelpFormatter),
                                     add_help=False,
                                     epilog="see: https://github.com/grouperenault/fmu_manipulation_toolbox/blob/main/"
                                            "container/README.md")

    parser.add_argument('-h', '-help', action="help")

    parser.add_argument("-container", action="append", dest="container_descriptions_list", default=[],
                        metavar="filename.{csv|json|ssp},[:step_size]", required=True,
                        help="Description of the container to create.")

    parser.add_argument("-datalog", action="store_true", dest="datalog", default=False,
                        help="Log into log file input, output and local variables of the container")

    parser.add_argument("-debug", action="store_true", dest="debug",
                        help="Add lot of useful log during the process.")

    # `-dump`, an abbreviation of `-dump-json` used so far, is kept explicitly: it would be ambiguous otherwise.
    parser.add_argument("-dump-json", "-dump", action="store_true", dest="dump", default=False,
                        help="Dump a JSON file for each container.")

    parser.add_argument("-dump-ssp", action="store_true", dest="dump_ssp", default=False,
                        help="Dump an SSP file for each container (routing resolved, options in an annotation).")

    parser.add_argument("-simulink", action="store", dest="simulink", default=None, metavar="FILE.m",
                        help="Also export the container as a MATLAB script FILE.m that builds the Simulink model "
                             "FILE_model.slx with FMU blocks (the FMUs stay in place).")

    parser.add_argument("-fmi", action="store", dest="fmi_version", required=False, default="2",
                        help="Define version of FMI to be used for container interface."
                             "Only '2' or '3' is supported.")

    parser.add_argument("-fmu-directory", action="store", dest="fmu_directory", required=False, default=".",
                        help="Directory containing initial FMU’s and used to generate containers. "
                             "If not defined, current directory is used.")

    parser.add_argument("-no-auto-input", action="store_false", dest="auto_input", default=True,
                        help="Create ONLY explicit input.")

    parser.add_argument("-no-auto-link", action="store_false", dest="auto_link", default=True,
                        help="Create ONLY explicit links.")

    parser.add_argument("-auto-local", action="store_true", dest="auto_local", default=False,
                        help="Expose local variables of the embedded fmu's.")

    parser.add_argument("-no-auto-output", action="store_false", dest="auto_output", default=True,
                        help="Create ONLY explicit output.")

    parser.add_argument("-auto-parameter", action="store_true", dest="auto_parameter", default=False,
                        help="Expose parameters of the embedded fmu's.")

    parser.add_argument("-mt", action="store_true", dest="mt", default=False,
                        help="Enable Multi-Threaded mode for the generated container.")

    parser.add_argument("-mt-threshold", action="store", dest="mt_threshold", type=float, default=MT_THRESHOLD,
                        metavar="seconds",
                        help="Multi-Threaded mode: the embedded fmu's whose mean step takes at least this duration get "
                             "a thread, measured over the first steps.")

    parser.add_argument("-me-solver", action="store", dest="me_solver", choices=list(ME_SOLVERS), default=ME_SOLVER,
                        help="Solver of the Model-Exchange fmu's of each container that does not give one (default: "
                             f"{ME_SOLVER}).")

    parser.add_argument("-profile", action="store_true", dest="profiling", default=False,
                        help="Enable Profiling mode for the generated container.")

    parser.add_argument("-sequential", action="store_true", dest="sequential", default=False,
                        help="Use sequential mode to schedule embedded fmu's.")

    parser.add_argument("-vr", action="store_true", dest="ts_multiplier", default=False,
                        help="Add TS_MULTIPLIER input port to control step_size")

    parser.add_argument("-reset-ports", action="store_true", dest="reset_ports", default=False,
                        help="Add a container.reset input to each embedded fmu, to reset it during the simulation.")

    config = parser.parse_args(sys.argv[1:])

    if config.debug:
        logger.setLevel(logging.DEBUG)

    if config.simulink and len(config.container_descriptions_list) > 1:
        logger.critical("'-simulink' names one script: give one '-container' only.")
        close_logger(logger)
        sys.exit(ExitCode.USAGE_ERROR)

    fmu_directory = Path(config.fmu_directory)
    logger.info(f"FMU directory: '{fmu_directory}'.")

    for description in config.container_descriptions_list:
        try:
            tokens = description.split(":")
            filename = ":".join(tokens[:-1])
            step_size = float(tokens[-1])
        except ValueError:
            step_size = None
            filename = description

        try:
            assembly = Assembly(filename, default_step_size=step_size, default_auto_link=config.auto_link,
                                default_auto_input=config.auto_input, default_auto_output=config.auto_output,
                                default_auto_local=config.auto_local, default_mt=config.mt,
                                default_sequential=config.sequential,
                                default_profiling=config.profiling, fmu_directory=fmu_directory, debug=config.debug,
                                default_auto_parameter=config.auto_parameter,
                                default_ts_multiplier=config.ts_multiplier,
                                default_reset_ports=config.reset_ports, default_mt_threshold=config.mt_threshold,
                                default_me_solver=config.me_solver)
        except FileNotFoundError as e:
            logger.critical(f"Cannot read the file: {e}.")
            close_logger(logger)
            sys.exit(ExitCode.INPUT_UNREADABLE)
        except (FMUContainerError, AssemblyError) as e:
            logger.critical(f"'{filename}': {e}")
            close_logger(logger)
            sys.exit(ExitCode.INVALID_INPUT)

        try:
            assembly.make_fmu(dump_json=config.dump, fmi_version=int(config.fmi_version), datalog=config.datalog)
            if config.dump_ssp:
                dump_file = Path(Path(filename).stem + "-dump").with_suffix(".ssp")
                logger.info(f"Writing '{dump_file}'.")
                assembly.write_ssp(dump_file)
            if config.simulink:
                assembly.make_simulink(config.simulink)     # after make_fmu: the implicit items are resolved
        except (FMUContainerError, AssemblyError) as e:
            logger.critical(f"'{filename}': {e}")
            close_logger(logger)
            sys.exit(ExitCode.OPERATION_FAILED)

        close_logger(logger)

if __name__ == "__main__":
    fmucontainer()
