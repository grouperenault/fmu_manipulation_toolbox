# `datalog2pcap`: native PCAPNG output and stabilization

> Follow-up of `docs/local/ls_bus_1_3.md` (D7, D10), which made `datalog2pcap` write DLT 252 exported PDUs for the
> Wireshark plugin `fmi_ls_bus.lua` (copy in `tests/data/ls-bus-spec/`).

## Problem

1. Every LS-BUS operation is an exported PDU (DLT 252) whose `PROTO_NAME` is `fmi_ls_bus_*`: without the Lua plugin,
   Wireshark shows raw bytes only, including for CAN.
2. The tool is flagged experimental (warning in the log, README, `cli-usage.md`). A malformed hexadecimal cell, an
   unreadable time, a missing CSV raise a Python traceback; the exit codes do not follow the ones of `fmutool`,
   `fmucontainer` and `fmusplit`; the output file cannot be chosen; the URL of the epilog (`doc/datalog.md`) is stale.

## Decisions (validated with the user, 2026-12-05)

The conversion follows the behavior of `fmi_ls_bus.lua`: **one packet per operation**, named in the Info column as
`<Operation Name> (0x<OPCODE>)`, its fields decoded with the names and value tables of the plugin.

- **D1 — Output**: native link types by default. `-lsbus` writes the current DLT 252 output, **byte-identical** (single
  unnamed interface), for the plugin.
- **D2 — Interfaces** (native output): one pcapng interface per LS-BUS column, its `if_name` is the name of the column
  (`node1.CanChannel.Tx_Data`). A column that also has operations without native equivalent gets a second interface
  with the same name, of link type 252. Interfaces are created at the first packet that needs them.
- **D3 — Operations without native equivalent**: exported PDU (DLT 252) with `PROTO_NAME = data-text-lines`, the tag
  `EXP_PDU_TAG_COL_PROT_TEXT` (33) = `FMI-LS-BUS` and the tag `EXP_PDU_TAG_COL_INFO_TEXT` (36) =
  `<Operation Name> (0x<OPCODE>)`. The payload is one text line per decoded field (names and value tables of the
  plugin, e.g. `Status: Error passive (0x02)`), then a last line with the raw bytes of the operation. Checked with
  tshark 4.6.2: Protocol and Info columns are filled without the plugin. The tag lengths include their padding.
- **D4 — Mapping to native packets** (everything else follows D3):

  | Bus | Operation | Native packet |
  |---|---|---|
  | CAN (SocketCAN, DLT 227) | 0x10 Transmit | CAN frame (IDE → `CAN_EFF_FLAG`, RTR → `CAN_RTR_FLAG`) |
  | | 0x11 CAN FD Transmit | CAN FD frame (`CANFD_FDF`, BRS, ESI) |
  | | 0x12 CAN XL Transmit | CAN XL frame (`CANXL_XLF`, SEC, SDT, VCID, AF) |
  | | 0x31 Bus Error | error frame `CAN_ERR_PROT` (bit, stuff, form error → type; CRC error → location CRC sequence), ACK error → `CAN_ERR_ACK`; broken error frame → D3 |
  | | 0x41 Status | error passive → `CAN_ERR_CRTL` (RX/TX passive), bus off → `CAN_ERR_BUSOFF`; error active → D3 |
  | LIN (DLT 212) | 0x10 Transmit | Header (frame part 0x01) → D3; Response (0x02) → LIN frame (ID, data, checksum type) |
  | | 0x30 Bus Error | LIN frame with error flags: checksum, parity, no response, frame error; other codes → D3 |
  | | 0x41 / 0x50 Wakeup | LIN wakeup event |
  | FlexRay (DLT 210) | 0x10 Transmit | FlexRay frame (channel, startup/sync/null/preamble indicators); channels A and B → one packet per channel |
  | | 0x50 Symbol | FlexRay symbol |
  | Ethernet (DLT 1) | 0x10 Transmit | Ethernet frame without FCS, **reassembled** (D5) |

  Always D3: Format Error, Confirm, CAN Arbitration Lost, Configuration, CAN Wakeup, FlexRay Cancel, FlexRay Start
  Communication, FlexRay Bus Error, Ethernet Bus Error, Ethernet Wakeup.
- **D5 — Ethernet fragments**: reassembled into one native frame at the last fragment, with its timestamp. An
  incomplete or out-of-order sequence is reported in the log and its fragments are written as D3 packets.
- **D6 — Checksums**: LIN checksum and FlexRay header CRC written as 0 (not carried by LS-BUS, not shown by the plugin).
- **D7 — Lost fields**: the fields of an operation that the native packet cannot carry are kept in an `opt_comment` of
  the packet, e.g. `CAN Bus Error (0x0031): ID: 0x123, Error Flag: Primary error flag, Is Sender: True` (CAN Bus Error:
  ID, error flag, is sender; LIN Bus Error: ID; Ethernet: start delimiter, number of fragments; FlexRay: none expected).
  A comment never starts with `Unsupported:` or `Ignored:`, which the plugin interprets.
- **D8 — Unknown operation code**: as the plugin does not dissect it, an exported PDU with `PROTO_NAME = data` (raw
  bytes), with a warning in the log.
- **D9 — Errors and exit codes** (codes of `cli/utils.py:ExitCode`):
  - missing or unreadable CSV or container → 3 (`INPUT_UNREADABLE`);
  - container not readable as a container, no LS-BUS column, unknown type of bus, missing `time` column, invalid cell
    (non-hexadecimal data, unreadable time) → 4 (`INVALID_INPUT`), with the line and the column; no PCAPNG left behind;
  - PCAPNG not writable → 6 (`OUTPUT_ERROR`);
  - invalid command line → 2 (argparse).
  An operation with an invalid length stays a warning (current behavior).
