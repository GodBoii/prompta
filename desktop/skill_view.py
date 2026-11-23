"""The result area in Skill mode: the SKILL.md and the files that ship with it (both editable), its check, the test
tasks and their with/without run, the rules it was written from, and saving it as a folder, a zip for claude.ai, a
Claude Code plugin, or an install for the agents on this Mac."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QLabel, QMessageBox, QVBoxLayout, QWidget

from document_view import DocumentView
from result_view import Disclosure, muted_label
from settings_ui import text_link
from skill_files import eval_files, extra_files, install_skill, plan_install, plugin_skill, save_skill, zip_skill
from widgets import PromptEdit

__all__ = ["SkillView", "evals_block", "save_skill", "tests_block"]

SURFACE_LABELS = {"portable": "Claude apps, API and Claude Code", "claudeCode": "Claude Code only"}


def _selectable(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def eval_tasks(tests: object) -> list[dict]:
    """The test tasks a run gave: each with a request and at least one expectation."""
    if not isinstance(tests, dict):
        return []
    return [
        t
        for t in tests.get("tasks") or []
        if isinstance(t, dict) and isinstance(t.get("prompt"), str) and t.get("expectations")
    ]


def tests_block(tests: object) -> QWidget | None:
    """Requests to try the skill with in a new chat: the ones that should load it, then near misses that should not,
    then the test tasks. None when the run gave none."""
    if not isinstance(tests, dict):
        return None
    trigger = [t for t in tests.get("trigger") or [] if isinstance(t, str) and t.strip()]
    skip = [t for t in tests.get("skip") or [] if isinstance(t, str) and t.strip()]
    tasks = [t["prompt"] for t in eval_tasks(tests)]
    if not trigger and not skip and not tasks:
        return None
    title = f"Try it: {len(trigger)} requests should load it, {len(skip)} should not"
    if tasks:
        title += f", {len(tasks)} test task{'s' if len(tasks) != 1 else ''} (saved to evals/)"
    block = Disclosure(title)
    for mark, items in (("✓", trigger), ("✗", skip), ("▸", tasks)):
        for text in items:
            block.body_layout.addWidget(_selectable(f"{mark}  {text}"))
    return block


def evals_block(result: object) -> QWidget | None:
    """The with/without run: the score of each side, then each task's expectations with both verdicts."""
    if not isinstance(result, dict) or not isinstance(result.get("summary"), dict):
        return None
    summary = result["summary"]
    with_skill, without = summary.get("withSkill") or {}, summary.get("withoutSkill") or {}
    title = (
        f"Test tasks: {with_skill.get('passed', 0)} of {with_skill.get('total', 0)} expectations pass with the skill, "
        f"{without.get('passed', 0)} of {without.get('total', 0)} without it"
    )
    block = Disclosure(title)
    for run in result.get("runs") or []:
        if not isinstance(run, dict):
            continue
        block.body_layout.addWidget(_selectable(f"▸  {run.get('prompt', '')}"))
        sides = [
            (run.get("withSkill") or {}).get("results") or [],
            (run.get("withoutSkill") or {}).get("results") or [],
        ]
        for i, item in enumerate(sides[0]):
            other = sides[1][i] if i < len(sides[1]) else {}
            marks = f"{'✓' if item.get('passed') else '✗'} with · {'✓' if other.get('passed') else '✗'} without"
            line = _selectable(f"    {marks}  {item.get('text', '')}")
            line.setToolTip(f"With: {item.get('evidence', '')}\nWithout: {other.get('evidence', '')}")
            block.body_layout.addWidget(line)
    block.body_layout.addWidget(
        muted_label("One run per side on the model in Settings; the skill's scripts are not run here.")
    )
    return block


