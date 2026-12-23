"""Unit tests of the container builder internals.

They check the classes of the `container` package one by one: public API, conversions (against the C runtime),
container types, value references, FMI-2 array families, step size, rules API and build.
"""
import importlib
import io
import logging
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from fmu_manipulation_toolbox.container import (
    ArrayAggregate,
    ContainerLayout,
    EmbeddedFMU,
    EmbeddedFMUPort,
    FMUContainer,
    FMUContainerError,
    Link,
    ValueReferenceTable,
)
from fmu_manipulation_toolbox.container import types as container_types

pytestmark = [pytest.mark.unit]

REPOSITORY = Path(__file__).resolve().parent.parent.parent
CONVERT_C = REPOSITORY / "container" / "convert.c"
CONTAINER_H = REPOSITORY / "container" / "container.h"


#: Public API of the `fmu_manipulation_toolbox.container` package: these classes must stay importable from it.
PUBLIC_NAMES = ("ArrayAggregate", "AutoWired", "Clock", "ClockList", "ContainerInput", "ContainerPort", "EmbeddedFMU",
                "EmbeddedFMUPort", "FMUContainer", "FMUContainerError", "FMUIOList", "IOReference", "InvolvedFMU",
                "Link", "LocalVariable", "Platform", "Port", "ValueReferenceTable")


@pytest.mark.parametrize("name", PUBLIC_NAMES)
def test_public_names(name):
    module = importlib.import_module("fmu_manipulation_toolbox.container")
    assert isinstance(getattr(module, name), type)


# --------------------------------------------------------------------------- #
#                         Conversions: Python vs C runtime                      #
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not CONVERT_C.is_file(), reason="C sources of the container runtime not available")
def test_conversions_match_the_c_runtime():
    """Every conversion written in `container.txt` is implemented by the runtime (`CASE(...)` of convert.c)."""
    c_names = set(re.findall(r"^\s*CASE\((\w+)\);", CONVERT_C.read_text(), flags=re.MULTILINE))
    assert set(Link.CONVERSION_FUNCTION.values()) == c_names


@pytest.mark.skipif(not CONTAINER_H.is_file(), reason="C sources of the container runtime not available")
def test_format_version_matches_the_c_runtime():
    """The builder writes the only `container.txt` format version read by the runtime (`CONTAINER_TXT_VERSION`)."""
    c_version = re.search(r"^#define\s+CONTAINER_TXT_VERSION\s+(\d+)", CONTAINER_H.read_text(), flags=re.MULTILINE)
    assert c_version is not None
    assert int(c_version.group(1)) == container_types.CONTAINER_TXT_VERSION


def test_lossy_conversions_are_prefixed():
    """Conversions to a narrower type, between signed and unsigned, or to boolean are flagged with `_`."""
    assert Link.CONVERSION_FUNCTION["real32/real64"] == "F32_F64"
    assert Link.CONVERSION_FUNCTION["real64/real32"] == "_F64_F32"
    assert Link.CONVERSION_FUNCTION["integer32/uinteger32"] == "_D32_U32"
    assert Link.CONVERSION_FUNCTION["real64/boolean"] == "_F64_B"
    assert Link.CONVERSION_FUNCTION["boolean/real64"] == "B_F64"


# --------------------------------------------------------------------------- #
#                                Container types                                #
# --------------------------------------------------------------------------- #
def test_type_tables_are_shared():
    """The class attributes of `EmbeddedFMUPort` and `Link` are aliases of `container.types` (compatibility)."""
    assert EmbeddedFMUPort.ALL_TYPES is container_types.ALL_TYPES
    assert EmbeddedFMUPort.FMI_TO_CONTAINER is container_types.FMI_TO_CONTAINER
    assert EmbeddedFMUPort.CONTAINER_TO_FMI is container_types.CONTAINER_TO_FMI
    assert Link.CONVERSION_FUNCTION is container_types.CONVERSION_FUNCTION


def test_container_to_fmi_is_the_inverse_in_the_same_order():
    """`split.py` reads the FMI-2 types of the old formats in this order."""
    assert list(container_types.CONTAINER_TO_FMI[2].items()) == [
        ("real64", "Real"), ("integer32", "Integer"), ("string", "String"), ("boolean", "Boolean")]
    assert list(container_types.CONTAINER_TO_FMI[3]) == [
        "real64", "real32", "integer8", "uinteger8", "integer16", "uinteger16", "integer32", "uinteger32",
        "integer64", "uinteger64", "string", "boolean1", "binary", "clock"]
    for fmi_version, table in container_types.FMI_TO_CONTAINER.items():
        assert {v: k for k, v in container_types.CONTAINER_TO_FMI[fmi_version].items()} == table


def test_start_value_types():
    assert container_types.START_VALUE_TYPES == container_types.ALL_TYPES[:-2]
    assert container_types.is_lossy("_F64_F32") and not container_types.is_lossy("F32_F64")


# --------------------------------------------------------------------------- #
#                              Value references                                 #
# --------------------------------------------------------------------------- #
def test_value_references_carry_the_type_in_the_upper_byte():
    table = ValueReferenceTable()
    assert table.add_vr("real64") == 0
    assert table.add_vr("real64") == 1
    assert table.add_vr("real32") == 1 << 24
    assert table.add_vr("integer32") == 6 << 24          # 100663296: the TS multiplier slot of container.txt
    assert table.add_vr("integer32") == (6 << 24) | 1    # 100663297: the solver slot
    assert table.add_vr("clock") == 14 << 24


def test_local_storage_offsets_follow_the_dimensions():
    table = ValueReferenceTable()
    first = table.add_vr("real64", local=True, port_size=3)
    second = table.add_vr("real64", local=True)
    exposed = table.add_vr("real64")                     # not local: no storage
    assert (first, second, exposed) == (0, 1, 2)
    assert table.vr_to_local == {first: 0, second: 3}
    assert table.nb_local("real64") == 2
    assert table.nb_storage("real64") == 4
    assert table.nb_storage("integer32") == 0


