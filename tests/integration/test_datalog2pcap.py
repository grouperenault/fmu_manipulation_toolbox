"""`datalog2pcap`: the operations of the four types of bus, one packet each, as native packets of Wireshark or, with
`-lsbus`, for the Wireshark plugin of FMI-LS-BUS.

The container gives the type of bus of the columns of the CSV. Reading the captures back here checks their structure;
the dissection by the plugin itself is checked when Wireshark is installed.
"""
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import NamedTuple

import pytest

from fmu_manipulation_toolbox.assembly import Assembly
from fmu_manipulation_toolbox.cli.datalog2pcap import DatalogConverter, DatalogError, datalog2pcap
from fmu_manipulation_toolbox.cli.utils import ExitCode

pytestmark = [
    pytest.mark.integration,
    pytest.mark.lsbus,
    pytest.mark.fmi3,
    pytest.mark.needs_container,
    pytest.mark.area("ls-bus"),
]

CAN_MIME = "fmi-ls-bus.can;"
#: Two operations of each type of bus in a single binary: their opcodes and lengths are what matters here.
OPERATION_1 = struct.pack("<II", 0x10, 12) + b"\x01\x02\x03\x04"
OPERATION_2 = struct.pack("<II", 0x20, 9) + b"\x05"
PLUGIN = Path(__file__).parent.parent / "data" / "ls-bus-spec" / "fmi_ls_bus.lua"
TSHARK = shutil.which("tshark") or (
    "/Applications/Wireshark.app/Contents/MacOS/tshark"
    if Path("/Applications/Wireshark.app/Contents/MacOS/tshark").exists() else None)


def _set_bus(filename: str, bus: str):
    source = Path(filename)
    patched = source.with_suffix(".tmp")
    with zipfile.ZipFile(source) as zip_in, zipfile.ZipFile(patched, "w", zipfile.ZIP_DEFLATED) as zip_out:
        for item in zip_in.infolist():
            data = zip_in.read(item.filename)
            if item.filename == "modelDescription.xml":
                data = data.decode().replace(CAN_MIME, f"fmi-ls-bus.{bus};").encode()
            zip_out.writestr(item, data)
    patched.replace(source)


def _build_container(bus="can") -> str:
    for filename in ("node1.fmu", "node2.fmu"):
        _set_bus(filename, bus)
    Assembly("nodes-only.json").make_fmu(fmi_version=3, datalog=True)
    return "nodes-only.fmu"


def _write_csv(data: bytes, clock="1") -> str:
    Path("datalog.csv").write_text("time,node1.CanChannel.Tx_Data,node1.CanChannel.Tx_Clock\n"
                                   f"1.5,{data.hex().upper()},{clock}\n"
                                   f"2.25,{OPERATION_1.hex().upper()},0\n")
    return "datalog.csv"


def _read_packets(filename) -> list[tuple[int, str, bytes]]:
    """(microseconds, PROTO_NAME, operation) of each Enhanced Packet Block."""
    data = Path(filename).read_bytes()
    packets = []
    offset = 0
    link_type = None
    while offset < len(data):
        block_type, length = struct.unpack_from("<II", data, offset)
        assert length % 4 == 0
        assert struct.unpack_from("<I", data, offset + length - 4)[0] == length
        if block_type == 0x0A0D0D0A:
            assert struct.unpack_from("<I", data, offset + 8)[0] == 0x1A2B3C4D
        elif block_type == 1:
            link_type = struct.unpack_from("<H", data, offset + 8)[0]
        elif block_type == 6:
            high, low, captured, original = struct.unpack_from("<IIII", data, offset + 12)
            assert captured == original
            packet = data[offset + 28:offset + 28 + captured]
            tag, tag_length = struct.unpack_from(">HH", packet, 0)
            assert tag == 12
            name = packet[4:4 + tag_length].rstrip(b"\0").decode()
            assert struct.unpack_from(">HH", packet, 4 + tag_length) == (0, 0)
            packets.append(((high << 32) | low, name, packet[8 + tag_length:]))
        else:
            pytest.fail(f"unexpected block {block_type:#x}")
        offset += length
    assert link_type == 252
    return packets


class Capture(NamedTuple):
    interfaces: list[tuple[int, str]]                       # (link type, name)
    packets: list[tuple[int, int, bytes, str | None]]       # (interface, microseconds, data, comment)


