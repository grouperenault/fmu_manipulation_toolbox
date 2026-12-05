import argparse
import csv
import logging
import re
import struct
import sys
import zipfile
from pathlib import Path
from typing import IO, Iterator, NamedTuple

from ..model_description import ModelDescription, ModelDescriptionError
from ..version import __version__ as version
from .utils import ExitCode, close_logger, make_wide, setup_logger

logger = setup_logger()

class DatalogError(Exception):
    """The datalog or its container cannot be converted."""

    def __init__(self, message: str, exit_code: ExitCode = ExitCode.INVALID_INPUT):
        super().__init__(message)
        self.exit_code = exit_code


class Operation(NamedTuple):
    """One LS-BUS operation of the datalog: a binary may hold several of them."""
    timestamp: int          # microseconds
    column: str
    bus_type: str
    opcode: int
    data: bytes             # whole operation, header included


class DatalogReader:
    """Read the LS-BUS operations of a container datalog.

    The CSV does not tell the type of bus of its columns: it is read from the MIME type of the variables, in the
    container.
    """

    OPERATION_HEADER_SIZE = 8
    MIME_TYPE = re.compile(r"application/org\.fmi-standard\.fmi-ls-bus\.([\w-]+)\b.*", re.IGNORECASE)

    def __init__(self, csv_filename: Path, fmu_filename: Path, supported_bus_types: set[str]):
        self.csv_filename = csv_filename
        self.fmu_filename = fmu_filename
        self.supported_bus_types = supported_bus_types

    def read_bus_types(self) -> dict[str, str]:
        """Type of bus of each LS-BUS binary of the container, by name of column of the datalog."""
        bus_types = {}
        try:
            with zipfile.ZipFile(self.fmu_filename) as container:
                lines = container.read("resources/container.txt").decode("utf-8").splitlines()
                position = lines.index("# NB of embedded FMU's") + 1
                nb_fmu = sum(int(token) for token in lines[position].split())
                for index in range(nb_fmu):
                    fmu_name = lines[position + 1 + 3 * index].split()[0]
                    descriptor = container.read(f"resources/{index:02x}/modelDescription.xml")
                    for port in ModelDescription.load(descriptor).iter_ports():
                        match = self.MIME_TYPE.fullmatch(port.get("mimeType", ""))
                        if match:
                            bus_types[f"{Path(fmu_name).stem.lower()}.{port.get('name')}"] = match.group(1).lower()
        except OSError as error:
            raise DatalogError(f"Cannot read the container '{self.fmu_filename}': {error}.",
                               ExitCode.INPUT_UNREADABLE) from error
        except (KeyError, ValueError, IndexError, zipfile.BadZipFile, ModelDescriptionError) as error:
            raise DatalogError(f"Cannot read the container '{self.fmu_filename}': {error}.") from error
        return bus_types

    def split_operations(self, data: bytes, bus_type: str, timestamp: int, column: str) -> Iterator[Operation]:
        """A binary may hold several operations."""
        offset = 0
        while offset < len(data):
            if len(data) - offset < self.OPERATION_HEADER_SIZE:
                logger.warning(f"Column '{column}': {len(data) - offset} byte(s) left, not enough for an operation.")
                return
            opcode, length = struct.unpack_from("<II", data, offset)
            if length < self.OPERATION_HEADER_SIZE or offset + length > len(data):
                logger.warning(f"Column '{column}': operation 0x{opcode:04X} has an invalid length {length}.")
                return

            logger.debug(f"Column '{column}' at {timestamp / 1e6}s: {bus_type} operation 0x{opcode:04X} of length "
                         f"{length}.")
            yield Operation(timestamp, column, bus_type, opcode, data[offset:offset + length])
            offset += length

    def operations(self) -> Iterator[Operation]:
        """Operations of the active clocks, in the order of the rows, then of the columns."""
        bus_types = self.read_bus_types()
        logger.debug(f"Loading '{self.csv_filename}'.")
        try:
            csvfile = open(self.csv_filename, newline="")
        except OSError as error:
            raise DatalogError(f"Cannot read the datalog '{self.csv_filename}': {error}.",
                               ExitCode.INPUT_UNREADABLE) from error
        try:
            with csvfile:
                yield from self.read_rows(csvfile, bus_types)
        except (csv.Error, UnicodeDecodeError) as error:
            raise DatalogError(f"Cannot read the datalog '{self.csv_filename}': {error}.") from error
        except OSError as error:
            raise DatalogError(f"Cannot read the datalog '{self.csv_filename}': {error}.",
                               ExitCode.INPUT_UNREADABLE) from error

    def read_rows(self, csvfile: IO[str], bus_types: dict[str, str]) -> Iterator[Operation]:
        # The datalog follows the locale of the importer: its first column is "time", then comes the separator.
        delimiter = csvfile.readline()[len("time"):][:1] or ","
        csvfile.seek(0)
        csv_reader = csv.DictReader(csvfile, delimiter=delimiter)

        if not csv_reader.fieldnames or csv_reader.fieldnames[0] != "time":
            raise DatalogError(f"The first column of '{self.csv_filename}' is not 'time'.")
        data_column_names = [name for name in csv_reader.fieldnames if name in bus_types]
        if not data_column_names:
            raise DatalogError(f"No column of '{self.csv_filename}' is an LS-BUS binary of '{self.fmu_filename}'.")
        unknown = [bus_types[name] for name in data_column_names if bus_types[name] not in self.supported_bus_types]
        if unknown:
            raise DatalogError(f"Unknown type of bus: {', '.join(sorted(set(unknown)))}.")

        clock_column_names = {}
        for column_name in data_column_names:
            splitted_name = column_name.split(".")
            splitted_name[-1] = splitted_name[-1].replace("_Data", "_Clock")
            clock_column_name = ".".join(splitted_name)

            if clock_column_name in csv_reader.fieldnames:
                logger.debug(f"Column '{column_name}' is clocked by '{clock_column_name}'.")
                clock_column_names[column_name] = clock_column_name

        for row in csv_reader:
            try:
                timestamp = round(float(row["time"].replace(",", ".")) * 1e6)
            except (AttributeError, ValueError, OverflowError):
                raise DatalogError(self.invalid_cell(csv_reader.line_num, "time", row["time"])) from None
            if timestamp < 0:
                raise DatalogError(self.invalid_cell(csv_reader.line_num, "time", row["time"]))

            for names in data_column_names:
                hex_data = row[names]
                if hex_data:
                    try:
                        clock = row[clock_column_names[names]] == "1"
                    except KeyError:
                        clock = True
                    if clock:
                        try:
                            data = bytes.fromhex(hex_data)
                        except ValueError:
                            raise DatalogError(self.invalid_cell(csv_reader.line_num, names, hex_data)) from None
                        yield from self.split_operations(data, bus_types[names], timestamp, names)

    def invalid_cell(self, line: int, column: str, value: str | None) -> str:
        shown = value if value is None or len(value) <= 40 else value[:40] + "..."
        return f"'{self.csv_filename}', line {line}, column '{column}': invalid value '{shown}'."