# --------------------------------------------------------------------------- #
#                              FMI-2 array families                             #
# --------------------------------------------------------------------------- #
def test_array_element_names():
    assert ArrayAggregate.parse_element_name("x[3]") == ("x", (3,))
    assert ArrayAggregate.parse_element_name("a.b[1,2]") == ("a.b", (1, 2))
    assert ArrayAggregate.parse_element_name("x") is None
    assert ArrayAggregate.parse_element_name("x[1][2]") == ("x[1]", (2,))
    assert ArrayAggregate.parse_element_name("x[1, 2]") is None


def test_array_aggregates_are_row_major():
    names = ["m[2,1]", "m[1,2]", "m[1,1]", "m[2,2]", "m[1,3]", "m[2,3]", "v[0]", "v[1]", "scalar"]
    aggregates = {agg.basename: agg for agg in ArrayAggregate.detect_all(names)}
    assert set(aggregates) == {"m", "v"}
    assert aggregates["m"].dims == (2, 3)
    assert aggregates["m"].ordered_element_names == ["m[1,1]", "m[1,2]", "m[1,3]", "m[2,1]", "m[2,2]", "m[2,3]"]
    assert aggregates["v"].dims == (2,)
    assert (aggregates["m"].size, aggregates["m"].rank, aggregates["m"].shape_str) == (6, 2, "2x3")


@pytest.mark.parametrize("names", [
    ["x[1]", "x[3]"],              # hole
    ["x[2]", "x[3]"],              # does not start at 0 or 1
    ["x[1]", "x[1,2]"],            # mixed ranks
    ["x[1,1]", "x[1,2]", "x[2,1]"],  # incomplete rectangle
], ids=["hole", "start", "ranks", "rectangle"])
def test_array_aggregates_reject_incomplete_families(names):
    assert ArrayAggregate.detect_all(names) == []


def test_array_aggregate_does_not_hide_an_existing_port():
    assert ArrayAggregate.detect_all(["x[1]", "x[2]", "x"], existing_names={"x"}) == []


# --------------------------------------------------------------------------- #
#                                  Step size                                    #
# --------------------------------------------------------------------------- #
def _container_with(tmp_path, *fmus) -> FMUContainer:
    """A container whose embedded FMUs are only described by their step size and capability, and optionally whether
    this step size is a `fixedInternalStepSize` (FMI-3)."""
    container = FMUContainer("test", tmp_path)
    for i, (step_size, variable, *fixed) in enumerate(fmus):
        container.involved_fmu[f"{i}.fmu"] = SimpleNamespace(
            name=f"{i}.fmu", is_me=False, step_size=step_size, imposes_step_size=bool(fixed and fixed[0]) or not variable,
            capabilities={"canHandleVariableCommunicationStepSize": "true" if variable else "false"})
    return container


@pytest.mark.parametrize("fmus, expected", [
    ([(0.1, True), (0.5, True)], 0.5),             # variable steps: the largest one
    ([(0.1, False), (0.2, False)], 0.2),           # fixed steps: their least common multiple
    ([(0.1, False), (0.25, False)], 0.5),
    ([(0.1, False), (0.5, True)], 0.1),            # variable steps ignored when one is fixed
    ([(None, True), (None, True)], 0.1),           # no step size at all: default
    ([(0.2, False), (0.3, False)], 0.6),           # exact least common multiple, no float rounding
    ([(0.1, False), (0.3, False), (None, False)], 0.3),
    ([(0.2, True, True), (0.3, True, True)], 0.6),  # fixedInternalStepSize: imposed even with variable steps
    ([(0.1, True, True), (0.5, True)], 0.1),
], ids=["variable", "fixed", "fixed-lcm", "mixed", "none", "exact-lcm", "exact-without-step",
        "fixed-internal", "fixed-internal-mixed"])
def test_default_step_size(tmp_path, fmus, expected):
    assert _container_with(tmp_path, *fmus).default_step_size() == pytest.approx(expected)


def test_default_step_size_ignores_fmus_without_step_size(tmp_path):
    assert _container_with(tmp_path, (None, True), (0.5, True)).default_step_size() == pytest.approx(0.5)


@pytest.mark.parametrize("step_size", [0.3, 2.0])
def test_default_step_size_is_exact(tmp_path, step_size):
    assert _container_with(tmp_path, (step_size, False)).default_step_size() == pytest.approx(step_size)


def _embedded_fmu(fmi_version: int, cosimulation: dict[str, str], experiment: dict[str, str]) -> EmbeddedFMU:
    """An `EmbeddedFMU` fed with the callbacks of the walk of a `modelDescription.xml`, in the order of the XSD."""
    fmu = EmbeddedFMU.__new__(EmbeddedFMU)
    fmu.name = "m.fmu"
    fmu.step_size = None
    fmu.fixed_internal_step_size = False
    fmu.has_event_mode = False
    fmu.capabilities = {}
    fmu.fmi_attrs({"fmiVersion": f"{fmi_version}.0", "guid": "g", "instantiationToken": "g"})
    fmu.cosimulation_attrs({"modelIdentifier": "m", **cosimulation})
    fmu.experiment_attrs(experiment)
    return fmu


@pytest.mark.parametrize("fmi_version, cosimulation, experiment, step_size, imposed", [
    (3, {"fixedInternalStepSize": "0.2", "canHandleVariableCommunicationStepSize": "true"}, {"stepSize": "0.5"},
     0.2, True),                                                                   # precedence over stepSize
    (3, {"fixedInternalStepSize": "0.2"}, {}, 0.2, True),                          # without stepSize
    (3, {"canHandleVariableCommunicationStepSize": "true"}, {"stepSize": "0.5"}, 0.5, False),
    (3, {}, {"stepSize": "0.5"}, 0.5, True),                                       # no variable step size
    (3, {"fixedInternalStepSize": "x", "canHandleVariableCommunicationStepSize": "true"}, {"stepSize": "0.5"},
     0.5, False),                                                                  # invalid: ignored
    (2, {"fixedInternalStepSize": "0.2", "canHandleVariableCommunicationStepSize": "true"}, {"stepSize": "0.5"},
     0.5, False),                                                                  # not an FMI-2 attribute
], ids=["precedence", "alone", "variable", "fixed", "invalid", "fmi2"])
def test_step_size_of_an_embedded_fmu(fmi_version, cosimulation, experiment, step_size, imposed):
    fmu = _embedded_fmu(fmi_version, cosimulation, experiment)
    assert fmu.step_size == pytest.approx(step_size)
    assert fmu.imposes_step_size is imposed


