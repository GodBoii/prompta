"""The result area in Skill mode: the SKILL.md and the files that ship with it (both editable), its check, the test
tasks and their with/without run, the rules it was written from, and saving it as a folder, a zip for claude.ai, a
Claude Code plugin, or an install for the agents on this Mac."""

from __future__ import annotations

import difflib
from html import escape
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from ui.views.document_view import DocumentView
from ui.views.result_view import Disclosure, muted_label
from ui.settings.settings_ui import text_link
from services.skill_files import (
    eval_files,
    extra_files,
    install_skill,
    plan_install,
    plugin_skill,
    save_skill,
    zip_skill,
)
from ui.components.widgets import PromptEdit

__all__ = [
    "SkillView",
    "evals_block",
    "fix_diff",
    "fix_problems",
    "review_block",
    "save_skill",
    "tests_block",
    "triggers_block",
]

MAX_RUN = 3  # test tasks a run takes (core/skills/skill-eval.ts)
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
        where = f"from {tests['from']}" if isinstance(tests.get("from"), str) else "saved to evals/"
        first = f", the first {MAX_RUN} run" if len(tasks) > MAX_RUN else ""
        title += f", {len(tasks)} test task{'s' if len(tasks) != 1 else ''} ({where}{first})"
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
    fixed = result.get("against") == "previous"  # after a fix: the fixed skill against the one before it
    first, second = ("the fixed skill", "the one before it") if fixed else ("the skill", "without it")
    marks_for = ("fixed", "before") if fixed else ("with", "without")
    title = (
        f"Test tasks: {with_skill.get('passed', 0)} of {with_skill.get('total', 0)} expectations pass with {first}, "
        f"{without.get('passed', 0)} of {without.get('total', 0)} {'with ' if fixed else ''}{second}"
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
            a, b = marks_for
            marks = f"{'✓' if item.get('passed') else '✗'} {a} · {'✓' if other.get('passed') else '✗'} {b}"
            line = _selectable(f"    {marks}  {item.get('text', '')}")
            evidence = f"{a.capitalize()}: {item.get('evidence', '')}\n{b.capitalize()}: {other.get('evidence', '')}"
            line.setToolTip(evidence)
            block.body_layout.addWidget(line)
    block.body_layout.addWidget(
        muted_label("One run per side on the model in Settings; the skill's scripts are not run here.")
    )
    return block


def trigger_queries(tests: object) -> tuple[list[str], list[str]]:
    """The requests that should load the skill and the near misses that should not."""
    if not isinstance(tests, dict):
        return [], []
    trigger = [t for t in tests.get("trigger") or [] if isinstance(t, str) and t.strip()]
    skip = [t for t in tests.get("skip") or [] if isinstance(t, str) and t.strip()]
    return trigger, skip


def triggers_block(result: object) -> QWidget | None:
    """When the skill loads: both sides' counts, then each request with how many runs loaded it and what was
    picked instead."""
    if not isinstance(result, dict) or not isinstance(result.get("summary"), dict):
        return None
    trigger, skip = result["summary"].get("trigger") or {}, result["summary"].get("skip") or {}
    title = (
        f"When it loads: {trigger.get('passed', 0)} of {trigger.get('total', 0)} requests load it, "
        f"{skip.get('passed', 0)} of {skip.get('total', 0)} near misses leave it alone"
    )
    block = Disclosure(title)
    name = str(result.get("name") or "")
    for run in result.get("runs") or []:
        if not isinstance(run, dict):
            continue
        should = run.get("shouldTrigger")
        mark = "✓" if run.get("passed") else "✗"
        side = "should load" if should else "should not"
        loaded = f"loaded {run.get('loaded', 0)}/{run.get('runs', 0)}"
        line = _selectable(f"{mark}  {side} · {loaded}  {run.get('query', '')}")
        picks = [p for p in run.get("picks") or [] if isinstance(p, dict)]
        line.setToolTip(
            "\n".join(
                f"{'this skill' if p.get('skill') == name else p.get('skill') or 'no skill'}: {p.get('why', '')}"
                for p in picks
            )
        )
        block.body_layout.addWidget(line)
    for query in result.get("failed") or []:
        block.body_layout.addWidget(_selectable(f"?  no answer, not counted · {query}"))
    block.body_layout.addWidget(
        muted_label(
            "Each request runs 3 times on the model in Settings, which sees this skill's name and description among "
            f"{len(result.get('others') or [])} other skills and picks one or none. A simulation: an "
            "agent's own routing may differ, and requests written from the description flatter it; the name counts "
            "as much as the description."
        )
    )
    return block


VERDICTS = {
    "accept": "Accept: nothing required is broken",
    "revise": "Revise: a required rule fails",
    "reject": "Reject: the file does not pass the format check",
}


def by_quote(items: list[dict]) -> list[tuple[dict, bool]]:
    """Items in order, those that quote the same words moved next to the first one: (item, its quote is the one
    above). Several rules failing on one line (an INSERT HERE) then read as one place with several problems."""
    groups: dict[str, list[dict]] = {}
    for n, item in enumerate(items):
        quote = str(item.get("quote") or "").strip()
        groups.setdefault(quote or f"\0{n}", []).append(item)
    return [(item, i > 0) for group in groups.values() for i, item in enumerate(group)]


def _finding(item: dict, *, same_quote: bool = False) -> QLabel:
    """One rule or checklist item: the mark, the rule with its source, then the quote, why and the fix.
    `same_quote`: the item above quotes the same words, so they are not repeated."""
    mark = {"fail": "✗", "pass": "✓", "n/a": "–"}.get(item.get("status", ""), "?")
    source = ""
    if item.get("source_url"):
        source = (
            f' <a href="{escape(str(item["source_url"]))}" style="color:#9a7b1f">'
            f"{escape(str(item.get('source_title') or 'source'))}</a>"
        )
    lines = [f"{mark}  {escape(str(item.get('text', '')))}{source}"]
    if item.get("quote"):
        lines.append("<i>the same words as above</i>" if same_quote else f"<i>“{escape(str(item['quote']))}”</i>")
    if item.get("reason"):
        lines.append(escape(str(item["reason"])))
    if item.get("fix"):
        lines.append(f"→ {escape(str(item['fix']))}")
    label = QLabel("<br>".join(lines))
    label.setObjectName("muted")
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setWordWrap(True)
    label.setOpenExternalLinks(True)
    label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.LinksAccessibleByMouse
    )
    return label


