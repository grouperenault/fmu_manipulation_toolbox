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


class Field(NamedTuple):
    """A field of an operation, as decoded by the Wireshark plugin `fmi_ls_bus.lua`.

    `size` bytes at `offset`, little-endian for the numbers. The format `data` (or `string`) is the payload whose length
    is the field at `offset` of `size` bytes, followed by the payload itself. `when` restricts the field to the values
    of the parameter type (byte at offset 8).
    """
    name: str
    offset: int
    size: int
    format: str                                 # hex, dec, bool, ether, data, string
    values: dict[int, str] | None = None
    when: tuple[int, ...] | None = None


FORMAT_ERROR = ("Format Error", (Field("Data Length", 8, 2, "dec"), Field("Data", 8, 2, "data")))
CAN_ID = Field("ID", 8, 4, "hex")
CAN_DATA = (Field("Data Length", 14, 2, "dec"), Field("Data", 14, 2, "data"))
LIN_ID = Field("ID", 8, 1, "hex")
FLEXRAY_CHANNEL = {0x01: "Channel A", 0x02: "Channel B", 0x03: "Channels A and B"}

#: Name and fields of each operation, by type of bus and operation code: the names and value tables of the plugin.
OPERATIONS: dict[str, dict[int, tuple[str, tuple[Field, ...]]]] = {
    "can": {
        0x01: FORMAT_ERROR,
        0x10: ("CAN Transmit", (CAN_ID, Field("Ide", 12, 1, "bool"), Field("Rtr", 13, 1, "bool"), *CAN_DATA)),
        0x11: ("CAN FD Transmit", (CAN_ID, Field("Ide", 12, 1, "bool"), Field("Brs", 13, 1, "bool"),
                                   Field("Esi", 14, 1, "bool"), Field("Data Length", 15, 2, "dec"),
                                   Field("Data", 15, 2, "data"))),
        0x12: ("CAN XL Transmit", (CAN_ID, Field("Ide", 12, 1, "bool"), Field("Sec", 13, 1, "bool"),
                                   Field("SDT", 14, 1, "hex"), Field("VCID", 15, 1, "hex"),
                                   Field("AF", 16, 4, "hex"), Field("Data Length", 20, 2, "dec"),
                                   Field("Data", 20, 2, "data"))),
        0x20: ("CAN Confirm", (CAN_ID,)),
        0x30: ("CAN Arbitration Lost", (CAN_ID,)),
        0x31: ("CAN Bus Error", (CAN_ID,
                                 Field("Error Code", 12, 1, "hex", {0x01: "Bit error", 0x02: "Bit stuffing error",
                                                                    0x03: "Form error", 0x04: "CRC error",
                                                                    0x05: "ACK error", 0x06: "Broken error frame"}),
                                 Field("Error Flag", 13, 1, "hex", {0x01: "Primary error flag",
                                                                    0x02: "Secondary error flag"}),
                                 Field("Is Sender", 14, 1, "bool"))),
        0x40: ("CAN Configuration", (Field("Parameter Type", 8, 1, "hex",
                                           {0x01: "CAN baud rate", 0x02: "CAN FD baud rate", 0x03: "CAN XL baud rate",
                                            0x04: "Arbitration lost behavior"}),
                                     Field("Baud Rate", 9, 4, "dec", when=(0x01, 0x02, 0x03)),
                                     Field("Arbitration Lost Behavior", 9, 1, "hex",
                                           {0x01: "Buffer and retransmit", 0x02: "Discard and notify"},
                                           when=(0x04,)))),
        0x41: ("CAN Status", (Field("Status", 8, 1, "hex", {0x01: "Error active", 0x02: "Error passive",
                                                            0x03: "Bus off"}),)),
        0x42: ("CAN Wakeup", ()),
    },
    "lin": {
        0x01: FORMAT_ERROR,
        0x10: ("LIN Transmit", (Field("Frame Part", 8, 1, "hex", {0x01: "Header", 0x02: "Response"}),
                                Field("ID", 9, 1, "hex"),
                                Field("Checksum Type", 10, 1, "hex", {0x01: "Classic checksum",
                                                                      0x02: "Enhanced checksum"}),
                                Field("Data Length", 11, 1, "dec"), Field("Data", 11, 1, "data"))),
        0x20: ("LIN Confirm", (LIN_ID,)),
        0x30: ("LIN Bus Error", (LIN_ID,
                                 Field("Error Code", 9, 1, "hex",
                                       {0x01: "Bit error", 0x02: "Checksum error", 0x03: "Identifier parity error",
                                        0x04: "No response error", 0x05: "Synch field error",
                                        0x06: "Synch tolerance error", 0x07: "Header timeout error",
                                        0x08: "Frame error", 0x09: "Physical bus error"}))),
        0x40: ("LIN Configuration", (Field("Parameter Type", 8, 1, "hex", {0x01: "Baud rate", 0x02: "Node type"}),
                                     Field("Baud Rate", 9, 4, "dec", when=(0x01,)),
                                     Field("Node Type", 9, 1, "hex", {0x01: "LIN Commander", 0x02: "LIN Responder"},
                                           when=(0x02,)))),
        0x41: ("LIN Wakeup", ()),
        0x50: ("LIN Wakeup", ()),
    },
    "ethernet": {
        0x01: FORMAT_ERROR,
        0x10: ("Ethernet Transmit", (Field("Start Delimiter", 8, 1, "hex"), Field("Fragment Counter", 9, 1, "dec"),
                                     Field("Last Fragment", 10, 1, "bool"),
                                     Field("Destination Address", 11, 6, "ether"),
                                     Field("Source Address", 17, 6, "ether"), Field("Type or Length", 23, 2, "hex"),
                                     Field("Data Length", 25, 4, "dec"), Field("Data", 25, 4, "data"))),
        0x20: ("Ethernet Confirm", ()),
        0x30: ("Ethernet Bus Error", (Field("Error Code", 8, 1, "hex", {0x00: "Unknown", 0x01: "Medium busy",
                                                                        0x02: "Collision"}),
                                      Field("Is Sender", 9, 1, "bool"))),
        0x40: ("Ethernet Configuration", (Field("Parameter Type", 8, 1, "hex", {0x00: "Supported PHY types"}),
                                          Field("MDI Mode", 9, 1, "hex", {0x00: "None", 0x01: "MDI", 0x02: "MDI-X",
                                                                          0x03: "Auto MDI-X"}),
                                          Field("Supported PHY Types Length", 10, 2, "dec"),
                                          Field("Supported PHY Types", 10, 2, "string"))),
        0x41: ("Ethernet Wakeup", ()),
    },
    "flexray": {
        0x01: FORMAT_ERROR,
        0x10: ("FlexRay Transmit", (Field("Cycle ID", 8, 1, "dec"), Field("Slot ID", 9, 2, "dec"),
                                    Field("Channel", 11, 1, "hex", FLEXRAY_CHANNEL),
                                    Field("Startup Frame Indicator", 12, 1, "bool"),
                                    Field("Sync Frame Indicator", 13, 1, "bool"),
                                    Field("Null Frame Indicator", 14, 1, "bool"),
                                    Field("Payload Preamble Indicator", 15, 1, "bool"),
                                    Field("Data Length", 16, 1, "dec"), Field("Data", 16, 1, "data"))),
        0x11: ("FlexRay Cancel", (Field("Cycle ID", 8, 1, "dec"), Field("Slot ID", 9, 2, "dec"),
                                  Field("Channel", 11, 1, "hex", FLEXRAY_CHANNEL))),
        0x12: ("FlexRay Confirm", (Field("Cycle ID", 8, 1, "dec"), Field("Slot ID", 9, 2, "dec"),
                                   Field("Channel", 11, 1, "hex", FLEXRAY_CHANNEL))),
        0x20: ("FlexRay Bus Error", (Field("Error Flags", 8, 1, "hex"), Field("Cycle ID", 9, 1, "dec"),
                                     Field("Segment Indicator", 10, 2, "hex", {0xFFFE: "Symbol window",
                                                                               0xFFFF: "Network idle time"}),
                                     Field("Channel", 12, 1, "hex", FLEXRAY_CHANNEL))),
        0x30: ("FlexRay Configuration", (
            Field("Parameter Type", 8, 1, "hex", {0x01: "FlexRay configuration"}),
            Field("Macrotick Duration", 9, 4, "dec"), Field("Macroticks per Cycle", 13, 2, "dec"),
            Field("Cycle Count Max", 15, 1, "dec"), Field("ActionPoint Offset", 16, 1, "dec"),
            Field("Static Slot Length", 17, 2, "dec"), Field("Number of Static Slots", 19, 2, "dec"),
            Field("Static Payload Length", 21, 1, "dec"), Field("Minislot ActionPoint Offset", 22, 1, "dec"),
            Field("Number of Minislots", 23, 2, "dec"), Field("Minislot Length", 25, 1, "dec"),
            Field("Maximum Dynamic Payload Length", 26, 1, "dec"), Field("Symbol ActionPoint Offset", 27, 1, "dec"),
            Field("Symbol Window Length", 28, 1, "dec"), Field("NIT Length", 29, 2, "dec"),
            Field("NM Vector Length", 31, 1, "dec"), Field("Dynamic Slot Idle Time", 32, 4, "dec"),
            Field("Coldstart Node", 36, 1, "hex", {0x01: "None", 0x02: "TT-D", 0x03: "TT-E", 0x04: "TT-L"}))),
        0x40: ("FlexRay Start Communication", (Field("Start Time", 8, 8, "dec"),)),
        0x50: ("FlexRay Symbol", (Field("Cycle ID", 8, 1, "dec"), Field("Channel", 9, 1, "hex", FLEXRAY_CHANNEL),
                                  Field("Type", 10, 1, "hex", {0x01: "Collision avoidance symbol",
                                                               0x02: "Media test symbol", 0x03: "Wakeup symbol"}),
                                  Field("Slot ID", 11, 2, "dec"))),
    },
}