def test_sanity_check_accepts_a_multiple_step_size(tmp_path, caplog):
    container = _container_with(tmp_path, (0.1, False))
    container.involved_fmu["0.fmu"].ports = {}
    with caplog.at_level(logging.WARNING, logger="fmu_manipulation_toolbox"):
        container.sanity_check(0.3)
    assert "divisible" not in caplog.text


# --------------------------------------------------------------------------- #
#                                 Rules API                                     #
# --------------------------------------------------------------------------- #
@pytest.fixture
def bouncing(area_dir) -> FMUContainer:
    container = FMUContainer("bouncing", area_dir)
    container.get_fmu("bb_position.fmu")
    container.get_fmu("bb_velocity.fmu")
    return container


@pytest.mark.area("containers/bouncing_ball")
def test_automatic_wiring_messages(bouncing, caplog):
    """The automatic wiring tells each port it links or exposes, a sentence per port (docs/developer/logging.md)."""
    with caplog.at_level(logging.INFO, logger="fmu_manipulation_toolbox"):
        bouncing.add_implicit_rule(auto_input=True, auto_output=True, auto_link=True)
    assert "Auto link: 'bb_velocity.fmu/velocity' → 'bb_position.fmu/velocity'." in caplog.messages
    assert "Auto output: port 'bb_position.fmu/position1' exposed as 'position1'." in caplog.messages
    assert any(message.startswith("Automatic wiring: ") and message.endswith(" links.") for message in caplog.messages)
    assert not any(message.startswith("AUTO") for message in caplog.messages)


@pytest.mark.area("containers/bouncing_ball")
def test_instances_of_one_fmu_are_distinct(bouncing):
    """An instance is designated by its name, its identifier comes from it, and its rules apply to it only."""
    instance = bouncing.get_fmu("bb_position.fmu", "bb_position-1.fmu")
    assert instance is not bouncing.involved_fmu["bb_position.fmu"]
    assert (instance.name, instance.id) == ("bb_position-1.fmu", "bb_position-1")
    assert bouncing.get_fmu("bb_position-1.fmu") is instance       # rules designate it by name only
    bouncing.add_output("bb_position-1.fmu", "position1", "position_2")
    assert bouncing.outputs["position_2"].fmu is instance


@pytest.mark.area("containers/bouncing_ball")
def test_auto_rules_with_instances(bouncing):
    """Instances are never auto-linked, and a name already exposed is qualified by the id of the FMU."""
    bouncing.get_fmu("bb_position.fmu", "bb_position-1.fmu")
    bouncing.get_fmu("bb_velocity.fmu", "bb_velocity-1.fmu")
    wired = bouncing.add_implicit_rule(auto_link=True, auto_input=True, auto_output=True)

    assert wired.rule_link == [["bb_velocity.fmu", "velocity", "bb_position.fmu", "velocity"]]
    assert sorted(bouncing.outputs) == ["bb_position-1.is_ground", "bb_position-1.position1", "is_ground",
                                        "position1", "velocity"]
    assert bouncing.outputs["velocity"].fmu.name == "bb_velocity-1.fmu"
    assert sorted(bouncing.inputs) == ["bb_position-1.velocity", "bb_velocity-1.reset", "reset"]


@pytest.mark.area("containers/bouncing_ball")
def test_one_name_cannot_designate_two_files(bouncing):
    bouncing.get_fmu("bb_position.fmu", "model-1.fmu")
    with pytest.raises(FMUContainerError, match="already designates"):
        bouncing.get_fmu("bb_velocity.fmu", "model-1.fmu")


@pytest.mark.area("containers/bouncing_ball")
@pytest.mark.parametrize("rule, message", [
    (lambda c: c.add_input("x", "bb_position.fmu", "position1"), "as an input of the container"),
    (lambda c: c.add_output("bb_position.fmu", "velocity", "v"), "as an output of the container"),
    (lambda c: c.drop_port("bb_position.fmu", "velocity"), "its causality is 'input', not 'output'"),
    (lambda c: c.add_link("bb_position.fmu", "velocity", "bb_velocity.fmu", "reset"),
     "has the causality 'input', not 'output'"),
    (lambda c: c.add_link("bb_position.fmu", "position1", "bb_velocity.fmu", "velocity"),
     "has the causality 'output', not 'input'"),
    (lambda c: c.add_start_value("bb_position.fmu", "velocity", "fast"), "not conforming to the format of 'real64'"),
    (lambda c: c.add_start_value("bb_position.fmu", "velocity", "1 2"), "dimension 1"),
], ids=["input-causality", "output-causality", "drop-causality", "link-from-input", "link-to-output",
        "start-format", "start-dimension"])
def test_rule_errors(bouncing, rule, message):
    with pytest.raises(FMUContainerError, match=message):
        rule(bouncing)


@pytest.mark.area("containers/bouncing_ball")
@pytest.mark.parametrize("value, expected", [(True, "true"), (False, "false"), ("true", "true"), ("0", "0")])
def test_boolean_start_value(bouncing, value, expected):
    """A Python bool (JSON true/false) is accepted as the start value of a Boolean port."""
    bouncing.add_start_value("bb_velocity.fmu", "reset", value)
    assert list(bouncing.start_values.values()) == [expected]


@pytest.mark.area("containers/bouncing_ball")
def test_duplicate_output_name(bouncing):
    bouncing.add_output("bb_position.fmu", "position1", "out")
    message = "The output 'out' of the container is already connected to port 'bb_position.fmu/position1'"
    with pytest.raises(FMUContainerError, match=message):
        bouncing.add_output("bb_velocity.fmu", "velocity", "out")


