"""Results of reference containers, unchanged by the performance work on the runtime.

The coupling sweep of the Model-Exchange solver must not change the results: they are compared with REF files made
before this change, on macOS (Apple silicon). The embedded FMUs run their own binaries on each platform (compiler,
libm, fused multiply-add), so the comparison allows a tolerance far above the rounding differences between platforms
(a few units of the last digit) and far below any change of behaviour; the results are identical bit for bit on one
machine (see `tools/bench_container.py`). `Feedthrough.fmu` (FMI-3) and `VanDerPol.fmu` have binaries for every
platform; the FMI-2 `Feedthrough.fmu` is compiled for the host.
"""
import logging
import re
import shutil
import zipfile
from pathlib import Path

import numpy as np
import pytest

from _helpers.archive import read_entry, rewrite_fmu
from _helpers.simulation import simulate
from fmu_manipulation_toolbox.assembly import Assembly, AssemblyNode
from fmu_manipulation_toolbox.container import FMUContainer
from fmu_manipulation_toolbox.model_description import ModelDescription

pytestmark = [pytest.mark.integration, pytest.mark.needs_fmpy, pytest.mark.needs_container,
              pytest.mark.area("containers/perf")]

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

#: Tolerance of the comparison with the REF files (relative and absolute).
TOLERANCE = 1e-12

#: Ports of `Feedthrough.fmu` (`<name>_input` -> `<name>_output`) linked from one instance to the next. No FMI-3
#: `Enumeration`, not in the REF files (see `test_container_enumeration.py`).
PORTS_3 = ("Float32_continuous", "Float64_continuous", "Float64_discrete", "Int8", "UInt8", "Int16", "UInt16",
           "Int32", "UInt32", "Int64", "UInt64", "Boolean", "String")
PORTS_2 = ("Float64_continuous", "Float64_discrete", "Int32", "Boolean", "String", "Enumeration")


def _me_only(source: str, target: str):
    """Copy of an FMU without its Co-Simulation interface: the container embeds it in Model-Exchange mode."""
    description = read_entry(source, "modelDescription.xml").decode("utf-8")
    description = re.sub(r"<CoSimulation\b.*?/>", "", description, flags=re.DOTALL)
    rewrite_fmu(source, target, replace={"modelDescription.xml": description.encode("utf-8")})


@pytest.fixture
def fmus(area_dir):
    shutil.copy(DATA_DIR / "compile" / "3.0" / "Feedthrough.fmu", "Feedthrough.fmu")
    shutil.copy(DATA_DIR / "containers" / "VanDerPol" / "VanDerPol.fmu", "VanDerPol.fmu")
    _me_only("VanDerPol.fmu", "VanDerPolME.fmu")
    _me_only("Feedthrough.fmu", "FeedthroughME.fmu")
    return area_dir


def _assert_results(name: str, outputs: list[str], start_values: dict | None = None, case: str | None = None):
    """Simulate `<name>.fmu` and compare the outputs with `REF-results-<case>.csv` (`case` defaults to `name`),
    within `TOLERANCE`. The results are also written with every digit into `results-<case>.csv`."""
    case = case or name
    result = simulate(f"{name}.fmu", stop_time=0.05, output_interval=0.001, start_values=start_values or {})
    values = np.column_stack([result["time"]] + [result[o] for o in outputs]).astype(float)
    np.savetxt(f"results-{case}.csv", values, delimiter=",", fmt="%.17g", header=",".join(["time"] + outputs),
               comments="")
    with open(f"REF-results-{case}.csv") as file:
        assert file.readline().strip() == ",".join(["time"] + outputs)
    reference = np.loadtxt(f"REF-results-{case}.csv", delimiter=",", skiprows=1, ndmin=2)
    assert values.shape == reference.shape
    np.testing.assert_allclose(values, reference, rtol=TOLERANCE, atol=TOLERANCE, err_msg=f"results of {case}")


def _chain(container: FMUContainer, source: str, names: list[str], ports: tuple[str, ...]):
    """`x0` of `source` feeds every port of the first instance but its string (converted to the type of the port);
    each instance feeds the next."""
    for port in ports:
        if port != "String":
            container.add_link(source, "x0", names[0], f"{port}_input")
    for upstream, downstream in zip(names, names[1:], strict=False):
        for port in ports:
            container.add_link(upstream, f"{port}_output", downstream, f"{port}_input")
    for port in ports:
        container.add_output(names[-1], f"{port}_output", port)


@pytest.mark.parametrize("mode", ["parallel", "sequential", "mt"])
def test_many_ports(fmus, mode):
    """Case A: chained instances of Feedthrough, every type of port (point 1)."""
    container = FMUContainer("many", ".", fmi_version=3)
    container.get_fmu("VanDerPol.fmu")
    names = ["Feedthrough.fmu"] + [f"Feedthrough-{i}.fmu" for i in range(1, 4)]
    for name in names:
        container.get_fmu("Feedthrough.fmu", name=name)
    _chain(container, "VanDerPol.fmu", names, PORTS_3)
    container.make_fmu("many.fmu", step_size=0.001, mt=mode == "mt", sequential=mode == "sequential")
    _assert_results("many", [p for p in PORTS_3 if p != "String"], case=f"many-{mode}")