class PcapngWriter:
    """Minimal PCAPNG writer: one section, interfaces with a resolution of one microsecond, Enhanced Packet Blocks."""

    OPT_END_OF_OPT = 0
    OPT_COMMENT = 1
    IF_NAME = 2

    def __init__(self, file: IO[bytes]):
        self.file = file
        self.nb_interfaces = 0
        # Section Header Block: byte-order magic, version 1.0, section length not specified
        self.write_block(0x0A0D0D0A, struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1))

    def write_block(self, block_type: int, body: bytes):
        padding = -len(body) % 4
        total_length = len(body) + padding + 12
        self.file.write(struct.pack("<II", block_type, total_length) + body + bytes(padding) +
                        struct.pack("<I", total_length))

    @classmethod
    def options(cls, options: list[tuple[int, bytes]]) -> bytes:
        if not options:
            return b""
        body = b"".join(struct.pack("<HH", code, len(value)) + value + bytes(-len(value) % 4)
                        for code, value in options)
        return body + struct.pack("<HH", cls.OPT_END_OF_OPT, 0)

    def add_interface(self, link_type: int, name: str | None = None) -> int:
        """Interface Description Block: link type, reserved, no snapshot length, and the name if any. The time
        resolution is the microsecond (default)."""
        options = [(self.IF_NAME, name.encode("utf-8"))] if name else []
        self.write_block(1, struct.pack("<HHI", link_type, 0, 0) + self.options(options))
        self.nb_interfaces += 1
        return self.nb_interfaces - 1

    def write_packet(self, interface: int, timestamp: int, packet: bytes, comment: str | None = None):
        """Enhanced Packet Block, with a comment if any."""
        options = [(self.OPT_COMMENT, comment.encode("utf-8"))] if comment else []
        self.write_block(6, struct.pack("<IIIII", interface, timestamp >> 32, timestamp & 0xFFFFFFFF,
                                        len(packet), len(packet)) + packet + bytes(-len(packet) % 4) +
                         self.options(options))


