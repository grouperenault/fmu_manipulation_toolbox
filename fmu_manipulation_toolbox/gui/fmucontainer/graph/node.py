"""NodeItem — rectangular node representing an FMU in the graph."""

import uuid
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsItem, QGraphicsRectItem, QGraphicsTextItem, QStyleOptionGraphicsItem

from fmu_manipulation_toolbox.container import ArrayAggregate
from fmu_manipulation_toolbox.gui.helper import crop_transparent_border, get_fmu_icon_path, load_scaled_pixmap
from fmu_manipulation_toolbox.operations import FMU, ModelVariable, OperationAbstract
from fmu_manipulation_toolbox.terminals import Terminals

from .constants import (
    COLOR_NODE_BG,
    COLOR_NODE_BORDER,
    COLOR_NODE_ME_TITLE_BG,
    COLOR_NODE_SELECTED,
    COLOR_NODE_SIGNAL_TITLE_BG,
    COLOR_NODE_TITLE_BG,
    COLOR_TEXT,
    FONT_TITLE,
    NODE_CORNER_RADIUS,
    NODE_ICON_MARGIN,
    NODE_ICON_SIZE,
    NODE_MIN_WIDTH,
    NODE_PORT_SPACING,
    NODE_TITLE_HEIGHT,
)


class NodeItem(QGraphicsRectItem, OperationAbstract):
    """Rectangular node representing an FMU. No visual ports — wires
    connect directly to the node edges.

    A node is designated by its `name`, unique in the scene, and distinct from
    its FMU file (`fmu_path`): the same file can be added several times, each
    node being an instance named `<stem>-<n>.fmu` (see
    `fmu_manipulation_toolbox.assembly.instance_name`). Wire mappings, start
    values and exposed ports refer to the node by its name.
    """

    read_only = True  # reads the FMU interface, never changes the descriptor

    def __init__(self, fmu_path: Path, x: float = 0, y: float = 0, name: str | None = None):
        super().__init__()

        self.uid = str(uuid.uuid4())
        self.name = name or fmu_path.name
        self.fmu_path = fmu_path

        # Title bar highlight (for selected container)
        self._title_highlighted = False
        self._title_bg_color = COLOR_NODE_TITLE_BG

        # Whether this node can be removed by the user (regular FMU nodes: yes;
        # virtual ConfigurationNode: no, as long as it is still relevant).
        self.deletable = True
        # True only for the virtual ConfigurationNode subclass below.
        self.is_container_signal = False

        # -- Read FMU ports ---------------------------------------------------
        self.fmu_input_names: list[str] = []
        self.fmu_output_names: list[str] = []
        self.fmu_terminal_names: list[str] = []
        self.fmu_port_causality: dict[str, str] = {}
        self.fmu_port_type: dict[str, str] = {}
        # Number of elements of each port: 1 for a scalar, the product of the `<Dimension start>` of an FMI-3 array,
        # the number of elements of an FMI-2 array aggregate, 0 when a dimension is a structural parameter.
        self.fmu_port_size: dict[str, int] = {}
        # Secondary descriptor attributes (variability, unit, description) kept
        # per port. They are not needed to draw the node, but they are what
        # makes a port listing readable for a human or a language model.
        self.fmu_port_details: dict[str, dict[str, str]] = {}
        self.fmu_start_values: dict[str, str] = {}
        self.user_start_values: dict[str, str] = {}
        # Exposed ports: the name under which the container exposes each port, None when it is not exposed.
        self.user_exposed_outputs: dict[str, str | None] = {}
        self.user_exposed_inputs: dict[str, str | None] = {}
        # Names under which the container holding the node exposes its ports in the loaded assembly, by
        # ("input" | "output", port): reused by the routing of the links that cross the container.
        self.container_port_names: dict[tuple[str, str], str] = {}
        self.fmu_step_size: str | None = None
        # Whether the FMU can handle a variable communication step size (Co-Simulation takes precedence).
        self.fmu_variable_step_size: bool = False
        # Whether fmu_step_size is the fixedInternalStepSize of an FMI-3 FMU (it takes precedence over stepSize).
        self.fmu_fixed_internal_step_size: bool = False
        self.fmu_generator: str = ""
        self.fmu_fmi_version: int | None = None
        # FMI kind advertised by the FMU descriptor.
        self.fmu_is_model_exchange: bool = False
        self.fmu_is_cosimulation: bool = False
        # Names of the underlying scalar element ports for each FMI-2 array
        # aggregate detected on this node (e.g. `myVector` -> `[myVector[1],
        # myVector[2], myVector[3]]`). Used to hide/mark the elements when
        # the aggregate is used in a wire.
        self.fmu_array_aggregate_elements: dict[str, list[str]] = {}

        # FMU icon (model.png), forced to NODE_ICON_SIZE x NODE_ICON_SIZE.
        self._icon_pixmap: QPixmap | None = None
        # Native size (px) of the source model.png, used to cap the display size.
        self._icon_native_width: int = 0
        self._icon_native_height: int = 0

        with FMU(fmu_path) as fmu:
            fmu.apply_operation(self)
            self._load_icon(fmu)

        # Pick the title bar color according to the FMI kind (ModelExchange
        # FMUs are shown in green).
        self._update_title_bg_color()

        # -- Wires attached to this node --------------------------------------
        self.wires: list = []  # List["WireItem"] — avoids circular import

        # Flags
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setZValue(1)

        # -- Size calculation -------------------------------------------------
        fm_title = QFontMetrics(FONT_TITLE)
        width, height = self._compute_size(fm_title)

        self.setRect(0, 0, width, height)
        self.setPos(x, y)

        # -- Title ------------------------------------------------------------
        self._title_item = QGraphicsTextItem(self.title, self)
        self._title_item.setDefaultTextColor(COLOR_TEXT)
        self._title_item.setFont(FONT_TITLE)
        self._title_item.setAcceptHoverEvents(False)
        self._title_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        tbr = self._title_item.boundingRect()
        self._title_item.setPos((width - tbr.width()) / 2, (NODE_TITLE_HEIGHT - tbr.height()) / 2)

    def __repr__(self):
        return "Collect I/O ports"

    # -- Icon / size ----------------------------------------------------------

    def _load_icon(self, fmu: FMU):
        """Load the FMU icon (model.png) into self._icon_pixmap.

        Any fully-transparent border around the image is cropped first, then the
        image is scaled to fit within NODE_ICON_SIZE x NODE_ICON_SIZE while
        preserving its aspect ratio, and stays sharp on HiDPI/Retina displays.
        The (cropped) native size is recorded to cap the display size. Must be
        called before the FMU temporary directory is deleted.
        """
        self._icon_pixmap = None
        self._icon_native_width = 0
        self._icon_native_height = 0
        icon_path = get_fmu_icon_path(fmu, fmu.fmi_version)
        if icon_path is None:
            return

        image = QImage(str(icon_path))
        if image.isNull():
            return

        image = crop_transparent_border(image)
        self._icon_native_width = image.width()
        self._icon_native_height = image.height()
        self._icon_pixmap = load_scaled_pixmap(
            image, NODE_ICON_SIZE, NODE_ICON_SIZE, keep_aspect_ratio=True
        )

    def _icon_aspect_ratio(self) -> float:
        """Return the width/height ratio of the loaded icon (default 1.0)."""
        px = self._icon_pixmap
        if px is None or px.height() == 0:
            return 1.0
        return px.width() / px.height()

    def _icon_display_size(self):
        """Return the (width, height) at which the icon is drawn.

        The icon keeps its aspect ratio and fits within a box of:
          - max width  = min(native_width,  NODE_ICON_SIZE)
          - max height = min(native_height, NODE_ICON_SIZE)
        so it is never upscaled beyond its native resolution nor NODE_ICON_SIZE.
        The node is always at least this wide, so no body-width clamp is needed.
        """
        ratio = self._icon_aspect_ratio()
        max_w = min(self._icon_native_width, NODE_ICON_SIZE)
        max_h = min(self._icon_native_height, NODE_ICON_SIZE)
        disp_w = max_w
        disp_h = disp_w / ratio
        if disp_h > max_h:
            disp_h = max_h
            disp_w = disp_h * ratio
        return disp_w, disp_h

    def _compute_size(self, fm_title: QFontMetrics):
        """Return the (width, height) of the node.

        The node width is max(title_width, min(native, NODE_ICON_SIZE) + 2*margin),
        floored at NODE_MIN_WIDTH, so a NODE_ICON_MARGIN margin is guaranteed on
        the left and right of the icon (the icon is centered in paint()). The
        body height reserves the same margin above and below the icon, whose
        aspect ratio is preserved.
        """
        title_width = fm_title.horizontalAdvance(self.title) + 20
        if self._icon_pixmap is not None:
            icon_max_w = min(self._icon_native_width, NODE_ICON_SIZE)
            width = max(NODE_MIN_WIDTH, title_width, icon_max_w + 2 * NODE_ICON_MARGIN)
            _, icon_h = self._icon_display_size()
            height = NODE_TITLE_HEIGHT + NODE_ICON_MARGIN + icon_h + NODE_ICON_MARGIN
        else:
            width = max(NODE_MIN_WIDTH, title_width)
            height = NODE_TITLE_HEIGHT + NODE_PORT_SPACING + 10
        return width, height

    def set_title_highlighted(self, highlighted: bool):
        if self._title_highlighted != highlighted:
            self._title_highlighted = highlighted
            self.update()

    def _update_title_bg_color(self):
        """Choose the title bar background color from the FMU's FMI kind.

        ModelExchange FMUs are shown with a green title bar so they stand out
        from CoSimulation FMUs (blue). If both kinds are advertised, the FMU is
        usable as a co-simulation slave, so the default (blue) color is kept.
        """
        if self.fmu_is_model_exchange and not self.fmu_is_cosimulation:
            self._title_bg_color = COLOR_NODE_ME_TITLE_BG
        else:
            self._title_bg_color = COLOR_NODE_TITLE_BG
        self.update()

    def fmi_attrs(self, attrs):
        self.fmu_generator = attrs.get("generationTool", "-")
        version = attrs.get("fmiVersion", "")
        if version == "2.0":
            self.fmu_fmi_version = 2
        elif version.startswith("3."):
            self.fmu_fmi_version = 3

    def experiment_attrs(self, attrs):
        if not self.fmu_fixed_internal_step_size:
            self.fmu_step_size = attrs.get("stepSize", "")

    def cosimulation_attrs(self, attrs):
        self.fmu_is_cosimulation = True
        self.fmu_variable_step_size = attrs.get("canHandleVariableCommunicationStepSize", "false") == "true"
        if self.fmu_fmi_version == 3 and "fixedInternalStepSize" in attrs:
            self.fmu_step_size = attrs["fixedInternalStepSize"]
            self.fmu_fixed_internal_step_size = True

    @property
    def fmu_imposes_step_size(self) -> bool:
        """Whether the step of the FMU constrains the step of its container (see `EmbeddedFMU.imposes_step_size`)."""
        return self.fmu_fixed_internal_step_size or not self.fmu_variable_step_size

    def modelexchange_attrs(self, attrs):
        self.fmu_is_model_exchange = True
        if not self.fmu_is_cosimulation:
            self.fmu_variable_step_size = attrs.get("canHandleVariableCommunicationStepSize", "false") == "true"

    def port_attrs(self, fmu_port: ModelVariable) -> int:
        causality = fmu_port.get("causality", "local")
        name = fmu_port.get("name", "")
        if causality in ("input", "parameter"):
            self.fmu_input_names.append(name)
        elif causality == "output":
            self.fmu_output_names.append(name)
        self.fmu_port_causality[name] = causality
        self.fmu_port_type[name] = fmu_port.fmi_type or ""
        self.fmu_port_size[name] = self._port_size(fmu_port)
        details = {key: fmu_port.get(key, None)
                   for key in ("variability", "unit", "description")}
        self.fmu_port_details[name] = {key: value for key, value in details.items()
                                       if value is not None}
        start = fmu_port.get("start", None)
        if start is not None:
            self.fmu_start_values[name] = start
        return 0

    @staticmethod
    def _port_size(fmu_port: ModelVariable) -> int:
        size = 1
        for kind, value in fmu_port.dimensions:
            if kind != "start":
                return 0
            size *= value
        return size

    def closure(self):
        for terminal in Terminals(self.fmu.tmp_directory):
            self.fmu_terminal_names.append(terminal.path)

        # For FMI-2 FMUs, expose contiguous families of scalar ports named
        # `basename[k]` or `basename[i,j,...]` (Modelica-style comma notation)
        # as virtual aggregated ports named `basename`, so the user can select
        # them in wires and connect them to FMI-3 array ports of matching shape.
        if self.fmu_fmi_version == 2:
            self._add_array_aggregates()

    def _add_array_aggregates(self):
        existing = set(self.fmu_port_causality.keys())
        for agg in ArrayAggregate.detect_all(
                list(self.fmu_port_causality.keys()),
                existing_names=existing,
                log_prefix=self.title,
        ):
            first = agg.ordered_element_names[0]
            causality = self.fmu_port_causality.get(first, "local")
            type_name = self.fmu_port_type.get(first, "")

            # All elements must share the same type and causality.
            if not all(self.fmu_port_causality.get(n) == causality
                       and self.fmu_port_type.get(n) == type_name
                       for n in agg.ordered_element_names):
                continue

            self.fmu_port_causality[agg.basename] = causality
            self.fmu_port_type[agg.basename] = type_name
            self.fmu_port_size[agg.basename] = len(agg.ordered_element_names)
            self.fmu_port_details[agg.basename] = {
                "description": f"Array aggregate of {len(agg.ordered_element_names)} "
                               f"scalar ports ({agg.ordered_element_names[0]}, ...)",
            }
            self.fmu_array_aggregate_elements[agg.basename] = list(agg.ordered_element_names)
            if causality in ("input", "parameter"):
                self.fmu_input_names.append(agg.basename)
            elif causality == "output":
                self.fmu_output_names.append(agg.basename)

    # -- Title -----------------------------------------------------------------

    @property
    def title(self) -> str:
        return self.name

    # -- Edge anchor -----------------------------------------------------------

    def edge_point(self, other_center: QPointF) -> QPointF:
        """Return the point on the node border closest to *other_center*."""
        r = self.sceneBoundingRect()
        cx, cy = r.center().x(), r.center().y()
        dx = other_center.x() - cx
        dy = other_center.y() - cy
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return QPointF(cx, cy)

        hw, hh = r.width() / 2.0, r.height() / 2.0
        if abs(dx) * hh > abs(dy) * hw:
            t = hw / abs(dx)
        else:
            t = hh / abs(dy)
        return QPointF(cx + dx * t, cy + dy * t)

    def center_scene_pos(self) -> QPointF:
        return self.sceneBoundingRect().center()

    # -- Rendering ----------------------------------------------------------------

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget=None):
        rect = self.rect()
        w, h = rect.width(), rect.height()

        # Body
        path_body = QPainterPath()
        path_body.addRoundedRect(0, 0, w, h, NODE_CORNER_RADIUS, NODE_CORNER_RADIUS)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(COLOR_NODE_BG))
        painter.drawPath(path_body)

        # Title bar
        path_title = QPainterPath()
        path_title.setFillRule(Qt.FillRule.WindingFill)
        path_title.addRoundedRect(0, 0, w, NODE_TITLE_HEIGHT, NODE_CORNER_RADIUS, NODE_CORNER_RADIUS)
        path_title.addRect(0, NODE_TITLE_HEIGHT - NODE_CORNER_RADIUS, NODE_CORNER_RADIUS, NODE_CORNER_RADIUS)
        path_title.addRect(w - NODE_CORNER_RADIUS, NODE_TITLE_HEIGHT - NODE_CORNER_RADIUS,
                           NODE_CORNER_RADIUS, NODE_CORNER_RADIUS)

        color = QColor(self._title_bg_color)
        if self._title_highlighted:
            color = color.lighter(150)
        painter.setBrush(QBrush(color))
        painter.drawPath(path_title.simplified())

        # Icon (size capped at min(native, NODE_ICON_SIZE), centered in the body)
        if self._icon_pixmap is not None:
            disp_w, disp_h = self._icon_display_size()
            icon_x = (w - disp_w) / 2
            target = QRectF(icon_x, NODE_TITLE_HEIGHT + NODE_ICON_MARGIN, disp_w, disp_h)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(target, self._icon_pixmap, QRectF(self._icon_pixmap.rect()))

        # Border
        pen_border = QPen(COLOR_NODE_SELECTED if self.isSelected() else COLOR_NODE_BORDER)
        pen_border.setWidthF(2.0 if self.isSelected() else 1.5)
        painter.setPen(pen_border)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(0, 0, w, h, NODE_CORNER_RADIUS, NODE_CORNER_RADIUS)

    # -- Move -> update wires --------------------------------------------------

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for wire in self.wires:
                wire.update_path()
        return super().itemChange(change, value)

    # -- Hover cursor feedback -------------------------------------------------

    def hoverMoveEvent(self, event):
        if event.pos().y() < NODE_TITLE_HEIGHT:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event):
        self.unsetCursor()
        super().hoverLeaveEvent(event)

    # -- Helpers ---------------------------------------------------------------

    def replace_fmu(self, new_fmu_path: Path, new_name: str | None = None):
        """Replace the underlying FMU file while keeping wires, start values and exposed ports.

        Args:
            new_fmu_path: The new FMU file.
            new_name: The new name of the node, unique in the scene (see `GraphScene.replace_node_fmu`). Defaults to
                the file name.
        """
        old_name = self.name
        new_name = new_name or new_fmu_path.name

        self.fmu_path = new_fmu_path
        self.name = new_name

        # Re-read ports from the new FMU
        self.fmu_input_names.clear()
        self.fmu_output_names.clear()
        self.fmu_terminal_names.clear()
        self.fmu_port_causality.clear()
        self.fmu_port_type.clear()
        self.fmu_port_size.clear()
        self.fmu_port_details.clear()
        self.fmu_start_values.clear()
        self.fmu_array_aggregate_elements.clear()
        self.fmu_step_size = None
        self.fmu_variable_step_size = False
        self.fmu_fixed_internal_step_size = False
        self.fmu_generator = ""
        self.fmu_fmi_version = None
        self.fmu_is_model_exchange = False
        self.fmu_is_cosimulation = False

        with FMU(new_fmu_path) as fmu:
            fmu.apply_operation(self)
            self._load_icon(fmu)

        # Refresh the title bar color (the new FMU may have a different FMI kind).
        self._update_title_bg_color()

        # Update FMU name in wire mappings
        if old_name != new_name:
            for wire in self.wires:
                wire.mappings = [
                    (new_name if m[0] == old_name else m[0], m[1],
                     new_name if m[2] == old_name else m[2], m[3])
                    for m in wire.mappings
                ]
                wire.terminal_mappings = [
                    (new_name if t[0] == old_name else t[0], t[1],
                     new_name if t[2] == old_name else t[2], t[3])
                    for t in wire.terminal_mappings
                ]
            # The reset port of this FMU on the ConfigurationNode, if any, follows its name.
            scene = self.scene()
            configuration_node = scene.configuration_node() if hasattr(scene, "configuration_node") else None
            if configuration_node is not None:
                configuration_node.rename_reset_port(old_name, new_name)

        # Update visual: title text and node width
        self._title_item.setPlainText(self.title)
        fm_title = QFontMetrics(FONT_TITLE)
        width, height = self._compute_size(fm_title)
        self.setRect(0, 0, width, height)
        tbr = self._title_item.boundingRect()
        self._title_item.setPos((width - tbr.width()) / 2, (NODE_TITLE_HEIGHT - tbr.height()) / 2)

        # Refresh wires paths (node size may have changed)
        for wire in self.wires:
            wire.update_path()

        self.update()

    def remove_wires(self):
        """Remove all wires connected to this node."""
        for wire in list(self.wires):
            wire.remove()