def _options(data: bytes) -> dict[int, bytes]:
    options = {}
    offset = 0
    while offset + 4 <= len(data):
        code, length = struct.unpack_from("<HH", data, offset)
        if code == 0:
            break
        options[code] = data[offset + 4:offset + 4 + length]
        offset += 4 + length + (-length % 4)
    return options


def _read_capture(filename) -> Capture:
    """Interfaces and packets of any capture written by `datalog2pcap`."""
    data = Path(filename).read_bytes()
    capture = Capture([], [])
    offset = 0
    while offset < len(data):
        block_type, length = struct.unpack_from("<II", data, offset)
        assert length % 4 == 0
        assert struct.unpack_from("<I", data, offset + length - 4)[0] == length
        body = data[offset + 8:offset + length - 4]
        if block_type == 0x0A0D0D0A:
            assert struct.unpack_from("<I", body)[0] == 0x1A2B3C4D
        elif block_type == 1:
            link_type = struct.unpack_from("<H", body)[0]
            capture.interfaces.append((link_type, _options(body[8:]).get(2, b"").decode()))
        elif block_type == 6:
            interface, high, low, captured, original = struct.unpack_from("<IIIII", body)
            assert captured == original
            assert interface < len(capture.interfaces)
            packet = body[20:20 + captured]
            comment = _options(body[20 + captured + (-captured % 4):]).get(1)
            capture.packets.append((interface, (high << 32) | low, packet, comment.decode() if comment else None))
        else:
            pytest.fail(f"unexpected block {block_type:#x}")
        offset += length
    return capture


def _exported_pdu(packet: bytes) -> tuple[dict[int, str], bytes]:
    """Tags (text) and payload of an exported PDU."""
    tags = {}
    offset = 0
    while True:
        tag, length = struct.unpack_from(">HH", packet, offset)
        offset += 4
        if tag == 0:
            return tags, packet[offset:]
        tags[tag] = packet[offset:offset + length].rstrip(b"\0").decode()
        offset += length


@pytest.mark.parametrize("bus, protocol", [("can", "fmi_ls_bus_can"), ("lin", "fmi_ls_bus_lin"),
                                           ("flexray", "fmi_ls_bus_flexray"), ("ethernet", "fmi_ls_bus_eth")])
def test_operations_of_each_bus(area_dir, bus, protocol):
    fmu = _build_container(bus)
    sys.argv = ["datalog2pcap", _write_csv(OPERATION_1 + OPERATION_2), "-fmu", fmu, "-lsbus"]
    datalog2pcap()
    # Two operations of the first row, nothing for the second one: its clock is not active.
    assert _read_packets("datalog.pcapng") == [(1500000, protocol, OPERATION_1), (1500000, protocol, OPERATION_2)]


def test_truncated_operation_is_reported(area_dir, caplog):
    fmu = _build_container()
    DatalogConverter(_write_csv(OPERATION_1 + struct.pack("<II", 0x20, 99)), fmu, lsbus=True).convert()
    assert _read_packets("datalog.pcapng") == [(1500000, "fmi_ls_bus_can", OPERATION_1)]
    assert "invalid length 99" in caplog.text


def test_csv_without_ls_bus_column_is_refused(area_dir):
    fmu = _build_container()
    Path("other.csv").write_text("time,x\n0,1\n")
    with pytest.raises(DatalogError, match="No column"):
        DatalogConverter("other.csv", fmu).convert()


def test_missing_container_is_refused(area_dir):
    with pytest.raises(DatalogError, match="Cannot read the container") as error:
        DatalogConverter(_write_csv(OPERATION_1), "missing.fmu").convert()
    assert error.value.exit_code == ExitCode.INPUT_UNREADABLE


def _exit_code(*args) -> int:
    sys.argv = ["datalog2pcap", *args]
    with pytest.raises(SystemExit) as error:
        datalog2pcap()
    return error.value.code


def test_exit_code_of_a_missing_datalog(area_dir):
    assert _exit_code("missing.csv", "-fmu", _build_container()) == ExitCode.INPUT_UNREADABLE


def test_exit_code_of_a_missing_container(area_dir):
    assert _exit_code(_write_csv(OPERATION_1), "-fmu", "missing.fmu") == ExitCode.INPUT_UNREADABLE


def test_exit_code_of_an_invalid_container(area_dir):
    Path("invalid.fmu").write_text("not a zip file")
    assert _exit_code(_write_csv(OPERATION_1), "-fmu", "invalid.fmu") == ExitCode.INVALID_INPUT