@pytest.mark.area("containers/bouncing_ball")
@pytest.mark.parametrize("first, second, message", [
    (lambda c: c.add_input("v", "bb_position.fmu", "velocity"),
     lambda c: c.add_input("w", "bb_position.fmu", "velocity"), "the container input 'v'"),
    (lambda c: c.add_input("v", "bb_position.fmu", "velocity"),
     lambda c: c.add_link("bb_velocity.fmu", "velocity", "bb_position.fmu", "velocity"), "the container input 'v'"),
    (lambda c: c.add_link("bb_velocity.fmu", "velocity", "bb_position.fmu", "velocity"),
     lambda c: c.add_input("v", "bb_position.fmu", "velocity"), "a link from port 'bb_velocity.fmu/velocity'"),
    (lambda c: c.add_link("bb_velocity.fmu", "velocity", "bb_position.fmu", "velocity"),
     lambda c: c.add_link("bb_position.fmu", "position1", "bb_position.fmu", "velocity"),
     "a link from port 'bb_velocity.fmu/velocity'"),
], ids=["input-input", "input-link", "link-input", "link-link"])
def test_input_fed_twice(bouncing, first, second, message):
    """An input of an embedded FMU has one feeder, a container input or a link."""
    first(bouncing)
    with pytest.raises(FMUContainerError, match=f"Port 'bb_position.fmu/velocity' is already fed by {message}"):
        second(bouncing)


@pytest.mark.area("containers/bouncing_ball")
@pytest.mark.parametrize("rule", [
    lambda c: c.add_input("x", "bb_position.fmu", "missing"),
    lambda c: c.add_output("bb_position.fmu", "missing", "x"),
    lambda c: c.drop_port("bb_position.fmu", "missing"),
    lambda c: c.add_link("bb_position.fmu", "missing", "bb_velocity.fmu", "reset"),
    lambda c: c.add_start_value("bb_position.fmu", "missing", "1"),
], ids=["input", "output", "drop", "link", "start"])
def test_missing_port_is_an_error(bouncing, rule):
    """A rule on a missing port raises instead of being logged and ignored."""
    with pytest.raises(FMUContainerError, match="Port 'bb_position.fmu/missing' does not exist"):
        rule(bouncing)
    assert not bouncing.rules and not bouncing.start_values


@pytest.mark.area("containers/bouncing_ball")
def test_missing_fmu_is_an_error(bouncing):
    with pytest.raises(FMUContainerError, match="Cannot add input 'x': Cannot load 'missing.fmu'"):
        bouncing.add_input("x", "missing.fmu", "u")


@pytest.mark.area("containers/bouncing_ball")
def test_lossy_link_is_accepted_with_a_warning(bouncing, caplog):
    with caplog.at_level(logging.WARNING, logger="fmu_manipulation_toolbox"):
        bouncing.add_link("bb_velocity.fmu", "velocity", "bb_velocity.fmu", "reset")
    assert "Lossy conversion 'F64_B': 'bb_velocity.fmu/velocity' → 'bb_velocity.fmu/reset'." in caplog.text


# --------------------------------------------------------------------------- #
#                                   Build                                       #
# --------------------------------------------------------------------------- #
@pytest.mark.area("containers/bouncing_ball")
def test_make_fmu_twice(bouncing):
    bouncing.add_link("bb_position.fmu", "is_ground", "bb_velocity.fmu", "reset")
    bouncing.add_link("bb_velocity.fmu", "velocity", "bb_position.fmu", "velocity")
    bouncing.add_output("bb_position.fmu", "position1", "position")
    bouncing.make_fmu("first.fmu", step_size=0.001, debug=True)
    bouncing.make_fmu("second.fmu", step_size=0.001, debug=True)
    assert Path("first/resources/container.txt").read_text() == Path("second/resources/container.txt").read_text()


@pytest.mark.area("containers/bouncing_ball")
def test_make_fmu_leaves_the_rules_unchanged(bouncing):
    """The value references live in the layout of each build; start and stop times stay unset."""
    bouncing.add_link("bb_velocity.fmu", "velocity", "bb_position.fmu", "velocity")
    bouncing.add_input("reset", "bb_velocity.fmu", "reset")
    bouncing.add_output("bb_position.fmu", "position1", "position")
    ports = {name: dict(vars(port)) for name, port in bouncing.involved_fmu["bb_position.fmu"].ports.items()}
    bouncing.make_fmu("container.fmu", step_size=0.001)
    assert (bouncing.start_time, bouncing.stop_time) == (None, None)
    assert {name: dict(vars(port)) for name, port in bouncing.involved_fmu["bb_position.fmu"].ports.items()} == ports


def test_layout_allocation_order():
    """Reserved variables first, then the links, then the container inputs and outputs."""
    layout = ContainerLayout.allocate([], {}, {}, nb_profiling=2)
    assert (layout.time, layout.ts_multiplier, layout.solver, layout.profiling) == (0, 6 << 24, (6 << 24) | 1, [1, 2])
    assert [layout.local_offset(vr) for vr in (layout.time, *layout.profiling, layout.ts_multiplier, layout.solver)] \
        == [0, 1, 2, 0, 1]


def test_port_xml_has_no_side_effect():
    """The default variability is computed for the XML element only."""
    port = EmbeddedFMUPort("real64", {"name": "x", "valueReference": 1, "causality": "output"})
    variable = port.xml(7, fmi_version=3)
    assert variable.get("variability") == "continuous" and variable.get("valueReference") == "7"
    assert port.variability is None


def test_port_xml_numeric_array_start_attribute():
    """FMI-3: the start values of a numeric array are the attribute `start`, not <Start> elements (XSD)."""
    port = EmbeddedFMUPort("real64", {"name": "x", "valueReference": 1, "causality": "output", "initial": "exact",
                                      "start": "0 2000 4000 6000"})
    port.dimensions = [("start", 4)]
    variable = port.xml(7, fmi_version=3)
    assert variable.get("start") == "0 2000 4000 6000"
    assert [child.tag for child in variable] == ["Dimension"]
    assert variable.find("Dimension").get("start") == "4"


def test_port_xml_string_start_elements():
    """FMI-3: one <Start> element per value of a string, after the <Dimension> elements; FMI-2: the first value."""
    port = EmbeddedFMUPort("string", {"name": "s", "valueReference": 1, "causality": "input"})
    variable = port.xml(7, start=["climb"], fmi_version=3)
    assert [(child.tag, child.get("value")) for child in variable] == [("Start", "climb")]
    port.dimensions = [("start", 2)]
    variable = port.xml(7, start=["a", "b c"], fmi_version=3)
    assert [(child.tag, child.get("value")) for child in variable] == [("Dimension", None), ("Start", "a"),
                                                                       ("Start", "b c")]
    port.dimensions = []
    variable = port.xml(7, start=["climb"], fmi_version=2)
    assert variable.find("String").get("start") == "climb"