class ConfigurationNode(NodeItem):
    """Singleton virtual node representing the `ts_multiplier` and `reset_ports` configuration.

    This node is *not* backed by a real FMU file: it is a purely graphical
    (GUI-only) representation, never exported to the `Assembly`/`AssemblyNode`
    model. It is titled "configuration" (no `.fmu` suffix) and appears in the
    scene as soon as at least one (non-root) container has its
    `ts_multiplier` checkbox checked. It exposes one virtual input port per
    such container, named `<container_without_.fmu_suffix>.ts_multiplier`,
    that ANY FMU in the assembly may be wired to.

    Unchecking a container's `ts_multiplier` does not remove its port nor an
    existing wire: the port becomes inactive and any wire referencing it is
    painted in red (invalid) — see `WireItem.is_invalid`. It becomes valid
    again automatically if the checkbox is rechecked. The node itself is
    only removed from the scene once ALL its ports are inactive AND no wire
    (valid or invalid) references it anymore (see `is_empty`/`cleanup_if_empty`).

    It also exposes one virtual Boolean input port per FMU (or sub-container)
    of each container with `reset_ports` checked (root included), named
    `<fmu_without_.fmu_suffix>.reset`: the wire is exported as a link to the
    reserved `container.reset` input of that FMU. Such a port can also be
    exposed as a container input (`reset_exposed`, edited in the detail panel
    of the node). The ports follow the same rules as the `ts_multiplier` ones.

    It behaves like a regular node (movable, selectable) but cannot be
    deleted by the user while it is still relevant (see `deletable`).
    """

    TITLE = "configuration"

    def __init__(self, x: float = 0, y: float = 0):
        # Do NOT call NodeItem.__init__ (it loads a real FMU file from disk).
        QGraphicsRectItem.__init__(self)

        self.uid = str(uuid.uuid4())
        self.name = self.TITLE
        self.fmu_path = Path(self.TITLE)

        self._title_highlighted = False
        self._title_bg_color = COLOR_NODE_SIGNAL_TITLE_BG
        self._icon_pixmap = None

        # port_name -> active (bool). `active` mirrors the owning container's
        # current `ts_multiplier` checkbox state.
        self.ts_multiplier_ports: dict[str, bool] = {}
        # port_name -> active (bool). `active` mirrors the `reset_ports`
        # checkbox of the container of the FMU.
        self.reset_ports: dict[str, bool] = {}
        # port_name -> exposed as a container input `container.<id>.reset`.
        self.reset_exposed: dict[str, bool] = {}

        self.fmu_input_names: list[str] = []
        self.fmu_output_names: list[str] = []
        self.fmu_terminal_names: list[str] = []
        self.fmu_port_causality: dict[str, str] = {}
        self.fmu_port_type: dict[str, str] = {}
        self.fmu_port_size: dict[str, int] = {}
        self.fmu_port_details: dict[str, dict[str, str]] = {}
        self.fmu_start_values: dict[str, str] = {}
        self.user_start_values: dict[str, str] = {}
        # Exposed ports: the name under which the container exposes each port, None when it is not exposed.
        self.user_exposed_outputs: dict[str, str | None] = {}
        self.user_exposed_inputs: dict[str, str | None] = {}
        self.fmu_step_size: str | None = None
        self.fmu_generator: str = ""
        self.fmu_fmi_version: int | None = None
        self.fmu_array_aggregate_elements: dict[str, list[str]] = {}

        self.wires: list = []
        self.deletable = False
        self.is_container_signal = True

        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setZValue(1)

        height = NODE_TITLE_HEIGHT + NODE_PORT_SPACING + 10
        fm_title = QFontMetrics(FONT_TITLE)
        width = max(NODE_MIN_WIDTH, fm_title.horizontalAdvance(self.title) + 20)
        self.setRect(0, 0, width, height)
        self.setPos(x, y)

        self._title_item = QGraphicsTextItem(self.title, self)
        self._title_item.setDefaultTextColor(COLOR_TEXT)
        self._title_item.setFont(FONT_TITLE)
        self._title_item.setAcceptHoverEvents(False)
        self._title_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        tbr = self._title_item.boundingRect()
        self._title_item.setPos((width - tbr.width()) / 2, (NODE_TITLE_HEIGHT - tbr.height()) / 2)

    def __repr__(self):
        return "ConfigurationNode()"

    # -- Port naming ------------------------------------------------------

    @staticmethod
    def port_name(container_name: str) -> str:
        """Return the static input port name for *container_name*.

        `<container_without_.fmu_suffix>.ts_multiplier`
        """
        base = container_name[:-4] if container_name.lower().endswith(".fmu") else container_name
        return f"{base}.ts_multiplier"

    # Reserved runtime port name statically exposed by a container FMU when
    # its `ts_multiplier` parameter is enabled (see container/builder.py `make_fmu_xml`).
    RUNTIME_PORT_NAME = "container.ts_multiplier"

    @staticmethod
    def container_name_from_port(port_name: str) -> str:
        """Reverse of `port_name`: return the container name (`.fmu` suffix
        restored) that a `ts_multiplier` port was derived from."""
        suffix = ".ts_multiplier"
        base = port_name[:-len(suffix)] if port_name.endswith(suffix) else port_name
        return f"{base}.fmu"

    # Reserved runtime input of an embedded FMU when the `reset_ports` parameter
    # of its container is enabled (see container/builder.py `add_reset_port`).
    RESET_RUNTIME_PORT_NAME = "container.reset"

    @staticmethod
    def reset_port_name(fmu_name: str) -> str:
        """Return the reset port name for the FMU (or sub-container) *fmu_name*.

        `<fmu_without_.fmu_suffix>.reset`
        """
        base = fmu_name[:-4] if fmu_name.lower().endswith(".fmu") else fmu_name
        return f"{base}.reset"

    @staticmethod
    def fmu_name_from_reset_port(port_name: str) -> str:
        """Reverse of `reset_port_name` (`.fmu` suffix restored)."""
        suffix = ".reset"
        base = port_name[:-len(suffix)] if port_name.endswith(suffix) else port_name
        return f"{base}.fmu"

    @staticmethod
    def reset_input_name(fmu_name: str) -> str:
        """Name of the container input exposing the reset of *fmu_name* (see
        `FMUContainer.reset_input_name`)."""
        return f"container.{Path(fmu_name).stem.lower()}.reset"

    def is_reset_port(self, port: str) -> bool:
        return port in self.reset_ports

    def port_active(self, port: str) -> bool:
        """Whether *port* (`ts_multiplier` or reset) exists and is active."""
        return self.ts_multiplier_ports.get(port, False) or self.reset_ports.get(port, False)

    def inactive_ports(self) -> set[str]:
        """Ports kept only for the wires that still reference them (drawn in red)."""
        return ({port for port, active in self.ts_multiplier_ports.items() if not active} |
                {port for port, active in self.reset_ports.items() if not active})

    def _port_in_use(self, port: str) -> bool:
        my_name = self.name
        for wire in self.wires:
            for m in wire.mappings:
                if len(m) < 4:
                    continue
                fmu_from, port_from, fmu_to, port_to = m
                if (fmu_from == my_name and port_from == port) or (fmu_to == my_name and port_to == port):
                    return True
        return False

    def _rebuild_ports(self):
        self.fmu_input_names = list(self.ts_multiplier_ports.keys()) + list(self.reset_ports.keys())
        self.fmu_port_causality = {p: "input" for p in self.fmu_input_names}
        self.fmu_port_type = {p: "Integer" for p in self.ts_multiplier_ports}
        self.fmu_port_type.update({p: "Boolean" for p in self.reset_ports})
        for wire in self.wires:
            wire.update()
        self.update()

    # -- Lifecycle ----------------------------------------------------------

    def set_port_active(self, container_name: str, active: bool):
        """Activate/deactivate the port for *container_name*.

        Deactivating never deletes a port that is still referenced by a wire
        (so that wire can be shown in red and possibly re-validated later);
        an unused inactive port is dropped immediately.
        """
        self._set_port_active(self.ts_multiplier_ports, self.port_name(container_name), active)
        self._rebuild_ports()

    def set_reset_port_active(self, fmu_name: str, active: bool):
        """Activate/deactivate the reset port of the FMU (or sub-container)
        *fmu_name*, as `set_port_active` does for `ts_multiplier`."""
        port = self.reset_port_name(fmu_name)
        self._set_port_active(self.reset_ports, port, active)
        if port not in self.reset_ports:
            self.reset_exposed.pop(port, None)
        self._rebuild_ports()

    def _set_port_active(self, ports: dict[str, bool], port: str, active: bool):
        if active:
            ports[port] = True
        elif self._port_in_use(port):
            ports[port] = False
        else:
            ports.pop(port, None)

    def rename_port(self, old_container_name: str, new_container_name: str):
        """Update the port name (and any wire mapping referencing it) when
        the owning container is renamed."""
        self._rename(self.ts_multiplier_ports, self.port_name(old_container_name),
                     self.port_name(new_container_name))
        # A sub-container may also be reset by its parent.
        self.rename_reset_port(old_container_name, new_container_name)

    def rename_reset_port(self, old_fmu_name: str, new_fmu_name: str):
        """Update the reset port name (and any wire mapping referencing it)
        when the FMU, or sub-container, is renamed."""
        old_port = self.reset_port_name(old_fmu_name)
        new_port = self.reset_port_name(new_fmu_name)
        if old_port in self.reset_exposed and old_port != new_port:
            self.reset_exposed[new_port] = self.reset_exposed.pop(old_port)
        self._rename(self.reset_ports, old_port, new_port)

    def _rename(self, ports: dict[str, bool], old_port: str, new_port: str):
        if old_port == new_port or old_port not in ports:
            return
        ports[new_port] = ports.pop(old_port)

        my_name = self.name
        for wire in self.wires:
            new_mappings = []
            for m in wire.mappings:
                if len(m) < 4:
                    new_mappings.append(m)
                    continue
                fmu_from, port_from, fmu_to, port_to = m
                if fmu_from == my_name and port_from == old_port:
                    port_from = new_port
                if fmu_to == my_name and port_to == old_port:
                    port_to = new_port
                new_mappings.append((fmu_from, port_from, fmu_to, port_to))
            wire.mappings = new_mappings
        self._rebuild_ports()

    def has_active_ports(self) -> bool:
        return any(self.ts_multiplier_ports.values()) or any(self.reset_ports.values())

    def is_empty(self) -> bool:
        """True when this node has no active port and no residual wire
        (valid or invalid) referencing it: it can be safely removed."""
        return not self.has_active_ports() and not self.wires

    def prune_inactive_unused_ports(self):
        """Drop inactive ports that are no longer referenced by any wire."""
        for ports in (self.ts_multiplier_ports, self.reset_ports):
            for port in list(ports.keys()):
                if not ports[port] and not self._port_in_use(port):
                    del ports[port]
                    self.reset_exposed.pop(port, None)
        self._rebuild_ports()

    def cleanup_if_empty(self):
        """Called after a wire attached to this node is removed: drop now
        orphaned inactive ports and, if nothing remains, delete the node
        entirely from the scene."""
        self.prune_inactive_unused_ports()
        if self.is_empty():
            scene = self.scene()
            if scene is not None:
                if hasattr(scene, "node_removed"):
                    scene.node_removed.emit(self)
                scene.removeItem(self)

    def replace_fmu(self, new_fmu_path: Path, new_name: str | None = None):
        raise NotImplementedError("ConfigurationNode is virtual and cannot be replaced.")