def test_exit_code_of_a_datalog_without_ls_bus_column(area_dir):
    fmu = _build_container()
    Path("other.csv").write_text("time,x\n0,1\n")
    assert _exit_code("other.csv", "-fmu", fmu) == ExitCode.INVALID_INPUT
    assert not Path("other.pcapng").exists()


def test_exit_code_of_a_datalog_without_time_column(area_dir):
    fmu = _build_container()
    Path("datalog.csv").write_text(f"node1.CanChannel.Tx_Data\n{OPERATION_1.hex()}\n")
    assert _exit_code("datalog.csv", "-fmu", fmu) == ExitCode.INVALID_INPUT


@pytest.mark.parametrize("row, column", [(f"3.5,{OPERATION_1.hex()}ZZ,1", "node1.CanChannel.Tx_Data"),
                                         (f"three,{OPERATION_1.hex()},1", "time")])
def test_invalid_cell_is_refused_without_partial_capture(area_dir, caplog, row, column):
    fmu = _build_container()
    csv = Path(_write_csv(OPERATION_1))
    csv.write_text(csv.read_text() + row + "\n")
    assert _exit_code(str(csv), "-fmu", fmu) == ExitCode.INVALID_INPUT
    assert f"line 4, column '{column}'" in caplog.text
    assert not Path("datalog.pcapng").exists()


def test_exit_code_of_an_unwritable_capture(area_dir):
    fmu = _build_container()
    assert _exit_code(_write_csv(OPERATION_1), "-fmu", fmu, "-output", "missing/out.pcapng") == ExitCode.OUTPUT_ERROR


def test_output_option(area_dir):
    fmu = _build_container()
    sys.argv = ["datalog2pcap", _write_csv(OPERATION_1), "-fmu", fmu, "-output", "capture.pcapng", "-lsbus"]
    datalog2pcap()
    assert _read_packets("capture.pcapng") == [(1500000, "fmi_ls_bus_can", OPERATION_1)]
    assert not Path("datalog.pcapng").exists()


@pytest.mark.parametrize("bus, name", [("can", "CAN Confirm"), ("lin", "LIN Confirm"),
                                       ("flexray", "FlexRay Bus Error"), ("ethernet", "Ethernet Confirm")])
def test_native_text_packet_of_each_bus(area_dir, bus, name):
    fmu = _build_container(bus)
    confirm = struct.pack("<IIB", 0x20, 9, 0x05)
    sys.argv = ["datalog2pcap", _write_csv(confirm), "-fmu", fmu]
    datalog2pcap()
    capture = _read_capture("datalog.pcapng")
    assert capture.interfaces == [(252, "node1.CanChannel.Tx_Data")]
    assert len(capture.packets) == 1
    interface, timestamp, packet, comment = capture.packets[0]
    assert (interface, timestamp, comment) == (0, 1500000, None)
    tags, payload = _exported_pdu(packet)
    assert tags == {12: "data-text-lines", 33: "FMI-LS-BUS", 36: f"{name} (0x0020)"}
    lines = payload.decode().splitlines()
    assert lines[:2] == ["OP Code: 0x00000020", "Length: 9"]
    assert lines[-1] == f"Raw: {confirm.hex().upper()}"


def test_native_text_packet_decodes_the_fields_of_the_plugin(area_dir):
    fmu = _build_container()
    status = struct.pack("<IIB", 0x41, 9, 0x01)
    configuration = struct.pack("<IIBI", 0x40, 13, 0x02, 2000000)
    DatalogConverter(_write_csv(status + configuration), fmu).convert()
    texts = [_exported_pdu(packet)[1].decode().splitlines()[2:-1]
             for _, _, packet, _ in _read_capture("datalog.pcapng").packets]
    assert texts == [["Status: Error active (0x01)"],
                     ["Parameter Type: CAN FD baud rate (0x02)", "Baud Rate: 2000000"]]


def test_native_unknown_operation_is_raw(area_dir, caplog):
    fmu = _build_container()
    unknown = struct.pack("<II", 0x99, 8)
    DatalogConverter(_write_csv(unknown), fmu).convert()
    [(_, _, packet, _)] = _read_capture("datalog.pcapng").packets
    assert _exported_pdu(packet) == ({12: "data"}, unknown)
    assert "unknown can operation 0x0099" in caplog.text


