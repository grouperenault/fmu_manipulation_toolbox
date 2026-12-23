"""Builder of FMU Containers."""

import getpass
import logging
import math
import os
import shutil
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any, TypeVar

from ..model_description import ModelDescription
from ..operations import FMUError
from ..terminals import TerminalError
from ..textfiles import ENCODING
from ..version import __version__ as tool_version
from . import xcp
from .embedded import EmbeddedFMU, EmbeddedFMUPort
from .errors import FMUContainerError
from .layout import ContainerLayout
from .rules import AutoWired, ContainerInput, ContainerPort, Link
from .txt import ClockList, FMUIOList, InvolvedFMU, LocalVariable, Port
from .types import ALL_TYPES, CONTAINER_TXT_VERSION, ME_SOLVER, ME_SOLVERS, MT_THRESHOLD, TIME_BASED_CLOCKS

logger = logging.getLogger("fmu_manipulation_toolbox")

# Step size of a container whose FMUs declare none.
DEFAULT_STEP_SIZE = 0.1

_PathT = TypeVar("_PathT", str, Path)


def _exact(value: float) -> Fraction:
    """A step size as a fraction, from its shortest decimal representation: `0.3` is 3/10, not the binary float."""
    return Fraction(repr(float(value)))


def deduce_step_size(step_sizes: list[tuple[float, bool]]) -> float | None:
    """Deduce the step size of a container from the step sizes of its FMUs.

    The step size is the least common multiple of the step sizes of the FMUs that cannot handle variable step
    sizes, computed exactly (`0.1` and `0.25` give `0.5`). If all FMUs support variable steps, it is the largest
    step size. Step sizes that are not strictly positive are ignored.

    Args:
        step_sizes: One `(step_size, variable)` pair per FMU, `variable` telling whether the FMU can handle a
            variable communication step size.

    Returns:
        float | None: The deduced step size in seconds, or `None` without any usable step size.
    """
    step_sizes = [(step_size, variable) for step_size, variable in step_sizes if step_size > 0]
    fixed = [_exact(step_size) for step_size, variable in step_sizes if not variable]
    if fixed:
        # lcm(a/b, c/d) = lcm(a, c) / gcd(b, d)
        return float(Fraction(math.lcm(*(f.numerator for f in fixed)), math.gcd(*(f.denominator for f in fixed))))
    if step_sizes:
        return max(step_size for step_size, _ in step_sizes)
    return None


@dataclass
class Platform:
    """Binary of the container runtime for one OS: directory in the toolbox resources, library suffix, directory in
    the container."""
    origin_bindir: str
    suffixe: str
    target_bindir: str