def _fake_fmu(name: str, ports):
    """Just enough of an EmbeddedFMU for the rules API and the container.txt writer."""
    return SimpleNamespace(
        name=name, id=name[:-4], fmi_version=2, is_me=False, terminals={}, ls=SimpleNamespace(is_bus=False),
        model_identifier=name[:-4], guid="{guid}", has_event_mode=False,
        ports={port_name: EmbeddedFMUPort(type_name, {"name": port_name, "valueReference": vr, "causality": causality})
               for port_name, type_name, causality, vr in ports})


def test_one_converted_copy_per_target_type(tmp_path):
    """A link feeding two inputs of the same converted type gets one converted copy and one conversion."""
    container = FMUContainer("test", tmp_path)
    container.involved_fmu["a.fmu"] = _fake_fmu("a.fmu", [("y", "real64", "output", 1)])
    container.involved_fmu["b.fmu"] = _fake_fmu("b.fmu", [("u1", "boolean", "input", 1), ("u2", "boolean", "input", 2)])
    container.add_link("a.fmu", "y", "b.fmu", "u1")
    container.add_link("a.fmu", "y", "b.fmu", "u2")
    layout = ContainerLayout.allocate(container.links.values(), container.inputs, container.outputs)
    txt = io.StringIO()
    container.make_fmu_txt(txt, 0.1, False, False, False, layout)
    lines = txt.getvalue().splitlines()

    converted = layout.converted[next(iter(container.links.values()))]["boolean"]
    boolean = lines.index("# boolean")
    assert lines[boolean + 1:boolean + 3] == ["1 1", f"{converted} 1 1 -1 0"]
    assert lines[boolean + 3] == "# boolean1"
    table = lines.index("# Conversion table of a.fmu: <VR_FROM> <VR_TO> <CONVERSION>")
    assert lines[table + 1:table + 3] == ["1",
                                          f"{layout.links[next(iter(container.links.values()))]} {converted} _F64_B"]
    assert lines[table + 3:table + 5] == ["# Reset trigger of a.fmu: <LOCAL_OFFSET>", "-1"]
    assert lines[table + 5].startswith("# Inputs of b.fmu")
    # Both inputs read the same converted copy (local offset 0 of the booleans).
    inputs = lines.index("# Inputs of b.fmu - boolean: <LOCAL_OFFSET> <DIM> <FMU_VR>")
    assert lines[inputs + 1:inputs + 4] == ["2", "0 1 1", "0 1 2"]


# --------------------------------------------------------------------------- #
#                         Reset ports (container.reset)                         #
# --------------------------------------------------------------------------- #
@pytest.fixture
def resettable(area_dir) -> FMUContainer:
    container = FMUContainer("bouncing", area_dir, reset_ports=True)
    container.get_fmu("bb_position.fmu")
    container.get_fmu("bb_velocity.fmu")
    return container


def _container_txt(container: FMUContainer) -> tuple[ContainerLayout, list[str]]:
    layout = ContainerLayout.allocate(container.links.values(), container.inputs, container.outputs)
    txt = io.StringIO()
    container.make_fmu_txt(txt, 0.1, False, False, False, layout)
    return layout, txt.getvalue().splitlines()


def _reset_trigger(lines: list[str], fmu_name: str) -> int:
    return int(lines[lines.index(f"# Reset trigger of {fmu_name}: <LOCAL_OFFSET>") + 1])


@pytest.mark.area("containers/bouncing_ball")
@pytest.mark.parametrize("fmi_version, type_name", [(2, "boolean"), (3, "boolean1")])
def test_reset_ports_option(area_dir, fmi_version, type_name):
    """Each embedded FMU gets a `container.reset` input of the Boolean type of the container, with the option only."""
    container = FMUContainer("bouncing", area_dir, fmi_version=fmi_version, reset_ports=True)
    port = container.get_fmu("bb_position.fmu").ports["container.reset"]
    assert (port.is_reset, port.causality, port.type_name) == (True, "input", type_name)

    assert "container.reset" not in FMUContainer("plain", area_dir).get_fmu("bb_position.fmu").ports


@pytest.mark.area("containers/bouncing_ball")
def test_reset_ports_exposed_by_auto_input(resettable):
    """auto_input exposes each reset port as `container.<id>.reset`, stored locally: the runtime reads it there."""
    resettable.add_link("bb_position.fmu", "is_ground", "bb_velocity.fmu", "reset")
    resettable.add_implicit_rule(auto_input=True, auto_output=False, auto_link=False)
    assert {"container.bb_position.reset", "container.bb_velocity.reset"} <= set(resettable.inputs)

    layout, lines = _container_txt(resettable)
    offsets = []
    for fmu in ("bb_position", "bb_velocity"):
        name = f"container.{fmu}.reset"
        offset = layout.reset_inputs[name]
        assert f"{layout.inputs[name]} 1 1 -1 {offset}" in lines
        assert _reset_trigger(lines, f"{fmu}.fmu") == offset
        offsets.append(offset)
    assert len(set(offsets)) == 2


@pytest.mark.area("containers/bouncing_ball")
def test_reset_port_fed_by_a_link(resettable):
    """A link to a reset port is read by the container from its local variable, and never set to the FMU."""
    resettable.add_link("bb_position.fmu", "is_ground", "bb_velocity.fmu", "container.reset")
    layout, lines = _container_txt(resettable)

    link = next(iter(resettable.links.values()))
    assert _reset_trigger(lines, "bb_velocity.fmu") == layout.local_offset(layout.links[link])
    assert _reset_trigger(lines, "bb_position.fmu") == -1
    inputs = lines.index("# Inputs of bb_velocity.fmu - boolean: <LOCAL_OFFSET> <DIM> <FMU_VR>")
    assert lines[inputs + 1] == "0"