def check_notes(payload: dict) -> list[str]:
    """The format check's warnings and notes: advice in a check (its errors stay above, where the verdict comes
    from)."""
    check = payload.get("check") or {}
    notes = [*(check.get("warnings") or []), *(check.get("structure") or []), *(check.get("leftovers") or [])]
    return [n for n in notes if isinstance(n, str)]


def review_counts(payload: dict) -> dict[str, int]:
    """Failed required items, then advice: failed advice items and the format check's notes."""
    fails = [f for f in payload.get("findings") or [] if isinstance(f, dict) and f.get("status") == "fail"]
    required = sum(1 for f in fails if f.get("severity") == "required")
    return {"required": required, "advice": len(fails) - required + len(check_notes(payload))}


def review_block(payload: dict) -> QWidget | None:
    """A check of an existing skill: the verdict, what must be fixed (open), the advice, then what passed.
    None for a skill the app wrote."""
    findings = [f for f in payload.get("findings") or [] if isinstance(f, dict)]
    if not findings and "verdict" not in payload:
        return None
    area = QWidget()
    layout = QVBoxLayout(area)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    layout.addWidget(muted_label(VERDICTS.get(str(payload.get("verdict")), "")))
    fails = [f for f in findings if f.get("status") == "fail"]
    required = [f for f in fails if f.get("severity") == "required"]
    advice = [f for f in fails if f.get("severity") != "required"]
    notes = check_notes(payload)
    rest = [f for f in findings if f.get("status") != "fail"]
    sections = [
        (f"Must fix · {len(required)}", required, [], True),
        (f"Advice · {len(advice) + len(notes)}", advice, notes, False),
        (f"Passed or not applicable · {len(rest)}", rest, [], False),
    ]
    for title, items, extra_notes, expanded in sections:
        if not items and not extra_notes:
            continue
        block = Disclosure(title, expanded=expanded)
        for item, same_quote in by_quote(items):
            block.body_layout.addWidget(_finding(item, same_quote=same_quote))
        for note in extra_notes:
            block.body_layout.addWidget(_selectable(f"?  {note}"))
        layout.addWidget(block)
    if any(f.get("status") == "unchecked" for f in findings):
        layout.addWidget(muted_label("? the model gave no usable mark for this item: check it yourself."))
    layout.addWidget(
        muted_label(
            "Checked by the model in Settings against the official skill rules; "
            "a quote is shown only when it is in the file."
        )
    )
    return area