def operation_name(operation: Operation) -> str | None:
    """Name of the operation as shown by the plugin, e.g. `CAN Confirm (0x0020)`; None if the plugin does not know
    it."""
    try:
        name = OPERATIONS[operation.bus_type][operation.opcode][0]
    except KeyError:
        return None
    return f"{name} (0x{operation.opcode:04X})"


def format_field(field: Field, data: bytes) -> str | None:
    """Value of the field as shown by the plugin, or None if the operation is too short to hold it."""
    if field.format in ("data", "string"):
        if field.offset + field.size > len(data):
            return None
        start = field.offset + field.size
        length = min(int.from_bytes(data[field.offset:start], "little"), max(len(data) - start, 0))
        value = data[start:start + length]
        if not value:
            return None
        return value.hex().upper() if field.format == "data" else value.decode("ascii", errors="replace")

    if field.offset + field.size > len(data):
        return None
    raw = data[field.offset:field.offset + field.size]
    if field.format == "ether":
        return ":".join(f"{byte:02x}" for byte in raw)
    number = int.from_bytes(raw, "little")
    if field.format == "bool":
        return "True" if number else "False"
    shown = f"0x{number:0{2 * field.size}X}" if field.format == "hex" else str(number)
    if field.values is not None:
        return f"{field.values.get(number, 'Unknown')} ({shown})"
    return shown


