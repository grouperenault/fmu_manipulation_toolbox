"""
Carousel announcing a version of the FMU Manipulation Toolbox (VERSION below): 1080 x 1350 slides (4:5), written into
one directory as

- one PDF, the format of a LinkedIn "document" post;
- PNG files, a preview of the pages;
- WebP files, the slides shown on the page "What's new" of the documentation (`docs/assets/release-<VERSION>/`).

    python tools/make_carousel.py --out DIR               # every slide: PDF, PNG and WebP files
    python tools/make_carousel.py --linkedin --out DIR    # the short selection of the LinkedIn post: PDF and PNG files

Texts and slides are in SLIDES below, the short selection in LINKEDIN_SLIDES; the images come from the resources of
the package. The slides of the previous versions are in the history of this file.
Requires PySide6 (with the `webp` image format plugin of Qt, shipped with the PySide6 wheels), and segno for the QR
code of the LinkedIn selection.
"""

import argparse
import functools
import sys
from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
)

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "fmu_manipulation_toolbox" / "resources"
DOC = ROOT / "docs"
DOC_URL = "https://grouperenault.github.io/fmu_manipulation_toolbox/"
VERSION = "2.1"

W, H = 1080, 1350
MARGIN = 80
WEBP_QUALITY = 85

# Colours of the application (gui/style.py)
BG_TOP, BG_BOTTOM = QColor("#3a3d41"), QColor("#232429")
PANEL = QColor("#282830")
TEXT = QColor("#e6e6e6")
MUTED = QColor("#a9aeb0")
BLUE, GREEN, PURPLE, ORANGE, RED = (QColor("#4571a4"), QColor("#4e6749"), QColor("#564967"), QColor("#98763f"),
                                    QColor("#692e2e"))
LIGHT = {"blue": QColor("#7fa8db"), "green": QColor("#8fc47a"), "purple": QColor("#b39ddb"),
         "orange": QColor("#e0b050"), "red": QColor("#e5735f")}

FONT = "Verdana"
MONO = "Menlo" if sys.platform == "darwin" else "Consolas"


def font(size, bold=False, family=FONT):
    f = QFont(family)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def image(path) -> QImage:
    img = QImage(str(path))
    if img.isNull():
        raise FileNotFoundError(path)
    return img


# ── Drawing helpers ─────────────────────────────────────────────────────

@functools.cache
def background_image() -> QImage:
    """The gradient of the background, as an image: painted as a gradient into the PDF, it is a shading that the PDF
    viewer of macOS (Preview, Quick Look) does not draw, and the slides come out white."""
    gradient = QLinearGradient(0, 0, 0, H)
    gradient.setColorAt(0, BG_TOP)
    gradient.setColorAt(1, BG_BOTTOM)
    img = QImage(W, H, QImage.Format.Format_RGB32)
    painter = QPainter(img)
    painter.fillRect(QRectF(0, 0, W, H), gradient)
    painter.end()
    return img


def background(p: QPainter, accent: QColor, number: int, total: int):
    p.drawImage(QRectF(0, 0, W, H), background_image())
    p.fillRect(QRectF(0, 0, W, 14), accent)
    # footer: logo, page number
    logo = image(RES / "fmu_manipulation_toolbox.png")
    p.drawImage(QRectF(MARGIN, H - 92, 220, 220 * logo.height() / logo.width()), logo)
    p.setFont(font(24))
    p.setPen(MUTED)
    p.drawText(QRectF(W - MARGIN - 200, H - 100, 200, 50), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
               f"{number} / {total}")


def text(p: QPainter, rect: QRectF, value: str, size: int, color=TEXT, bold=False, align=Qt.AlignmentFlag.AlignLeft,
         family=FONT) -> float:
    """Draw wrapped text in *rect*; return the height used."""
    f = font(size, bold, family)
    p.setFont(f)
    p.setPen(color)
    flags = align | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
    bound = QFontMetricsF(f).boundingRect(rect, flags, value)
    p.drawText(rect, flags, value)
    return bound.height()