@pytest.mark.needs_compiler
def test_many_ports_fmi2(fmus):
    """Case A with the FMI-2 Feedthrough, compiled for the host (point 1, FMI-2 calls)."""
    from fmu_manipulation_toolbox.compiler import OperationCompileSources
    from fmu_manipulation_toolbox.operations import FMU

    rewrite_fmu(DATA_DIR / "compile" / "2.0" / "Feedthrough.fmu", "no-binaries.fmu", drop=("binaries/",))
    with FMU("no-binaries.fmu") as fmu:
        fmu.apply_operation(OperationCompileSources())
        fmu.repack("Feedthrough2.fmu")

    container = FMUContainer("many2", ".", fmi_version=2)
    container.get_fmu("VanDerPol.fmu")
    names = ["Feedthrough2.fmu"] + [f"Feedthrough2-{i}.fmu" for i in range(1, 4)]
    for name in names:
        container.get_fmu("Feedthrough2.fmu", name=name)
    _chain(container, "VanDerPol.fmu", names, PORTS_2)
    container.make_fmu("many2.fmu", step_size=0.001)
    _assert_results("many2", [p for p in PORTS_2 if p != "String"])


def test_me_uncoupled(fmus):
    """Case B: two Model-Exchange FMUs without coupling (point 2: no sweep)."""
    container = FMUContainer("uncoupled", ".", fmi_version=3)
    container.get_fmu("VanDerPolME.fmu")
    container.get_fmu("VanDerPolME.fmu", name="VanDerPolME-1.fmu")
    container.add_output("VanDerPolME.fmu", "x0", "x0")
    container.add_output("VanDerPolME-1.fmu", "x1", "x1")
    container.make_fmu("uncoupled.fmu", step_size=0.001)
    _assert_results("uncoupled", ["x0", "x1"])


def _coupled(name: str, **options):
    """Model-Exchange FMUs coupled in chain, built as `<name>.fmu` with the options of `make_fmu`."""
    container = FMUContainer(name, ".", fmi_version=3)
    container.get_fmu("VanDerPolME.fmu")
    container.get_fmu("FeedthroughME.fmu")
    container.get_fmu("FeedthroughME.fmu", name="FeedthroughME-1.fmu")
    container.add_link("VanDerPolME.fmu", "x0", "FeedthroughME.fmu", "Float64_continuous_input")
    container.add_link("VanDerPolME.fmu", "x1", "FeedthroughME.fmu", "Float32_continuous_input")
    container.add_link("FeedthroughME.fmu", "Float64_continuous_output", "FeedthroughME-1.fmu",
                       "Float64_continuous_input")
    container.add_link("FeedthroughME.fmu", "Float32_continuous_output", "FeedthroughME-1.fmu",
                       "Float32_continuous_input")
    container.add_output("FeedthroughME-1.fmu", "Float64_continuous_output", "y")
    container.add_output("FeedthroughME-1.fmu", "Float32_continuous_output", "z")
    container.make_fmu(f"{name}.fmu", step_size=0.001, **options)


@pytest.mark.parametrize("solver", [0, 1], ids=["euler", "rk4"])
def test_me_coupled(fmus, solver):
    """Case C: Model-Exchange FMUs coupled in chain (point 2: targeted sweep), the solver set by the importer."""
    _coupled("coupled")
    _assert_results("coupled", ["y", "z"], start_values={"container.solver": solver}, case=f"coupled-{solver}")


def test_me_solver_is_the_default_of_the_container(fmus):
    """`me_solver="rk4"`: RK4 without any start value of the importer (`container.txt` carries it)."""
    _coupled("coupled", me_solver="rk4")
    _assert_results("coupled", ["y", "z"], case="coupled-1")


def test_me_solver_of_an_assembly_node(fmus):
    """`me_solver` of an `AssemblyNode` (the JSON option) reaches the built container."""
    node = AssemblyNode("coupled.fmu", step_size=0.001, auto_link=False, auto_input=False, auto_output=False,
                        me_solver="rk4")
    node.add_fmu("VanDerPolME.fmu")
    node.add_fmu("FeedthroughME.fmu")
    node.add_fmu("FeedthroughME-1.fmu", "FeedthroughME.fmu")
    node.add_link("VanDerPolME.fmu", "x0", "FeedthroughME.fmu", "Float64_continuous_input")
    node.add_link("VanDerPolME.fmu", "x1", "FeedthroughME.fmu", "Float32_continuous_input")
    node.add_link("FeedthroughME.fmu", "Float64_continuous_output", "FeedthroughME-1.fmu", "Float64_continuous_input")
    node.add_link("FeedthroughME.fmu", "Float32_continuous_output", "FeedthroughME-1.fmu", "Float32_continuous_input")
    node.add_output("FeedthroughME-1.fmu", "Float64_continuous_output", "y")
    node.add_output("FeedthroughME-1.fmu", "Float32_continuous_output", "z")
    assembly = Assembly(fmu_directory=Path(".").resolve())
    assembly.root = node
    assembly.make_fmu(fmi_version=3)
    _assert_results("coupled", ["y", "z"], case="coupled-1")