@pytest.mark.area("containers/bouncing_ball")
def test_reset_input_fans_out(resettable):
    """One container input may reset several FMUs, and feed regular inputs too: the reset ports share one local
    variable, listed first."""
    for fmu_name, port_name in (("bb_position.fmu", "container.reset"), ("bb_velocity.fmu", "container.reset"),
                                ("bb_velocity.fmu", "reset")):
        resettable.add_input("reset_all", fmu_name, port_name)
    layout, lines = _container_txt(resettable)

    offset = layout.reset_inputs["reset_all"]
    reset_vr = resettable.involved_fmu["bb_velocity.fmu"].ports["reset"].vr
    assert f"{layout.inputs['reset_all']} 1 2 -1 {offset} 1 {reset_vr}" in lines
    assert _reset_trigger(lines, "bb_position.fmu") == _reset_trigger(lines, "bb_velocity.fmu") == offset


def test_reset_port_does_not_replace_a_real_port(tmp_path):
    """An FMU with a real port named `container.reset` cannot be embedded with reset_ports: the port is not hidden."""
    container = FMUContainer("test", tmp_path, reset_ports=True)
    fmu = _fake_fmu("a.fmu", [("container.reset", "boolean", "input", 1)])
    with pytest.raises(FMUContainerError, match="reserves this name"):
        container.add_reset_port(fmu)
    assert not fmu.ports["container.reset"].is_reset


@pytest.mark.area("containers/bouncing_ball")
def test_default_reset_input_name_is_not_merged(resettable):
    """Exposed without explicit name, a reset is not merged into a container input of the same name; an explicit
    name still feeds several ports."""
    resettable.add_input("container.bb_velocity.reset", "bb_position.fmu", "container.reset")
    with pytest.raises(FMUContainerError, match="already has a variable"):
        resettable.add_input("", "bb_velocity.fmu", "container.reset")
    with pytest.raises(FMUContainerError, match="already has a variable"):
        resettable.add_implicit_rule(auto_input=True, auto_output=False, auto_link=False)

    resettable.add_input("container.bb_velocity.reset", "bb_velocity.fmu", "container.reset")
    assert len(resettable.inputs["container.bb_velocity.reset"].cport_list) == 2


@pytest.mark.area("containers/bouncing_ball")
def test_reset_port_has_no_start_value(resettable):
    with pytest.raises(FMUContainerError, match="drives the reset"):
        resettable.add_start_value("bb_position.fmu", "container.reset", "true")


@pytest.mark.area("containers/bouncing_ball")
def test_unwired_reset_port_is_a_warning(resettable, caplog):
    """A reset port neither linked nor exposed is reported as a warning, not as an unconnected input."""
    with caplog.at_level(logging.DEBUG, logger="fmu_manipulation_toolbox"):
        resettable.sanity_check(0.1)
    assert "Reset of FMU 'bb_velocity.fmu' is neither linked nor exposed" in caplog.text
    assert "container.reset' is not connected" not in caplog.text


@pytest.mark.area("containers/bouncing_ball")
def test_reset_input_in_model_description(resettable):
    resettable.add_input("", "bb_velocity.fmu", "container.reset")
    resettable.make_fmu("reset.fmu", step_size=0.001, debug=True)

    variables = {variable.get("name"): variable
                 for variable in ET.parse("reset/modelDescription.xml").getroot().find("ModelVariables")}
    variable = variables["container.bb_velocity.reset"]
    assert (variable.get("causality"), variable.get("variability")) == ("input", "discrete")
    assert variable.find("Boolean").get("start") == "false"


# --------------------------------------------------------------------------- #
#                 Initialization order of the embedded FMUs                    #
# --------------------------------------------------------------------------- #
def _cport(fmu: str, clock=None, type_name="real64", is_reset=False):
    return SimpleNamespace(fmu=SimpleNamespace(name=fmu),
                           port=SimpleNamespace(clock=clock, type_name=type_name, is_reset=is_reset))


def _link(cport_from, *cports_to):
    return SimpleNamespace(cport_from=cport_from, cport_to_list=list(cports_to))


def _order(links, fmus=("a", "b", "c", "d")):
    container = SimpleNamespace(links={i: link for i, link in enumerate(links)}, _link_graph=FMUContainer._link_graph)
    return FMUContainer.initialization_order(container, {name: rank for rank, name in enumerate(fmus)})


@pytest.mark.parametrize("links, expected", [
    ([], [0, 1, 2, 3]),                                                                   # no link
    ([_link(_cport("c"), _cport("b")), _link(_cport("b"), _cport("a"))], [2, 1, 0, 3]),  # chain c -> b -> a
    ([_link(_cport("d"), _cport("a"), _cport("b"))], [2, 3, 0, 1]),                      # fork d -> a, b
    ([_link(_cport("b"), _cport("a")), _link(_cport("a"), _cport("b")),
      _link(_cport("d"), _cport("c"))], [3, 2, 0, 1]),                                    # loop a <-> b, d -> c first
    ([_link(_cport("c"), _cport("b")), _link(_cport("b"), _cport("c")),
      _link(_cport("a"), _cport("c"))], [0, 3, 1, 2]),                                    # loop b <-> c fed by a
], ids=["no-link", "chain", "fork", "loop", "loop-fed"])
def test_initialization_order(links, expected):
    assert _order(links) == expected


@pytest.mark.parametrize("link", [
    _link(None, _cport("a")),                                     # clock fed by the importer
    _link(_cport("d", type_name="clock"), _cport("a")),           # clock
    _link(_cport("d", clock="7"), _cport("a", clock="3")),        # clocked variable
    _link(_cport("d"), _cport("a", is_reset=True)),               # container.reset trigger
    _link(_cport("a"), _cport("a")),                              # an FMU on itself
], ids=["importer-clock", "clock", "clocked", "reset", "self"])
def test_initialization_order_ignores(link):
    assert _order([link]) == [0, 1, 2, 3]


def _check_sequential(links, me=(), fmus=("a", "b", "c", "d")):
    container = SimpleNamespace(links={i: link for i, link in enumerate(links)}, _link_graph=FMUContainer._link_graph,
                                involved_fmu={name: SimpleNamespace(is_me=name in me) for name in fmus})
    FMUContainer.check_sequential_order(container, {name: rank for rank, name in enumerate(fmus)})