def test_native_interfaces_are_named_after_the_columns(area_dir):
    fmu = _build_container()
    confirm = struct.pack("<II", 0x42, 8)
    Path("datalog.csv").write_text("time,node1.CanChannel.Tx_Data,node2.CanChannel.Tx_Data\n"
                                   f"1,{confirm.hex()},{confirm.hex()}\n"
                                   f"2,{confirm.hex()},\n")
    DatalogConverter("datalog.csv", fmu).convert()
    capture = _read_capture("datalog.pcapng")
    assert capture.interfaces == [(252, "node1.CanChannel.Tx_Data"), (252, "node2.CanChannel.Tx_Data")]
    assert [(interface, timestamp) for interface, timestamp, _, _ in capture.packets] == [(0, 1000000), (1, 1000000),
                                                                                      (0, 2000000)]


def _native(bus: str, operations: bytes) -> Capture:
    """Native capture of operations of the column `node1.CanChannel.Tx_Data`, at 1.5 s."""
    fmu = _build_container(bus)
    DatalogConverter(_write_csv(operations), fmu).convert()
    return _read_capture("datalog.pcapng")


def _native_packets(capture: Capture) -> list[tuple[int, bytes, str | None]]:
    """(link type, data, comment) of each packet."""
    return [(capture.interfaces[interface][0], packet, comment) for interface, _, packet, comment in capture.packets]


def _info(packet: bytes) -> str:
    return _exported_pdu(packet)[0][36]


def _can_transmit(can_id, ide, rtr, data) -> bytes:
    return struct.pack("<IIIBBH", 0x10, 16 + len(data), can_id, ide, rtr, len(data)) + data


def test_native_can_frames(area_dir):
    capture = _native("can", _can_transmit(0x123, 0, 0, b"\x01\x02") + _can_transmit(0x1ABCDEF, 1, 0, b"\x09") +
                      _can_transmit(0x7FF, 0, 1, b"") +
                      struct.pack("<IIIBBBH", 0x11, 17 + 12, 0x456, 0, 1, 1, 12) + bytes(range(12)) +
                      struct.pack("<IIIBBBBIH", 0x12, 22 + 3, 0x0AB, 0, 1, 0x07, 0x05, 0xCAFEBABE, 3) + b"xyz")
    assert capture.interfaces == [(227, "node1.CanChannel.Tx_Data")]
    assert _native_packets(capture) == [
        (227, struct.pack(">IBBH", 0x123, 2, 0, 0) + b"\x01\x02", None),
        (227, struct.pack(">IBBH", 0x81ABCDEF, 1, 0, 0) + b"\x09", None),
        (227, struct.pack(">IBBH", 0x400007FF, 0, 0, 0), None),
        (227, struct.pack(">IBBH", 0x456, 12, 0x07, 0) + bytes(range(12)), None),
        (227, struct.pack(">I", 0x000500AB) + struct.pack("<BBHI", 0x81, 0x07, 3, 0xCAFEBABE) + b"xyz", None)]


def test_native_can_xl_lost_fields(area_dir):
    capture = _native("can", struct.pack("<IIIBBBBIH", 0x12, 22, 0x1234, 1, 0, 0, 0, 0, 0))
    [(_, _, comment)] = _native_packets(capture)
    assert comment == "CAN XL Transmit (0x0012): ID: 0x00001234, Ide: True"


def test_native_can_errors(area_dir):
    def bus_error(code, flag, is_sender):
        return struct.pack("<IIIBBB", 0x31, 15, 0x123, code, flag, is_sender)

    capture = _native("can", bus_error(0x01, 0x01, 1) + bus_error(0x04, 0x02, 0) + bus_error(0x05, 0x01, 1) +
                      bus_error(0x06, 0x01, 0) + struct.pack("<IIB", 0x41, 9, 0x02) +
                      struct.pack("<IIB", 0x41, 9, 0x03) + struct.pack("<IIB", 0x41, 9, 0x01))
    assert capture.interfaces == [(227, "node1.CanChannel.Tx_Data"), (252, "node1.CanChannel.Tx_Data")]
    packets = _native_packets(capture)
    assert packets[:3] == [
        (227, struct.pack(">IBBH", 0x20000008, 8, 0, 0) + bytes([0, 0, 0x81, 0, 0, 0, 0, 0]),
         "CAN Bus Error (0x0031): ID: 0x00000123, Error Flag: Primary error flag (0x01)"),
        (227, struct.pack(">IBBH", 0x20000008, 8, 0, 0) + bytes([0, 0, 0, 0x08, 0, 0, 0, 0]),
         "CAN Bus Error (0x0031): ID: 0x00000123, Error Flag: Secondary error flag (0x02)"),
        (227, struct.pack(">IBBH", 0x20000020, 8, 0, 0) + bytes(8),
         "CAN Bus Error (0x0031): ID: 0x00000123, Error Flag: Primary error flag (0x01), Is Sender: True")]
    assert packets[3][0] == 252 and _info(packets[3][1]) == "CAN Bus Error (0x0031)"     # broken error frame
    assert packets[4:6] == [(227, struct.pack(">IBBH", 0x20000004, 8, 0, 0) + bytes([0, 0x30, 0, 0, 0, 0, 0, 0]), None),
                            (227, struct.pack(">IBBH", 0x20000040, 8, 0, 0) + bytes(8), None)]
    assert packets[6][0] == 252 and _info(packets[6][1]) == "CAN Status (0x0041)"         # error active