def decode_fields(operation: Operation) -> list[tuple[str, str]]:
    """(name, value) of the fields of the operation, as decoded by the plugin, without its header."""
    _, fields = OPERATIONS[operation.bus_type][operation.opcode]
    parameter_type = operation.data[8] if len(operation.data) > 8 else None
    decoded = []
    for field in fields:
        if field.when is not None and parameter_type not in field.when:
            continue
        value = format_field(field, operation.data)
        if value is not None:
            decoded.append((field.name, value))
    return decoded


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


class NativeEncoder:
    """Operations as native packets of Wireshark, readable without plugin.

    Each column of the datalog has its own interfaces, named after the column: one of the native link type of its bus,
    and one of link type 252 for the operations without native equivalent. Those are exported PDUs shown as text, with
    the Protocol and Info columns of the plugin (`FMI-LS-BUS`, `CAN Confirm (0x0020)`) and the decoded fields.
    Interfaces are created at their first packet.
    """

    EXP_PDU_TAG_COL_PROT_TEXT = 33
    EXP_PDU_TAG_COL_INFO_TEXT = 36

    LINKTYPE_CAN_SOCKETCAN = 227
    CAN_EFF_FLAG = 0x80000000
    CAN_RTR_FLAG = 0x40000000
    CAN_ERR_FLAG = 0x20000000
    CANFD_BRS = 0x01
    CANFD_ESI = 0x02
    CANFD_FDF = 0x04
    CANXL_SEC = 0x01
    CANXL_XLF = 0x80
    CAN_ERR_CRTL = 0x04
    CAN_ERR_PROT = 0x08
    CAN_ERR_ACK = 0x20
    CAN_ERR_BUSOFF = 0x40
    CAN_ERR_CRTL_PASSIVE = 0x10 | 0x20          # RX and TX passive
    CAN_ERR_PROT_TX = 0x80
    CAN_ERR_PROT_LOC_CRC_SEQ = 0x08
    #: Type of protocol error (data[2]) of each LS-BUS error code of CAN, or location (data[3]) for the CRC error.
    CAN_PROT_ERRORS = {0x01: (0x01, 0), 0x02: (0x04, 0), 0x03: (0x02, 0), 0x04: (0, CAN_ERR_PROT_LOC_CRC_SEQ)}

    LINKTYPE_LIN = 212
    LIN_FORMAT_REVISION = 1
    LIN_FRAME = 0
    LIN_EVENT = 3
    LIN_EVENT_WAKEUP = 0xB0B00004               # wake-up event by wake-up signal
    #: Error flag of the LIN link type for each LS-BUS error code of LIN.
    LIN_ERRORS = {0x02: 0x08, 0x03: 0x04, 0x04: 0x01, 0x08: 0x02}

    LINKTYPE_FLEXRAY = 210
    FLEXRAY_FRAME = 0x01
    FLEXRAY_SYMBOL = 0x02
    FLEXRAY_CHANNEL_B = 0x80
    #: Measurement header of each LS-BUS channel: channels A and B give a packet each.
    FLEXRAY_CHANNELS = {0x01: (0,), 0x02: (FLEXRAY_CHANNEL_B,), 0x03: (0, FLEXRAY_CHANNEL_B)}

    LINKTYPE_ETHERNET = 1
    ETHERNET_SFD = 0xD5

    def __init__(self, writer: PcapngWriter):
        self.writer = writer
        self.interfaces: dict[tuple[str, int], int] = {}
        #: Fragments of the Ethernet frame being received, by column.
        self.fragments: dict[str, list[Operation]] = {}

    def interface(self, column: str, link_type: int) -> int:
        try:
            return self.interfaces[(column, link_type)]
        except KeyError:
            interface = self.writer.add_interface(link_type, column)
            self.interfaces[(column, link_type)] = interface
            return interface

    def write(self, operation: Operation, link_type: int, packet: bytes, comment: str | None = None,
              timestamp: int | None = None):
        self.writer.write_packet(self.interface(operation.column, link_type),
                                 operation.timestamp if timestamp is None else timestamp, packet, comment)

    @classmethod
    def exported_pdu(cls, tags: list[tuple[int, str]], payload: bytes) -> bytes:
        """The length of each tag includes its padding, as Wireshark reads them."""
        header = b""
        for tag, text in tags:
            value = text.encode("utf-8")
            value += bytes(-len(value) % 4)
            header += struct.pack(">HH", tag, len(value)) + value
        return header + struct.pack(">HH", LsBusEncoder.EXP_PDU_TAG_END_OF_OPT, 0) + payload

    def write_text(self, operation: Operation, comment: str | None = None):
        """Operation without native equivalent: its fields as lines of text, then its raw bytes."""
        lines = [f"OP Code: 0x{operation.opcode:08X}", f"Length: {len(operation.data)}"]
        lines += [f"{name}: {value}" for name, value in decode_fields(operation)]
        lines.append(f"Raw: {operation.data.hex().upper()}")
        packet = self.exported_pdu([(LsBusEncoder.EXP_PDU_TAG_PROTO_NAME, "data-text-lines"),
                                    (self.EXP_PDU_TAG_COL_PROT_TEXT, "FMI-LS-BUS"),
                                    (self.EXP_PDU_TAG_COL_INFO_TEXT, operation_name(operation))],
                                   "".join(f"{line}\n" for line in lines).encode("utf-8"))
        self.write(operation, LsBusEncoder.LINKTYPE_WIRESHARK_UPPER_PDU, packet, comment)

    def write_unknown(self, operation: Operation):
        """Operation code unknown to the plugin: raw bytes, as the plugin does not dissect it."""
        logger.warning(f"Column '{operation.column}': unknown {operation.bus_type} operation 0x{operation.opcode:04X}.")
        self.write(operation, LsBusEncoder.LINKTYPE_WIRESHARK_UPPER_PDU,
                   self.exported_pdu([(LsBusEncoder.EXP_PDU_TAG_PROTO_NAME, "data")], operation.data))

    @staticmethod
    def payload(operation: Operation, length_offset: int, length_size: int) -> bytes | None:
        """Payload of the operation, after its length; None if the operation does not hold it entirely."""
        start = length_offset + length_size
        if start > len(operation.data):
            return None
        length = int.from_bytes(operation.data[length_offset:start], "little")
        if start + length > len(operation.data):
            return None
        return operation.data[start:start + length]

    @staticmethod
    def lost_fields(operation: Operation, names: tuple[str, ...]) -> str | None:
        """Comment with the fields that the native packet cannot carry."""
        fields = [f"{name}: {value}" for name, value in decode_fields(operation) if name in names]
        return f"{operation_name(operation)}: {', '.join(fields)}" if fields else None

    def write_can(self, operation: Operation, can_id: int, payload: bytes, flags: int = 0,
                  comment: str | None = None):
        """SocketCAN frame: CAN ID (big-endian), payload length, flags of CAN FD, reserved, payload."""
        self.write(operation, self.LINKTYPE_CAN_SOCKETCAN,
                   struct.pack(">IBBH", can_id, len(payload), flags, 0) + payload, comment)

    def write_can_error(self, operation: Operation, error_class: int, data: bytes, comment: str | None = None):
        """SocketCAN error frame: the class is in the CAN ID, the details in the 8 bytes of payload."""
        self.write_can(operation, self.CAN_ERR_FLAG | error_class, data.ljust(8, b"\0"), comment=comment)

    def encode_can(self, operation: Operation) -> bool:
        data = operation.data
        if operation.opcode in (0x10, 0x11) and len(data) >= 16:
            can_id, ide = struct.unpack_from("<IB", data, 8)
            can_id &= 0x1FFFFFFF if ide else 0x7FF
            can_id |= self.CAN_EFF_FLAG if ide else 0
            if operation.opcode == 0x10:
                payload = self.payload(operation, 14, 2)
                if payload is None:
                    return False
                rtr = data[13]
                self.write_can(operation, can_id | (self.CAN_RTR_FLAG if rtr else 0), payload)
            else:
                payload = self.payload(operation, 15, 2)
                if payload is None:
                    return False
                brs, esi = data[13], data[14]
                self.write_can(operation, can_id, payload,
                               self.CANFD_FDF | (self.CANFD_BRS if brs else 0) | (self.CANFD_ESI if esi else 0))
            return True

        if operation.opcode == 0x12 and len(data) >= 22:
            # CAN XL: priority (11 bits) and VCID in a big-endian word, flags, SDT, length and AF in little-endian
            can_id, ide, sec, sdt, vcid, af = struct.unpack_from("<IBBBBI", data, 8)
            payload = self.payload(operation, 20, 2)
            if payload is None:
                return False
            lost = (("ID",) if can_id > 0x7FF else ()) + (("Ide",) if ide else ())
            self.write(operation, self.LINKTYPE_CAN_SOCKETCAN,
                       struct.pack(">I", (vcid << 16) | (can_id & 0x7FF)) +
                       struct.pack("<BBHI", self.CANXL_XLF | (self.CANXL_SEC if sec else 0), sdt, len(payload), af) +
                       payload, self.lost_fields(operation, lost))
            return True

        if operation.opcode == 0x31 and len(data) >= 15:
            error_code, is_sender = data[12], data[14]
            if error_code in self.CAN_PROT_ERRORS:
                error_type, location = self.CAN_PROT_ERRORS[error_code]
                error_type |= self.CAN_ERR_PROT_TX if is_sender else 0
                self.write_can_error(operation, self.CAN_ERR_PROT, bytes([0, 0, error_type, location]),
                                     self.lost_fields(operation, ("ID", "Error Flag")))
                return True
            if error_code == 0x05:
                self.write_can_error(operation, self.CAN_ERR_ACK, b"",
                                     self.lost_fields(operation, ("ID", "Error Flag", "Is Sender")))
                return True
            return False

        if operation.opcode == 0x41 and len(data) >= 9:
            if data[8] == 0x02:
                self.write_can_error(operation, self.CAN_ERR_CRTL, bytes([0, self.CAN_ERR_CRTL_PASSIVE]))
                return True
            if data[8] == 0x03:
                self.write_can_error(operation, self.CAN_ERR_BUSOFF, b"")
                return True
        return False

    def write_lin(self, operation: Operation, message_type: int, checksum_type: int = 0, frame_id: int = 0,
                  errors: int = 0, payload: bytes = b""):
        """LIN frame or event: format revision, reserved, payload length / message type / checksum type, protected ID
        (without parity), checksum (0: not carried by LS-BUS), errors, payload."""
        self.write(operation, self.LINKTYPE_LIN,
                   struct.pack("<B3xBBBB", self.LIN_FORMAT_REVISION,
                               (len(payload) << 4) | (message_type << 2) | checksum_type, frame_id & 0x3F, 0, errors) +
                   payload)

    def encode_lin(self, operation: Operation) -> bool:
        data = operation.data
        if operation.opcode == 0x10 and len(data) >= 12 and data[8] == 0x02:        # response; the header is text
            payload = self.payload(operation, 11, 1)
            if payload is None or len(payload) > 8:
                return False
            checksum_type = data[10] if data[10] in (0x01, 0x02) else 0
            self.write_lin(operation, self.LIN_FRAME, checksum_type, data[9], payload=payload)
            return True

        if operation.opcode == 0x30 and len(data) >= 10 and data[9] in self.LIN_ERRORS:
            self.write_lin(operation, self.LIN_FRAME, frame_id=data[8], errors=self.LIN_ERRORS[data[9]])
            return True

        if operation.opcode in (0x41, 0x50):
            self.write_lin(operation, self.LIN_EVENT, payload=struct.pack(">I", self.LIN_EVENT_WAKEUP))
            return True
        return False

    def encode_flexray(self, operation: Operation) -> bool:
        data = operation.data
        if operation.opcode == 0x10 and len(data) >= 17:
            cycle_id, slot_id, channel, startup, sync, null, preamble = struct.unpack_from("<BHBBBBB", data, 8)
            payload = self.payload(operation, 16, 1)
            if payload is None or channel not in self.FLEXRAY_CHANNELS:
                return False
            payload += bytes(len(payload) % 2)          # the length of the payload is a number of 2-byte words
            # Indicators, frame ID, payload length, header CRC (0: not carried by LS-BUS), cycle count. The null frame
            # indicator of FlexRay is 0 for a null frame.
            header = struct.pack(">HBBB", ((0x40 if preamble else 0) | (0 if null else 0x20) | (0x10 if sync else 0) |
                                           (0x08 if startup else 0)) << 8 | (slot_id & 0x7FF),
                                 (len(payload) // 2) << 1, 0, cycle_id & 0x3F)
            for measurement in self.FLEXRAY_CHANNELS[channel]:
                self.write(operation, self.LINKTYPE_FLEXRAY,
                           bytes([measurement | self.FLEXRAY_FRAME, 0]) + header + payload)
            return True

        if operation.opcode == 0x50 and len(data) >= 13 and data[9] in self.FLEXRAY_CHANNELS:
            comment = self.lost_fields(operation, ("Cycle ID", "Type", "Slot ID"))
            for measurement in self.FLEXRAY_CHANNELS[data[9]]:
                # Measurement header and symbol length (unknown)
                self.write(operation, self.LINKTYPE_FLEXRAY, bytes([measurement | self.FLEXRAY_SYMBOL, 0]), comment)
            return True
        return False

    def encode_ethernet(self, operation: Operation) -> bool:
        """Fragments are reassembled, per column, until the one with `Last Fragment`: the frame has its timestamp.
        Neither the start delimiter nor the fragment counter are checked."""
        if operation.opcode != 0x10 or len(operation.data) < 29 or self.payload(operation, 25, 4) is None:
            return False
        fragments = self.fragments.setdefault(operation.column, [])
        fragments.append(operation)
        if not operation.data[10]:          # not the last fragment
            return True
        del self.fragments[operation.column]

        first = fragments[0].data
        frame = first[11:23] + struct.pack(">H", struct.unpack_from("<H", first, 23)[0])
        frame += b"".join(self.payload(fragment, 25, 4) for fragment in fragments)
        lost = [f"Start Delimiter: 0x{first[8]:02X}"] if first[8] != self.ETHERNET_SFD else []
        if len(fragments) > 1:
            lost.append(f"Fragments: {len(fragments)}")
        self.write(operation, self.LINKTYPE_ETHERNET, frame,
                   f"{operation_name(operation)}: {', '.join(lost)}" if lost else None)
        return True

    def encode(self, operation: Operation):
        if operation_name(operation) is None:
            self.write_unknown(operation)
            return
        native = getattr(self, f"encode_{operation.bus_type}", None)
        if native is None or not native(operation):
            self.write_text(operation)

    def finish(self):
        """The fragments of an incomplete Ethernet frame are written as text."""
        for column, fragments in self.fragments.items():
            logger.warning(f"Column '{column}': Ethernet frame incomplete at the end of the datalog, "
                           f"{len(fragments)} fragment(s) without the last one.")
            for fragment in fragments:
                self.write_text(fragment)
        self.fragments.clear()


class DatalogConverter:
    """Convert the LS-BUS operations of a container datalog to a PCAPNG file."""

    def __init__(self, csv_filename: Path | str, fmu_filename: Path | str, pcap_filename: Path | str | None = None,
                 lsbus: bool = False):
        """With `lsbus`, the operations are written for the Wireshark plugin of FMI-LS-BUS, else as native packets."""
        self.csv_filename = Path(csv_filename)
        self.fmu_filename = Path(fmu_filename)
        self.pcap_filename = Path(pcap_filename) if pcap_filename else self.csv_filename.with_suffix(".pcapng")
        self.lsbus = lsbus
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
                encoder = (LsBusEncoder if self.lsbus else NativeEncoder)(PcapngWriter(file))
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

    parser.add_argument("-lsbus", action="store_true", dest="lsbus",
                        help="Write the operations for the Wireshark plugin of FMI-LS-BUS (exported PDUs), instead of "
                             "native packets.")

    parser.add_argument("-debug", action="store_true", dest="debug",
                        help="Add lot of useful log during the process.")

    config = parser.parse_args(sys.argv[1:])

    if config.debug:
        logger.setLevel(logging.DEBUG)

    try:
        DatalogConverter(config.csv_filename, config.fmu_filename, config.pcap_filename,
                         config.lsbus).convert()
    except DatalogError as error:
        logger.critical(f"{error}")
        close_logger(logger)
        sys.exit(error.exit_code)

    close_logger(logger)


if __name__ == "__main__":
    datalog2pcap()