@pytest.mark.parametrize("links, expected", [
    ([_link(_cport("c"), _cport("b"))], "a, c, b, d"),                                # chain c -> b
    ([_link(_cport("d"), _cport("a"), _cport("b"))], "c, d, a, b"),                   # fork d -> a, b
    ([_link(_cport("a"), _cport("b")), _link(_cport("b"), _cport("a")),
      _link(_cport("d"), _cport("a"))], "c, d, a, b"),                                # loop a <-> b fed by d
], ids=["chain", "fork", "loop-fed"])
def test_sequential_order_mismatch_is_a_warning(links, expected, caplog):
    with caplog.at_level(logging.WARNING, logger="fmu_manipulation_toolbox"):
        _check_sequential(links)
    assert "the order of the configuration does not match the topological order" in caplog.text
    assert f"Topological order of the Co-Simulation FMUs: {expected}." in caplog.text


@pytest.mark.parametrize("links, me", [
    ([], ()),                                                                         # no link
    ([_link(_cport("a"), _cport("b")), _link(_cport("b"), _cport("d"))], ()),         # chain along the configuration
    ([_link(_cport("d"), _cport("a"))], ("d",)),                                      # an ME FMU feeds a CS FMU
    ([_link(_cport("c"), _cport("d")), _link(_cport("d"), _cport("a"))], ("d",)),     # c -> a through an ME FMU
    ([_link(_cport("a"), _cport("b")), _link(_cport("b"), _cport("a"))], ()),         # loop a <-> b
    ([_link(_cport("b"), _cport("c")), _link(_cport("c"), _cport("b")),
      _link(_cport("a"), _cport("c"))], ()),                                          # loop b <-> c fed by a
], ids=["no-link", "chain", "me-source", "through-me", "loop", "loop-fed"])
def test_sequential_order_match(links, me, caplog):
    with caplog.at_level(logging.WARNING, logger="fmu_manipulation_toolbox"):
        _check_sequential(links, me)
    assert caplog.text == ""


# --------------------------------------------------------------------------- #
#                          FMUs that cannot be embedded                        #
# --------------------------------------------------------------------------- #
def _fmu_of(tmp_path, descriptor: str) -> Path:
    fmu = tmp_path / "model.fmu"
    with zipfile.ZipFile(fmu, "w") as archive:
        archive.writestr("modelDescription.xml", descriptor)
    return fmu


@pytest.mark.parametrize("attributes, implementation, message", [
    ('fmiVersion="2.0"', "", "does not implement Co-Simulation"),  # a description only
    ('fmiVersion="2.0"', '<CoSimulation modelIdentifier="m"/>', "has no guid"),
    ('fmiVersion="3.0"', '<CoSimulation modelIdentifier="m"/>', "has no instantiationToken"),
], ids=["description-only", "fmi2-without-guid", "fmi3-without-token"])
def test_an_fmu_that_cannot_be_embedded_is_refused_clearly(tmp_path, attributes, implementation, message):
    fmu = _fmu_of(tmp_path, f'<fmiModelDescription {attributes} modelName="m">{implementation}<ModelVariables/>'
                            '</fmiModelDescription>')
    with pytest.raises(FMUContainerError, match=message):
        FMUContainer("test", tmp_path).get_fmu(fmu.name)


# --------------------------------------------------------------------------- #
#                    Clocks and clocked variables are not exposed               #
# --------------------------------------------------------------------------- #
@pytest.fixture
def node(tmp_path) -> FMUContainer:
    """A container embedding an LS-BUS node: two clocks and two variables clocked by them."""
    shutil.copy(REPOSITORY / "tests" / "data" / "ls-bus" / "node1.fmu", tmp_path)
    container = FMUContainer("test", tmp_path)
    container.get_fmu("node1.fmu")
    return container


@pytest.mark.parametrize("port", ["CanChannel.Tx_Clock", "CanChannel.Tx_Data"], ids=["clock", "clocked"])
def test_a_clock_or_a_clocked_variable_is_not_exposed_as_output(node, port, caplog):
    with caplog.at_level(logging.ERROR, logger="fmu_manipulation_toolbox"):
        node.add_output("node1.fmu", port, "")      # reported, left out: the build goes on
    assert not node.outputs
    assert "clocks and clocked variables cannot be exposed" in caplog.text


@pytest.mark.parametrize("port", ["CanChannel.Rx_Clock", "CanChannel.Rx_Data"], ids=["clock", "clocked"])
def test_a_clock_or_a_clocked_variable_is_not_exposed_as_input(node, port, caplog):
    with caplog.at_level(logging.ERROR, logger="fmu_manipulation_toolbox"):
        node.add_input("", "node1.fmu", port)
    assert not node.inputs
    assert "clocks and clocked variables cannot be exposed" in caplog.text


def test_implicit_rules_leave_out_clocks_and_clocked_variables(node, caplog):
    with caplog.at_level(logging.WARNING, logger="fmu_manipulation_toolbox"):
        node.add_implicit_rule(auto_input=True, auto_output=True, auto_link=False, auto_local=True)
    assert not node.inputs and not node.outputs
    for port in ("CanChannel.Rx_Clock", "CanChannel.Rx_Data", "CanChannel.Tx_Clock", "CanChannel.Tx_Data"):
        assert f"{port}' is not exposed" in caplog.text


# --------------------------------------------------------------------------- #
#                 Time-based input clocks neither linked nor exposed            #
# --------------------------------------------------------------------------- #
CLOCKED_DESCRIPTOR = """<fmiModelDescription fmiVersion="3.0" modelName="m" instantiationToken="{t}">
  <CoSimulation modelIdentifier="m" hasEventMode="true"/>
  <ModelVariables>
    <Clock name="periodic" valueReference="1" causality="input" intervalVariability="constant" intervalDecimal="0.1"/>
    <Clock name="triggered" valueReference="2" causality="input" intervalVariability="triggered"/>
  </ModelVariables>
</fmiModelDescription>"""