def test_native_can_inconsistent_length_is_text(area_dir):
    transmit = struct.pack("<IIIBBH", 0x10, 17, 0x123, 0, 0, 4) + b"\x01"      # 4 bytes declared, 1 present
    [(link_type, packet, _)] = _native_packets(_native("can", transmit))
    assert link_type == 252 and _info(packet) == "CAN Transmit (0x0010)"


def _lin(payload_type_checksum: int, frame_id: int, errors: int, payload: bytes = b"") -> bytes:
    return bytes([1, 0, 0, 0, payload_type_checksum, frame_id, 0, errors]) + payload


def test_native_lin(area_dir):
    def transmit(part, frame_id, checksum, data):
        return struct.pack("<IIBBBB", 0x10, 12 + len(data), part, frame_id, checksum, len(data)) + data

    def bus_error(frame_id, code):
        return struct.pack("<IIBB", 0x30, 10, frame_id, code)

    capture = _native("lin", transmit(0x01, 0x10, 0x02, b"") + transmit(0x02, 0x10, 0x02, b"\xAA\xBB") +
                      transmit(0x02, 0x20, 0x01, b"\x01") + bus_error(0x10, 0x02) + bus_error(0x11, 0x03) +
                      bus_error(0x12, 0x04) + bus_error(0x13, 0x08) + bus_error(0x14, 0x01) +
                      struct.pack("<II", 0x41, 8) + struct.pack("<II", 0x50, 8))
    packets = _native_packets(capture)
    assert packets[0][0] == 252 and _info(packets[0][1]) == "LIN Transmit (0x0010)"       # header
    assert packets[1:7] == [(212, _lin(0x22, 0x10, 0, b"\xAA\xBB"), None), (212, _lin(0x11, 0x20, 0, b"\x01"), None),
                            (212, _lin(0, 0x10, 0x08), None), (212, _lin(0, 0x11, 0x04), None),
                            (212, _lin(0, 0x12, 0x01), None), (212, _lin(0, 0x13, 0x02), None)]
    assert packets[7][0] == 252 and _info(packets[7][1]) == "LIN Bus Error (0x0030)"      # bit error
    assert packets[8:] == [(212, _lin(0x4C, 0, 0, b"\xB0\xB0\x00\x04"), None)] * 2


def test_native_flexray(area_dir):
    def transmit(cycle_id, slot_id, channel, startup, sync, null, preamble, data):
        return struct.pack("<IIBHBBBBBB", 0x10, 17 + len(data), cycle_id, slot_id, channel, startup, sync, null,
                           preamble, len(data)) + data

    capture = _native("flexray", transmit(63, 0x7FF, 0x02, 1, 1, 0, 1, b"\x01\x02\x03\x04") +
                      transmit(3, 5, 0x03, 0, 0, 1, 0, b"\x01") + transmit(3, 5, 0x00, 0, 0, 0, 0, b"") +
                      struct.pack("<IIBBBH", 0x50, 13, 7, 0x01, 0x03, 12))
    packets = _native_packets(capture)
    assert packets[:3] == [
        (210, bytes([0x81, 0, 0x7F, 0xFF, 0x04, 0, 63, 1, 2, 3, 4]), None),
        (210, bytes([0x01, 0, 0x00, 0x05, 0x02, 0, 3, 1, 0]), None),         # null frame, payload padded
        (210, bytes([0x81, 0, 0x00, 0x05, 0x02, 0, 3, 1, 0]), None)]
    assert packets[3][0] == 252 and _info(packets[3][1]) == "FlexRay Transmit (0x0010)"   # no channel
    assert packets[4:] == [(210, bytes([0x02, 0]), "FlexRay Symbol (0x0050): Cycle ID: 7, "
                                                   "Type: Wakeup symbol (0x03), Slot ID: 12")]


