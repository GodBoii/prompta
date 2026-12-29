"""Prompta result layout: collapsible blocks, chip flow, labels and target constants."""

from __future__ import annotations

import re
from html import escape


from PyQt6.QtCore import QPoint, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import (
    QLabel,
    QLayout,
    QPushButton,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


GENERAL_TARGET = "general"
CONTROL_HEIGHT = 28
BLOCK_GAP = 28  # air between the result blocks: prompt, understood, why
SUBSECTION_GAP = 14  # air above each subsection inside "How this prompt was built"
ACTION_HEIGHT = 34
# Routine pipeline notes, present on most results; they stay in the folded details and are not counted.
NOTE_PREFIXES = ("General ", "High stakes:", "Low stakes:", "Prompt-injection guard added")


def split_warnings(warnings: list[str]) -> tuple[list[str], list[str]]:
    """(actionable warnings shown under the prompt, routine notes kept in the details)."""
    unique = list(dict.fromkeys(warnings))
    notes = [w for w in unique if w.startswith(NOTE_PREFIXES)]
    return [w for w in unique if w not in notes], notes


def find_layout(layout: QLayout, widget: QWidget) -> QLayout | None:
    """The layout that directly holds `widget`, searched recursively from `layout`."""
    if layout.indexOf(widget) >= 0:
        return layout
    for i in range(layout.count()):
        child = layout.itemAt(i).layout()
        if child is not None and (found := find_layout(child, widget)) is not None:
            return found
    return None


TAB_ACCENT = QColor("#f4ca38")
TAB_BAR_GAP = 4  # air between the text and its underline


def spaced_capitals(widget: QWidget) -> None:
    """Draws `widget`'s text in capitals with 2px tracking (the header's mode tabs, the Settings tabs).
    The text itself stays as written, so screen readers say "Prompt", not P-R-O-M-P-T."""
    widget.ensurePolished()  # the stylesheet's font size first, or polishing later would reset the font
    font = widget.font()
    font.setCapitalization(QFont.Capitalization.AllUppercase)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
    widget.setFont(font)


def paint_tab_underline(widget: QWidget, area: QRect, text: str) -> None:
    """A straight 2px yellow bar with round ends under `text`, centred in `area`: the chosen tab's mark,
    the same in the header's mode switch and in the prompt's variant tabs."""
    bold = QFont(widget.font())
    bold.setWeight(QFont.Weight.DemiBold)
    metrics = QFontMetrics(bold)
    width = metrics.horizontalAdvance(text)
    # Letter spacing also follows the last letter: the word ends that much earlier than its advance.
    trailing = bold.letterSpacing() if bold.letterSpacingType() == QFont.SpacingType.AbsoluteSpacing else 0
    left = area.center().x() + 1 - width / 2
    top = area.center().y() + (metrics.ascent() - metrics.descent()) / 2 + metrics.descent() + TAB_BAR_GAP - 1
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(TAB_ACCENT)
    painter.drawRoundedRect(QRectF(left, top, width - trailing, 2), 1, 1)
    painter.end()


class UnderlineTabBar(QTabBar):
    """Tabs whose chosen one is underlined instead of filled. `gap_right`: the stylesheet's right margin
    on each tab, left out so the bar centres on the word."""

    def __init__(self, gap_right: int = 0) -> None:
        super().__init__()
        self.gap_right = gap_right

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        index = self.currentIndex()
        if index >= 0:
            paint_tab_underline(self, self.tabRect(index).adjusted(0, 0, -self.gap_right, 0), self.tabText(index))


class UnderlineTab(QPushButton):
    """A checkable word in the header's mode switch; underlined while chosen."""

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.isChecked():
            paint_tab_underline(self, self.rect(), self.text())


class Disclosure(QWidget):
    """A ▸/▾ toggle with collapsible content below it."""

    def __init__(self, title: str, expanded: bool = False, field_label: bool = False, collapsible: bool = True) -> None:
        super().__init__()
        self._title = title
        self._field_label = field_label
        self._collapsible = collapsible
        expanded = expanded or not collapsible
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.button = QToolButton()
        self.button.setObjectName("disclosure")
        self.button.setProperty("field", field_label)
        self.button.setCheckable(True)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.button.toggled.connect(self._toggle)
        if not collapsible:  # a plain section heading: always open, nothing to click
            self.button.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.button.unsetCursor()
        box.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(8)
        box.addWidget(self.body)
        self.button.setChecked(expanded)
        self._toggle(expanded)

    def title(self) -> str:
        return self._title

    def _toggle(self, expanded: bool) -> None:
        title = self._title.upper() if self._field_label else self._title
        self.button.setText(f"{'▾' if expanded else '▸'}  {title}" if self._collapsible else title)
        self.body.setVisible(expanded)


class FlowLayout(QLayout):
    """Left-to-right rows that wrap: chips never get squeezed into two-line pills. Hidden widgets take no room."""

    def __init__(self, spacing: int = 6, line_spacing: int = 8) -> None:
        super().__init__()
        self._items: list = []
        self.line_spacing = line_spacing  # air between wrapped rows
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect, apply: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        gap = self.spacing()
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if x > rect.x() and x + hint.width() > rect.right() + 1:
                x, y, line = rect.x(), y + line + self.line_spacing, 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + gap
            line = max(line, hint.height())
        return y + line - rect.y()


def chip_label(text: str, tooltip: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("chip")
    if tooltip:
        label.setToolTip(tooltip)
    return label


def spec_text(config: dict) -> tuple[str, str]:
    """Run settings as one quiet line plus hover text: 'Recommended: temp 0.3 · top_p 0.95 · max 1024'."""
    value = lambda key: config.get(key) if config.get(key) is not None else "default"
    max_tokens = str(value("max_tokens"))
    short, _, tail = max_tokens.partition(" (")
    tooltip = " ".join(
        part for part in (f"max_tokens: {max_tokens}." if tail else "", config.get("rationale", "")) if part
    )
    return f"Recommended: temp {value('temperature')} · top_p {value('top_p')} · max {short.lower()}", tooltip


def note_chip(note: str) -> QLabel:
    """A pipeline note as a short chip (text before the colon), full text on hover."""
    head = re.split(r":|\.\s", note, maxsplit=1)[0].strip()  # "K3.1" keeps its dot
    return chip_label(head if len(head) <= 48 else head[:46] + "…", note)


def muted_label(text: str, name: str = "muted") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def keyed_label(key: str, text: str, stacked: bool = False) -> QLabel:
    """Body text led by a quiet key: "Format  Markdown table"; a list goes under its key."""
    body = escape(text).replace("\n", "<br>")
    label = QLabel(f'<span style="color:#74694f">{escape(key)}</span>' + ("<br>" if stacked else "&nbsp;&nbsp;") + body)
    label.setObjectName("keyed")
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label