@pytest.fixture
def clocked(tmp_path) -> FMUContainer:
    """A container embedding an FMU with a periodic and a triggered input clock."""
    fmu = _fmu_of(tmp_path, CLOCKED_DESCRIPTOR)
    container = FMUContainer("test", tmp_path)
    container.get_fmu(fmu.name)
    return container


def test_an_unlinked_time_based_input_clock_is_scheduled(clocked):
    links = clocked.scheduled_clock_links()
    assert [(link.cport_from, [cport.port.name for cport in link.cport_to_list]) for link in links] \
        == [(None, ["periodic"])]
    assert not clocked.links                     # the rules are not modified


def test_a_linked_time_based_input_clock_is_not_scheduled_again(clocked):
    clocked.add_link("model.fmu", "periodic", "model.fmu", "triggered")
    assert clocked.scheduled_clock_links() == []


def test_sanity_check_tells_the_scheduled_clocks_apart(clocked, caplog):
    with caplog.at_level(logging.INFO, logger="fmu_manipulation_toolbox"):
        clocked.sanity_check(0.1)
    assert "Input clock 'model.fmu/periodic' is not linked: the container schedules it." in caplog.text
    assert "Input 'model.fmu/triggered' is not connected." in caplog.text


DATA_DIR = Path(__file__).parent.parent / "data"


@pytest.fixture
def aggregates(tmp_path) -> Path:
    """Two FMI-2 FMUs whose real ports are the elements of arrays with value references that are not consecutive:
    `u[1]` (7), `u[2]` (9), `y[1]` (8), `y[2]` (10) (the Feedthrough of the Reference-FMUs, renamed)."""
    source = DATA_DIR / "compile" / "2.0" / "Feedthrough.fmu"
    with zipfile.ZipFile(source) as archive:
        text = archive.read("modelDescription.xml").decode()
    for old, new in (('name="Float64_continuous_output"', 'name="y[1]"'),
                     ('name="Float64_discrete_output" valueReference="10" causality="output" variability="discrete"',
                      'name="y[2]" valueReference="10" causality="output"'),
                     ('name="Float64_continuous_input"', 'name="u[1]"'),
                     ('name="Float64_discrete_input" valueReference="9" causality="input" variability="discrete"',
                      'name="u[2]" valueReference="9" causality="input"')):
        assert old in text
        text = text.replace(old, new)
    for name in ("a.fmu", "b.fmu"):
        with zipfile.ZipFile(source) as zin, zipfile.ZipFile(tmp_path / name, "w") as zout:
            for item in zin.infolist():
                zout.writestr(item, text if item.filename == "modelDescription.xml" else zin.read(item))
    return tmp_path


def _section(lines: list[str], header: str) -> list[str]:
    """Entries of a section of `container.txt` whose first line is their number."""
    start = lines.index(header) + 1
    return lines[start + 1:start + 1 + int(lines[start].split()[0])]


def test_fmi2_aggregate_with_value_references_not_consecutive(aggregates):
    port = FMUContainer("c", aggregates, fmi_version=3).get_fmu("a.fmu").ports["y"]
    assert (port.is_fmi2_aggregate, port.size(), port.vrs) == (True, 2, [8, 10])


def test_fmi2_aggregate_link_exchanges_each_element(aggregates):
    container = FMUContainer("c", aggregates, fmi_version=3)
    container.add_link("a.fmu", "y", "b.fmu", "u")
    layout, lines = _container_txt(container)
    offset = layout.local_offset(layout.links[next(iter(container.links.values()))])
    assert _section(lines, "# Outputs of a.fmu - real64: <LOCAL_OFFSET> <DIM> <FMU_VR>") == \
        [f"{offset} 1 8", f"{offset + 1} 1 10"]
    assert _section(lines, "# Inputs of b.fmu - real64: <LOCAL_OFFSET> <DIM> <FMU_VR>") == \
        [f"{offset} 1 7", f"{offset + 1} 1 9"]


def test_fmi2_aggregate_start_value_of_each_element(aggregates):
    container = FMUContainer("c", aggregates, fmi_version=3)
    container.get_fmu("a.fmu")
    container.add_start_value("a.fmu", "u", "1 3")
    _, lines = _container_txt(container)
    assert _section(lines, "# Start values of a.fmu - real64: <FMU_VR> <DIM> <RESET> <VALUE>") == \
        ["7 1 1 1", "9 1 1 3"]


def test_fmi2_aggregate_exposed_through_a_local_variable(aggregates):
    """The runtime exchanges a port of an FMI-2 FMU as one scalar: an exposed aggregate is a local variable of the
    container, whose elements are exchanged one by one with the FMU."""
    container = FMUContainer("c", aggregates, fmi_version=3)
    container.get_fmu("a.fmu")
    container.add_output("a.fmu", "y", "y")
    container.add_input("u", "a.fmu", "u")
    layout, lines = _container_txt(container)

    output, local_input = layout.local_offset(layout.outputs["y"]), layout.local_offset(layout.aggregate_inputs["u"])
    assert layout.outputs["y"] == layout.aggregate_outputs["y"]
    assert f"{layout.outputs['y']} 2 1 -1 {output}" in lines
    assert f"{layout.inputs['u']} 2 1 -1 {local_input}" in lines
    assert f"{layout.aggregate_inputs['u']} 2 1 -1 {local_input}" in lines
    assert _section(lines, "# Outputs of a.fmu - real64: <LOCAL_OFFSET> <DIM> <FMU_VR>") == \
        [f"{output} 1 8", f"{output + 1} 1 10"]
    assert _section(lines, "# Inputs of a.fmu - real64: <LOCAL_OFFSET> <DIM> <FMU_VR>") == \
        [f"{local_input} 1 7", f"{local_input + 1} 1 9"]


def test_an_unknown_me_solver_is_refused(tmp_path):
    with pytest.raises(FMUContainerError, match="Unknown ME solver 'rk45'"):
        FMUContainer("unknown", tmp_path).make_fmu("unknown.fmu", me_solver="rk45")


def test_negative_mt_threshold_is_refused(tmp_path):
    with pytest.raises(FMUContainerError, match="cannot be negative"):
        FMUContainer("negative", tmp_path).make_fmu("negative.fmu", mt=True, mt_threshold=-1.0)