DESTINATION = bytes.fromhex("FFFFFFFFFFFF")
SOURCE = bytes.fromhex("020000000001")


def _ethernet(data: bytes, last=1, delimiter=0xD5, counter=0, type_or_length=0x0800) -> bytes:
    return struct.pack("<IIBBB6s6sHI", 0x10, 29 + len(data), delimiter, counter, last, DESTINATION, SOURCE,
                       type_or_length, len(data)) + data


def test_native_ethernet(area_dir):
    capture = _native("ethernet", _ethernet(b"\x45" + bytes(45)) + _ethernet(b"abc", delimiter=0x07))
    assert capture.interfaces == [(1, "node1.CanChannel.Tx_Data")]
    assert _native_packets(capture) == [
        (1, DESTINATION + SOURCE + b"\x08\x00\x45" + bytes(45), None),
        (1, DESTINATION + SOURCE + b"\x08\x00abc", "Ethernet Transmit (0x0010): Start Delimiter: 0x07")]


def test_native_ethernet_fragments_are_reassembled(area_dir):
    fmu = _build_container("ethernet")
    rows = [_ethernet(b"abc", last=0, delimiter=0xE6), _ethernet(b"def", last=0, delimiter=0x61, counter=1),
            _ethernet(b"ghi", last=1, delimiter=0x52, counter=2)]
    Path("datalog.csv").write_text("time,node1.CanChannel.Tx_Data\n" +
                                   "".join(f"{index},{row.hex()}\n" for index, row in enumerate(rows)))
    DatalogConverter("datalog.csv", fmu).convert()
    capture = _read_capture("datalog.pcapng")
    assert capture.packets == [(0, 2000000, DESTINATION + SOURCE + b"\x08\x00abcdefghi",
                                "Ethernet Transmit (0x0010): Start Delimiter: 0xE6, Fragments: 3")]


def test_native_ethernet_fragments_per_column(area_dir):
    fmu = _build_container("ethernet")
    first, last = _ethernet(b"abc", last=0).hex(), _ethernet(b"def").hex()
    Path("datalog.csv").write_text("time,node1.CanChannel.Tx_Data,node2.CanChannel.Tx_Data\n"
                                   f"1,{first},{first}\n2,{last},\n3,,{last}\n")
    DatalogConverter("datalog.csv", fmu).convert()
    capture = _read_capture("datalog.pcapng")
    assert capture.interfaces == [(1, "node1.CanChannel.Tx_Data"), (1, "node2.CanChannel.Tx_Data")]
    assert [(interface, timestamp, packet[14:]) for interface, timestamp, packet, _ in capture.packets] == [
        (0, 2000000, b"abcdef"), (1, 3000000, b"abcdef")]


def test_native_ethernet_incomplete_frame_is_text(area_dir, caplog):
    capture = _native("ethernet", _ethernet(b"abc", last=0) + _ethernet(b"def", last=0))
    assert [_info(packet) for _, packet, _ in _native_packets(capture)] == ["Ethernet Transmit (0x0010)"] * 2
    assert "2 fragment(s) without the last one" in caplog.text


def test_can_option_is_removed(area_dir):
    sys.argv = ["datalog2pcap", "-can", "datalog.csv"]
    with pytest.raises(SystemExit):
        datalog2pcap()


@pytest.mark.skipif(TSHARK is None, reason="Wireshark is not installed")
@pytest.mark.parametrize("bus, protocol", [("can", "fmi_ls_bus_can"), ("lin", "fmi_ls_bus_lin"),
                                           ("flexray", "fmi_ls_bus_flexray"), ("ethernet", "fmi_ls_bus_eth")])
def test_capture_is_dissected_by_the_plugin(area_dir, bus, protocol):
    fmu = _build_container(bus)
    DatalogConverter(_write_csv(OPERATION_1), fmu, lsbus=True).convert()
    output = subprocess.run([TSHARK, "-X", f"lua_script:{PLUGIN}", "-r", "datalog.pcapng", "-T", "fields",
                             "-e", "frame.protocols", "-e", "_ws.col.Protocol", "-e", "_ws.col.Info"],
                            capture_output=True, text=True, check=True).stdout
    assert protocol in output
    assert "FMI-LS-BUS" in output
