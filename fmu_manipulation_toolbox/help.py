
class Help:
    _usage = {
        '-h': "display help.",
        '-input': "this option is mandatory to specify the filename of the FMU to be loaded.",

        '-output': "this option is used to specify the filename of the FMU to be created after manipulations."
                   " If it is not provided, no new fmu will be saved and some manipulations can be lost.",

        '-remove-toplevel': "rename the ports of the input fmu by striping all characters until the first '.' "
                            "(toplevel bus). If no '.' is present, the port won't be renamed. Resulting fmu should be "
                            "saved by using -output option. Note: before version 1.2.6, this option was spelled  "
                            "-remove-toplel.",

        '-merge-toplevel': "replace first '.' by an '_' on every port name.",

        '-trim-until': "remove a prefix from port name.  Example '-trim-until _' : will rename port names of the"
                       " FMU by removing part of the name until the first  '_'. Prefix can be longer than a "
                       "single character. ",

        '-remove-regexp': "remove ports that match the regular-expression.  Other ports will be kept. Resulting "
                          "fmu should be saved by using -output option. This option is available from version 1.1. "
                          "See https://en.wikipedia.org/wiki/Regular_expression to have more detail of expected "
                          "format.",

        '-keep-only-regexp': "keep only ports that match the regular-expression.  Other ports will be removed. "
                             "Resulting fmu should be saved by using -output option. This option is available from "
                             "version 1.1. See https://en.wikipedia.org/wiki/Regular_expression to have more detail "
                             "of expected format.",

        '-remove-all': "equivalent to '-remove-regexp .*'. Typical use case is to use it with -only-* options.\n"
                       "Example: in order to suppress all parameters of FMU: -only-parameters -remove-all",

        '-dump-csv': "list all names of the ports of the input fmu and store them inside path/to/list.csv. "
                     "This file is ';' separated. It contains two columns in order to be easily reused by "
                     "-rename-from-csv option.",

        '-rename-from-csv': "rename the ports of fmu accordingly to path/to/translation.csv. This file is ';' "
                            "separated. It contains two columns. First column contains original names. Second column "
                            "contains new names. * If a port is not found in the file, it won't be renamed. This is "
                            "working with version > 1.2.6. It is safer to keep ALL port in csv. * If the new name is"
                            " empty, the port will be removed. This is working starting version 1.1. * If a name in "
                            "the file is not present in input FMU, it will be ignored. (no warning will be issued). "
                            "Resulting fmu should be saved by using -output option.",

        '-add-remoting-win32': "this option is windows specific. It will add 'win32' interface to a 'win64' fmu."
                               " Please upgrade to version 1.2.1 before using this option. Resulting fmu should be"
                               " saved by using -output option.",

        '-add-remoting-win64': "this option is windows specific. It will add 'win64' interface to a 'win32' fmu."
                               " Please upgrade to version 1.2.1 before using this option. Resulting fmu should be"
                               " saved by using -output option.",

        '-add-frontend-win32': "this option is windows specific. It can be used with 'win32' fmu. At simulation time, "
                               "the FMU will spawn a dedicated process tu run the model. This option is available from "
                               "version 1.4. Resulting fmu should be saved by using -output option.",

        '-add-frontend-win64': "this option is windows specific. It can be used with 'win64' fmu. At simulation time, "
                               "the FMU will spawn a dedicated process tu run the model. This option is available from "
                               "version 1.4. Resulting fmu should be saved by using -output option.",

        '-extract-descriptor': "save the modelDescription.xml into the specified location. If modification options "
                               "(like -rename-from-csv or -remove-toplevel are set), the saved file will contain "
                               "modification. This option is available from version 1.1.",

        '-remove-sources': "Remove sources folder from the FMU. This option is available from version 1.3.",

        '-compile-sources': "compile the sources embedded in the FMU for the current platform, when its binary is "
                            "missing. A C compiler is required (Visual Studio on Windows). This option is "
                            "available from version 2.0. Resulting fmu should be saved by using -output option.",

        '-compile-options': "with -compile-sources: additional options of the compiler, e.g. "
                            "-compile-options=\"-DFOO=1 -I/opt/include\" (use '=' when the value starts with '-'). "
                            "This option is available from version 2.0.",

        '-link-options': "with -compile-sources: additional options of the linker, e.g. "
                         "-link-options=-L/opt/lib (use '=' when the value starts with '-'). This option is "
                         "available from version 2.0.",

        '-link-libraries': "with -compile-sources: additional libraries to link with, by name and separated by "
                           "commas, e.g. -link-libraries foo,bar (-lfoo -lbar, or foo.lib bar.lib with Visual "
                           "Studio). This option is available from version 2.0.",

        '-only-parameters': "apply operation only on ports with  causality = 'parameter'. This "
                            "option is available from version 1.3.",

        '-only-inputs': "apply operation only on ports with  causality = 'input'. This "
                        "option is available from version 1.3.",

        '-only-outputs': "apply operation only on ports with  causality = 'output'. This "
                         "option is available from version 1.3.",

        '-only-locals': "apply operation only on ports with  causality = 'local'. This "
                         "option is available from version 1.9.",

        '-only-type': "apply operation only on ports of this type, e.g. 'Real' or 'Float64'. On a FMI-3 FMU, a "
                      "FMI-2 type selects its family: 'Real' for Float32 and Float64, 'Integer' for every "
                      "integer type. Can be repeated, and combined with -only-* options: a port must match each "
                      "of them. This option is available from version 2.1.",

        '-only-variability': "apply operation only on ports of this variability: constant, fixed, tunable, "
                             "discrete or continuous (the default of the FMI standard when not declared). Can be "
                             "repeated, and combined with -only-* options. This option is available from "
                             "version 2.1.",

        '-summary': "display useful information regarding the FMU.",

        '-check': "performs some check of FMU and display Errors or Warnings. This is useful to avoid later "
                  "issues when using the FMU.",

        '-ref-rtol': "with -check: relative tolerance of the comparison of the experiments of FMI-LS-REF with their "
                     "references (default: 1e-3). This option is available from version 2.1.",

        '-ref-atol': "with -check: absolute tolerance of the comparison of the experiments of FMI-LS-REF with their "
                     "references (default: 1e-6). This option is available from version 2.1.",

        '-ref-timeout': "with -check: time limit of the simulation of each experiment of FMI-LS-REF, in seconds "
                        "(default: 60). This option is available from version 2.1.",

        '-debug': "log the details of the operations, e.g. the command lines of -compile-sources. This option is "
                  "available from version 2.1.",

        # GUI message
        "gui-apply-only": "Apply operation only on ports with specified causality. If selected, at least one causality "
        "should be selected.",

        # Container message
        "-step_size": "Simulation step size for the container. This value (in seconds) determines the time increment\n"
                      "used during simulation.",
        "-mt": "Enable multi-threading for this container. Allows parallel execution if supported.",
        "-mt_threshold": "Multi-threading: an FMU whose mean step takes at least this duration (in seconds,\n"
                         "measured over the first 20 steps) gets a thread; the others run on the main thread.",
        "-profiling": "Enable profiling to collect performance metrics during simulation.\n"
                      "The container will expose as local variables (named 'container.rt_ratio_*') these metrics.",
        "-sequential": "Force sequential execution of FMUs in this container, disabling parallelism.\n"
                       "The order of execution is shown in the above tree.",
        "-auto_link": "Automatically connect compatible ports between FMUs in the container.",
        "-auto_input": "Automatically expose all input ports of contained FMUs at the container level.",
        "-auto_output": "Automatically expose all output ports of contained FMUs at the container level.",
        "-auto_parameter": "Automatically expose all parameter ports of contained FMUs at the container level.",
        "-auto_local": "Automatically expose all local ports of contained FMUs at the container level.",
        "-ts_multiplier": "Enable time step multiplier for this container.\n"
                          "The multiplier can be set with input variable name 'container.ts_multiplier'",
        "-me_solver": "Fixed-step solver of the Model-Exchange FMUs of this container: euler (one evaluation per\n"
                      "step) or rk4 (four evaluations, a larger step for the same accuracy). Start value of the\n"
                      "parameter 'container.solver', read at initialization. Ignored without Model-Exchange FMU.",
        "-reset_ports": "Add a reset input to each FMU of this container.\n"
                        "Wire it from the 'configuration' node ('<fmu>.reset' ports): when it is true, the container "
                        "resets the FMU and initializes it again at the current time.",
    }


    def usage(self, key: str) -> str:
        return self._usage[key]
