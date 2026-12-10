"""Integration tests for the Command Line Interfaces (`fmutool`, `fmucontainer`,
`fmusplit`).

Each test runs in an isolated copy of
its data area (see the ``area_dir`` fixture) and drives the CLI by setting
``sys.argv`` (restored automatically by the ``clean_argv`` fixture).
"""
import logging
import sys
from pathlib import Path

import pytest

from _helpers.assertions import assert_identical_files
from fmu_manipulation_toolbox.assembly import Assembly
from fmu_manipulation_toolbox.cli.fmucontainer import fmucontainer
from fmu_manipulation_toolbox.cli.fmusplit import fmusplit
from fmu_manipulation_toolbox.cli.fmutool import fmutool

pytestmark = [pytest.mark.integration]


@pytest.mark.area("operations")
def test_fmutool(area_dir):
    sys.argv = ["fmutool", "-input", "bouncing_ball.fmu", "-summary", "-check",
                "-dump-csv", "cli-bouncing_ball.csv"]
    fmutool()
    assert_identical_files("cli-bouncing_ball.csv", "REF-bouncing_ball.csv")


@pytest.mark.area("containers/bouncing_ball")
def test_fmucontainer_csv(area_dir):
    sys.argv = ["fmucontainer", "-container", "cli-bouncing.csv",
                "-fmu-directory", ".", "-mt", "-debug"]
    fmucontainer()
    assert_identical_files("REF-container.txt", "cli-bouncing/resources/container.txt")


@pytest.mark.area("containers/bouncing_ball")
def test_fmucontainer_simulink(area_dir, caplog):
    """`-simulink` writes the MATLAB script after the build: the implicit links, resolved by it, are exported."""
    caplog.set_level(logging.DEBUG, logger="fmu_manipulation_toolbox")
    sys.argv = ["fmucontainer", "-container", "bouncing_unlinked.csv", "-simulink", "auto_model.m"]
    fmucontainer()
    assert Path("bouncing_unlinked.fmu").exists()
    script = Path("auto_model.m").read_text(encoding="utf-8")
    assert script.startswith("function model = auto_model()")
    assert "add_line(model, 'bb_velocity/1', 'bb_position/1', 'autorouting', 'on');" in script
    assert not any("implicit links" in message for message in caplog.messages)


@pytest.mark.area("containers/bouncing_ball")
def test_fmucontainer_reset_ports(area_dir):
    """`-reset-ports`: with the default auto_input, each FMU gets its exposed `container.<id>.reset` trigger."""
    sys.argv = ["fmucontainer", "-container", "cli-bouncing.csv", "-fmu-directory", ".", "-reset-ports", "-debug"]
    fmucontainer()
    lines = Path("cli-bouncing/resources/container.txt").read_text().splitlines()
    for fmu in ("bb_position.fmu", "bb_velocity.fmu"):
        assert int(lines[lines.index(f"# Reset trigger of {fmu}: <LOCAL_OFFSET>") + 1]) >= 0


@pytest.mark.area("containers/bouncing_ball")
def test_fmucontainer_mt_threshold(area_dir):
    """`-mt-threshold`: the threshold of a heavy FMU, on the flags line of `container.txt`."""
    sys.argv = ["fmucontainer", "-container", "cli-bouncing.csv", "-fmu-directory", ".", "-mt", "-mt-threshold",
                "0.002", "-debug"]
    fmucontainer()
    lines = Path("cli-bouncing/resources/container.txt").read_text().splitlines()
    flags = "# Container flags <MT> <Profiling> <Sequential> <MT_THRESHOLD_US> <ME_SOLVER>"
    assert lines[lines.index(flags) + 1] == "1 0 0 2000 0"


@pytest.mark.area("containers/bouncing_ball")
def test_fmucontainer_me_solver(area_dir):
    """`-me-solver`: the solver of the containers that do not give one, on the flags line of `container.txt`."""
    sys.argv = ["fmucontainer", "-container", "cli-bouncing.csv", "-fmu-directory", ".", "-me-solver", "rk4", "-debug"]
    fmucontainer()
    lines = Path("cli-bouncing/resources/container.txt").read_text().splitlines()
    assert lines[2].split()[-1] == "1"


@pytest.mark.area("containers/bouncing_ball")
def test_fmucontainer_me_solver_of_the_description_prevails(area_dir):
    Path("euler.json").write_text('{"name": "euler.fmu", "me_solver": "euler", '
                                  '"fmu": ["bb_position.fmu", "bb_velocity.fmu"]}')
    sys.argv = ["fmucontainer", "-container", "euler.json", "-fmu-directory", ".", "-me-solver", "rk4", "-debug"]
    fmucontainer()
    lines = Path("euler/resources/container.txt").read_text().splitlines()
    assert lines[2].split()[-1] == "0"


