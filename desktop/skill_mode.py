"""Prompt / Skill / Project / Agent switch and the "Works in" picker shown in Skill mode.

Skill mode writes a SKILL.md (pipeline/skill.ts), Project mode an agent instruction file
(pipeline/instructions.ts, picker in instructions_mode.py) and Agent mode a subagent
(pipeline/agent.ts, picker in agent_mode.py) instead of a prompt; the prompt controls
(Written for, Runs in, Technique) do not apply to them and are hidden by the window.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from controls import Dropdown
from result_view import CONTROL_HEIGHT, UnderlineTab, spaced_capitals
from settings_ui import field_label

PROMPT_MODE = "prompt"
SKILL_MODE = "skill"
INSTRUCTIONS_MODE = "instructions"
AGENT_MODE = "agent"
MODES = (PROMPT_MODE, INSTRUCTIONS_MODE, SKILL_MODE, AGENT_MODE)


class ModeSwitch(QFrame):
    """Four tabs in the header: Prompt, Project, Skill and Subagent, drawn as plain words (the
    chosen one dark, bold and underlined), with no tooltips. `changed(mode)` fires on every switch."""

    changed = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("modeTabs")  # plain words, not the variant switch's pills (app.qss)
        self.setAccessibleName("What to build")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self.buttons = QButtonGroup(self)
        self.buttons.setExclusive(True)
        self._by_mode: dict[str, QPushButton] = {}
        segments = [
            (PROMPT_MODE, "Prompt"),
            (INSTRUCTIONS_MODE, "Project"),
            (SKILL_MODE, "Skill"),
            (AGENT_MODE, "Subagent"),
        ]
        for index, (mode, label) in enumerate(segments):
            button = UnderlineTab(label)
            button.setObjectName("modeTab")
            button.setCheckable(True)
            button.setFixedHeight(24)
            spaced_capitals(button)  # after the stylesheet's font size, before it is measured
            # Wide enough for the bold face, so the row does not shift when a tab is chosen.
            bold = button.font()
            bold.setWeight(QFont.Weight.DemiBold)
            button.setFixedWidth(QFontMetrics(bold).horizontalAdvance(label) + 4)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.toggled.connect(lambda on, m=mode: self._on_toggled(m, on))
            self.buttons.addButton(button, index)
            self._by_mode[mode] = button
            row.addWidget(button)
        self._by_mode[PROMPT_MODE].setChecked(True)

    def _on_toggled(self, mode: str, on: bool) -> None:
        if on:
            self.changed.emit(mode)

    def mode(self) -> str:
        return next((mode for mode, button in self._by_mode.items() if button.isChecked()), PROMPT_MODE)

    def set_mode(self, mode: str) -> None:
        self._by_mode[mode if mode in self._by_mode else PROMPT_MODE].setChecked(True)


WRITE_TASK = "write"
CHECK_TASK = "check"
AUTO_SURFACE = "auto"
SURFACE_ITEMS = [
    {
        "key": "portable",
        "label": "Claude apps, API and Claude Code",
        "hint": "Standard keys only: name, description, license, …",
    },
    {
        "key": "claudeCode",
        "label": "Claude Code only",
        "hint": "Also when_to_use, paths, context: fork, …",
    },
]
AUTO_ITEM = {"key": AUTO_SURFACE, "label": "As its frontmatter says", "hint": "Claude Code keys mean Claude Code only"}


class SurfaceSelector(QWidget):
    """What to do in Skill mode, write a new skill or check an existing one (`taskChanged(task)`), and where the
    skill must work: portable (six standard keys) or Claude Code (its extensions allowed). A check can also read
    the surface from the skill's own frontmatter."""

    taskChanged = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(field_label("Task"))
        self.task_picker = Dropdown("Write a skill", popup_width=320)
        self.task_picker.setAccessibleName("Write a new skill or check an existing one")
        self.task_picker.set_items(
            [
                {"key": WRITE_TASK, "label": "Write a skill", "hint": "A new SKILL.md from your request"},
                {
                    "key": CHECK_TASK,
                    "label": "Check a skill",
                    "hint": "Paste a SKILL.md or drop its folder: what breaks the official rules",
                },
            ],
            keep=WRITE_TASK,
        )
        self.task_picker.ensurePolished()
        self.task_picker.setFixedHeight(CONTROL_HEIGHT)
        self.task_picker.changed.connect(self._on_task)
        layout.addWidget(self.task_picker)
        layout.addSpacing(8)
        layout.addWidget(field_label("Works in"))
        self.picker = Dropdown("Claude apps, API and Claude Code", popup_width=320)
        self.picker.setAccessibleName("Where the skill will work")
        self.picker.setToolTip("Decides which frontmatter keys the skill may use.")
        self.picker.set_items(SURFACE_ITEMS, keep="portable")
        self.picker.ensurePolished()  # its own stylesheet would reset the height when polished later
        self.picker.setFixedHeight(CONTROL_HEIGHT)
        layout.addWidget(self.picker)

    def task(self) -> str:
        return self.task_picker.current_key() or WRITE_TASK

    def set_task(self, task: str) -> None:
        self.task_picker.set_current(task if task in (WRITE_TASK, CHECK_TASK) else WRITE_TASK)
        self._on_task(self.task())

    def _on_task(self, task: str) -> None:
        """A check offers "as its frontmatter says" and starts on it; writing has no file to read it from."""
        checking = task == CHECK_TASK
        items = [AUTO_ITEM, *SURFACE_ITEMS] if checking else SURFACE_ITEMS
        if self.picker.item_keys() != [i["key"] for i in items]:
            current = self.surface()
            self.picker.set_items(items)
            self.picker.set_current(AUTO_SURFACE if checking else (current if current != AUTO_SURFACE else "portable"))
        self.taskChanged.emit(task)

    def surface(self) -> str:
        """portable or claudeCode; "auto" only while checking."""
        return self.picker.current_key() or "portable"

    def set_surface(self, surface: str) -> None:
        known = self.picker.item_keys()
        self.picker.set_current(surface if surface in known else "portable")
