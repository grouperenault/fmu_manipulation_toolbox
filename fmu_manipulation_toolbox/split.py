import json
import logging
import re
import zipfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from .container.types import (
    ALL_TYPES,
    CONTAINER_TO_FMI,
    CONVERSION_FUNCTION,
    FMI_TO_CONTAINER,
    ME_SOLVER,
    ME_SOLVERS,
    MT_THRESHOLD,
    START_VALUE_TYPES,
    enumeration_as_integer,
)
from .model_description import ModelDescription, ModelDescriptionError
from .terminals import Terminal, Terminals
from .textfiles import ENCODING

logger = logging.getLogger("fmu_manipulation_toolbox")


class FMUSplitterError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message

    def __str__(self):
        return str(self.message)


class FMUSplitterPort:
    def __init__(self, fmu_filename: str, port_name: str):
        self.fmu_filename = fmu_filename
        self.port_name = port_name

    def __str__(self):
        return f"{self.fmu_filename}/{self.port_name}"

    def __hash__(self):
        return hash((self.fmu_filename, self.port_name))

    def __eq__(self, other: object) -> bool:
        return (isinstance(other, FMUSplitterPort) and
                self.fmu_filename == other.fmu_filename and
                self.port_name == other.port_name)


class FMUSplitterLink:
    def __init__(self):
        # Ordered lists (with insertion-order deduplication) rather than sets:
        # this keeps the emitted JSON deterministic and reproducible, matching
        # the order in which ports are declared in container.txt.
        self.writers: list[FMUSplitterPort] = []
        self.readers: list[FMUSplitterPort] = []

    @staticmethod
    def _append_unique(dst: list["FMUSplitterPort"], port: "FMUSplitterPort") -> None:
        if port not in dst:
            dst.append(port)

    def add_writer(self, port: "FMUSplitterPort") -> None:
        self._append_unique(self.writers, port)

    def add_reader(self, port: "FMUSplitterPort") -> None:
        self._append_unique(self.readers, port)

    def extend_readers(self, ports: Iterable["FMUSplitterPort"]) -> None:
        for p in ports:
            self._append_unique(self.readers, p)

    def __str__(self):
        w = ", ".join(str(p) for p in self.writers)
        r = ", ".join(str(p) for p in self.readers)
        return f"{{{w}}} -> {{{r}}}"