@pytest.mark.area("containers/arch")
def test_fmucontainer_json(area_dir):
    sys.argv = ["fmucontainer", "-fmu-directory", ".", "-container", "cli-flat.json", "-dump"]
    fmucontainer()
    assert_identical_files("REF-cli-flat-dump.json", "cli-flat-dump.json")


@pytest.mark.area("containers/ssp")
def test_fmusplit_ssp(area_dir):
    # Build the SSP container first, so that the test does not depend on
    # another one leaving `bouncing.fmu` behind.
    Assembly("bouncing.ssp").make_fmu()
    sys.argv = ["fmusplit", "-fmu", "bouncing.fmu"]
    fmusplit()
    assert Path("bouncing.dir/bb_position.fmu").exists()
    assert Path("bouncing.dir/bb_velocity.fmu").exists()
    assert_identical_files("REF-split-bouncing.json", "bouncing.dir/bouncing.json")



@pytest.mark.area("operations")
def test_fmutool_only_type_and_variability(area_dir):
    """The operations see only the ports matching every `-only-*` option: here, what `-dump-csv` lists."""
    sys.argv = ["fmutool", "-input", "bouncing_ball.fmu", "-only-type", "Real", "-only-variability", "fixed",
                "-dump-csv", "cli-fixed-reals.csv"]
    fmutool()
    rows = [row.split(";") for row in Path("cli-fixed-reals.csv").read_text().splitlines()[1:]]
    assert rows
    assert all(row[4] == "fixed" and row[5] == "Real" for row in rows)


@pytest.mark.area("operations")
def test_fmutool_messages(area_dir, caplog):
    """The progress messages are sentences, without level nor tag in their text (docs/developer/logging.md)."""
    caplog.set_level(logging.DEBUG, logger="fmu_manipulation_toolbox")
    sys.argv = ["fmutool", "-input", "bouncing_ball.fmu", "-only-parameters", "-only-inputs", "-only-type", "Real",
                "-summary", "-output", "cli-messages.fmu"]
    fmutool()
    infos = [record.getMessage() for record in caplog.records if record.levelno == logging.INFO]
    for message in ("Reading 'bouncing_ball.fmu'.",
                    "Operations restricted to causality 'parameter', 'input'.",
                    "Operations restricted to type 'Real'.",
                    "Operation: FMU Summary.",
                    "Writing 'cli-messages.fmu'."):
        assert message in infos
    assert not any(record.getMessage().startswith(("READING", "WRITING", "INFO ")) for record in caplog.records)


@pytest.mark.area("operations")
def test_fmutool_without_output(area_dir, caplog):
    caplog.set_level(logging.DEBUG, logger="fmu_manipulation_toolbox")
    sys.argv = ["fmutool", "-input", "bouncing_ball.fmu", "-summary"]
    fmutool()
    assert ("Modified FMU is not saved. If necessary, use the '-output' option." in
            [record.getMessage() for record in caplog.records if record.levelno == logging.INFO])


@pytest.mark.area("containers/arch")
def test_fmucontainer_dump_ssp(area_dir):
    """The SSP dump has the whole routing and is read back into the same container."""
    import zipfile

    from fmu_manipulation_toolbox.ssp import validate_ssd

    sys.argv = ["fmucontainer", "-fmu-directory", ".", "-container", "hierarchical.json", "-dump-ssp"]
    fmucontainer()

    with zipfile.ZipFile("hierarchical-dump.ssp") as ssp:
        ssd = ssp.read("SystemStructure.ssd")
    assert validate_ssd(ssd, "hierarchical-dump.ssp") == 0
    assert b'startElement="level1" startConnector="integrate" endElement="gain"' in ssd
    assert Assembly("hierarchical-dump.ssp").root.children


@pytest.mark.area("containers/arch")
def test_fmucontainer_dump_abbreviation_is_kept(area_dir):
    """`-dump` was an abbreviation of `-dump-json`: still accepted, now that `-dump-ssp` exists."""
    sys.argv = ["fmucontainer", "-fmu-directory", ".", "-container", "hierarchical.json", "-dump"]
    fmucontainer()
    assert Path("hierarchical-dump.json").is_file()
    assert not Path("hierarchical-dump.ssp").exists()