class FMUContainer:
    """Builds an FMU Container that embeds multiple FMUs into a single FMU.

    An `FMUContainer` acts as both an FMI co-simulation FMU and an FMI importer.
    It loads embedded FMUs, wires their ports together, and generates the
    `modelDescription.xml`, the runtime configuration (`container.txt`), and the
    final `.fmu` archive.

    Examples:
        ```python
        from pathlib import Path
        from fmu_manipulation_toolbox.container import FMUContainer

        container = FMUContainer("bouncing", Path("fmus"), fmi_version=2)
        container.get_fmu("bb_position.fmu")
        container.get_fmu("bb_velocity.fmu")
        container.add_link("bb_position.fmu", "is_ground",
                           "bb_velocity.fmu", "reset")
        container.add_implicit_rule(auto_input=True, auto_output=True)
        container.make_fmu("bouncing.fmu", step_size=0.1)
        ```

    Attributes:
        fmu_directory (Path): Directory containing the source FMUs.
        identifier (str): Model identifier for the container.
        fmi_version (int): FMI version of the container interface (`2` or `3`).
        involved_fmu (OrderedDict[str, EmbeddedFMU]): Embedded FMUs, keyed
            by filename, in insertion order.
        inputs (dict[str, ContainerInput]): Container input ports, keyed by
            exposed name.
        outputs (dict[str, ContainerPort]): Container output ports, keyed by
            exposed name.
        links (dict[ContainerPort, Link]): Internal links between embedded FMUs.
        start_values (dict[ContainerPort, str]): Start values for embedded FMU ports.
        start_time (float | None): Start time of the default experiment; `None` to take
            the one of the first embedded FMU.
        stop_time (float | None): Stop time of the default experiment; `None` to take
            the one of the first embedded FMU.

    Raises:
        FMUContainerError: If the FMU directory is invalid.
    """

    #: Name of the virtual input added to each embedded FMU by the option `reset_ports`.
    RESET_PORT = "container.reset"

    def __init__(self, identifier: str, fmu_directory: str | Path, description_pathname=None, fmi_version=2,
                 reset_ports=False):
        self.fmu_directory = Path(fmu_directory)
        self.identifier = identifier
        if not self.fmu_directory.is_dir():
            raise FMUContainerError(f"'{self.fmu_directory}' is not a valid directory.")
        self.involved_fmu = InvolvedFMU()

        self.description_pathname = description_pathname
        self.fmi_version = fmi_version
        self.reset_ports = reset_ports

        self.start_time: float | None = None
        self.stop_time: float | None = None

        self.have_me = False

        # Rules
        self.inputs: dict[str, ContainerInput] = {}
        self.outputs: dict[str, ContainerPort] = {}
        self.links: dict[ContainerPort, Link] = {}

        self.rules: dict[ContainerPort, str] = {}
        self.start_values: dict[ContainerPort, str] = {}
        self.terminal_parameters: list[tuple[ContainerPort, ContainerPort]] = []
        # What feeds each input of the embedded FMUs: a container input or a link, never both, never two (B6).
        self.input_feeders: dict[ContainerPort, str] = {}

    def get_fmu(self, fmu_filename: str, name: str | None = None) -> EmbeddedFMU:
        """Load an embedded FMU from the FMU directory.

        An embedded FMU is designated by its name: its filename, or the name of an instance when the same FMU is
        embedded several times. Each instance is a distinct embedded FMU, extracted in its own directory of the
        container. If the FMU has already been loaded, returns the cached instance.

        Args:
            fmu_filename (str): Filename of the FMU (e.g. `"model.fmu"`).
            name (str | None): Name of the instance (e.g. `"model-1.fmu"`). Defaults to the filename. Once loaded,
                the instance is designated by this name in every rule.

        Returns:
            EmbeddedFMU: The loaded and analysed FMU.

        Raises:
            FMUContainerError: If the FMU cannot be loaded, or if `name` already designates another file.
        """
        fmu_name = Path(name or fmu_filename).name
        if fmu_name in self.involved_fmu:
            fmu = self.involved_fmu[fmu_name]
            if name is not None:  # a rule designates the FMU by name only: no file to compare with
                loaded_from = Path(fmu.fmu.fmu_filename).resolve()
                if loaded_from != (self.fmu_directory / fmu_filename).resolve():
                    raise FMUContainerError(f"'{fmu_name}' already designates '{fmu.fmu.fmu_filename}': "
                                            f"it cannot also designate '{fmu_filename}'.")
            return fmu

        try:
            fmu = EmbeddedFMU(self.fmu_directory / fmu_filename, name=fmu_name)
        except (FMUContainerError, FMUError) as e:
            raise FMUContainerError(f"Cannot load '{fmu_filename}': {e}") from e

        if not fmu.fmi_version == self.fmi_version:
            logger.warning(f"FMU '{fmu.name}' (FMI-{fmu.fmi_version}) is embedded in an FMI-{self.fmi_version} "
                           f"container.")
        if self.reset_ports:
            self.add_reset_port(fmu)
        self.involved_fmu[fmu.name] = fmu

        if fmu.is_me:
            fmu_type = "ME"
            self.have_me = True
        else:
            fmu_type = "CS"

        logger.info(f"Involved FMU #{len(self.involved_fmu)}: {fmu}, {fmu_type}.")

        return fmu

    def add_reset_port(self, fmu: EmbeddedFMU):
        """Add the virtual `container.reset` input to an embedded FMU (option `reset_ports`).

        When this input is `true` at the start of an internal step, the container resets the FMU and initializes it
        again at the current time; the input goes back to `false` at the end of the step. Its type is the Boolean
        of the container (`fmi2Boolean` or `fmi3Boolean`).

        Args:
            fmu (EmbeddedFMU): The embedded FMU.

        Raises:
            FMUContainerError: If the FMU already has a port named `container.reset`.
        """
        if self.RESET_PORT in fmu.ports:
            raise FMUContainerError(f"FMU '{fmu.name}' has a port named '{self.RESET_PORT}': it cannot be embedded "
                                    f"with the option reset_ports, which reserves this name.")
        port = EmbeddedFMUPort("boolean" if self.fmi_version == 2 else "boolean1", {
            "name": self.RESET_PORT,
            "valueReference": -1,   # no value reference in the FMU
            "causality": "input",
            "variability": "discrete",
            "start": "false",
            "description": f"Reset of the embedded FMU '{fmu.name}'",
        })
        port.is_reset = True
        fmu.ports[self.RESET_PORT] = port

    def reset_input_name(self, fmu: EmbeddedFMU) -> str:
        """Name under which the container exposes the `container.reset` input of `fmu`."""
        return f"container.{fmu.id}.reset"

    def _default_reset_input_name(self, fmu: EmbeddedFMU) -> str:
        """`reset_input_name`, for an exposure without explicit name (`auto_input`, or `add_input` with an empty
        name): an input or an output of the container may already have this name (e.g. an input of a sub-container
        exposed by `auto_input`), and the reset must not be merged into it.

        Raises:
            FMUContainerError: If the name is already used by the container.
        """
        name = self.reset_input_name(fmu)
        if name in self.inputs or name in self.outputs:
            raise FMUContainerError(f"Cannot expose the reset of FMU '{fmu.name}' as '{name}': the container already "
                                    f"has a variable of this name.")
        return name

    def mark_ruled(self, cport: ContainerPort, rule: str):
        if cport in self.rules:
            previous_rule = self.rules[cport]
            if rule not in ("OUTPUT", "LINK") and previous_rule not in ("OUTPUT", "LINK"):
                raise FMUContainerError(f"{cport} is already used as {previous_rule.lower()}: it cannot also be used "
                                        f"as {rule.lower()}.")

        self.rules[cport] = rule

    def check_not_fed(self, cport: ContainerPort, feeder: str):
        """Refuse a second feeder (container input or link) for an input of an embedded FMU.

        Clocks are excepted: LS-BUS connects input clocks together.

        Raises:
            FMUContainerError: If the input is already fed.
        """
        if cport.port.type_name != "clock" and cport in self.input_feeders:
            raise FMUContainerError(f"{cport} is already fed by {self.input_feeders[cport]}: "
                                    f"it cannot also be fed by {feeder}.")

    def get_all_cports(self):
        cport_list = []
        for fmu in self.involved_fmu.values():
            for port_name in fmu.ports:
                try:
                    cport = ContainerPort(fmu, port_name)
                    cport_list.append(cport)
                except FMUContainerError:
                    pass

        return cport_list

    def add_input(self, container_port_name: str, to_fmu_filename: str, to_port_name: str):
        """Expose a port of an embedded FMU as a container input.

        Multiple embedded FMU ports can be connected to the same container
        input (fan-out), provided they share the same type and causality.

        Args:
            container_port_name (str): Exposed name on the container. If empty,
                defaults to `to_port_name`, or `container.<id>.reset` for the
                `container.reset` port (refused when that name is already used).
            to_fmu_filename (str): Filename of the embedded FMU.
            to_port_name (str): Name of the input port on the embedded FMU.

        Raises:
            FMUContainerError: If the FMU or the port does not exist, if the port
                causality is not `"input"`, `"parameter"` or `"structuralParameter"` (a scalar that gives no
                dimension), or if types do not match an existing input with the same name.
        """
        try:
            cport_to = ContainerPort(self.get_fmu(to_fmu_filename), to_port_name)
        except FMUContainerError as e:
            raise FMUContainerError(f"Cannot add input '{container_port_name or to_port_name}': {e.reason}") from e

        if not container_port_name:
            container_port_name = self._default_reset_input_name(cport_to.fmu) if cport_to.port.is_reset \
                else to_port_name

        if cport_to.port.causality not in ("input", "parameter", "structuralParameter"):  # check causality
            raise FMUContainerError(f"Cannot use {cport_to} as an input of the container: its causality is "
                                    f"'{cport_to.port.causality}'.")
        if not cport_to.is_exposable("INPUT"):
            return
        if cport_to.port.causality == "structuralParameter":
            cport_to.check_structural_parameter()

        feeder = f"the container input '{container_port_name}'"
        self.check_not_fed(cport_to, feeder)
        try:
            input_port = self.inputs[container_port_name]
            input_port.add_cport(cport_to)
        except KeyError:
            self.inputs[container_port_name] = ContainerInput(container_port_name, cport_to)
        self.input_feeders[cport_to] = feeder

        logger.debug(f"{cport_to} is an input of the container.")
        self.mark_ruled(cport_to, 'INPUT')

    def add_output(self, from_fmu_filename: str, from_port_name: str, container_port_name: str):
        """Expose a port of an embedded FMU as a container output.

        Args:
            from_fmu_filename (str): Filename of the embedded FMU.
            from_port_name (str): Name of the output port on the embedded FMU.
            container_port_name (str): Exposed name on the container. If empty,
                defaults to `from_port_name`.

        Raises:
            FMUContainerError: If the FMU or the port does not exist, if the port
                causality is not `"output"` or `"local"`, or if the exposed name is
                already used.
        """
        if not container_port_name:  # empty is allowed
            container_port_name = from_port_name

        try:
            cport_from = ContainerPort(self.get_fmu(from_fmu_filename), from_port_name)
        except FMUContainerError as e:
            raise FMUContainerError(f"Cannot add output '{container_port_name}': {e.reason}") from e

        if cport_from.port.causality not in ("output", "local"):  # check causality
            raise FMUContainerError(f"Cannot use {cport_from} as an output of the container: its causality is "
                                    f"'{cport_from.port.causality}'.")
        if not cport_from.is_exposable("OUTPUT"):
            return

        if container_port_name in self.outputs:
            raise FMUContainerError(f"The output '{container_port_name}' of the container is already connected to "
                                    f"port {self.outputs[container_port_name].label}.")

        logger.debug(f"{cport_from} is an output of the container.")
        self.mark_ruled(cport_from, 'OUTPUT')
        self.outputs[container_port_name] = cport_from

    def drop_port(self, from_fmu_filename: str, from_port_name: str):
        """Explicitly ignore an output port of an embedded FMU.

        Prevents the port from being auto-exposed or flagged as unconnected.

        Args:
            from_fmu_filename (str): Filename of the embedded FMU.
            from_port_name (str): Name of the output port to drop.

        Raises:
            FMUContainerError: If the FMU or the port does not exist, or if the
                port causality is not `"output"`.
        """

        try:
            cport_from = ContainerPort(self.get_fmu(from_fmu_filename), from_port_name)
        except FMUContainerError as e:
            raise FMUContainerError(f"Cannot drop port: {e.reason}") from e

        if not cport_from.port.causality == "output":  # check causality
            raise FMUContainerError(f"Cannot drop {cport_from}: its causality is '{cport_from.port.causality}', not "
                                    f"'output'.")

        logger.debug(f"{cport_from} is dropped.")
        self.mark_ruled(cport_from, 'DROP')

    def add_link(self, from_fmu_filename: str, from_port_name: str, to_fmu_filename: str, to_port_name: str):
        """Connect an output of one embedded FMU to an input of another.

        If both port names match FMI Terminal definitions, a terminal-level
        connection is made (connecting all member ports). Otherwise, a regular
        port-to-port link is created.

        Args:
            from_fmu_filename (str): Filename of the source FMU.
            from_port_name (str): Output port name (or terminal name).
            to_fmu_filename (str): Filename of the destination FMU.
            to_port_name (str): Input port name (or terminal name).

        Raises:
            FMUContainerError: If an FMU or a port does not exist, if port
                causalities are invalid or types
                are incompatible.
        """
        fmu_from = self.get_fmu(from_fmu_filename)
        fmu_to = self.get_fmu(to_fmu_filename)

        if from_port_name in fmu_from.terminals and to_port_name in fmu_to.terminals:
            # TERMINAL Connection
            terminal1 = fmu_from.terminals[from_port_name]
            terminal2 = fmu_to.terminals[to_port_name]
            if terminal1 == terminal2:
                logger.debug(f"Plugging the terminals '{terminal1.path}' and '{terminal2.path}'.")
                try:
                    links = terminal1.connect(terminal2)
                except TerminalError as e:
                    raise FMUContainerError(f"Cannot plug the terminals of '{fmu_from.name}' and '{fmu_to.name}': "
                                            f"{e}") from e
                for terminal1_port_name, terminal2_port_name in links:
                    self.add_link_regular(fmu_from, terminal1_port_name, fmu_to, terminal2_port_name)
                for terminal1_port_name, terminal2_port_name in terminal1.connected_parameters(terminal2):
                    self.terminal_parameters.append((ContainerPort(fmu_from, terminal1_port_name),
                                                     ContainerPort(fmu_to, terminal2_port_name)))
            else:
                logger.error(f"Cannot plug the incompatible terminals '{terminal1.path}' and '{terminal2.path}'.")
        else:
            # REGULAR port connection
            try:
                self.add_link_regular(fmu_from, from_port_name, fmu_to, to_port_name)
            except FMUContainerError as e:
                paths = fmu_from.terminals.paths_of(from_port_name) + fmu_to.terminals.paths_of(to_port_name)
                if paths:
                    raise FMUContainerError(f"{e.reason} A nested terminal is designated by its full path: "
                                            f"{', '.join(paths)}.") from e
                raise

    def add_link_regular(self, fmu_from: EmbeddedFMU, from_port_name: str, fmu_to: EmbeddedFMU, to_port_name: str):

        try:
            cport_from = ContainerPort(fmu_from, from_port_name)
            cport_to = ContainerPort(fmu_to, to_port_name)
        except FMUContainerError as e:
            raise FMUContainerError(f"Cannot link '{from_port_name}' to '{to_port_name}': {e.reason}") from e

        if cport_to.port.causality == "output" and cport_from.port.causality == "input":
            logger.debug("Link orientation inverted.")
            tmp = cport_to
            cport_to = cport_from
            cport_from = tmp

        feeder = f"a link from port {cport_from.label}"
        self.check_not_fed(cport_to, feeder)
        try:
            local = self.links[cport_from]
        except KeyError:
            local = Link(cport_from)
            self.links[cport_from] = local

        local.add_target(cport_to)  # Causality is check in the add() function
        self.input_feeders[cport_to] = feeder

        logger.debug(f"Link: {cport_from.label} → {cport_to.label}.")
        self.mark_ruled(cport_from, 'LINK')
        self.mark_ruled(cport_to, 'LINK')

        # If either side is an FMI-2 array aggregate, also mark each
        # underlying scalar element port as LINK so it is not reported
        # as unconnected.
        for cport in (cport_from, cport_to):
            for elt_name in cport.port.element_names:
                try:
                    self.mark_ruled(ContainerPort(cport.fmu, elt_name), 'LINK')
                except FMUContainerError:
                    pass

    def add_start_value(self, fmu_filename: str, port_name: str, value: str):
        """Set a start value for a port of an embedded FMU.

        The value is automatically converted to the appropriate type
        (float, int, bool, or string).

        Args:
            fmu_filename (str): Filename of the embedded FMU.
            port_name (str): Name of the port.
            value (str): Start value as a string (a Python `bool`, e.g. a JSON `true`, is accepted for a
                Boolean port).

        Raises:
            FMUContainerError: If the FMU or the port does not exist, if the port
                type has no start value (binary, clock), or if the value cannot be
                converted to the port's type.
        """

        try:
            cport = ContainerPort(self.get_fmu(fmu_filename), port_name)
        except FMUContainerError as e:
            raise FMUContainerError(f"Cannot set start value: {e.reason}") from e

        if cport.port.is_reset:
            raise FMUContainerError(f"Start value cannot be set on {cport}: it drives the reset of the FMU.")

        self.start_values[cport] = self.start_value_text(cport, value)

    @staticmethod
    def start_value_text(cport: ContainerPort, value) -> str:
        """The start value `value` of `cport`, checked and formatted for `container.txt`.

        Raises:
            FMUContainerError: If the port type has no start value (binary, clock), or if the value cannot be
                converted to the port's type.
        """
        if isinstance(value, bool):     # JSON true/false: str() would give 'True'/'False'
            value = "true" if value else "false"

        # Check dimensions
        value_tokens = str(value).split(' ')
        if not len(value_tokens) == cport.port.size():
            raise FMUContainerError(f"The start value of {cport} does not match its dimension "
                                    f"{cport.port.size()}.")

        # Check type
        for token in value_tokens:
            try:
                if cport.port.type_name.startswith('real'):
                    float(token)
                elif cport.port.type_name.startswith('integer') or  cport.port.type_name.startswith('uinteger'):
                    int(token)
                elif cport.port.type_name.startswith('boolean'):
                    if token not in ("true", "false", "0", "1"):
                        raise ValueError(f"Invalid boolean value: '{token}'")
                elif cport.port.type_name == 'string':
                    pass
                else:
                    raise FMUContainerError(f"Start value cannot be set on {cport} of type '{cport.port.type_name}'.")
            except ValueError:
                raise FMUContainerError(f"Start value of {cport} is not conforming to the format of "
                                        f"'{cport.port.type_name}'.") from None

        # Format is different for string
        if cport.port.type_name == 'string':
            value = "\n" + "\n".join(value_tokens)

        return value

    def apply_terminal_parameters(self):
        """Give to the parameters of Configuration terminals the value of the connected Bus Simulation.

        These variables are parameters: they cannot be linked. The value is propagated when it is known at build
        time, unless the user has set a start value.
        """
        for cport1, cport2 in self.terminal_parameters:
            if cport1.port.causality == "parameter" and cport2.port.causality != "parameter":
                target, source = cport1, cport2
            elif cport2.port.causality == "parameter" and cport1.port.causality != "parameter":
                target, source = cport2, cport1
            else:
                logger.debug(f"No value to propagate between {cport1} and port {cport2.label}.")
                continue

            if target in self.start_values:
                logger.debug(f"The start value of {target} is kept: port {source.label} is not propagated.")
            elif source.port.start_value is None:
                logger.warning(f"The value of {source} is known at runtime only: it is not propagated to port "
                               f"{target.label}.")
            else:
                logger.info(f"The start value of {target} is taken from port {source.label}: "
                            f"{source.port.start_value}.")
                self.add_start_value(target.fmu.name, target.port.name, source.port.start_value)

    def find_inputs(self, port_to_connect: EmbeddedFMUPort) -> list[ContainerPort]:
        candidates = []
        for cport in self.get_all_cports():
            if (cport.port.causality == 'input' and cport not in self.rules and cport.port.name == port_to_connect.name
                    and cport.port.type_name == port_to_connect.type_name):
                candidates.append(cport)
        return candidates

    def add_implicit_rule(self, auto_input=True, auto_output=True, auto_link=True, auto_parameter=False,
                          auto_local=False) -> AutoWired:
        """Automatically wire unconnected ports of embedded FMUs.

        Processes all ports in the following order:

        1. **auto_link**: Connect outputs to inputs with matching names and types.
        2. **auto_output**: Expose remaining unconnected outputs.
        3. **auto_local**: Expose local variables.
        4. **auto_input**: Expose remaining unconnected inputs.
        5. **auto_parameter**: Expose parameters.
        6. Always: expose the variables that configure the XCP services of the embedded FMUs (FMI-LS-XCP), as
           `<fmu id>.<variable>`.

        Args:
            auto_input (bool): Expose unconnected input ports.
            auto_output (bool): Expose unconnected output ports.
            auto_link (bool): Link matching output/input ports automatically.
            auto_parameter (bool): Expose parameter ports.
            auto_local (bool): Expose local variables.

        Returns:
            AutoWired: Record of all automatically created rules.
        """
        auto_wired = AutoWired()
        all_cports = self.get_all_cports()
        # Candidates of the auto-links, by (name, type), in the order of `all_cports`: same result as `find_inputs`,
        # without going through every port for each output.
        inputs_by_signature: dict[tuple[str, str], list[ContainerPort]] = defaultdict(list)
        for cport in all_cports:
            if cport.port.causality == 'input':
                inputs_by_signature[(cport.port.name, cport.port.type_name)].append(cport)

        # Auto Link outputs. The instances of an FMU share its port names: they are never auto-linked, otherwise an
        # output would feed the inputs of every instance.
        for cport in all_cports:
            if cport.port.causality == 'output':
                candidates_cport_list = [candidate for candidate in
                                         inputs_by_signature[(cport.port.name, cport.port.type_name)]
                                         if candidate not in self.rules and not candidate.fmu.is_instance]
                if auto_link and candidates_cport_list and not cport.fmu.is_instance:
                    for candidate_cport in candidates_cport_list:
                        logger.info(f"Auto link: {cport.label} → {candidate_cport.label}.")
                        self.add_link(cport.fmu.name, cport.port.name,
                                      candidate_cport.fmu.name, candidate_cport.port.name)
                        auto_wired.add_link(cport.fmu.name, cport.port.name,
                                            candidate_cport.fmu.name, candidate_cport.port.name)
                elif auto_output and cport not in self.rules and cport.port.is_clocked:
                    logger.warning(f"Auto output: port {cport.label} is not exposed: clocks and clocked variables "
                                   f"cannot be "
                                   f"exposed.")
                elif auto_output and cport not in self.rules:
                    output_name = self._auto_name(cport)
                    logger.info(f"Auto output: port {cport.label} exposed as '{output_name}'.")
                    self.add_output(cport.fmu.name, cport.port.name, output_name)
                    auto_wired.add_output(cport.fmu.name, cport.port.name, output_name)
            elif cport.port.causality == 'local':
                local_portname = None
                if cport.port.name.startswith("container."):
                    local_portname = "container." + cport.fmu.id + "." + cport.port.name[10:]
                    logger.info(f"Profiling: port {cport.label} exposed.")
                elif auto_local and cport.port.is_clocked:
                    logger.debug(f"Auto local: port {cport.label} is not exposed: clocks and clocked variables cannot "
                                 f"be exposed.")
                elif auto_local:
                    local_portname = cport.fmu.id + "." + cport.port.name
                    logger.info(f"Auto local: port {cport.label} exposed as '{local_portname}'.")
                if local_portname:
                    self.add_output(cport.fmu.name, cport.port.name, local_portname)
                    auto_wired.add_output(cport.fmu.name, cport.port.name, local_portname)

        # Auto link inputs
        for cport in all_cports:
            if cport not in self.rules:
                if auto_parameter and cport.port.causality == 'parameter':
                    parameter_name = cport.fmu.id + "." + cport.port.name
                    logger.info(f"Auto parameter: port {cport.label} exposed as '{parameter_name}'.")
                    self.add_input(parameter_name, cport.fmu.name, cport.port.name)
                    auto_wired.add_parameter(parameter_name, cport.fmu.name, cport.port.name)
                elif auto_input and cport.port.causality == 'input' and cport.port.type_name == "clock" \
                        and cport.port.interval_variability in TIME_BASED_CLOCKS:
                    logger.info(f"Auto input: port {cport.label} is not exposed (a clock cannot be): the container "
                                f"schedules it.")
                elif auto_input and cport.port.causality == 'input' and cport.port.is_clocked:
                    logger.warning(f"Auto input: port {cport.label} is not exposed: clocks and clocked variables "
                                   f"cannot be "
                                   f"exposed.")
                elif auto_input and cport.port.causality == 'input' :
                    input_name = self._default_reset_input_name(cport.fmu) if cport.port.is_reset \
                        else self._auto_name(cport)
                    logger.info(f"Auto input: port {cport.label} exposed as '{input_name}'.")
                    self.add_input(input_name, cport.fmu.name, cport.port.name)
                    auto_wired.add_input(input_name, cport.fmu.name, cport.port.name)

        # FMI-LS-XCP: the variables that configure the XCP services of the embedded FMUs, whatever the options
        xcp.expose_variables(self, auto_wired)

        logger.info(f"Automatic wiring: {auto_wired}")

        return auto_wired

    def _auto_name(self, cport: ContainerPort) -> str:
        """Name under which `auto_input` / `auto_output` expose `cport`: its port name, or `<id>.<port>` when the
        port name is already exposed, as an input or as an output (the instances of an FMU share its port names,
        and the variables of the container need distinct names)."""
        if cport.port.name in self.inputs or cport.port.name in self.outputs:
            return f"{cport.fmu.id}.{cport.port.name}"
        return cport.port.name

    def default_step_size(self) -> float:
        """Compute the default step size from embedded FMUs.

        The step size is the least common multiple of the step sizes of the FMUs that
        impose their step (`fixedInternalStepSize` of FMI-3, or no variable step size),
        computed exactly (`0.1` and `0.25` give `0.5`). Otherwise, returns the largest step size.
        FMUs without step size are ignored; without any step size, the default is 0.1 s.

        Returns:
            float: Computed step size in seconds.
        """
        step_sizes = {fmu.name: fmu.step_size for fmu in self.involved_fmu.values() if fmu.step_size}
        for name, step_size in list(step_sizes.items()):
            if step_size < 0:
                logger.warning(f"FMU '{name}' declares a negative step size ({step_size}s): ignored.")
                del step_sizes[name]

        step_size = deduce_step_size([
            (step_sizes[fmu.name], not fmu.imposes_step_size)
            for fmu in self.involved_fmu.values() if fmu.name in step_sizes])
        if step_size is not None:
            return step_size

        logger.warning(f"Defaulting to the step size {DEFAULT_STEP_SIZE}s.")
        return DEFAULT_STEP_SIZE

    def scheduled_clock_links(self) -> list[Link]:
        """Links of the time-based input clocks that are neither linked nor exposed (a clock cannot be exposed).

        Each one gets a link without source, like input clocks linked together: the container schedules it from its
        interval and shift. Built again at each build, the rules are not modified.
        """
        links = []
        for fmu in self.involved_fmu.values():
            for port_name, fmu_port in fmu.ports.items():
                if fmu_port.type_name == "clock" and fmu_port.causality == "input" \
                        and fmu_port.interval_variability in TIME_BASED_CLOCKS:
                    cport = ContainerPort(fmu, port_name)
                    if cport not in self.rules:
                        links.append(Link(cport))
        return links

    def sanity_check(self, step_size: float):
        """Validate the container configuration before building.

        Warns about step size mismatches and unconnected ports.

        Args:
            step_size (float): The container's internal step size.
        """
        for fmu in self.involved_fmu.values():
            if fmu.step_size and fmu.imposes_step_size:
                ts_ratio = _exact(step_size) / _exact(fmu.step_size)   # exact: 0.3 / 0.1 is 3
                logger.debug(f"Container step size {step_size}s = {fmu.step_size}s x {float(ts_ratio)} for "
                             f"'{fmu.name}'.")
                if ts_ratio < 1:
                    logger.warning(f"The step size of the container ({step_size}s) is lower than the one of FMU "
                                   f"'{fmu.name}' ({fmu.step_size}s).")
                if ts_ratio.denominator != 1:
                    logger.warning(f"The step size of the container ({step_size}s) should be a multiple of the one of "
                                   f"FMU "
                                   f"'{fmu.name}' ({fmu.step_size}s).")
            for port_name, fmu_port in fmu.ports.items():
                if fmu_port.is_fmi2_aggregate:
                    continue
                cport = ContainerPort(fmu, port_name)
                if cport not in self.rules:
                    if cport.port.is_reset:
                        logger.warning(f"Reset of FMU '{fmu.name}' is neither linked nor exposed: "
                                       f"the FMU will never be reset.")
                    elif cport.port.causality == 'input' and cport.port.type_name == "clock" \
                            and cport.port.interval_variability in TIME_BASED_CLOCKS:
                        logger.info(f"Input clock {cport.label} is not linked: the container schedules it.")
                    elif cport.port.causality == 'input':
                        logger.error(f"Input {cport.label} is not connected.")
                    if cport.port.causality == 'output':
                        logger.warning(f"Output {cport.label} is not connected.")

    def make_fmu(self, fmu_filename: str | Path, step_size: float | None = None, debug=False, mt=False,
                 profiling=False, sequential=False, ts_multiplier=False, datalog=False,
                 mt_threshold: float = MT_THRESHOLD, me_solver: str = ME_SOLVER):
        """Build the FMU Container archive.

        Generates the `modelDescription.xml`, the `container.txt` runtime
        configuration, and packages everything into a `.fmu` zip archive.

        Args:
            fmu_filename (str | Path): Output filename for the container.
            step_size (float | None): Internal time step in seconds. If `None`,
                deduced from the embedded FMUs.
            debug (bool): Keep intermediate build artifacts.
            mt (bool): Enable multithreaded mode.
            profiling (bool): Enable profiling mode.
            sequential (bool): Use sequential scheduling.
            ts_multiplier (bool): Add a `TS_MULTIPLIER` input port.
            datalog (bool): Generate a datalog configuration.
            mt_threshold (float): Multithreaded mode: the embedded FMUs whose mean step takes at least this
                duration, in seconds, get a worker thread (see `MT_THRESHOLD`).
            me_solver (str): Default solver of the Model-Exchange FMUs, `"euler"` or `"rk4"` (see `ME_SOLVERS`):
                the start value of the parameter `container.solver`. Without Model-Exchange FMU, it is ignored.
        """
        if mt_threshold < 0:
            raise FMUContainerError(f"The threshold of the multithreaded mode cannot be negative: {mt_threshold}.")
        if me_solver not in ME_SOLVERS:
            raise FMUContainerError(f"Unknown ME solver '{me_solver}': {', '.join(ME_SOLVERS)}.")
        if isinstance(fmu_filename, str):
            fmu_filename = Path(fmu_filename)

        self.apply_terminal_parameters()
        xcp.check_ports(self)

        if step_size is None:
            logger.info("The step size will be deduced from the embedded FMUs.")
            step_size = self.default_step_size()
        self.sanity_check(step_size)

        if mt and len(self.involved_fmu) < 2:
            logger.error("The multi-threaded mode needs several FMUs: the container runs in mono-threaded mode.")
            mt = False

        logger.info(f"Building '{fmu_filename}' with a step size of {step_size}s.")

        base_directory = self.fmu_directory / fmu_filename.with_suffix('')
        resources_directory = self.make_fmu_skeleton(base_directory)

        # Allocated again at each build: the rules are never modified by a build.
        links = [*self.links.values(), *self.scheduled_clock_links()]
        layout = ContainerLayout.allocate(links, self.inputs, self.outputs,
                                          nb_profiling=len(self.involved_fmu) if profiling else 0,
                                          fmi_version=self.fmi_version)

        self.make_fmu_xml(base_directory / "modelDescription.xml", step_size, profiling, ts_multiplier, layout,
                          me_solver=me_solver)
        with open(resources_directory / "container.txt", "w", encoding=ENCODING) as txt_file:
            self.make_fmu_txt(txt_file, step_size, mt, profiling, sequential, layout, mt_threshold=mt_threshold,
                              me_solver=me_solver)

        if datalog:
            with open(resources_directory / "datalog.txt", "w", encoding=ENCODING) as datalog_file:
                self.make_datalog(datalog_file, layout)

        xcp.write_manifest(self, base_directory, list(self.get_platforms(verbose=False)))

        self.make_fmu_package(base_directory, fmu_filename)
        if not debug:
            self.make_fmu_cleanup(base_directory)

    def make_fmu_xml(self, xml_filename: Path, step_size: float, profiling: bool, ts_multiplier: bool,
                     layout: ContainerLayout, me_solver: str = ME_SOLVER):
        """Build the container `modelDescription.xml` and write it (UTF-8, see `ModelDescription.save`).

        The document is built as an ElementTree, so that names and descriptions
        coming from the embedded FMUs are escaped. FMI-2 `<Unknown index>`
        entries are computed from the actual position of the output variables.
        The value references come from `layout`.
        """
        timestamp = datetime.now().strftime('%Y-%m-%dT%H:%M:%SZ')
        guid = str(uuid.uuid4())
        embedded_fmu = ", ".join([fmu_name for fmu_name in self.involved_fmu])
        try:
            author = getpass.getuser()
        except OSError:
            author = "Unspecified"

        capabilities = {}
        for capability in EmbeddedFMU.capability_list:
            capabilities[capability] = "false"
            for fmu in self.involved_fmu.values():
                if fmu.capabilities[capability] == "true":
                    capabilities[capability] = "true"

        first_fmu = next(iter(self.involved_fmu.values()))
        start_time = self.start_time
        if start_time is None:
            start_time = first_fmu.start_time
            logger.info(f"Start time: {start_time}s (deduced from '{first_fmu.name}').")
        else:
            logger.info(f"Start time: {start_time}s.")

        stop_time = self.stop_time
        if stop_time is None:
            stop_time = first_fmu.stop_time
            logger.info(f"Stop time: {stop_time}s (deduced from '{first_fmu.name}').")
        else:
            logger.info(f"Stop time: {stop_time}s.")

        root = ET.Element("fmiModelDescription", {
            "fmiVersion": f"{self.fmi_version}.0",
            "modelName": self.identifier,
            "generationTool": f"FMUContainer-{tool_version}",
            "generationDateAndTime": timestamp,
            "guid" if self.fmi_version == 2 else "instantiationToken": guid,
            "description": f"FMUContainer with {embedded_fmu}",
            "author": author,
            "license": "Proprietary",
            "copyright": "See Embedded FMU's copyrights.",
            "variableNamingConvention": "structured",
        })

        if self.fmi_version == 2:
            cosimulation = {
                "modelIdentifier": self.identifier,
                "canHandleVariableCommunicationStepSize": "true",
                "canBeInstantiatedOnlyOncePerProcess": capabilities['canBeInstantiatedOnlyOncePerProcess'],
                "canNotUseMemoryManagementFunctions": "true",
                "canGetAndSetFMUstate": "false",
                "canSerializeFMUstate": "false",
                "providesDirectionalDerivative": "false",
                "needsExecutionTool": capabilities['needsExecutionTool'],
            }
        else:
            cosimulation = {
                "modelIdentifier": self.identifier,
                "canHandleVariableCommunicationStepSize": "true",
                "fixedInternalStepSize": str(step_size),    # TS_MULTIPLIER keeps the steps on this grid
                "canBeInstantiatedOnlyOncePerProcess": capabilities['canBeInstantiatedOnlyOncePerProcess'],
                "canNotUseMemoryManagementFunctions": "true",
                "canGetAndSetFMUState": "false",
                "canSerializeFMUState": "false",
                "providesDirectionalDerivatives": "false",
                "providesAdjointDerivatives": "false",
                "providesPerElementDependencies": "false",
                "providesEvaluateDiscreteStates": "false",
                "hasEventMode": "false",
                "needsExecutionTool": capabilities['needsExecutionTool'],
            }
        ET.SubElement(root, "CoSimulation", cosimulation)

        log_categories = ET.SubElement(root, "LogCategories")
        ET.SubElement(log_categories, "Category", {"name": "Info", "description": "Info log messages."})
        ET.SubElement(log_categories, "Category", {"name": "Error", "description": "Error log messages."})
        ET.SubElement(log_categories, "Category", {"name": "logFmiCalls",
                                                   "description": "Trace of the FMI calls to the embedded FMUs."})

        default_experiment = {"stepSize": str(step_size)}
        if start_time is not None:
            default_experiment["startTime"] = str(start_time)
        if stop_time is not None:
            default_experiment["stopTime"] = str(stop_time)
        ET.SubElement(root, "DefaultExperiment", default_experiment)

        model_variables = ET.SubElement(root, "ModelVariables")
        if self.fmi_version == 2:
            time = ET.SubElement(model_variables, "ScalarVariable",
                                 {"valueReference": str(layout.time), "name": "time", "causality": "independent"})
            ET.SubElement(time, "Real")
        else:
            ET.SubElement(model_variables, "Float64",
                          {"valueReference": str(layout.time), "name": "time", "causality": "independent"})

        def add_variable(variable: ET.Element | None) -> ET.Element | None:
            if variable is not None:
                model_variables.append(variable)
            return variable

        logger.debug(f"Value reference of the time: {layout.time}.")

        vr_ts_multiplier = layout.ts_multiplier
        if ts_multiplier:
            logger.debug(f"Value reference of the TS multiplier: {vr_ts_multiplier}.")
            port = EmbeddedFMUPort("integer32", {"valueReference": vr_ts_multiplier,
                                                 "name": "container.ts_multiplier",
                                                 "causality": "input",
                                                 "description": "Timestep multiplier",
                                                 "variability": "discrete",
                                                 "start": 1,
                                                 "initial": "exact"})
            add_variable(port.xml(vr_ts_multiplier, fmi_version=self.fmi_version))

        vr_solver = layout.solver
        if self.have_me:
            # Read once by the runtime, at the end of the initialization: a fixed parameter.
            logger.debug(f"Value reference of the solver configuration: {vr_solver}.")
            port = EmbeddedFMUPort("integer32", {"valueReference": vr_solver,
                                                 "name": "container.solver",
                                                 "causality": "parameter",
                                                 "description": "ME solver: 0 = euler, 1 = rk4 (read at "
                                                                "initialization)",
                                                 "variability": "fixed",
                                                 "start": ME_SOLVERS[me_solver],
                                                 "initial": "exact"})
            add_variable(port.xml(vr_solver, fmi_version=self.fmi_version))

        if profiling:
            for fmu, vr in zip(self.involved_fmu.values(), layout.profiling, strict=True):
                port = EmbeddedFMUPort("real64", {"valueReference": vr,
                                        "name": f"container.{fmu.id}.rt_ratio",
                                        "description": f"RT ratio for embedded FMU '{fmu.name}'"})
                add_variable(port.xml(vr, fmi_version=self.fmi_version))

        nb_clocks = 0
        for link in layout.links:
            if link.cport_from:
                add_variable(link.cport_from.port.xml(layout.links[link], name=link.name, causality='local',
                                                      fmi_version=self.fmi_version))
            else:
                # LS-BUS allow Clock generated by fmi-importer
                port = EmbeddedFMUPort("Clock",
                                       {"name": "", "valueReference": -1, "intervalVariability": "triggered"},
                                       fmi_version=3)
                add_variable(port.xml(layout.links[link], name=f"container.clock{nb_clocks}", causality='local',
                                      fmi_version=self.fmi_version))
                nb_clocks += 1

        for input_port_name, input_port in self.inputs.items():
            # Get Start and XML from first connected input
            start = self.start_values.get(input_port.cport_list[0], None)
            if start is not None and input_port.cport_list[0].port.type_name == "string":
                start = start.split("\n")[1:]     # format of container.txt ("\n" before each value): the values
            causality = None
            if self.fmi_version == 2 and input_port.cport_list[0].port.causality == "structuralParameter":
                causality = "parameter"     # set by the container in Configuration Mode
            add_variable(input_port.cport_list[0].port.xml(layout.inputs[input_port_name], name=input_port_name,
                                                           causality=causality, start=start,
                                                           fmi_version=self.fmi_version))

        outputs = []    # (value reference of a container output, its variable element), for <ModelStructure>
        for output_port_name, output_port in self.outputs.items():
            conversion = layout.output_conversions.get(output_port_name)
            variable = add_variable(output_port.port.xml(layout.outputs[output_port_name], name=output_port_name,
                                                         fmi_version=self.fmi_version,
                                                         type_name=conversion.type_name if conversion else None))
            if variable is not None:
                outputs.append((layout.outputs[output_port_name], variable))

        # FMI-2 §2.2.8, FMI-3 §2.4.8: the initial unknowns are the outputs with initial="calculated" or "approx". An
        # output that copies initial="exact" (and its start value) from its embedded FMU is not one.
        initial_unknowns = [(vr, variable) for vr, variable in outputs if self._initial_of(variable) != "exact"]
        model_structure = ET.SubElement(root, "ModelStructure")
        if self.fmi_version == 2:
            # FMI-2 §2.2.8: <Unknown index> is the 1-based position of the variable in <ModelVariables>.
            positions = {id(variable): index for index, variable in enumerate(model_variables, start=1)}
            for section, entries in (("Outputs", outputs), ("InitialUnknowns", initial_unknowns)):
                if entries:
                    unknowns = ET.SubElement(model_structure, section)
                    for _, variable in entries:
                        ET.SubElement(unknowns, "Unknown", {"index": str(positions[id(variable)])})
        else:
            for tag, entries in (("Output", outputs), ("InitialUnknown", initial_unknowns)):
                for output_vr, _ in entries:
                    ET.SubElement(model_structure, tag, {"valueReference": str(output_vr)})

        ModelDescription(root).save(xml_filename)

    @staticmethod
    def _initial_of(variable: ET.Element) -> str:
        """The `initial` of a generated output, given or by default (FMI-2 §2.2.7, FMI-3 §2.4.7.4: `exact` for a
        constant output, `calculated` otherwise)."""
        initial = variable.get("initial")
        if initial is None:
            initial = "exact" if variable.get("variability") == "constant" else "calculated"
        return initial

    @staticmethod
    def _link_graph(links, fmu_rank: dict[str, int]) -> dict[int, set[int]]:
        """Graph of the embedded FMUs of `fmu_rank`, with an edge from the FMU of an output to the FMU of an input it
        is linked to. The clocks, the clocked variables, the `container.reset` triggers, the links of an FMU on
        itself and the links with an FMU absent from `fmu_rank` make no edge.

        Args:
            links: The links of the container.
            fmu_rank (dict[str, int]): Index of each embedded FMU in `container.txt`, by FMU name.

        Returns:
            dict[int, set[int]]: The indexes of the FMUs fed by each FMU, by FMU index.
        """
        successors: dict[int, set[int]] = {rank: set() for rank in fmu_rank.values()}
        for link in links:
            cport_from = link.cport_from
            if cport_from is None or cport_from.port.clock or cport_from.port.type_name == "clock":
                continue
            for cport_to in link.cport_to_list:
                if cport_to.port.is_reset or cport_to.port.clock or cport_to.fmu.name == cport_from.fmu.name:
                    continue
                if cport_from.fmu.name in fmu_rank and cport_to.fmu.name in fmu_rank:
                    successors[fmu_rank[cport_from.fmu.name]].add(fmu_rank[cport_to.fmu.name])
        return successors

    def initialization_order(self, fmu_rank: dict[str, int]) -> list[int]:
        """Order in which the embedded FMUs propagate their links during the initialization.

        Topological sort of the graph of the embedded FMUs, with an edge from the FMU of an output to the FMU of an
        input it is linked to. The clocks, the clocked variables and the `container.reset` triggers make no edge
        (they are not propagated during the initialization). Between independent FMUs, the order of the
        configuration (`fmu_rank`) decides. A loop is cut before its first FMU in the configuration, which is then
        initialized without the values computed by the loop: a warning is logged.

        Args:
            fmu_rank (dict[str, int]): Index of each embedded FMU in `container.txt`, by FMU name.

        Returns:
            list[int]: The indexes of every embedded FMU, in initialization order.
        """
        successors = self._link_graph(self.links.values(), fmu_rank)

        nb_predecessors = {rank: 0 for rank in successors}
        for targets in successors.values():
            for target in targets:
                nb_predecessors[target] += 1

        name_of = {rank: name for name, rank in fmu_rank.items()}
        order: list[int] = []
        remaining = set(successors)
        while remaining:
            ready = [rank for rank in remaining if nb_predecessors[rank] == 0]
            if ready:
                rank = min(ready)
            else:                                                # a loop: cut before its first FMU
                rank = min(remaining)
                logger.warning(f"Loop of links through the embedded FMU '{name_of[rank]}': it is initialized "
                               f"without the values its inputs get from the loop.")
            order.append(rank)
            remaining.remove(rank)
            for target in successors[rank]:
                nb_predecessors[target] -= 1
        return order

    def check_sequential_order(self, fmu_rank: dict[str, int]) -> None:
        """Warn when the sequential scheduling steps the Co-Simulation FMUs against the order of their links.

        In sequential mode, the Co-Simulation FMUs step one after the other in the order of the configuration, each
        one with the outputs just computed by the previous ones: an FMU placed before an FMU it depends on gets the
        outputs of the previous step. The links inside a loop are left out (one of them goes backwards whatever the
        order), as are the Model-Exchange FMUs, which step together after the Co-Simulation FMUs.

        Args:
            fmu_rank (dict[str, int]): Index of each embedded FMU in `container.txt`, by FMU name.
        """
        cs_rank = {name: rank for name, rank in fmu_rank.items() if not self.involved_fmu[name].is_me}
        successors = self._link_graph(self.links.values(), cs_rank)

        def reachable(start: int) -> set[int]:
            seen: set[int] = set()
            stack = [start]
            while stack:
                for target in successors[stack.pop()]:
                    if target not in seen:
                        seen.add(target)
                        stack.append(target)
            return seen

        # Predecessors of each FMU outside of its loops: a source reachable from its target is in a loop with it.
        reachable_from = {rank: reachable(rank) for rank in successors}
        predecessors: dict[int, set[int]] = {rank: set() for rank in successors}
        for source, targets in successors.items():
            for target in targets:
                if source not in reachable_from[target]:
                    predecessors[target].add(source)

        if any(source > target for target, sources in predecessors.items() for source in sources):
            # The FMUs of a loop wait for the predecessors of the whole loop.
            waiting_for = {rank: set().union(*(predecessors[other] for other in successors
                                               if other == rank or rank in reachable_from[other] and
                                               other in reachable_from[rank]))
                           for rank in successors}
            order: list[int] = []
            while len(order) < len(waiting_for):
                order.append(min(rank for rank, sources in waiting_for.items()
                                 if rank not in order and sources.issubset(order)))
            name_of = {rank: name for name, rank in cs_rank.items()}
            logger.warning(f"Sequential mode: the order of the configuration does not match the topological order "
                           f"of the links. Topological order of the Co-Simulation FMUs: "
                           f"{', '.join(name_of[rank] for rank in order)}.")

    @staticmethod
    def check_clocks_of_link(link: Link, scheduled_clocks: list[ContainerPort]):
        """Warn about the input clocks of a link that will not tick together: they share their local variable."""
        if not scheduled_clocks:
            logger.warning(f"No clock drives {', '.join(str(cport) for cport in link.cport_to_list)}: "
                           f"they will never tick.")

        declared = {(cport.port.interval_decimal, cport.port.shift_decimal or "0") for cport in scheduled_clocks
                    if cport.port.interval_decimal is not None}
        if len(declared) > 1:
            logger.warning(f"The ticks of {', '.join(str(cport) for cport in scheduled_clocks)} must match, "
                           f"but their intervals and shifts differ.")

    def make_fmu_txt(self, txt_file, step_size: float, mt: bool, profiling: bool, sequential: bool,
                     layout: ContainerLayout, mt_threshold: float = MT_THRESHOLD, me_solver: str = ME_SOLVER):
        print(f"# Version {CONTAINER_TXT_VERSION}", file=txt_file)
        print("# Container flags <MT> <Profiling> <Sequential> <MT_THRESHOLD_US> <ME_SOLVER>", file=txt_file)
        flags = [str(int(bool(flag))) for flag in (mt, profiling, sequential)]
        print(" ".join(flags + [str(round(mt_threshold * 1e6)), str(ME_SOLVERS[me_solver])]), file=txt_file)

        print("# Internal time step in seconds", file=txt_file)
        print(f"{step_size}", file=txt_file)

        print("# NB of embedded FMU's", file=txt_file)
        # An exposed structural parameter has a start value of Configuration Mode (its start value by default): the
        # runtime sets it in Configuration Mode only. The FMUs with such values go through their Configuration Mode.
        start_values = dict(self.start_values)
        for input_port in self.inputs.values():
            for cport in input_port.cport_list:
                if cport.port.causality == "structuralParameter" and cport not in start_values and \
                        cport.port.start_value is not None:
                    start_values[cport] = self.start_value_text(cport, cport.port.start_value)
        configured = {cport.fmu.name for cport in start_values if cport.port.causality == "structuralParameter"}
        fmu_rank = self.involved_fmu.write_txt(txt_file, configured)

        print("# Initialization order of the embedded FMU's", file=txt_file)
        print(" ".join(str(rank) for rank in self.initialization_order(fmu_rank)), file=txt_file)
        if sequential:
            self.check_sequential_order(fmu_rank)


        # Prepare data structure
        inputs_per_type: dict[str, list[ContainerInput]] = defaultdict(list) # Container's INPUT
        outputs_per_type: dict[str, list[tuple[str, ContainerPort]]] = defaultdict(list) # Container's OUTPUT

        fmu_io_list = FMUIOList(layout.table)
        clock_list = ClockList(self.involved_fmu)

        local_per_type: dict[str, list[LocalVariable]] = defaultdict(list)
        links_per_fmu: dict[str, list[Link]] = defaultdict(list)
        # Local storage offset of the `container.reset` trigger of each FMU, by FMU name
        reset_triggers: dict[str, int] = {}

        # Fill data structure
        # Inputs
        for input_port_name, input_port in self.inputs.items():
            inputs_per_type[input_port.type_name].append(input_port)
            for cport in input_port.cport_list:
                if cport.port.is_reset:
                    reset_triggers[cport.fmu.name] = layout.reset_inputs[input_port_name]

        # Start values
        for cport, value in start_values.items():
            fmu_io_list.add_start_value(cport, value)

        # Outputs; those exposed through a local variable (converted, FMI-2 array aggregate) are listed with the local
        # variables
        for output_port_name, output_port in self.outputs.items():
            if output_port_name not in layout.output_conversions and output_port_name not in layout.aggregate_outputs:
                outputs_per_type[output_port.port.type_name].append((output_port_name, output_port))

        # Links
        for link in layout.links:
            scheduled_clocks = []

            # FMU Outputs
            if link.cport_from:
                local_per_type[link.cport_from.port.type_name].append(LocalVariable(layout.links[link], link.size))
                fmu_io_list.add_output(link.cport_from, layout.links[link])
                for cport_to in link.cport_to_list:
                    if cport_to.port.interval_variability in TIME_BASED_CLOCKS:
                        logger.warning(f"{cport_to} ticks with port {link.cport_from.label} only: their ticks must "
                                       f"match.")
            else:
                local_per_type["clock"].append(LocalVariable(layout.links[link], link.size))
                for cport_to in link.cport_to_list:
                    if cport_to.port.interval_variability in TIME_BASED_CLOCKS:
                        scheduled_clocks.append(cport_to)
                        logger.info(f"FMI-LS-BUS: the importer schedules the clock {cport_to.label} "
                                    f"(valueReference {cport_to.port.vr}, local {layout.links[link]}).")
                        clock_list.append(cport_to, layout.links[link])
                self.check_clocks_of_link(link, scheduled_clocks)

            # Converted copies: one local variable per target type, whatever the number of targets of that type.
            for type_name in link.conversions:
                local_per_type[type_name].append(LocalVariable(layout.converted[link][type_name], link.size))
            if link.conversions:
                assert link.cport_from is not None
                links_per_fmu[link.cport_from.fmu.name].append(link)

            # FMU Inputs
            for cport_to in link.cport_to_list:
                if cport_to not in scheduled_clocks:
                    # LS-BUS allows, importer to feed clock signal. In this case, cport_from is None
                    # A scheduled clock is activated directly by the schedule, no need to add input link!
                    if link.cport_from is None or cport_to.port.type_name == link.cport_from.port.type_name:
                        local_vr = layout.links[link]
                    else:
                        local_vr = layout.converted[link][cport_to.port.type_name]
                    if cport_to.port.is_reset:
                        # Read by the container, never set to the FMU.
                        reset_triggers[cport_to.fmu.name] = layout.local_offset(local_vr)
                    else:
                        fmu_io_list.add_input(cport_to, local_vr)

        # Outputs exposed through a converted local variable: the value of the FMU and its converted copy, unless the
        # link of the port already has them (allocated after the local variables of the links, in this order).
        output_conversions_per_fmu: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
        for conversion in {id(conversion): conversion for conversion in layout.output_conversions.values()}.values():
            size = conversion.cport.port.size()
            if conversion.own_local:
                local_per_type[conversion.cport.port.type_name].append(LocalVariable(conversion.local, size))
                fmu_io_list.add_output(conversion.cport, conversion.local)
            if conversion.own_copy:
                local_per_type[conversion.type_name].append(LocalVariable(conversion.vr, size))
                output_conversions_per_fmu[conversion.cport.fmu.name].append(
                    (conversion.local, conversion.vr, conversion.conversion))

        # FMI-2 array aggregates exposed by the container: a local variable, whose elements are exchanged one by one
        # with the FMU (allocated after the converted outputs, the outputs first).
        aggregate_locals = {}
        for output_port_name, vr in layout.aggregate_outputs.items():
            output_port = self.outputs[output_port_name]
            if vr not in aggregate_locals:
                aggregate_locals[vr] = (output_port.port.type_name, output_port.port.size())
                fmu_io_list.add_output(output_port, vr)
        for input_port_name, vr in layout.aggregate_inputs.items():
            input_port = self.inputs[input_port_name]
            aggregate_locals[vr] = (input_port.type_name, input_port.size)
            for cport in input_port.cport_list:
                if cport.port.is_fmi2_aggregate:
                    fmu_io_list.add_input(cport, vr)
        for vr, (type_name, size) in sorted(aggregate_locals.items()):
            local_per_type[type_name].append(LocalVariable(vr, size))

        print("# NB local variables:", ", ".join(ALL_TYPES), file=txt_file)
        nb_storage = [f"{layout.table.nb_storage(type_name)}" for type_name in ALL_TYPES]
        print(" ".join(nb_storage), file=txt_file, end='')
        print("", file=txt_file)

        print("# CONTAINER I/O: <VR> <DIM> <NB> <FMU_INDEX> <FMU_VR> [<FMU_INDEX> <FMU_VR>]", file=txt_file)
        for type_name in ALL_TYPES:
            print(f"# {type_name}" , file=txt_file)
            nb_local = (len(inputs_per_type[type_name]) +
                        len(outputs_per_type[type_name]) +
                        layout.table.nb_local(type_name))
            input_links = {input_port.name: self._input_links(input_port, layout, fmu_rank)
                           for input_port in inputs_per_type[type_name]}
            nb_input_link = sum(len(links) - 1 for links in input_links.values())
            print(f"{nb_local} {nb_local + nb_input_link}", file=txt_file)
            # Reserved variables, stored locally: <FMU_INDEX> is -1 (-2 for profiling) and <FMU_VR> the local offset.
            if type_name == "real64":
                print(f"{layout.time} 1 1 -1 {layout.local_offset(layout.time)}", file=txt_file)
                for vr in layout.profiling:
                    print(f"{vr} 1 1 -2 {layout.local_offset(vr)}", file=txt_file)
            elif type_name == "integer32":
                for vr in (layout.ts_multiplier, layout.solver):
                    print(f"{vr} 1 1 -1 {layout.local_offset(vr)}", file=txt_file)

            for input_port in inputs_per_type[type_name]:
                links = input_links[input_port.name]
                print(f"{layout.inputs[input_port.name]} {input_port.size} {len(links)}", " ".join(links),
                      file=txt_file)
            for output_port_name, output_port in outputs_per_type[type_name]:
                print(f"{layout.outputs[output_port_name]} {output_port.port.size()} 1 "
                      f"{fmu_rank[output_port.fmu.name]} {output_port.port.vr}", file=txt_file)
            offset_storage = 0
            for local_variable in local_per_type[type_name]:
                print(f"{local_variable.vr} {local_variable.dimension} 1 -1 "
                      f"{(local_variable.vr & 0xFFFFFF) + offset_storage}", file=txt_file)
                offset_storage += local_variable.dimension - 1
        # LINKS
        for fmu in self.involved_fmu.values():
            fmu_io_list.write_txt(fmu.name, txt_file)

            print(f"# Conversion table of {fmu.name}: <VR_FROM> <VR_TO> <CONVERSION>", file=txt_file)
            print(sum(len(link.conversions) for link in links_per_fmu[fmu.name]) +
                  len(output_conversions_per_fmu[fmu.name]), file=txt_file)
            for link in links_per_fmu[fmu.name]:
                for type_name, conversion_function in link.conversions.items():
                    print(f"{layout.links[link]} {layout.converted[link][type_name]} {conversion_function}",
                          file=txt_file)
            for vr_from, vr_to, conversion_function in output_conversions_per_fmu[fmu.name]:
                print(f"{vr_from} {vr_to} {conversion_function}", file=txt_file)

            print(f"# Reset trigger of {fmu.name}: <LOCAL_OFFSET>", file=txt_file)
            print(reset_triggers.get(fmu.name, -1), file=txt_file)

        # CLOCKS
        clock_list.write_txt(txt_file)

    @staticmethod
    def _input_links(input_port: ContainerInput, layout: ContainerLayout, fmu_rank: dict[str, int]) -> list[str]:
        """`<FMU_INDEX> <FMU_VR>` pairs of a container input. The `container.reset` ports it feeds share one local
        variable (`-1 <LOCAL_OFFSET>`), and so do the FMI-2 array aggregates it feeds: listed first, the getter of the
        container reads the first pair."""
        links = []
        if input_port.has_reset:
            links.append(f"-1 {layout.reset_inputs[input_port.name]}")
        if input_port.name in layout.aggregate_inputs:     # FMI-2 array aggregates: through their local variable
            links.append(f"-1 {layout.local_offset(layout.aggregate_inputs[input_port.name])}")
        links.extend(f"{fmu_rank[cport.fmu.name]} {cport.port.vr}" for cport in input_port.cport_list
                     if not cport.port.is_reset and not cport.port.is_fmi2_aggregate)
        return links

    def make_datalog(self, datalog_file, layout: ContainerLayout):
        print("# Datalog filename", file=datalog_file)
        print(f"{self.identifier}-datalog.csv", file=datalog_file)

        ports = defaultdict(list)
        for input_port_name, input_port in self.inputs.items():
            ports[input_port.type_name].append(Port(layout.inputs[input_port_name], input_port_name))
        for output_port_name, output_port in self.outputs.items():
            conversion = layout.output_conversions.get(output_port_name)
            ports[conversion.type_name if conversion else output_port.port.type_name].append(
                Port(layout.outputs[output_port_name], output_port_name))
        for link in layout.links:
            if link.cport_from is None:
                # LS-BUS allows connected input clocks. The column is named after the clock that ticks by itself, the
                # one of the sender: `datalog2pcap` finds the clock of `<name>_Data` with this name.
                scheduled = [cport for cport in link.cport_to_list
                             if cport.port.interval_variability in TIME_BASED_CLOCKS]
                name = f"{scheduled[0].fmu.id}.{scheduled[0].port.name}" if scheduled else link.name
                ports[link.cport_to_list[0].port.type_name].append(Port(layout.links[link], name))
            else:
                ports[link.cport_from.port.type_name].append(Port(layout.links[link], link.name))

        for type_name in ALL_TYPES:
            print(f"# {type_name}: <VR> <NAME>" , file=datalog_file)
            print(f"{len(ports[type_name])}", file=datalog_file)
            for port in ports[type_name]:
                print(f"{port.vr} {port.name}", file=datalog_file)

    @staticmethod
    def long_path(path: _PathT) -> _PathT | str:
        # https://stackoverflow.com/questions/14075465/copy-a-file-with-a-too-long-path-to-another-directory-in-python
        if os.name == 'nt':
            return "\\\\?\\" + os.path.abspath(str(path))
        else:
            return path

    @staticmethod
    def copyfile(origin, destination):
        logger.debug(f"Copying '{origin}' to '{destination}'.")
        shutil.copy(origin, destination)

    def get_platforms(self, verbose=True) -> Generator[Platform, Any, None]:
        fmu_iter = iter(self.involved_fmu.values())
        try:
            fmu = next(fmu_iter)
        except StopIteration:
            raise FMUContainerError("No fmu declared in this container.") from None

        os_list = fmu.platforms
        logger.debug(f"FMU '{fmu.name}' OS support: {', '.join(fmu.platforms)}.")

        for fmu in fmu_iter:
            logger.debug(f"FMU '{fmu.name}' OS support: {', '.join(fmu.platforms)}.")
            os_list &= fmu.platforms

        suffixes = {
            "Windows": "dll",
            "Linux": "so",
            "Darwin": "dylib"
        }

        origin_bindirs = {
            "Windows": "win64",
            "Linux": "linux64",
            "Darwin": "darwin64"
        }

        if self.fmi_version == 3:
            target_bindirs = {
                "Windows": "x86_64-windows",
                "Linux": "x86_64-linux",
                "Darwin": "aarch64-darwin"
            }
        else:
            target_bindirs = origin_bindirs

        if not verbose:
            pass
        elif os_list:
            logger.info(f"Container will be built for {', '.join(os_list)}.")
        else:
            logger.error("No common OS found for the embedded FMUs: the container will not be runnable. Try again "
                         "with '-debug'.")

        for os_name in os_list:
            try:
                yield Platform(origin_bindirs[os_name], suffixes[os_name], target_bindirs[os_name])
            except KeyError:
                raise FMUContainerError(f"OS '{os_name}' is not supported.") from None

    def make_fmu_skeleton(self, base_directory: Path) -> Path:
        logger.debug(f"Initialize directory '{base_directory}'.")

        origin = Path(__file__).parent.parent / "resources"  # resources of the toolbox package
        resources_directory = base_directory / "resources"
        documentation_directory = base_directory / "documentation"
        binaries_directory = base_directory / "binaries"

        base_directory.mkdir(exist_ok=True)
        resources_directory.mkdir(exist_ok=True)
        binaries_directory.mkdir(exist_ok=True)
        documentation_directory.mkdir(exist_ok=True)

        if self.description_pathname:
            self.copyfile(self.description_pathname, documentation_directory)

        # Model icon location depends on the FMI version:
        #   - FMI-3: terminalsAndIcons/icon.png
        #   - FMI-2: model.png at the FMU root
        if self.fmi_version == 3:
            terminals_and_icons_directory = base_directory / "terminalsAndIcons"
            terminals_and_icons_directory.mkdir(exist_ok=True)
            self.copyfile(origin / "fmucontainer.png", terminals_and_icons_directory / "icon.png")
        else:
            self.copyfile(origin / "fmucontainer.png", base_directory / "model.png")

        for platform in self.get_platforms():
            library_filename = origin / platform.origin_bindir / f"container.{platform.suffixe}"
            if library_filename.is_file():
                binary_directory = binaries_directory / platform.target_bindir
                binary_directory.mkdir(exist_ok=True)
                self.copyfile(library_filename, binary_directory / f"{self.identifier}.{platform.suffixe}")
            else:
                logger.error(f"File '{library_filename}' not found.")

        for i, fmu in enumerate(self.involved_fmu.values()):
            with zipfile.ZipFile(fmu.fmu.fmu_filename) as zin:
                zin.extractall(self.long_path(resources_directory / f"{i:02x}"))
            # FMI-3 gives a NULL resourcePath to an FMU without resources folder (2.3.1), which some FMUs do not
            # expect (strdup(resourcePath)): every embedded FMU gets one, empty when it has none.
            os.makedirs(self.long_path(resources_directory / f"{i:02x}" / "resources"), exist_ok=True)

        return resources_directory

    def make_fmu_package(self, base_directory: Path, fmu_filename: Path):
        logger.debug(f"Zipping directory '{base_directory}' into '{fmu_filename}'.")
        zip_directory = self.long_path(str(base_directory.absolute()))
        offset = len(zip_directory) + 1
        with zipfile.ZipFile(self.fmu_directory / fmu_filename, "w", zipfile.ZIP_DEFLATED) as zip_file:
            def add_file(directory: Path):
                for entry in directory.iterdir():
                    if entry.is_dir():
                        if not any(entry.iterdir()):
                            zip_file.write(str(entry), str(entry)[offset:])     # an empty folder is kept
                        add_file(directory / entry)
                    elif entry.is_file():
                        zip_file.write(str(entry), str(entry)[offset:])

            add_file(Path(zip_directory))
        logger.info(f"'{fmu_filename}' is available.")

    def make_fmu_cleanup(self, base_directory: Path):
        logger.debug(f"Delete directory '{base_directory}'.")
        shutil.rmtree(self.long_path(base_directory))