class LsBusEncoder:
    """Each operation is an exported PDU (link type 252) on a single interface: its PROTO_NAME selects the dissector of
    the Wireshark plugin of FMI-LS-BUS."""

    LINKTYPE_WIRESHARK_UPPER_PDU = 252
    EXP_PDU_TAG_END_OF_OPT = 0
    EXP_PDU_TAG_PROTO_NAME = 12
    #: Dissector of the plugin for each type of bus of the MIME types.
    PROTOCOLS = {
        "can": "fmi_ls_bus_can",
        "lin": "fmi_ls_bus_lin",
        "flexray": "fmi_ls_bus_flexray",
        "ethernet": "fmi_ls_bus_eth",
    }

    def __init__(self, writer: PcapngWriter):
        self.writer = writer
        self.interface = writer.add_interface(self.LINKTYPE_WIRESHARK_UPPER_PDU)

    @classmethod
    def exported_pdu_header(cls, bus_type: str) -> bytes:
        protocol = cls.PROTOCOLS[bus_type].encode()
        protocol += bytes(-len(protocol) % 4)
        return (struct.pack(">HH", cls.EXP_PDU_TAG_PROTO_NAME, len(protocol)) + protocol +
                struct.pack(">HH", cls.EXP_PDU_TAG_END_OF_OPT, 0))

    def encode(self, operation: Operation):
        self.writer.write_packet(self.interface, operation.timestamp,
                                 self.exported_pdu_header(operation.bus_type) + operation.data)

    def finish(self):
        """Nothing is pending at the end of the datalog."""


class DatalogConverter:
    """Convert the LS-BUS operations of a container datalog to a PCAPNG file."""

    def __init__(self, csv_filename: Path | str, fmu_filename: Path | str, pcap_filename: Path | str | None = None):
        self.csv_filename = Path(csv_filename)
        self.fmu_filename = Path(fmu_filename)
        self.pcap_filename = Path(pcap_filename) if pcap_filename else self.csv_filename.with_suffix(".pcapng")
        self.nb_operations = 0

    def convert(self):
        """Write the PCAPNG file. On error, no partial file is left behind."""
        reader = DatalogReader(self.csv_filename, self.fmu_filename, set(LsBusEncoder.PROTOCOLS))
        operations = reader.operations()
        first = next(operations, None)      # the container and the header of the datalog are checked first
        logger.info(f"Creating the PCAPNG file '{self.pcap_filename}'.")
        try:
            file = open(self.pcap_filename, "wb")
        except OSError as error:
            raise DatalogError(f"Cannot write '{self.pcap_filename}': {error}.", ExitCode.OUTPUT_ERROR) from error
        try:
            with file:
                encoder = LsBusEncoder(PcapngWriter(file))
                if first is not None:
                    encoder.encode(first)
                    self.nb_operations += 1
                for operation in operations:
                    encoder.encode(operation)
                    self.nb_operations += 1
                encoder.finish()
        except OSError as error:
            self.pcap_filename.unlink(missing_ok=True)
            raise DatalogError(f"Cannot write '{self.pcap_filename}': {error}.", ExitCode.OUTPUT_ERROR) from error
        except DatalogError:
            self.pcap_filename.unlink(missing_ok=True)
            raise

        logger.info(f"{self.nb_operations} operation(s) written to '{self.pcap_filename}'.")


def datalog2pcap():
    logger.info(f"datalog2pcap version {version}.")
    logger.warning("datalog2pcap is still experimental.")

    parser = argparse.ArgumentParser(prog="datalog2pcap",
                                     description="Convert the LS-BUS datalog of a container to a PCAPNG file.",
                                     formatter_class=make_wide(argparse.ArgumentDefaultsHelpFormatter),
                                     add_help=False,
                                     epilog="see: https://grouperenault.github.io/fmu_manipulation_toolbox/"
                                            "user-guide/fmutool/cli-usage/")

    parser.add_argument('-h', '-help', action="help")

    parser.add_argument("csv_filename", metavar="datalog.csv", help="Datalog with LS-BUS data and clocks.")

    parser.add_argument("-fmu", action="store", dest="fmu_filename", metavar="container.fmu", required=True,
                        help="Container that produced the datalog: it gives the type of bus of each column.")

    parser.add_argument("-output", action="store", dest="pcap_filename", metavar="file.pcapng", default=None,
                        help="PCAPNG file to write. Default: the datalog with the suffix '.pcapng'.")

    parser.add_argument("-debug", action="store_true", dest="debug",
                        help="Add lot of useful log during the process.")

    config = parser.parse_args(sys.argv[1:])

    if config.debug:
        logger.setLevel(logging.DEBUG)

    try:
        DatalogConverter(config.csv_filename, config.fmu_filename, config.pcap_filename).convert()
    except DatalogError as error:
        logger.critical(f"{error}")
        close_logger(logger)
        sys.exit(error.exit_code)

    close_logger(logger)


if __name__ == "__main__":
    datalog2pcap()