class SkillView(DocumentView):
    """`fileEdited(variant, text)`: a shipped file was edited; variant 1 is the first file in path order.
    `evalsRequested(request)`: run the test tasks on the SKILL.md and files as edited."""

    SLOGAN = "THOUGHTS IN. SKILLS OUT."
    fileEdited = pyqtSignal(int, str)
    evalsRequested = pyqtSignal(dict)

    def render_skill(self, payload: dict, source_thoughts: str | None = None) -> None:
        check = payload.get("check") or {}
        surface = SURFACE_LABELS.get(payload.get("surface", ""), "")
        state = "Valid" if check.get("valid") else "Not valid"
        reviewed = " · reviewed" if payload.get("reviewed") else ""
        repaired = " · fixed after the first check" if payload.get("repaired") else ""
        # The view's own copy: edits go here and to history, never into the payload the history entry holds.
        self.file_texts = dict(sorted(extra_files(payload).items()))
        evals, holder = self._evals_area(payload)
        extras = [w for w in (self._files_block(), tests_block(payload.get("tests")), evals) if w]
        self.render_document(
            payload,
            title=payload.get("name") or "SKILL.md",
            status=f"{state} · works in {surface}{reviewed}{repaired}",
            text=payload.get("skill", ""),
            file_label="SKILL.md",
            save_label="Save as folder…",
            save_tip="Creates <folder>/<name>/ with SKILL.md, its files and evals/: the folder is named like the skill",
            on_save=self.save,
            more_actions=[
                ("Save as zip…", "A zip to upload in claude.ai, Settings → Capabilities → Skills", self.save_zip),
                (
                    "Save as plugin…",
                    "A Claude Code plugin folder with its own marketplace, ready to install",
                    self.save_plugin,
                ),
                (
                    "Install for agents",
                    "Puts the skill in ~/.agents/skills and links it into each agent's skills folder",
                    self.install,
                ),
            ],
            source_thoughts=source_thoughts,
            extras=extras,
        )
        self.evals_holder = holder  # after render_document: its clear() forgets the last skill's holder
        self.show_evals(payload.get("evalRun"))

    def _files_block(self) -> QWidget | None:
        """Each file that ships next to SKILL.md, editable like SKILL.md itself."""
        if not self.file_texts:
            return None
        count = len(self.file_texts)
        block = Disclosure(f"{count} file{'s' if count != 1 else ''} ship{'' if count != 1 else 's'} with it")
        for variant, (path, text) in enumerate(self.file_texts.items(), 1):
            block.body_layout.addWidget(muted_label(path))
            editor = PromptEdit(text, self)
            editor.setAccessibleName(path)
            editor.copy_button.setToolTip(f"Copy {path}")
            editor.fit_to_content()
            editor.textChanged.connect(lambda e=editor, p=path, v=variant: self._file_edited(p, v, e.toPlainText()))
            block.body_layout.addWidget(editor)
        return block

    def _file_edited(self, path: str, variant: int, text: str) -> None:
        self.file_texts[path] = text
        self.fileEdited.emit(variant, text)

    def _evals_area(self, payload: dict) -> tuple[QWidget | None, QVBoxLayout | None]:
        """The Run link and the layout the run's results go in; (None, None) when the skill has no test tasks."""
        if not eval_tasks(payload.get("tests")):
            return None, None
        area = QWidget()
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        run = text_link("Run test tasks with and without the skill")
        run.setToolTip("Each task runs twice on the model in Settings, then a grader checks every expectation")
        run.clicked.connect(lambda: self.evalsRequested.emit(self.evals_request()))
        layout.addWidget(run, 0, Qt.AlignmentFlag.AlignLeft)
        holder = QVBoxLayout()
        holder.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(holder)
        return area, holder

    def evals_request(self) -> dict:
        return {
            "skill": self.editor.toPlainText() if self.editor else self.payload.get("skill", ""),
            "files": dict(self.file_texts),
            "tasks": eval_tasks(self.payload.get("tests")),
        }

    def show_evals(self, result: object) -> None:
        """Puts a run's results under the Run link, in place of the last ones."""
        holder: QVBoxLayout | None = getattr(self, "evals_holder", None)
        if holder is None:
            return
        while holder.count():
            item = holder.takeAt(0)
            if widget := item.widget():
                widget.hide()
                widget.deleteLater()
        block = evals_block(result)
        if block is not None:
            holder.addWidget(block)

    def clear(self) -> None:
        self.evals_holder = None
        super().clear()

    def _skill(self) -> tuple[str, str, dict[str, str]] | None:
        """Name, the SKILL.md and its files as edited; None before a skill is shown."""
        name = self.payload.get("name") or ""
        if not name or self.editor is None:
            return None
        return name, self.editor.toPlainText(), dict(self.file_texts)

    def _with_evals(self, name: str, files: dict[str, str]) -> dict[str, str]:
        return {**files, **eval_files(name, self.payload.get("tests"))}

    def save(self) -> None:
        skill = self._skill()
        if skill is None:
            return
        name, text, files = skill
        folder = QFileDialog.getExistingDirectory(self, "Choose where to create the skill folder")
        if not folder:
            return
        target = Path(folder) / name
        if target.exists():
            answer = QMessageBox.question(self, "Replace the skill?", f"{target} already exists. Replace its files?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        save_skill(Path(folder), name, text, self._with_evals(name, files))

    def save_zip(self) -> None:
        skill = self._skill()
        if skill is None:
            return
        name, text, files = skill
        path, _ = QFileDialog.getSaveFileName(self, "Save the skill as a zip", f"{name}.zip", "Zip (*.zip)")
        if path:  # the dialog has already asked before replacing a file
            zip_skill(Path(path), name, text, self._with_evals(name, files))

    def save_plugin(self) -> None:
        skill = self._skill()
        if skill is None:
            return
        name, text, files = skill
        folder = QFileDialog.getExistingDirectory(self, "Choose where to create the plugin folder")
        if not folder:
            return
        target = Path(folder) / f"{name}-plugin"
        if target.exists():
            answer = QMessageBox.question(self, "Replace the plugin?", f"{target} already exists. Replace its files?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        plugin_skill(Path(folder), name, self.payload.get("description") or "", text, self._with_evals(name, files))

    def install(self, home: Path | None = None) -> None:
        skill = self._skill()
        if skill is None:
            return
        name, text, files = skill
        home = home or Path.home()
        plan = plan_install(name, home)
        where = "\n".join(f"  {link.parent}" for link in plan.links) or "  (no agent skills folders found)"
        message = f"Writes {plan.shared} and links it into:\n{where}"
        if plan.conflicts:
            moved = "\n".join(f"  {p}" for p in plan.conflicts)
            message += f"\n\nAlready there, moved to ~/.agents/skills-backup:\n{moved}"
        answer = QMessageBox.question(self, f"Install {name}?", message)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            done = install_skill(name, text, self._with_evals(name, files), home)
        except OSError as e:
            QMessageBox.warning(self, "Install failed", str(e))
            return
        QMessageBox.information(
            self, "Installed", f"{name} is in {done.shared}, linked into {len(done.links)} agent folders."
        )