class FMUSplitter:
    def __init__(self, fmu_filename: str):
        self.fmu_filename = Path(fmu_filename)
        self.directory = self.fmu_filename.with_suffix(".dir")
        self.zip: zipfile.ZipFile | None = zipfile.ZipFile(self.fmu_filename)
        self.filenames_list = self.zip.namelist()
        self.dir_set = self.get_dir_set()

        if "resources/container.txt" not in self.filenames_list:
            raise FMUSplitterError("This FMU is not an FMU container.")

        self.directory.mkdir(exist_ok=True)
        logger.info(f"Preparing to split '{self.fmu_filename}' into '{self.directory}'.")

    def get_dir_set(self) -> set[str]:
        dir_set = set()
        for filename in self.filenames_list:
            parent = "/".join(filename.split("/")[:-1])
            dir_set.add(parent+"/")
        return dir_set

    def __del__(self):
        self.close()

    def __enter__(self) -> "FMUSplitter":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying zip file. Safe to call multiple times, and
        even when ``__init__`` failed before ``self.zip`` was assigned (e.g.
        the FMU file does not exist): ``__del__`` must never raise."""
        if getattr(self, "zip", None) is not None:
            logger.debug("Closing the ZIP file.")
            assert self.zip is not None
            self.zip.close()
            self.zip = None

    def split_fmu(self):
        logger.info("Splitting.")
        config = self._split_fmu(fmu_filename=str(self.fmu_filename), relative_path="")
        config_filename = self.directory / self.fmu_filename.with_suffix(".json").name
        with open(config_filename, "w", encoding=ENCODING) as file:
            json.dump(config, file, indent=2)
        logger.info(f"Container definition saved to '{config_filename}'.")

    def _split_fmu(self, fmu_filename: str, relative_path: str) -> dict[str, Any] | str:
        txt_filename = f"{relative_path}resources/container.txt"

        if txt_filename in self.filenames_list:
            description = FMUSplitterDescription(self.zip)
            config = description.parse_txt_file(txt_filename)
            config["name"] = Path(fmu_filename).name
            for i, fmu_candidate_filename in enumerate(config["candidate_fmu"]):
                directory = f"{relative_path}resources/{i:02x}/"
                if directory not in self.dir_set:
                    directory = f"{relative_path}resources/{fmu_candidate_filename}/"
                    if directory not in self.dir_set:
                        raise FMUSplitterError(f"'{directory}' not found in the FMU.")
                sub_config = self._split_fmu(fmu_filename=fmu_candidate_filename, relative_path=directory)
                if isinstance(sub_config, str):
                    key = "fmu"
                else:
                    key = "container"
                try:
                    config[key].append(sub_config)
                except KeyError:
                    config[key] = [sub_config]
            config.pop("candidate_fmu")
        else:
            config = fmu_filename
            self.extract_fmu(relative_path, str(self.directory / fmu_filename))

        return config

    def extract_fmu(self, directory: str, filename: str):
        logger.debug(f"Extracting '{directory}' to '{filename}'.")
        with zipfile.ZipFile(filename, "w", zipfile.ZIP_DEFLATED) as fmu_file:
            assert self.zip is not None
            for file in self.zip.namelist():
                if file.startswith(directory) and len(file) > len(directory):
                    data = self.zip.read(file)
                    fmu_file.writestr(file[len(directory):], data)
        logger.info(f"Extracting '{filename}'.")


class FMUSplitterDescription:
    # Reverse mapping from conversion function name to (source_type, target_type).
    # Built dynamically from CONVERSION_FUNCTION so that any conversion
    # supported by the container side is automatically recognized here. Lossy
    # conversions (prefixed with '_' in CONVERSION_FUNCTION) are kept as-is
    # since the C side writes the identifier including the leading underscore.
    REVERSE_CONVERSION = {
        conversion_name: tuple(type_pair.split("/"))
        for type_pair, conversion_name in CONVERSION_FUNCTION.items()
    }

    # Types of the format 2 of container.txt: binary and clock came with format 3.
    FORMAT_2_TYPES = tuple(type_name for type_name in ALL_TYPES if type_name not in ("binary", "clock"))

    # Matches variable names of the form "SomeName[k]" or "SomeName[i,j,...]"
    # (FMI-2 array elements, Modelica-style comma notation).
    _ARRAY_ELEM_RE = re.compile(r"^(.+)\[\d+(?:,\d+)*]$")

    def __init__(self, handle):
        self.zip = handle
        self.links: dict[str, dict[int, FMUSplitterLink]] = dict((el, {}) for el in ALL_TYPES)
        self.vr_to_name: dict[str, dict[str, dict[int, dict[str, str]]]] = {} # name, fmi_type, vr <-> {name, causality}
        # Terminals declared by each candidate FMU (loaded from its
        # embedded terminalsAndIcons.xml inside the outer container zip).
        # `None` means no such file was present.
        self.terminals_by_fmu: dict[str, Terminals | None] = {}
        self.config: dict[str, Any] = {
            "auto_input": False,
            "auto_output": False,
            "auto_parameter": False,
            "auto_local": False,
            "auto_link": False,
        }
        self.file_format = 1
        self.fmi_version = 2  # of the container, read from its modelDescription.xml
        self.reset_triggers: list[tuple[str, int]] = []  # (fmu_filename, local offset of `container.reset`)
        self.pending_conversions: list[tuple] = []  # (vr_from, vr_to, conversion_name)
        self.local_to_vr: dict[str, dict[int, int]] = {}  # fmi_type → (local_slot → container_vr)
        # fmu_filename → fmi_type → basename → frozenset of element names
        self.basename_map: dict[str, dict[str, dict[str, frozenset[str]]]] = {}


    @staticmethod
    def get_line(file):
        for line in file:
            line = line.decode('utf-8').strip()
            logger.debug(f"Read: '{line}'.")
            if not line.startswith("#"):
                return line
        raise FMUSplitterError("This file seems to be truncated.")

    def parse_model_description(self, directory: str, fmu_filename: str):

        if directory == ".":
            filename = "modelDescription.xml"
        else:
            filename = f"{directory}/modelDescription.xml"

        self.vr_to_name[fmu_filename] = dict((el, {}) for el in ALL_TYPES)
        with self.zip.open(filename) as file:
            logger.debug(f"Parsing '{filename}' of '{fmu_filename}'.")
            try:
                model_description = ModelDescription.load(file.read())
            except ModelDescriptionError as error:
                raise FMUSplitterError(f"'{filename}': {error}") from error

        fmi_version = model_description.fmi_version
        if fmu_filename == ".":
            self.fmi_version = fmi_version
        for port in model_description.iter_ports():
            if port.fmi_type is None:
                continue                            # no type element: not handled by the container
            fmi_type = enumeration_as_integer(port.fmi_type, fmi_version)  # as handled by the container
            container_type = FMI_TO_CONTAINER[fmi_version].get(fmi_type)
            if container_type is not None:
                self.vr_to_name[fmu_filename][container_type][int(port["valueReference"])] = {
                    "name": port["name"],
                    "causality": port.get("causality", "local")}  # "local" is the default of both standards

        # Also load terminalsAndIcons.xml, if any, so that later we can
        # aggregate multiple port-to-port links into a single terminal link.
        if directory == ".":
            term_filename = "terminalsAndIcons/terminalsAndIcons.xml"
        else:
            term_filename = f"{directory}/terminalsAndIcons/terminalsAndIcons.xml"
        if term_filename in self.zip.namelist():
            with self.zip.open(term_filename) as term_file:
                self.terminals_by_fmu[fmu_filename] = Terminals.from_xml_source(
                    term_file, label=term_filename)
        else:
            self.terminals_by_fmu[fmu_filename] = None

        # Build the basename map for array-element detection.
        self._build_basename_map(fmu_filename)

    @property
    def supported_fmi_types(self) -> tuple[str, ...]:
        if self.file_format == 0 or self.file_format == 1:
            return tuple(CONTAINER_TO_FMI[2].keys())
        elif self.file_format == 2:
            return self.FORMAT_2_TYPES
        else: #self.file_format >= 3:
            return ALL_TYPES

    @property
    def supported_fmi_types_start(self) -> tuple[str, ...]:
        if self.file_format == 0 or self.file_format == 1:
            return tuple(CONTAINER_TO_FMI[2].keys())
        elif self.file_format == 2:
            return self.FORMAT_2_TYPES
        else: #self.file_format >= 3:
            return START_VALUE_TYPES

    def parse_txt_file_header(self, file, txt_filename):
        logger.debug("Reading the header.")
        header = file.readline().decode('utf-8').strip()
        if "Version " in header:
            self.file_format = int(header[header.index("Version ")+8:])
            logger.debug(f"File format: {self.file_format}.")

        flags = self.get_line(file).split(" ")
        if len(flags) == 1:
            #self.supported_fmi_types = tuple(CONTAINER_TO_FMI[2].keys())
            self.config["mt"] = flags[0] == "1"
            self.config["profiling"] = self.get_line(file) == "1"
            self.config["sequential"] = False
            self.file_format = 1
            logger.debug(f"File format: {self.file_format}.")
        elif len(flags) >= 3:
            #self.supported_fmi_types = ALL_TYPES
            self.config["mt"] = flags[0] == "1"
            self.config["profiling"] = flags[1] == "1"
            self.config["sequential"] = flags[2] == "1"
            if len(flags) >= 4 and int(flags[3]) / 1e6 != MT_THRESHOLD:     # format ≥ 10, in µs
                self.config["mt_threshold"] = int(flags[3]) / 1e6
            if len(flags) >= 5:                                             # format ≥ 11
                me_solver = {value: name for name, value in ME_SOLVERS.items()}.get(int(flags[4]))
                if me_solver is None:
                    raise FMUSplitterError(f"Unknown ME solver '{flags[4]}' in the flags '{' '.join(flags)}'.")
                if me_solver != ME_SOLVER:
                    self.config["me_solver"] = me_solver
            if self.file_format == 1:
                self.file_format = 2
            logger.debug(f"File format: {self.file_format}.")
        else:
            raise FMUSplitterError(f"Cannot interpret the flags '{' '.join(flags)}'.")

        self.config["step_size"] = float(self.get_line(file))

        # Format ≥ 6: "<nb_fmu_cs> <nb_fmu_me>", Co-Simulation FMUs first.
        # Older formats: a single "<nb_fmu>" count (Co-Simulation only).
        nb_fmu_tokens = self.get_line(file).split(" ")
        nb_fmu_cs = int(nb_fmu_tokens[0])
        nb_fmu_me = int(nb_fmu_tokens[1]) if len(nb_fmu_tokens) > 1 else 0
        nb_fmu = nb_fmu_cs + nb_fmu_me

        logger.debug(f"Options: mt={self.config['mt']}, profiling={self.config['profiling']}, "
                     f"sequential={self.config['sequential']}.")
        logger.debug(f"Number of FMUs: {nb_fmu} ({nb_fmu_cs} CS, {nb_fmu_me} ME).")

        self.config["candidate_fmu"] = []

        for i in range(nb_fmu):
            # format is
            #    filename.fmu
            # or
            #    filename.fmu fmi_version [has_event_mode]
            fmu_filename = self.get_line(file)
            if ' ' in fmu_filename:
                fmu_filename = fmu_filename.split(' ')[0]
                # fmi version is not needed for further operations
            base_directory = "/".join(txt_filename.split("/")[0:-1])
            directory = f"{base_directory}/{fmu_filename}"
            if f"{directory}/modelDescription.xml" not in self.zip.namelist():
                directory = f"{base_directory}/{i:02x}"
                if f"{directory}/modelDescription.xml" not in self.zip.namelist():
                    raise FMUSplitterError(f"Cannot find the FMU directory in '{directory}'.")
            self.parse_model_description(directory, fmu_filename)
            self.config["candidate_fmu"].append(fmu_filename)
            _library = self.get_line(file)
            _uuid = self.get_line(file)
            logger.debug(f"FMU {i}/{nb_fmu} analysed.")

        if self.file_format >= 7:
            _initialization_order = self.get_line(file)

        _nb_local_variables = self.get_line(file)
        logger.debug("End of the header.")

    def add_port(self, fmi_type: str, fmu_id: int, fmu_vr: int, container_vr: int, dim:int=1):
        if fmu_id >= 0:
            fmu_filename = self.config["candidate_fmu"][fmu_id]
            causality = self.vr_to_name[fmu_filename][fmi_type][fmu_vr]["causality"]
            fmu_port_name = self.vr_to_name[fmu_filename][fmi_type][fmu_vr]["name"]
            try:
                container_port = self.vr_to_name["."][fmi_type][container_vr]["name"]
            except KeyError:
                # This container VR is not in the container's modelDescription.xml
                # (e.g. FMI3-only types in an FMI2 container). It's an internal link
                # variable, not an exposed container port — skip it.
                logger.debug(f"Skipping a container I/O entry: valueReference {container_vr} of type {fmi_type} is not "
                             f"in the modelDescription.xml of the container.")
                return
            if not causality == "output":
                causality = "input"
                definition = [container_port, fmu_filename, fmu_port_name]
            else:
                definition = [fmu_filename, fmu_port_name, container_port]

            try:
                self.config[causality].append(definition)
            except KeyError:
                self.config[causality] = [definition]

            logger.debug(f"Adding a container port ({causality}): {definition}.")
        else:
            type_map = self.local_to_vr.setdefault(fmi_type, {})
            for local_offset in range(fmu_vr, fmu_vr + dim):
                type_map[local_offset] = container_vr & 0xFFFFFF

    def parse_txt_file_ports(self, file):
        for fmi_type in self.supported_fmi_types:
            logger.debug(f"Reading the container ports of type {fmi_type}.")
            nb_port_variables = self.get_line(file).split(" ")[0]
            for _i in range(int(nb_port_variables)):
                tokens = self.get_line(file).split(" ")
                if len(tokens) == 3:
                    self.file_format = 0
                if self.file_format >= 4:
                    container_vr = int(tokens[0])
                    dim = int(tokens[1])
                    nb = int(tokens[2])
                    for j in range(nb):
                        fmu_id = int(tokens[3 + 2 * j])
                        fmu_vr = int(tokens[4 + 2 * j])
                        self.add_port(fmi_type, fmu_id, fmu_vr, container_vr, dim=dim)
                elif self.file_format == 3 or self.file_format == 2 or self.file_format == 1:
                    container_vr = int(tokens[0])
                    nb = int(tokens[1])
                    for j in range(nb):
                        fmu_id = int(tokens[2 + 2 * j])
                        fmu_vr = int(tokens[2 + 2 * j + 1])
                        self.add_port(fmi_type, fmu_id, fmu_vr, container_vr)
                else:  # For FMUContainer <= 1.8.4
                    container_vr = int(tokens[0])
                    fmu_id = int(tokens[1])
                    fmu_vr = int(tokens[2])
                    self.add_port(fmi_type, fmu_id, fmu_vr, container_vr)

    @staticmethod
    def get_nb(line):
        try:
            (nb_str, _) = line.split(" ")
            nb = int(nb_str)
        except ValueError:
            nb = int(line)

        return nb

    def get_pivot(self, fmi_type, local: str):
        if self.file_format >= 5:  # format 5: per-FMU lines give the local storage offset, not the local VR
            try:
                return self.local_to_vr[fmi_type][int(local) & 0xFFFFFF]
            except KeyError:
                raise FMUSplitterError(f"Cannot get the pivot for {fmi_type} local={int(local) & 0xFFFFFF} "
                                       f"({local}).") from None
        else:
            return int(local)

    def add_input(self, fmi_type, fmu_filename, local, fmu_vr):
        pivot = self.get_pivot(fmi_type, local)
        link = self.links[fmi_type].setdefault(pivot, FMUSplitterLink())
        name = self.vr_to_name[fmu_filename][fmi_type][int(fmu_vr)]["name"]
        link.add_reader(FMUSplitterPort(fmu_filename, name))

    def add_output(self, fmi_type, fmu_filename, local, fmu_vr):
        pivot = self.get_pivot(fmi_type, local)
        link = self.links[fmi_type].setdefault(pivot, FMUSplitterLink())
        name = self.vr_to_name[fmu_filename][fmi_type][int(fmu_vr)]["name"]
        link.add_writer(FMUSplitterPort(fmu_filename, name))

    def parse_txt_file(self, txt_filename: str):
        self.parse_model_description(str(Path(txt_filename).parent.parent).replace("\\", "/"), ".")
        logger.debug(f"Parsing the container file '{txt_filename}'.")
        with (self.zip.open(txt_filename) as file):
            self.parse_txt_file_header(file, txt_filename)
            self.parse_txt_file_ports(file)

            for fmu_filename in self.config["candidate_fmu"]:
                # Inputs per FMUs

                for fmi_type in self.supported_fmi_types:
                    nb_input = int(self.get_line(file))
                    logger.debug(f"Inputs of '{fmu_filename}' of type {fmi_type}: {nb_input}.")

                    for _i in range(nb_input):
                        if self.file_format >= 4:
                            local, _dim, vr = self.get_line(file).split(" ")
                        else:
                            local, vr = self.get_line(file).split(" ")
                        self.add_input(fmi_type, fmu_filename, local, vr)

                    #clocked
                    if self.file_format >= 3 and not fmi_type == "clock":
                        nb_input = self.get_nb(self.get_line(file))
                        logger.debug(f"Clocked inputs of '{fmu_filename}' of type {fmi_type}: {nb_input}.")
                        for _i in range(nb_input):
                            if self.file_format >= 4:
                                # Line format:
                                #   <FMU_VR_CLOCK> <n> [<LOCAL_OFFSET> <DIM> <FMU_VR>] × n
                                tokens = self.get_line(file).split(" ")
                                _clock, n = tokens[0], int(tokens[1])
                                for j in range(n):
                                    local = tokens[2 + 3 * j]
                                    vr = tokens[4 + 3 * j]
                                    self.add_input(fmi_type, fmu_filename, local, vr)
                            else:
                                # Line format:
                                #   <FMU_VR_CLOCK> <n> [<VR> <FMU_VR>] × n
                                tokens = self.get_line(file).split(" ")
                                _clock, n = tokens[0], int(tokens[1])
                                for j in range(n):
                                    local = tokens[2 + 2 * j]
                                    vr = tokens[3 + 2 * j]
                                    self.add_input(fmi_type, fmu_filename, local, vr)

                for fmi_type in self.supported_fmi_types_start:
                    nb_start_as_string = self.get_line(file).split(" ")[0]
                    nb_start = int(nb_start_as_string)
                    logger.debug(f"Start values of '{fmu_filename}' of type {fmi_type}: {nb_start}.")
                    for _i in range(nb_start):
                        tokens = self.get_line(file).split(" ")
                        vr = int(tokens[0])
                        value = tokens[-1]
                        start_definition = [fmu_filename, self.vr_to_name[fmu_filename][fmi_type][vr]["name"],
                                            value]
                        try:
                            self.config["start"].append(start_definition)
                        except KeyError:
                            self.config["start"] = [start_definition]

                # Output per FMUs
                for fmi_type in self.supported_fmi_types:
                    nb_output = int(self.get_line(file))
                    logger.debug(f"Outputs of '{fmu_filename}' of type {fmi_type}: {nb_output}.")

                    for _i in range(nb_output):
                        if self.file_format >= 4:
                            local, _dim, vr = self.get_line(file).split(" ")
                        else:
                            local, vr = self.get_line(file).split(" ")
                        self.add_output(fmi_type, fmu_filename, local, vr)

                    if self.file_format >=3 and not fmi_type == "clock":
                        nb_output = self.get_nb(self.get_line(file))
                        logger.debug(f"Clocked outputs of type {fmi_type}: {nb_output}.")

                        for _i in range(nb_output):
                            if self.file_format >= 4:
                                # Line format:
                                #   <FMU_VR_CLOCK> <n> [<LOCAL_OFFSET> <DIM> <FMU_VR>] × n
                                tokens = self.get_line(file).split(" ")
                                _clock, n = tokens[0], int(tokens[1])
                                for j in range(n):
                                    local = tokens[2 + 3 * j]
                                    vr = tokens[4 + 3 * j]
                                    self.add_output(fmi_type, fmu_filename, local, vr)
                            else:
                                # Line format:
                                #   <FMU_VR_CLOCK> <n> [<VR> <FMU_VR>] × n
                                tokens = self.get_line(file).split(" ")
                                _clock, n = tokens[0], int(tokens[1])
                                for j in range(n):
                                    local = tokens[2 + 2 * j]
                                    vr = tokens[3 + 2 * j]
                                    self.add_output(fmi_type, fmu_filename, local, vr)

                #conversion
                if self.file_format > 1:
                    nb_conversion = int(self.get_line(file))
                    for _i in range(nb_conversion):
                        tokens = self.get_line(file).split(" ")
                        vr_from = tokens[0]
                        vr_to = tokens[1]
                        conversion_name = tokens[2]
                        self.pending_conversions.append((vr_from, vr_to, conversion_name))

                # reset trigger (`container.<fmu>.reset`)
                if self.file_format >= 7:
                    offset = int(self.get_line(file))
                    if offset >= 0:
                        self.reset_triggers.append((fmu_filename, offset))

            logger.debug("End of the parsing.")

        self._add_reset_triggers()

        # Apply pending conversions now that all FMU inputs/outputs have been parsed
        for vr_from, vr_to, conversion_name in self.pending_conversions:
            if conversion_name in self.REVERSE_CONVERSION:
                source_type, target_type = self.REVERSE_CONVERSION[conversion_name]
                # Container VRs may carry FMI-3 type bits in the high byte; the
                # keys used in self.links are masked with 0xFFFFFF (see add_port),
                # so we must apply the same mask here to look up the right link.
                vr_from_int = int(vr_from) & 0xFFFFFF
                vr_to_int = int(vr_to) & 0xFFFFFF
                if vr_to_int in self.links.get(target_type, {}):
                    target_link = self.links[target_type][vr_to_int]
                    source_link = self.links[source_type].setdefault(vr_from_int, FMUSplitterLink())
                    source_link.extend_readers(target_link.readers)
                    del self.links[target_type][vr_to_int]
            else:
                logger.warning(f"Unknown conversion function '{conversion_name}'.")

        covered_by_terminal = self._terminal_variables()

        for fmi_type, links in self.links.items():
            for link in links.values():
                if not link.writers:
                    # Orphan readers: no writer found for this container slot.
                    for reader in link.readers:
                        if (reader.fmu_filename, reader.port_name) in covered_by_terminal:
                            logger.debug(f"Orphan reader silenced (covered by a terminal): {reader}.")
                            continue
                        if fmi_type == "clock":
                            logger.error(
                                f"The connections of FMI-LS-BUS clocks are not supported: "
                                f"'{reader.fmu_filename}/{reader.port_name}' is skipped.")
                        else:
                            logger.warning(
                                f"Unresolved {fmi_type} input port "
                                f"'{reader.fmu_filename}/{reader.port_name}' "
                                f"(no matching writer): skipped.")
                    continue

                writers = self._try_aggregate(link.writers)
                readers = self._try_aggregate(link.readers)

                for writer in writers:
                    for reader in readers:
                        definition = [writer.fmu_filename, writer.port_name,
                                      reader.fmu_filename, reader.port_name]
                        try:
                            self.config["link"].append(definition)
                        except KeyError:
                            self.config["link"] = [definition]


        # Collapse groups of port-to-port links that together realize a
        # complete terminal-to-terminal connection into a single link entry.
        self._aggregate_terminal_links()

        return self.config

    def _add_reset_triggers(self):
        """Rules of the `container.reset` ports (format ≥ 7), and the option `reset_ports`.

        The trigger of an FMU is a local variable: an input of the container when it is exposed, or the variable of a
        link (or its converted copy) otherwise. Without any wired trigger, nothing tells that the option was set: it
        is not restored.
        """
        type_name = "boolean" if self.fmi_version == 2 else "boolean1"
        for fmu_filename, offset in self.reset_triggers:
            try:
                container_vr = self.local_to_vr[type_name][offset]
            except KeyError:
                logger.warning(f"Reset trigger of '{fmu_filename}' not found (local {type_name} {offset}): skipped.")
                continue

            # `local_to_vr` keeps the value references without their type byte.
            variable = next((variable for vr, variable in self.vr_to_name["."][type_name].items()
                             if vr & 0xFFFFFF == container_vr), None)
            if variable is not None and variable["causality"] == "input":
                self.config.setdefault("input", []).append([variable["name"], fmu_filename, "container.reset"])
            else:
                link = self.links[type_name].setdefault(container_vr, FMUSplitterLink())
                link.add_reader(FMUSplitterPort(fmu_filename, "container.reset"))
            self.config["reset_ports"] = True

    def _build_basename_map(self, fmu_filename: str):
        """For each fmi_type, scan variable names and build
        ``basename → frozenset(element_names)`` for variables that follow the
        FMI-2 array-element notation ``SomeName[k]``."""
        bmap: dict[str, dict[str, frozenset[str]]] = {}
        for fmi_type, vr_dict in self.vr_to_name[fmu_filename].items():
            type_map: dict[str, set[str]] = {}
            for _vr, info in vr_dict.items():
                m = self._ARRAY_ELEM_RE.match(info["name"])
                if m:
                    type_map.setdefault(m.group(1), set()).add(info["name"])
            bmap[fmi_type] = {base: frozenset(elems) for base, elems in type_map.items()}
        self.basename_map[fmu_filename] = bmap

    def _try_aggregate(self, ports: list['FMUSplitterPort']) -> list['FMUSplitterPort']:
        """If all ports in *ports* belong to the same FMU and their names
        exactly match the element-name set of a known array basename for that
        FMU, return a singleton list containing the basename port. Otherwise,
        return the original list unchanged.

        Note: *fmi_type* refers to the type of the link the ports belong to.
        After a type conversion the ports on one side may have a different
        fmi_type than the link, so we scan the basename map across all
        fmi_types of that FMU rather than just *fmi_type*.
        """
        if len(ports) <= 1:
            return ports
        fmus = {p.fmu_filename for p in ports}
        if len(fmus) != 1:
            return ports
        fmu = next(iter(fmus))
        names = frozenset(p.port_name for p in ports)
        for type_map in self.basename_map.get(fmu, {}).values():
            for base, elem_set in type_map.items():
                if names == elem_set:
                    logger.debug(
                        f"Aggregated {len(ports)} ports into '{base}' ('{fmu}').")
                    return [FMUSplitterPort(fmu, base)]
        return ports

    def _aggregate_terminal_links(self):
        """Detect groups of port-to-port links between two FMUs that
        realize a terminal-to-terminal connection, and replace them by a
        single link entry referring to the terminals.

        Strategy: for each link whose *both* endpoints are member
        variables of two compatible terminals (same ``kind`` and
        ``matchingRule``) on their respective FMUs, group it under the
        unordered terminal-pair. All grouped links are then removed and
        replaced by a single ``[fmu_a, term_a, fmu_b, term_b]`` entry.

        This is deliberately permissive: it does not require every
        variable pair returned by ``Terminal.connect`` to be present,
        because some FMU containers omit half-duplex members (typical
        LS-BUS setups where the bus does not emit clocks). The presence
        of at least one qualifying link between two compatible terminals
        is enough to conclude that the two terminals are wired together.
        """
        if not self.config.get("link"):
            return

        # Map (fmu_filename, variable_name) → owning terminal object.
        var_to_terminal: dict[tuple[str, str], Terminal] = {}
        for fmu_filename, terms in self.terminals_by_fmu.items():
            if not terms:
                continue
            for term in terms:
                # A nested terminal is in `terms` too: a link belongs to the terminal that declares its variable.
                for var in term.members.values():
                    var_to_terminal[(fmu_filename, var)] = term

        if not var_to_terminal:
            return

        links: list[list[str]] = self.config["link"]
        # Group link indices by unordered (fmu, terminal_name) pair.
        # Keep the canonical order stable for deterministic output.
        grouped: dict[tuple[str, str, str, str], list[int]] = {}
        for idx, link in enumerate(links):
            fmu_from, port_from, fmu_to, port_to = link
            if fmu_from == fmu_to:
                continue
            term_a = var_to_terminal.get((fmu_from, port_from))
            term_b = var_to_terminal.get((fmu_to, port_to))
            if term_a is None or term_b is None:
                continue
            assert term_a is not None and term_b is not None
            # `Terminal.__eq__` compares kind and matchingRule.
            if term_a != term_b:
                continue
            a = (fmu_from, term_a.path)
            b = (fmu_to, term_b.path)
            key = (a[0], a[1], b[0], b[1]) if a <= b else (b[0], b[1], a[0], a[1])
            grouped.setdefault(key, []).append(idx)

        if not grouped:
            return

        removed: set[int] = set()
        added: list[list[str]] = []
        for key, idx_list in grouped.items():
            for idx in idx_list:
                removed.add(idx)
            added.append([key[0], key[1], key[2], key[3]])
            logger.info(
                f"Aggregated {len(idx_list)} port links into the terminal "
                f"connection '{key[0]}/{key[1]}' ↔ '{key[2]}/{key[3]}'.")

        self.config["link"] = [link for i, link in enumerate(links) if i not in removed]
        self.config["link"].extend(added)

    def _terminal_variables(self) -> set[tuple[str, str]]:
        """Return the set of ``(fmu_filename, variable_name)`` pairs that
        are declared as members (direct or through sub-terminals) of some
        terminal in any candidate FMU."""
        result: set[tuple[str, str]] = set()
        for fmu_filename, terms in self.terminals_by_fmu.items():
            if not terms:
                continue
            for term in terms:
                for var in self._terminal_variable_names(term):
                    result.add((fmu_filename, var))
        return result

    @staticmethod
    def _terminal_variable_names(term: Terminal) -> Iterator[str]:
        """Yield every leaf variable name reachable from ``term`` (direct
        members and members of sub-terminals, recursively)."""
        yield from term.members.values()
        for sub in term.sub_terminals.values():
            yield from FMUSplitterDescription._terminal_variable_names(sub)