def fix_problems(payload: dict, *, advice: bool) -> list[dict]:
    """What a fix is asked to change: failed required items and format errors; with `advice`, the failed advice
    items and the format check's notes too."""
    fails = [f for f in payload.get("findings") or [] if isinstance(f, dict) and f.get("status") == "fail"]
    picked = [f for f in fails if advice or f.get("severity") == "required"]
    problems = [
        {k: str(f[k]) for k in ("id", "text", "quote", "fix") if isinstance(f.get(k), str) and f[k].strip()}
        for f in picked
    ]
    errors = [e for e in (payload.get("check") or {}).get("errors") or [] if isinstance(e, str)]
    notes = check_notes(payload) if advice else []
    return [*problems, *({"text": n} for n in (*errors, *notes))]


def fix_diff(old: str, new: str) -> tuple[str, int, int]:
    """The changed lines with a line of context, as rich text: removed lines red, added green. Also the counts of
    added and removed lines."""
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=1))[2:]
    added = sum(1 for line in lines if line.startswith("+"))
    removed = sum(1 for line in lines if line.startswith("-"))
    colors = {"+": "#2f7d32", "-": "#b3261e", "@": "#9a8f73"}
    rows = []
    for line in lines:
        color = colors.get(line[:1])
        text = escape(line) if not line.startswith("@@") else "⋯"
        rows.append(f'<span style="color:{color}">{text}</span>' if color else text)
    html = '<pre style="white-space:pre-wrap; margin:0">' + "\n".join(rows) + "</pre>"
    return html, added, removed