def test_the_importer_overrides_me_solver(fmus):
    """The parameter `container.solver` set by the importer before the initialization prevails over `me_solver`."""
    _coupled("coupled", me_solver="rk4")
    _assert_results("coupled", ["y", "z"], start_values={"container.solver": 0}, case="coupled-0")


@pytest.mark.parametrize("me_solver, start", [("euler", "0"), ("rk4", "1")])
def test_container_solver_is_a_fixed_parameter(fmus, me_solver, start):
    _coupled("coupled", me_solver=me_solver)
    with zipfile.ZipFile("coupled.fmu") as fmu:
        description = ModelDescription.load(fmu.read("modelDescription.xml"))
        flags = fmu.read("resources/container.txt").decode().splitlines()[2]
    solver = next(variable for variable in description.variables() if variable.get("name") == "container.solver")
    assert (solver.get("causality"), solver.get("variability"), solver.get("initial"), solver.get("start")) == \
        ("parameter", "fixed", "exact", start)
    assert flags.split()[-1] == start


def test_a_parent_sets_the_solver_of_a_sub_container(fmus, caplog):
    """A start value of the parent on `container.solver` of a sub-container selects its solver, and the parameter
    left unset by a parent is not reported as an unconnected input."""
    for name, start in (("rk4", 1), ("plain", None)):
        inner = AssemblyNode("inner.fmu", step_size=0.001, auto_link=False, auto_input=False, auto_output=False)
        inner.add_fmu("VanDerPolME.fmu")
        inner.add_output("VanDerPolME.fmu", "x0", "x0")
        assembly = Assembly(fmu_directory=Path(".").resolve())
        root = AssemblyNode(f"{name}.fmu", step_size=0.001, auto_link=False, auto_input=False, auto_output=False)
        root.add_sub_node(inner)
        root.add_output("inner.fmu", "x0", "x0")
        if start is not None:
            root.add_start_value("inner.fmu", "container.solver", start)
        assembly.root = root
        with caplog.at_level(logging.INFO):
            assembly.make_fmu(filename=f"{name}.fmu")

    assert "inner.fmu: Solver configured to use the RK4 integrator." in _debug_messages("rk4")
    assert "inner.fmu: Solver configured to use the Euler integrator." in _debug_messages("plain")
    assert "container.solver' is not connected" not in caplog.text


def test_me_fed_by_cs(fmus):
    """Case D: a Co-Simulation FMU feeds a Model-Exchange FMU (point 2: inputs set once per step)."""
    container = FMUContainer("mixed", ".", fmi_version=3)
    container.get_fmu("VanDerPol.fmu")
    container.get_fmu("FeedthroughME.fmu")
    container.add_link("VanDerPol.fmu", "x0", "FeedthroughME.fmu", "Float64_continuous_input")
    container.add_output("FeedthroughME.fmu", "Float64_continuous_output", "y")
    container.make_fmu("mixed.fmu", step_size=0.001)
    _assert_results("mixed", ["y"])


def _debug_messages(name: str) -> list[str]:
    messages = []
    simulate(f"{name}.fmu", stop_time=0.002, debug_logging=True,
             logger=lambda *args: messages.append(args[-1].decode("utf-8")))
    return messages


def test_me_couplings_are_found(fmus):
    """The solver refreshes only the ME -> ME couplings, found at configuration (point 2), conversions included."""
    container = FMUContainer("found", ".", fmi_version=3)
    container.get_fmu("VanDerPol.fmu")
    container.get_fmu("VanDerPolME.fmu")
    container.get_fmu("FeedthroughME.fmu")
    container.get_fmu("FeedthroughME.fmu", name="FeedthroughME-1.fmu")
    container.add_link("VanDerPolME.fmu", "x0", "FeedthroughME.fmu", "Float64_continuous_input")
    container.add_link("VanDerPolME.fmu", "x1", "FeedthroughME.fmu", "Float32_continuous_input")   # converted
    container.add_link("VanDerPol.fmu", "x0", "FeedthroughME-1.fmu", "Float64_continuous_input")  # from a CS FMU
    container.add_output("FeedthroughME.fmu", "Float64_continuous_output", "y")
    container.make_fmu("found.fmu", step_size=0.001)

    messages = _debug_messages("found")
    assert "Solver: ME FMU 'VanDerPolME.fmu': 0 coupled continuous input(s), feeds an ME FMU." in messages
    assert "Solver: ME FMU 'FeedthroughME.fmu': 2 coupled continuous input(s), does not feed an ME FMU." in messages
    assert "Solver: ME FMU 'FeedthroughME-1.fmu': 0 coupled continuous input(s), does not feed an ME FMU." \
        in messages