- **D10 — `-output file.pcapng`**: name of the PCAPNG file; default: the CSV with the suffix `.pcapng` (current).
- **Not in scope**: GUI and MCP integration, dissection checks with tshark beyond the existing ones (the current tshark
  test of the plugin output stays, skipped without Wireshark).

Findings while prototyping (tshark 4.6.2): SocketCAN classic/FD/XL and error frames, LIN frames and wakeup events,
FlexRay frames and symbols, Ethernet, `if_name` and `opt_comment` are dissected natively. The plugin decodes the
Ethernet *Type or Length* as little-endian: it is written big-endian in the native frame.

## Steps

1. **Restructure without change of output**: in `cli/datalog2pcap.py`, split `DatalogConverter` into a pcapng writer
   (SHB, IDB with optional `if_name`, EPB with optional `opt_comment`), a datalog reader (types of bus from the
   container, rows → timestamp, column, operations) and an encoder interface, with the current DLT 252 encoder. Tests
   unchanged, `REF-nodes-only-datalog.pcapng` identical.
   *Commit*: `datalog2pcap: split the reader of the datalog, the pcapng writer and the DLT 252 encoder`
2. **Errors, exit codes and `-output`** (D9, D10): exceptions carrying their `ExitCode`, line and column of the invalid
   cells, removal of the partial PCAPNG, `-output`, epilog URL to `docs/user-guide/fmutool/cli-usage.md`. Tests of each
   exit code and of `-output`.
   *Commit*: `datalog2pcap: exit codes of the CLI tools, invalid cells refused, option -output`
3. **Native output framework and `-lsbus`** (D1, D2, D3, D8): native encoder with lazy interfaces per column, D3 text
   packets, table of the names and value tables of the plugin (all operations decoded as text at this step), `-lsbus`
   for the current encoder. Tests: interfaces, names, D3 packets of each bus, `-lsbus` byte-identical.
   *Commit*: `datalog2pcap: native output by default, one interface per column, -lsbus for the Wireshark plugin`
4. **CAN** (D4, D7): Transmit, FD, XL, Bus Error and Status to SocketCAN, lost fields in comments. Tests on the bytes
   of the packets.
   *Commit*: `datalog2pcap: native CAN, CAN FD, CAN XL and error frames`
5. **LIN** (D4, D6, D7): Response, Bus Error flags, Wakeup to DLT 212; Header as text. Tests.
   *Commit*: `datalog2pcap: native LIN frames, errors and wakeup events`
6. **FlexRay** (D4, D6): Transmit (one packet per channel) and Symbol to DLT 210. Tests.
   *Commit*: `datalog2pcap: native FlexRay frames and symbols`
7. **Ethernet** (D4, D5, D7): reassembly of the fragments, Type or Length big-endian, incomplete sequences reported.
   Tests: unfragmented, fragmented, incomplete, interleaved columns.
   *Commit*: `datalog2pcap: native Ethernet frames with reassembly of the fragments`
8. **Stabilization**: remove the warning `datalog2pcap is still experimental.`, add a reference capture of the native
   output to `test_datalog.py` (next to the `-lsbus` one), run the whole test suite.
   *Commit*: `datalog2pcap: no longer experimental, reference capture of the native output`
9. **User documentation**: `docs/user-guide/fmutool/cli-usage.md` (no experimental warning, native output and its
   mapping, `-lsbus` and the plugin, `-output`, exit codes), `docs/user-guide/fmucontainer/ls-bus.md`, `README.md`
   (remove "(experimental)"), `CHANGELOG.md` and `docs/whats-new.md` (🔴 **BREAKING** native output by default,
   `-lsbus`), then move this plan to `docs/local/done/`.
   *Commit*: `docs: datalog2pcap native output, -lsbus, -output and exit codes`

## Notes

- Fully implemented on 2026-12-05, checked with tshark 4.6.2 (native packets, comments, interfaces).
- **D5 refined with the user** (step 7): the LS-BUS specification refers to IEEE 802.3 clause 99 (MAC Merge) without
  giving the values of the start delimiters nor the encoding of the fragment counter. The reassembly is per column, on
  *Last Fragment* only; neither the start delimiter nor the fragment counter are checked. The fragments of a frame
  incomplete at the end of the datalog are written as text at the end of the capture.
- **D7 adjusted to what the native packets carry**: the ID of a LIN Bus Error is in the protected ID, and *Is Sender*
  of a CAN protocol error is the flag `CAN_ERR_PROT_TX`, so they are not in the comment. The comment of an Ethernet
  frame names the start delimiter only when it is not `0xD5`, and the number of fragments only when there are several.
  A FlexRay Symbol keeps its cycle ID, type and slot ID in the comment (the native symbol has none of them). A CAN XL
  frame keeps its ID when it exceeds 11 bits, and *Ide* when it is set.
- LIN: Wireshark 4.6.2 does not know the message types 1 and 2 of the LIN link type; a Wakeup is an event (message
  type 3) `0xB0B00004` *Wake-up event by Wake-up signal*. The protected ID is written without its parity bits (D6).
- FlexRay: `nullFrameIndicator` of LS-BUS is TRUE for a null frame (`fmi3LsBusFlexRay.h`), the native bit is 0 for a
  null frame.
- `test_lsbus.py::test_ls_bus_datalog_with_a_decimal_comma` compares the default output with the native reference.