class SkillView(DocumentView):
    """`fileEdited(variant, text)`: a shipped file was edited; variant 1 is the first file in path order.
    `evalsRequested(request)`: run the test tasks on the SKILL.md and files as edited.
    `reviewRequested(request)`: check the SKILL.md and files as edited again (a checked skill only).
    `testsRequested(request)`: write test tasks from the SKILL.md as edited (a checked skill whose folder has none).
    `fixRequested(request)`: fix what the check found in the SKILL.md as edited; the answer comes to show_fix.
    `triggersRequested(request)`: try the requests that should and should not load it against its description."""

    SLOGAN = "THOUGHTS IN. SKILLS OUT."
    fileEdited = pyqtSignal(int, str)
    evalsRequested = pyqtSignal(dict)
    reviewRequested = pyqtSignal(dict)
    testsRequested = pyqtSignal(dict)
    fixRequested = pyqtSignal(dict)
    triggersRequested = pyqtSignal(dict)

    def render_skill(self, payload: dict, source_thoughts: str | None = None) -> None:
        check = payload.get("check") or {}
        surface = SURFACE_LABELS.get(payload.get("surface", ""), "")
        state = "Valid" if check.get("valid") else "Not valid"
        reviewed = " · reviewed" if payload.get("reviewed") else ""
        repaired = " · fixed after the first check" if payload.get("repaired") else ""
        review = review_block(payload)
        if review is not None:
            counts = review_counts(payload)
            state = f"Checked · {counts['required']} to fix, {counts['advice']} advice"
        # The view's own copy: edits go here and to history, never into the payload the history entry holds.
        self.file_texts = dict(sorted(extra_files(payload).items()))
        lead, fix_holder = self._review_area(review, payload) if review is not None else (None, None)
        tests_area = self._tests_area(payload, checked=review is not None)
        # A checked skill's tests sit under the check, before a file of hundreds of lines; a written one's after it.
        lead_widgets = [w for w in (lead, tests_area) if w] if review is not None else []
        extras = [w for w in (self._files_block(), None if review is not None else tests_area) if w]
        check_again = (
            [("Check again", "Checks the SKILL.md and its files as edited here", self._request_review)]
            if review is not None
            else []
        )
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
                *check_again,
            ],
            source_thoughts=source_thoughts,
            extras=extras,
            lead=lead_widgets or None,  # what to fix comes before a file of hundreds of lines
            show_warnings=review is None,
        )
        self.tests_area = tests_area  # after render_document: its clear() forgets the last skill's areas
        self.fix_holder = fix_holder
        self._fill_tests()
        self.show_evals(payload.get("evalRun"))
        self.show_triggers(payload.get("triggerRun"))

    def _review_area(self, review: QWidget, payload: dict) -> tuple[QWidget, QVBoxLayout]:
        """The check, the Fix links when something fails, and where a proposed fix is shown."""
        area = QWidget()
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(review)
        required, everything = fix_problems(payload, advice=False), fix_problems(payload, advice=True)
        links = []
        if required:
            tip = "Fixes what must be fixed with the smallest changes; you see the diff first"
            links.append(("Fix required", tip, False))
        if len(everything) > len(required):
            links.append(("Fix all, advice too", "Also follows the advice; you see the diff first", True))
        if links:
            row = QHBoxLayout()
            row.setSpacing(16)
            for label, tip, advice in links:
                link = text_link(label)
                link.setToolTip(tip)
                link.clicked.connect(lambda _=False, a=advice: self._request_fix(a))
                row.addWidget(link)
            row.addStretch(1)
            layout.addLayout(row)
        holder = QVBoxLayout()
        holder.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(holder)
        return area, holder

    def _request_fix(self, advice: bool) -> None:
        self.fix_source = self.editor.toPlainText() if self.editor else self.payload.get("skill", "")
        request = {
            "skill": self.fix_source,
            "files": dict(self.file_texts),
            "surface": self.payload.get("surface", "portable"),
            "problems": fix_problems(self.payload, advice=advice),
        }
        if self.payload.get("intent"):
            request["intent"] = self.payload["intent"]
        self.fixRequested.emit(request)

    compare_holder: QVBoxLayout | None = None
    fix_holder: QVBoxLayout | None = None
    triggers_holder: QVBoxLayout | None = None

    def _clear_fix(self) -> None:
        self.compare_holder = None
        holder: QVBoxLayout | None = getattr(self, "fix_holder", None)
        while holder is not None and holder.count():
            item = holder.takeAt(0)
            if item is not None and (widget := item.widget()):
                widget.hide()
                widget.deleteLater()

    def show_fix(self, result: dict) -> None:
        """A proposed fix: what changed, whether it still passes the format check, and Use it, Compare, Discard."""
        holder: QVBoxLayout | None = getattr(self, "fix_holder", None)
        if holder is None:
            return
        self._clear_fix()
        fixed = str(result.get("skill") or "")
        source = getattr(self, "fix_source", "") or self.payload.get("skill", "")
        if not result.get("changed"):
            holder.addWidget(muted_label("The model returned the SKILL.md unchanged: nothing to apply."))
            return
        diff, added, removed = fix_diff(source, fixed)
        title = f"Proposed fix · {added} line{'s' if added != 1 else ''} added, {removed} removed"
        block = Disclosure(title, expanded=True)
        check = result.get("check") or {}
        notes = [] if check.get("valid") else [f"Not valid: {e}" for e in check.get("errors") or []]
        notes += [
            f"{w} Fill them in (Use it, then edit) before comparing: a run reads them as they are."
            for w in check.get("warnings") or []
            if "INSERT HERE" in w
        ]
        for note in notes:
            block.body_layout.addWidget(_selectable(f"?  {note}"))
        label = QLabel(diff)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        block.body_layout.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(16)
        use = text_link("Use it")
        use.setToolTip("Puts the fixed SKILL.md in the editor; Check again shows what is left")
        use.clicked.connect(lambda: self._use_fix(fixed))
        row.addWidget(use)
        if eval_tasks(self.payload.get("tests")):
            compare = text_link("Compare on the test tasks")
            compare.setToolTip("Runs each test task with the fixed skill and with the one before it")
            compare.clicked.connect(lambda: self.evalsRequested.emit(self._compare_request(fixed, source)))
            row.addWidget(compare)
        discard = text_link("Discard")
        discard.clicked.connect(self._clear_fix)
        row.addWidget(discard)
        row.addStretch(1)
        block.body_layout.addLayout(row)
        self.compare_holder = QVBoxLayout()
        block.body_layout.addLayout(self.compare_holder)
        holder.addWidget(block)

    def _compare_request(self, fixed: str, source: str) -> dict:
        return {**self.evals_request(), "skill": fixed, "baseline": {"skill": source}}

    def _use_fix(self, fixed: str) -> None:
        if self.editor is not None:
            self.editor.setPlainText(fixed)  # an edit like any other: it reaches history and Save
        self._clear_fix()
        holder: QVBoxLayout | None = getattr(self, "fix_holder", None)
        if holder is not None:
            holder.addWidget(muted_label("The fixed SKILL.md is in the editor. Check again to see what is left."))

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

    def _tests_area(self, payload: dict, *, checked: bool) -> QWidget | None:
        """Where the test tasks, their Run link and the run's results go; None for a written skill without tasks.
        A checked skill always has one: with no tasks in its folder it offers to write them."""
        if not checked and tests_block(payload.get("tests")) is None:
            return None
        area = QWidget()
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        return area

    def _fill_tests(self) -> None:
        """The area's content for the tests the skill has now: rebuilt when test tasks are written for it."""
        area: QWidget | None = getattr(self, "tests_area", None)
        self.evals_holder = None
        self.triggers_holder = None
        if area is None:
            return
        layout = area.layout()
        assert layout is not None
        while layout.count():
            item = layout.takeAt(0)
            if item is not None and (widget := item.widget()):
                widget.hide()
                widget.deleteLater()
        inner = QWidget()
        column = QVBoxLayout(inner)
        column.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(inner)
        tests = self.payload.get("tests")
        if (block := tests_block(tests)) is not None:
            column.addWidget(block)
        if any(trigger_queries(tests)):
            check = text_link("Check when it loads")
            check.setToolTip(
                "Each request runs 3 times: the model sees this skill's name and description among others and "
                "picks one or none, as an agent does before it reads a skill"
            )
            check.clicked.connect(lambda: self.triggersRequested.emit(self.triggers_request()))
            column.addWidget(check, 0, Qt.AlignmentFlag.AlignLeft)
            triggers = QVBoxLayout()
            triggers.setContentsMargins(0, 0, 0, 0)
            column.addLayout(triggers)
            self.triggers_holder = triggers
        if eval_tasks(tests):
            run = text_link("Run test tasks with and without the skill")
            run.setToolTip("Each task runs twice on the model in Settings, then a grader checks every expectation")
            run.clicked.connect(lambda: self.evalsRequested.emit(self.evals_request()))
            column.addWidget(run, 0, Qt.AlignmentFlag.AlignLeft)
            holder = QVBoxLayout()
            holder.setContentsMargins(0, 0, 0, 0)
            column.addLayout(holder)
            self.evals_holder = holder
        else:
            write = text_link("Write test tasks for this skill")
            write.setToolTip(
                "Its folder has no evals/evals.json: three tasks with checkable expectations are written from the "
                "SKILL.md on the model in Settings, then they can run with and without the skill"
            )
            write.clicked.connect(lambda: self.testsRequested.emit(self.tests_request()))
            column.addWidget(write, 0, Qt.AlignmentFlag.AlignLeft)

    def show_tests(self, tests: dict) -> None:
        """Test tasks written for the skill on screen: shown with their Run link, and saved with it as evals/."""
        self.payload = {**self.payload, "tests": tests}  # a copy: history gets the field through its own call
        self._fill_tests()

    def tests_request(self) -> dict:
        request = {"skill": self.editor.toPlainText() if self.editor else self.payload.get("skill", "")}
        if self.payload.get("intent"):
            request["intent"] = self.payload["intent"]
        return request

    def _request_review(self) -> None:
        request = {
            "skill": self.editor.toPlainText() if self.editor else self.payload.get("skill", ""),
            "files": dict(self.file_texts),
            "surface": self.payload.get("surface", "portable"),
        }
        if self.payload.get("intent"):
            request["intent"] = self.payload["intent"]
        self.reviewRequested.emit(request)

    def evals_request(self) -> dict:
        return {
            "skill": self.editor.toPlainText() if self.editor else self.payload.get("skill", ""),
            "files": dict(self.file_texts),
            "tasks": eval_tasks(self.payload.get("tests")),
        }

    def triggers_request(self) -> dict:
        trigger, skip = trigger_queries(self.payload.get("tests"))
        skill = self.editor.toPlainText() if self.editor else self.payload.get("skill", "")
        return {"skill": skill, "trigger": trigger, "skip": skip}

    def show_triggers(self, result: object) -> None:
        """Puts a trigger check's results under its link, in place of the last ones."""
        holder: QVBoxLayout | None = getattr(self, "triggers_holder", None)
        if holder is None:
            return
        while holder.count():
            item = holder.takeAt(0)
            if item is not None and (widget := item.widget()):
                widget.hide()
                widget.deleteLater()
        block = triggers_block(result)
        if block is not None:
            holder.addWidget(block)

    def show_evals(self, result: object) -> None:
        """Puts a run's results under the Run link, in place of the last ones; a comparison after a fix goes under
        the fix."""
        compare = isinstance(result, dict) and result.get("against") == "previous"
        holder: QVBoxLayout | None = getattr(self, "compare_holder" if compare else "evals_holder", None)
        if holder is None:
            return
        while holder.count():
            item = holder.takeAt(0)
            if item is not None and (widget := item.widget()):
                widget.hide()
                widget.deleteLater()
        block = evals_block(result)
        if block is not None:
            holder.addWidget(block)

    def clear(self) -> None:
        self.evals_holder = None
        self.triggers_holder = None
        self.tests_area = None
        self.fix_holder = None
        self.compare_holder = None
        super().clear()

    def _skill(self) -> tuple[str, str, dict[str, str]] | None:
        """Name, the SKILL.md and its files as edited; None before a skill is shown."""
        name = self.payload.get("name") or ""
        if not name or self.editor is None:
            return None
        return name, self.editor.toPlainText(), dict(self.file_texts)

    def _with_evals(self, name: str, files: dict[str, str]) -> dict[str, str]:
        # The folder's own evals/ wins over the ones rebuilt from its tests: they keep fields a run does not use.
        return {**eval_files(name, self.payload.get("tests")), **files}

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
