"""The solver of the Model-Exchange FMUs (`me_solver`) in the options of a container of the GUI."""
import json
import shutil

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

try:
    from PySide6.QtWidgets import QApplication, QComboBox, QStyleOptionViewItem

    _app = QApplication.instance() or QApplication([])
    from fmu_manipulation_toolbox.gui.fmucontainer.__main__ import MainWindow
    from fmu_manipulation_toolbox.gui.fmucontainer.tree.model import TreeItemRoles
except Exception as exc:  # pragma: no cover - environment dependent
    pytest.skip(f"GUI dependencies not available: {exc}", allow_module_level=True)

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qapp):
    window = MainWindow()
    try:
        yield window
    finally:
        window._dirty = False
        window._graph.scene.blockSignals(True)
        window.close()
        window.deleteLater()
        QApplication.processEvents()


@pytest.fixture
def ball(data_dir, tmp_path):
    """Co-Simulation FMUs: the option is accepted all the same (decision D4 of the plan me_solver_option)."""
    for name in ("bb_position.fmu", "bb_velocity.fmu"):
        shutil.copy(data_dir / "containers" / "bouncing_ball" / name, tmp_path / name)
    return tmp_path


def _row(detail, key: str) -> int:
    model = detail._model
    return next(row for row in range(model.rowCount()) if model.item(row, 0).text() == key)


def test_the_me_solver_is_an_option_of_the_container(window):
    assert TreeItemRoles.get_container_params(window._tree.root).parameters["me_solver"] == "euler"


def test_the_me_solver_is_saved_and_loaded(window, ball, tmp_path):
    window._graph.scene.add_node(ball / "bb_position.fmu")
    window._graph.scene.add_node(ball / "bb_velocity.fmu")
    TreeItemRoles.get_container_params(window._tree.root).parameters["me_solver"] = "rk4"
    window.save_as_json(tmp_path / "solved.json")
    assert json.loads((tmp_path / "solved.json").read_text())["me_solver"] == "rk4"

    window.import_assembly_file(str(tmp_path / "solved.json"))
    assert TreeItemRoles.get_container_params(window._tree.root).parameters["me_solver"] == "rk4"


def test_the_default_me_solver_is_not_written(window, ball, tmp_path):
    window._graph.scene.add_node(ball / "bb_position.fmu")
    window.save_as_json(tmp_path / "plain.json")
    assert "me_solver" not in json.loads((tmp_path / "plain.json").read_text())


def test_the_me_solver_is_chosen_in_a_combo_box(window):
    """The detail panel edits `me_solver` with a combo box of the solvers, and writes the choice back."""
    detail = window._tree.container_detail
    parameters = TreeItemRoles.get_container_params(window._tree.root)
    detail.set_container(parameters)
    index = detail._model.index(_row(detail, "me_solver"), 1)
    delegate = detail._table.itemDelegateForColumn(1)

    editor = delegate.createEditor(detail._table, QStyleOptionViewItem(), index)
    assert isinstance(editor, QComboBox)
    assert [editor.itemText(i) for i in range(editor.count())] == ["euler", "rk4"]
    delegate.setEditorData(editor, index)
    assert editor.currentText() == "euler"
    editor.setCurrentText("rk4")
    delegate.setModelData(editor, detail._model, index)

    assert parameters.parameters["me_solver"] == "rk4"


def test_the_other_parameters_keep_their_editor(window):
    detail = window._tree.container_detail
    detail.set_container(TreeItemRoles.get_container_params(window._tree.root))
    index = detail._model.index(_row(detail, "step_size"), 1)
    editor = detail._table.itemDelegateForColumn(1).createEditor(detail._table, QStyleOptionViewItem(), index)
    assert not isinstance(editor, QComboBox)