def kicker(p: QPainter, y: float, label: str, color: QColor) -> float:
    p.setFont(font(26, True))
    width = QFontMetricsF(p.font()).horizontalAdvance(label) + 40
    rect = QRectF(MARGIN, y, width, 50)
    path = QPainterPath()
    path.addRoundedRect(rect, 25, 25)
    p.fillPath(path, color)
    p.setPen(TEXT)
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
    return y + 50


def bullets(p: QPainter, y: float, items: list[str], color: QColor, size=34, spacing=26) -> float:
    for item in items:
        p.setBrush(color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(MARGIN + 10, y + size * 0.62), 8, 8)
        y += text(p, QRectF(MARGIN + 40, y, W - 2 * MARGIN - 40, 400), item, size) + spacing
    return y


def screenshot(p: QPainter, img: QImage, rect: QRectF, source: QRectF | None = None, radius=18):
    """Draw *img* (or its part *source*, in pixels) fitted in *rect*, with rounded corners and a shadow."""
    source = source or QRectF(0, 0, img.width(), img.height())
    scale = min(rect.width() / source.width(), rect.height() / source.height())
    size = QSizeF(source.width() * scale, source.height() * scale)
    target = QRectF(rect.x() + (rect.width() - size.width()) / 2, rect.y(), size.width(), size.height())
    for i, alpha in ((14, 40), (8, 60), (3, 90)):
        shadow = QPainterPath()
        shadow.addRoundedRect(target.adjusted(-i, -i + 10, i, i + 10), radius + i, radius + i)
        p.fillPath(shadow, QColor(0, 0, 0, alpha))
    clip = QPainterPath()
    clip.addRoundedRect(target, radius, radius)
    p.save()
    p.setClipPath(clip)
    p.drawImage(target, img, source)
    p.restore()
    p.setPen(QPen(QColor("#5a5e63"), 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(clip)
    return target.bottom()


def bubble(p: QPainter, rect: QRectF, value: str, fill: QColor, label: str, label_color: QColor) -> float:
    f = font(30)
    inner = rect.adjusted(36, 66, -36, 0)
    inner.setHeight(400)
    height = QFontMetricsF(f).boundingRect(inner, Qt.TextFlag.TextWordWrap, value).height() + 66 + 34
    frame = QRectF(rect.x(), rect.y(), rect.width(), height)
    path = QPainterPath()
    path.addRoundedRect(frame, 28, 28)
    p.fillPath(path, fill)
    text(p, QRectF(frame.x() + 36, frame.y() + 22, frame.width() - 72, 40), label, 24, label_color, bold=True)
    text(p, inner, value, 30)
    return frame.bottom()


def box(p: QPainter, rect: QRectF, title: str, subtitle: str, fill: QColor):
    path = QPainterPath()
    path.addRoundedRect(rect, 22, 22)
    p.fillPath(path, fill)
    text(p, rect.adjusted(20, 26, -20, 0), title, 32, bold=True, align=Qt.AlignmentFlag.AlignHCenter)
    text(p, rect.adjusted(20, 76, -20, 0), subtitle, 24, MUTED if fill == PANEL else TEXT,
         align=Qt.AlignmentFlag.AlignHCenter)


def arrow(p: QPainter, start: float, end: float, y: float, color: QColor):
    """Horizontal arrow from `start` to `end`, its head at `end`: left to right, or right to left."""
    direction = 1 if end >= start else -1
    p.setPen(QPen(color, 5))
    p.drawLine(QPointF(start, y), QPointF(end - 20 * direction, y))
    head = QPainterPath()
    head.moveTo(end, y)
    head.lineTo(end - 28 * direction, y - 16)
    head.lineTo(end - 28 * direction, y + 16)
    head.closeSubpath()
    p.fillPath(head, color)


def code(p: QPainter, rect: QRectF, lines: list[tuple[str, str]]) -> float:
    path = QPainterPath()
    path.addRoundedRect(rect, 22, 22)
    p.fillPath(path, PANEL)
    y = rect.y() + 34
    width = rect.width() - 68
    for command, comment in lines:
        # A command stays on one line: a long one is written smaller rather than wrapped over its comment.
        size = 27
        while size > 18 and QFontMetricsF(font(size, family=MONO)).horizontalAdvance(command) > width:
            size -= 1
        text(p, QRectF(rect.x() + 34, y + (27 - size), width, 50), command, size, LIGHT["green"], family=MONO)
        text(p, QRectF(rect.x() + 34, y + 40, rect.width() - 68, 50), comment, 22, MUTED)
        y += 98
    return rect.bottom()


def qr_code(p: QPainter, rect: QRectF, url: str):
    """Dark modules on a white rounded tile: phone cameras read a light background more reliably."""
    import segno  # only the LinkedIn selection needs it
    matrix = [list(row) for row in segno.make(url, error="m", micro=False).matrix_iter(scale=1, border=0)]
    quiet = 3  # modules of white margin around the code
    module = rect.width() / (len(matrix) + 2 * quiet)
    path = QPainterPath()
    path.addRoundedRect(rect, 18, 18)
    p.fillPath(path, QColor("white"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("black"))
    for row, modules in enumerate(matrix):
        for column, dark in enumerate(modules):
            if dark:
                # A slight overlap avoids hairlines between adjacent modules in the PDF viewers.
                p.drawRect(QRectF(rect.x() + (quiet + column) * module, rect.y() + (quiet + row) * module,
                                  module + 0.5, module + 0.5))


def title_block(p, y, kick, kick_color, title, subtitle=None, purpose=None, purpose_color=MUTED):
    """The kicker, then *purpose* (what a standard is for), the title and the subtitle."""
    y = kicker(p, y, kick, kick_color) + 34
    if purpose:
        y += text(p, QRectF(MARGIN, y, W - 2 * MARGIN, 300), purpose, 28, purpose_color) + 30
    y += text(p, QRectF(MARGIN, y, W - 2 * MARGIN, 300), title, 60, bold=True) + 26
    if subtitle:
        y += text(p, QRectF(MARGIN, y, W - 2 * MARGIN, 300), subtitle, 32, MUTED) + 40
    return y


# ── Slides ──────────────────────────────────────────────────────────────

def cover(p, n, total):
    background(p, BLUE, n, total)
    icon = image(RES / "icon.png")
    p.drawImage(QRectF((W - 300) / 2, 150, 300, 300), icon)
    logo = image(RES / "fmu_manipulation_toolbox.png")
    p.drawImage(QRectF((W - 860) / 2, 500, 860, 860 * logo.height() / logo.width()), logo)
    text(p, QRectF(MARGIN, 700, W - 2 * MARGIN, 120), f"Version {VERSION}", 104, LIGHT["blue"], bold=True,
         align=Qt.AlignmentFlag.AlignHCenter)
    text(p, QRectF(MARGIN + 40, 850, W - 2 * MARGIN - 80, 200),
         "The open-source toolbox to analyse, modify and combine FMUs", 38, TEXT, align=Qt.AlignmentFlag.AlignHCenter)
    chips = ("FMI 2.0 & 3.0", "SSP 1.0 & 2.0", "LS-BUS · LS-XCP · LS-REF")
    p.setFont(font(23, True))
    widths = [QFontMetricsF(p.font()).horizontalAdvance(c) + 44 for c in chips]
    x = (W - sum(widths) - 20 * (len(chips) - 1)) / 2
    for chip, width in zip(chips, widths, strict=True):
        rect = QRectF(x, 1060, width, 58)
        path = QPainterPath()
        path.addRoundedRect(rect, 29, 29)
        p.fillPath(path, QColor("#4b4e51"))
        p.setPen(TEXT)
        p.setFont(font(23, True))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, chip)
        x += width + 20
    text(p, QRectF(MARGIN, 1160, W - 2 * MARGIN, 60), "What's new  →", 30, MUTED, align=Qt.AlignmentFlag.AlignHCenter)


def tools(p, n, total):
    background(p, BLUE, n, total)
    y = title_block(p, 110, "THE TOOLBOX", BLUE, "Three tools, one toolbox",
                    "Graphical interfaces, command line and Python API and AI agents for FMI-2 and FMI-3 FMUs.")
    entries = (("fmutool.png", "FMU Tool", "summarise, check, rename or remove ports, compile sources, add remoting"),
               ("fmueditor.png", "FMU Editor", "edit names, descriptions and experiment settings"),
               ("fmucontainer.png", "FMU Container Builder", "combine FMUs into one FMU, graphically"))
    for icon, name, what in entries:
        p.drawImage(QRectF(MARGIN, y, 150, 150), image(RES / icon))
        text(p, QRectF(MARGIN + 190, y + 18, W - 2 * MARGIN - 190, 60), name, 38, bold=True)
        text(p, QRectF(MARGIN + 190, y + 72, W - 2 * MARGIN - 190, 120), what, 28, MUTED)
        y += 200
    y += 10
    bullets(p, y, ["CLI: fmutool, fmucontainer, fmusplit, datalog2pcap", "Python API for your own scripts and checkers",
                   "MCP server, fmutool-agent and agent skills"], LIGHT["blue"], size=30, spacing=18)


def dashed_frame(p: QPainter, rect: QRectF, color: QColor, label: str):
    """The frame of a container, with its name."""
    path = QPainterPath()
    path.addRoundedRect(rect, 30, 30)
    p.setPen(QPen(color, 4, Qt.PenStyle.DashLine))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    text(p, QRectF(rect.x() + 30, rect.y() + 24, 600, 50), label, 30, color, bold=True, family=MONO)


def both_ways(p: QPainter, x: float, top: float, bottom: float, color: QColor):
    """A vertical exchange: an arrow down and an arrow up, side by side."""
    for dx, start, end in ((-14, top, bottom), (14, bottom, top)):
        direction = 1 if end > start else -1
        p.setPen(QPen(color, 4))
        p.drawLine(QPointF(x + dx, start), QPointF(x + dx, end - direction * 16))
        head = QPainterPath()
        head.moveTo(x + dx, end)
        head.lineTo(x + dx - 11, end - direction * 22)
        head.lineTo(x + dx + 11, end - direction * 22)
        head.closeSubpath()
        p.fillPath(head, color)


def ls_bus(p, n, total):
    background(p, PURPLE, n, total)
    y = title_block(p, 110, "NEW · FMI-LS-BUS", PURPLE, "A whole network in one FMU",
                    "CAN, LIN, FlexRay and Ethernet: the nodes and the Bus Simulation simulated together in a "
                    "container.",
                    "The FMI standard that lets FMUs exchange network frames over a simulated bus, not only signals.", LIGHT["purple"])
    outer = QRectF(MARGIN, y + 10, W - 2 * MARGIN, 420)
    dashed_frame(p, outer, LIGHT["purple"], "network.fmu")
    gap = 40
    width = (outer.width() - 2 * 30 - 2 * gap) / 3
    top = outer.y() + 90
    for rank in range(3):
        left = outer.x() + 30 + rank * (width + gap)
        box(p, QRectF(left, top, width, 120), f"Node {rank + 1}", "ECU model", BLUE)
        both_ways(p, left + width / 2, top + 128, top + 192, LIGHT["purple"])
    box(p, QRectF(outer.x() + 30, top + 200, outer.width() - 60, 110), "Bus Simulation",
        "CAN · LIN · FlexRay · Ethernet", PURPLE)
    y = outer.bottom() + 50
    bullets(p, y, ["Up to FMI-LS-BUS 1.3.0-rc.1, every time-based clock",
                   "Datalog → PCAPNG for Wireshark",
                   "fmutool -check applies the LS-BUS rules"], LIGHT["purple"], size=31, spacing=16)


def ls_xcp(p, n, total):
    background(p, PURPLE, n, total)
    y = title_block(p, 110, "NEW · FMI-LS-XCP", PURPLE, "Measure and calibrate inside a container",
                    "Your testing and tuning software can connect directly to each virtual component inside "
                    "the simulation.", "Thanks to industry-standard compatibility, you can measure and adjust "
                    "these simulated components just as if they were real hardware.", LIGHT["purple"])
    top = y + 10
    tool = QRectF(MARGIN, top + 115, 260, 170)
    box(p, tool, "MCD tool", "XCP master", PANEL)
    outer = QRectF(MARGIN + 380, top, W - 2 * MARGIN - 380, 400)
    dashed_frame(p, outer, LIGHT["purple"], "container.fmu")
    for rank, (name, port) in enumerate((("engine.fmu", "XCP :5555 · A2L"), ("gearbox.fmu", "XCP :5556 · A2L"))):
        rect = QRectF(outer.x() + 30, outer.y() + 90 + rank * 150, outer.width() - 60, 125)
        box(p, rect, name, port, BLUE)
        middle = rect.y() + 62
        p.setPen(QPen(LIGHT["purple"], 4))
        p.drawLine(QPointF(tool.right() + 10, tool.center().y()), QPointF(tool.right() + 60, middle))
        arrow(p, tool.right() + 60, rect.left() - 10, middle, LIGHT["purple"])
    y = outer.bottom() + 50
    bullets(p, y, ["Manifest and A2L files provided by the container",
                   "Configuration exposed as <fmu id>.<variable>",
                   "fmutool -check validates manifest, A2L and roles"], LIGHT["purple"], size=31, spacing=16)


def ls_ref(p, n, total):
    background(p, GREEN, n, total)
    y = title_block(p, 110, "NEW · FMI-LS-REF", GREEN, "Check the results, not only the XML",
                    "fmutool -check replays the experiments shipped in the FMU and compares its outputs with the "
                    "references.",
                    "The FMI standard for FMUs that ship reference experiments and their expected results.",
                    LIGHT["green"])
    plot = QRectF(MARGIN, y + 10, W - 2 * MARGIN, 270)
    path = QPainterPath()
    path.addRoundedRect(plot, 22, 22)
    p.fillPath(path, PANEL)
    # A damped oscillation: the reference as a line, the replay as dots on it.
    import math
    left, right = plot.x() + 50, plot.right() - 50
    middle, amplitude = plot.y() + plot.height() / 2 + 10, plot.height() * 0.36

    def value(t):
        return middle - amplitude * math.exp(-2.2 * t) * math.cos(14 * t)
    curve = QPainterPath()
    for i in range(201):
        t = i / 200
        point = QPointF(left + t * (right - left), value(t))
        curve.moveTo(point) if i == 0 else curve.lineTo(point)
    p.setPen(QPen(MUTED, 4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(curve)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(LIGHT["green"])
    for i in range(0, 41):
        t = i / 40
        p.drawEllipse(QPointF(left + t * (right - left), value(t)), 7, 7)
    text(p, QRectF(plot.right() - 330, plot.y() + 20, 300, 40), "— reference", 24, MUTED,
         align=Qt.AlignmentFlag.AlignRight)
    text(p, QRectF(plot.right() - 330, plot.y() + 56, 300, 40), "●  replay", 24, LIGHT["green"],
         align=Qt.AlignmentFlag.AlignRight)
    y = code(p, QRectF(MARGIN, plot.bottom() + 36, W - 2 * MARGIN, 140),
             [("fmutool -input model.fmu -check", "each experiment replayed in its own process")]) + 46
    bullets(p, y, ["Tolerances (relative and absolute) can be tuned.",
                   "The result files of the Reference FMUs too"], LIGHT["green"], size=30, spacing=14)


def ssp(p, n, total):
    background(p, ORANGE, n, total)
    y = title_block(p, 110, "NOW STABLE · SSP", ORANGE, "SSP in, SSP out",
                    "Read and write SSP 2.0 and 1.0 systems: the file comes back as the same container.")
    top = y + 30
    width = (W - 2 * MARGIN - 2 * 90) / 3
    ssd = QRectF(MARGIN, top, width, 170)
    assembly = QRectF(MARGIN + width + 90, top, width, 170)
    fmu = QRectF(MARGIN + 2 * (width + 90), top, width, 170)
    box(p, ssd, "system.ssp", "SSP 1.0 or 2.0", ORANGE)
    box(p, assembly, "Assembly", "GUI, CLI, API", PANEL)
    box(p, fmu, "container", "FMU 2.0 or 3.0", GREEN)
    arrow(p, ssd.right() + 10, assembly.left() - 10, top + 55, LIGHT["orange"])
    arrow(p, assembly.left() - 10, ssd.right() + 10, top + 115, LIGHT["orange"])
    arrow(p, assembly.right() + 10, fmu.left() - 10, top + 85, LIGHT["green"])
    text(p, QRectF(ssd.right(), top + 6, 90, 40), "read", 20, MUTED, align=Qt.AlignmentFlag.AlignHCenter)
    text(p, QRectF(ssd.right(), top + 126, 90, 40), "write", 20, MUTED, align=Qt.AlignmentFlag.AlignHCenter)
    text(p, QRectF(assembly.right(), top + 104, 90, 40), "build", 20, MUTED, align=Qt.AlignmentFlag.AlignHCenter)
    y = top + 250
    bullets(p, y, ["Parameter bindings, geometry, units, start and stop times",
                   "Validated against the SSP 2.0.1 schema",
                   "What the container cannot honour is refused, never ignored",
                   "Architecture wires: sketch the dependencies before the ports exist"],
            LIGHT["orange"], size=31, spacing=22)


def skills(p, n, total):
    background(p, PURPLE, n, total)
    y = title_block(p, 110, "NEW · AI AGENTS", PURPLE, "Agent skills for Claude Code",
                    "Three skills drive the toolbox: fmu-inspect, fmu-edit and fmu-container.")
    y = code(p, QRectF(MARGIN, y, W - 2 * MARGIN, 2 * 98 + 40), [
        ("/plugin marketplace add grouperenault/fmu_manipulation_toolbox", "the repository is a plugin marketplace"),
        ("/plugin install fmu-manipulation-toolbox@fmutool", "the skills, ready to use"),
    ]) + 40
    y = bubble(p, QRectF(MARGIN + 120, y, W - 2 * MARGIN - 120, 0),
               "Remove the fixed parameters of model.fmu, then rename its outputs from names.csv.",
               BLUE, "YOU", TEXT) + 26
    bubble(p, QRectF(MARGIN, y, W - 2 * MARGIN - 120, 0),
           "Done: model-clean.fmu written, and checked. Two names of the CSV file are not in the FMU.",
           PANEL, "AGENT", LIGHT["purple"])


def agent_cli(p, n, total):
    background(p, PURPLE, n, total)
    y = title_block(p, 110, "NEW · AI AGENTS", PURPLE, "Any agent that runs commands",
                    "fmutool-agent: the tools of the MCP server as a JSON command line. No MCP client needed.")
    y = code(p, QRectF(MARGIN, y, W - 2 * MARGIN, 3 * 98 + 40), [
        ("fmutool-agent list-tools", "the tools, and the version of the toolbox"),
        ("fmutool-agent describe_port --args '{…}'", "same arguments, same results as the MCP server"),
        ("fmutool-agent save_as_fmu --state a.json", "the assembly is kept between calls"),
    ]) + 60
    bullets(p, y, ["Assembly files in the AI Assistant: JSON, CSV and SSP",
                   "New tools: describe_port, inspect_ssp",
                   "Filters by type and variability"], LIGHT["purple"], size=31, spacing=16)


def install(p, n, total):
    background(p, BLUE, n, total)
    y = title_block(p, 110, "PACKAGING", BLUE, "Install only what you need",
                    "Python 3.10 to 3.14, on Windows, Linux and macOS.")
    code(p, QRectF(MARGIN, y, W - 2 * MARGIN, 4 * 98 + 40), [
        ("pip install fmu-manipulation-toolbox", "command line, Python API, fmutool-agent"),
        ('pip install "fmu-manipulation-toolbox[gui]"', "+ graphical interfaces"),
        ('pip install "fmu-manipulation-toolbox[mcp]"', "+ AI Assistant (MCP server)"),
        ('pip install "fmu-manipulation-toolbox[all]"', "everything"),
    ])
    bullets(p, y + 4 * 98 + 100, ["Wheels include the native binaries (container, remoting)",
                                  f"The agent skills need {VERSION} or later"],
            LIGHT["blue"], size=30, spacing=18)


def get_it(p, n, total):
    background(p, GREEN, n, total)
    icon = image(RES / "icon.png")
    p.drawImage(QRectF((W - 240) / 2, 150, 240, 240), icon)
    text(p, QRectF(MARGIN, 440, W - 2 * MARGIN, 200), f"Try {VERSION} and tell us what you think", 60, bold=True,
         align=Qt.AlignmentFlag.AlignHCenter)
    y = 640
    for label, value in (("Source code", "github.com/grouperenault/fmu_manipulation_toolbox"),
                         ("Documentation", "grouperenault.github.io/fmu_manipulation_toolbox"),
                         ("Package", "pypi.org/project/fmu-manipulation-toolbox")):
        text(p, QRectF(MARGIN, y, W - 2 * MARGIN, 50), label, 28, MUTED, align=Qt.AlignmentFlag.AlignHCenter)
        text(p, QRectF(MARGIN - 20, y + 44, W - 2 * MARGIN + 40, 60), value, 31, LIGHT["green"], bold=True,
             align=Qt.AlignmentFlag.AlignHCenter)
        y += 140
    text(p, QRectF(MARGIN, y + 20, W - 2 * MARGIN, 120), "Open source · issues, ideas and stars welcome", 30,
         TEXT, align=Qt.AlignmentFlag.AlignHCenter)


def get_it_qr(p, n, total):
    """The call to action of the LinkedIn post: a QR code to the documentation, links in a PDF being hard to follow."""
    background(p, GREEN, n, total)
    icon = image(RES / "icon.png")
    p.drawImage(QRectF((W - 180) / 2, 110, 180, 180), icon)
    text(p, QRectF(MARGIN, 330, W - 2 * MARGIN, 200), f"Try {VERSION} and tell us what you think", 60, bold=True,
         align=Qt.AlignmentFlag.AlignHCenter)
    text(p, QRectF(MARGIN, 520, W - 2 * MARGIN, 50), "Scan for the documentation", 30, MUTED,
         align=Qt.AlignmentFlag.AlignHCenter)
    size = 420
    qr_code(p, QRectF((W - size) / 2, 585, size, size), DOC_URL)
    text(p, QRectF(MARGIN - 20, 1030, W - 2 * MARGIN + 40, 60), DOC_URL.removeprefix("https://").rstrip("/"), 31,
         LIGHT["green"], bold=True, align=Qt.AlignmentFlag.AlignHCenter)
    text(p, QRectF(MARGIN, 1110, W - 2 * MARGIN, 120), "Open source · issues, ideas and stars welcome", 30,
         TEXT, align=Qt.AlignmentFlag.AlignHCenter)


SLIDES = (cover, tools, ls_bus, ls_xcp, ls_ref, ssp, skills, agent_cli, install, get_it)
# A LinkedIn carousel is read in a few swipes: one new feature per slide, between the cover and the call to action.
LINKEDIN_SLIDES = (cover, ls_bus, ls_xcp, ls_ref, ssp, skills, get_it_qr)


def main():
    parser = argparse.ArgumentParser(
        description=f"Make the carousel announcing the FMU Manipulation Toolbox {VERSION}.")
    parser.add_argument("--out", required=True, type=Path, metavar="DIR",
                        help="directory receiving the PDF, the PNG and the WebP files")
    parser.add_argument("--linkedin", action="store_true",
                        help="only the short selection of the LinkedIn post, without the WebP files")
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    slides = LINKEDIN_SLIDES if args.linkedin else SLIDES

    app = QGuiApplication(sys.argv[:1])
    pdf = QPdfWriter(str(out / f"carousel-fmu-manipulation-toolbox-{VERSION}.pdf"))
    pdf.setResolution(72)
    pdf.setPageLayout(QPageLayout(QPageSize(QSizeF(W, H), QPageSize.Unit.Point), QPageLayout.Orientation.Portrait,
                                  QMarginsF(0, 0, 0, 0)))
    pdf.setTitle(f"FMU Manipulation Toolbox {VERSION}")
    pdf_painter = QPainter(pdf)
    pdf_painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    for number, slide in enumerate(slides, start=1):
        if number > 1:
            pdf.newPage()
        slide(pdf_painter, number, len(slides))
        png = QImage(W, H, QImage.Format.Format_ARGB32)
        painter = QPainter(png)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                               | QPainter.RenderHint.TextAntialiasing)
        slide(painter, number, len(slides))
        painter.end()
        png.save(str(out / f"slide-{number:02}.png"))
        if not args.linkedin and not png.save(str(out / f"slide-{number:02}.webp"), "WEBP", WEBP_QUALITY):
            raise RuntimeError("the webp image format plugin of Qt is missing")
    pdf_painter.end()
    app.processEvents()
    print(f"{len(slides)} slides written into {out}")


if __name__ == "__main__":
    main()
