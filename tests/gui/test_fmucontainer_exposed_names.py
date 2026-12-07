"""Names of the exposed ports in the Container Builder GUI (plan `exposed_ports_fixes`).

An assembly loaded in the GUI and saved again keeps the name under which each port is exposed, even when it is not
the name of the port: two instances of one FMU exposing the same port under two names, a port of an FMU of a
sub-container exposed up to the root under another name.
"""
import json
import shutil
from pathlib import Path, PureWindowsPath

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

try:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from fmu_manipulation_toolbox.assembly import Assembly
    from fmu_manipulation_toolbox.gui.fmucontainer.__main__ import MainWindow
except Exception as exc:  # pragma: no cover - environment dependent
    pytest.skip(f"GUI dependencies not available: {exc}", allow_module_level=True)

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qapp):
    window = MainWindow()
    try:
        yield window
    finally:
        # A dirty window would pop a modal "save your changes?" dialog on close, which never returns under the
        # offscreen platform; the scene signals are blocked so that the teardown does not touch deleted items.
        window._dirty = False
        window._graph.scene.blockSignals(True)
        window.close()
        window.deleteLater()
        QApplication.processEvents()


@pytest.fixture
def ball_dir(data_dir, tmp_path) -> Path:
    for name in ("bb_position.fmu", "bb_velocity.fmu"):
        shutil.copy(data_dir / "containers" / "bouncing_ball" / name, tmp_path / name)
    return tmp_path


def _base(reference: str) -> str:
    return PureWindowsPath(reference).name  # understands both separators


def _ports(node: dict) -> dict:
    """The exposed ports and the links of a JSON node and of its sub-containers, the FMUs by their file name."""
    return {
        "input": sorted((source, _base(fmu), port) for source, fmu, port in node.get("input", [])),
        "output": sorted((_base(fmu), port, target) for fmu, port, target in node.get("output", [])),
        "link": sorted((_base(a), pa, _base(b), pb) for a, pa, b, pb in node.get("link", [])),
        "container": {child["name"]: _ports(child) for child in node.get("container", [])},
    }


def _gui_round_trip(window, json_path: Path) -> dict:
    window.import_assembly_file(str(json_path))
    assembly = window.create_assembly()
    assert assembly is not None
    return assembly.json_encode()


def _write(path: Path, description: dict) -> Path:
    path.write_text(json.dumps(description))
    return path


def _two_instances(directory: Path) -> Path:
    """Two instances of `bb_position.fmu` exposing `position1` and `velocity` under their own names."""
    return _write(directory / "pair.json", {
        "name": "pair.fmu", "auto_link": False, "auto_input": False, "auto_output": False,
        "fmu": ["front.fmu", "rear.fmu"],
        "path": {"front.fmu": "bb_position.fmu", "rear.fmu": "bb_position.fmu"},
        "input": [["front.velocity", "front.fmu", "velocity"], ["rear.velocity", "rear.fmu", "velocity"]],
        "output": [["front.fmu", "position1", "front.position"], ["rear.fmu", "position1", "rear.position"]],
    })


def test_two_instances_keep_their_exposed_names(window, ball_dir):
    written = _gui_round_trip(window, _two_instances(ball_dir))

    assert _ports(written) == _ports(Assembly(ball_dir / "pair.json").json_encode())
    assert _ports(written)["output"] == [("front.fmu", "position1", "front.position"),
                                         ("rear.fmu", "position1", "rear.position")]


def test_the_exposed_names_survive_save_and_load(window, ball_dir, tmp_path):
    window.import_assembly_file(str(_two_instances(ball_dir)))
    window.save_as_json(tmp_path / "again.json")

    assert _ports(_gui_round_trip(window, tmp_path / "again.json")) == \
        _ports(Assembly(ball_dir / "pair.json").json_encode())


def test_an_output_of_a_sub_container_exposed_at_the_root_under_its_name(window, ball_dir):
    """The root exposes `inner.fmu/front.position`: the GUI exposes `position1` of `front.fmu` under that name,
    not a port `front.position` that `front.fmu` does not have."""
    _write(ball_dir / "nested.json", {
        "name": "root.fmu", "auto_link": False, "auto_input": False, "auto_output": False,
        "container": [{
            "name": "inner.fmu", "auto_link": False, "auto_input": False, "auto_output": False,
            "fmu": ["front.fmu", "rear.fmu"],
            "path": {"front.fmu": "bb_position.fmu", "rear.fmu": "bb_position.fmu"},
            "output": [["front.fmu", "position1", "front.position"], ["rear.fmu", "position1", "rear.position"]],
        }],
        "output": [["inner.fmu", "front.position", "front.position"], ["inner.fmu", "rear.position", "rear.position"]],
    })

    written = _gui_round_trip(window, ball_dir / "nested.json")

    assert _ports(written) == _ports(Assembly(ball_dir / "nested.json").json_encode())
    nodes = {node.name: node for node in window._graph.scene.fmu_nodes()}
    exposed = {port: name for port, name in nodes["front.fmu"].user_exposed_outputs.items() if name}
    assert exposed == {"position1": "front.position"}


def test_a_checked_box_keeps_the_loaded_name(window, ball_dir):
    """The detail panel writes the loaded exposed name back into the node, not the name of the port."""
    window.import_assembly_file(str(_two_instances(ball_dir)))
    front = next(node for node in window._graph.scene.fmu_nodes() if node.name == "front.fmu")
    detail = window._tree.fmu_detail

    detail.set_node(front)
    detail.sync_to_node()

    assert front.user_exposed_outputs["position1"] == "front.position"
    assert front.user_exposed_inputs["velocity"] == "front.velocity"
