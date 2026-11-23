"""A generated skill on disk: the folder (SKILL.md, references/, scripts/, evals/), a zip for claude.ai, and an
install that keeps one copy in ~/.agents/skills and links it into every agent's skills folder that exists."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

# Files the pipeline may hand over, one level under the skill folder (skill-split.ts, skill-script.ts).
# A file in a folder of the skill (references/a.md, agents/grader.md): no part starts with a dot, so no "..".
SHIPPED_PATH = re.compile(r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)+[A-Za-z0-9_-][A-Za-z0-9_.-]*")
SHARED_DIR = Path(".agents/skills")
# Skills folders of agents that read SKILL.md, relative to home. A folder is linked only when it already exists,
# so an agent that is not installed gets nothing. OpenClaw also reads ~/.agents/skills itself.
AGENT_DIRS = (
    ".claude/skills",
    ".codex/skills",
    ".cursor/skills",
    ".copilot/skills",
    ".continue/skills",
    ".gemini/skills",
    ".gemini/config/skills",
    ".gemini/antigravity/skills",
    ".gemini/antigravity-ide/skills",
    ".gemini/antigravity-cli/skills",
    ".config/opencode/skills",
    ".opencode/skills",
    ".config/devin/skills",
    ".codeium/windsurf/skills",
    ".kiro/skills",
    ".zencoder/skills",
    ".grok/skills",
    ".pi/agent/skills",
    ".hermes/skills",
    ".openclaw/skills",
)
AGENT_GLOBS = (".hermes/profiles/*/skills",)


def extra_files(payload: dict) -> dict[str, str]:
    """Files in the skill's folders (references/…, scripts/…, agents/…); a top-level file, a path that leaves the
    folder, or anything not text is left out."""
    files = payload.get("files")
    if not isinstance(files, dict):
        return {}
    return {
        path: text
        for path, text in files.items()
        if isinstance(path, str) and isinstance(text, str) and SHIPPED_PATH.fullmatch(path)
    }


def eval_files(name: str, tests: object) -> dict[str, str]:
    """evals/evals.json and evals/trigger-queries.json in skill-creator's format, from what the run gave."""
    if not isinstance(tests, dict):
        return {}
    out: dict[str, str] = {}
    tasks = [t for t in tests.get("tasks") or [] if isinstance(t, dict) and t.get("prompt") and t.get("expectations")]
    if tasks:
        evals = [
            {
                "id": i,
                "prompt": t["prompt"],
                "expected_output": t.get("expected_output") or "",
                "files": [],
                "expectations": [e for e in t["expectations"] if isinstance(e, str)],
            }
            for i, t in enumerate(tasks, 1)
        ]
        out["evals/evals.json"] = json.dumps({"skill_name": name, "evals": evals}, ensure_ascii=False, indent=2) + "\n"
    queries = [
        {"query": q, "should_trigger": should}
        for key, should in (("trigger", True), ("skip", False))
        for q in tests.get(key) or []
        if isinstance(q, str) and q.strip()
    ]
    if queries:
        out["evals/trigger-queries.json"] = json.dumps(queries, ensure_ascii=False, indent=2) + "\n"
    return out


def write_folder(target: Path, text: str, files: dict[str, str]) -> Path:
    """Writes SKILL.md and `files` into `target`; scripts are made executable. Returns the SKILL.md path."""
    target.mkdir(parents=True, exist_ok=True)
    skill = target / "SKILL.md"
    skill.write_text(text, encoding="utf-8")
    for rel, content in files.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        if rel.startswith("scripts/"):
            path.chmod(0o755)
    return skill


def save_skill(folder: Path, name: str, text: str, files: dict[str, str] | None = None) -> Path:
    """Writes <folder>/<name>/SKILL.md and its files: the folder name must match `name`. Returns the SKILL.md path."""
    return write_folder(folder / name, text, files or {})


def plugin_skill(folder: Path, name: str, description: str, text: str, files: dict[str, str] | None = None) -> Path:
    """A Claude Code plugin around the skill, with its own one-plugin marketplace so it installs from the folder:
    <folder>/<name>-plugin/.claude-plugin/{plugin.json, marketplace.json} and skills/<name>/.
    Returns the plugin root."""
    root = folder / f"{name}-plugin"
    meta = root / ".claude-plugin"
    meta.mkdir(parents=True, exist_ok=True)
    plugin = {"name": name, "description": description, "version": "0.1.0"}
    (meta / "plugin.json").write_text(json.dumps(plugin, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    marketplace = {
        "name": f"{name}-marketplace",
        "description": f"A local marketplace with one plugin: {name}.",
        "owner": {"name": "local"},
        "plugins": [{"name": name, "description": description, "source": "./"}],
    }
    (meta / "marketplace.json").write_text(
        json.dumps(marketplace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_folder(root / "skills" / name, text, files or {})
    inside = "\n".join(f"- `skills/{name}/{rel}`" for rel in ["SKILL.md", *sorted(files or {})])
    readme = (
        f"# {name}\n\n{description}\n\n"
        f"A Claude Code plugin that ships one Agent Skill. Claude loads the skill when a request matches its "
        f"description, then follows SKILL.md and reads the other files only when a step needs them.\n\n"
        f"## Contents\n\n{inside}\n\n"
        f"## Install\n\nFrom the folder that holds this one:\n\n```bash\n"
        f"claude plugin marketplace add ./{name}-plugin\nclaude plugin install {name}@{name}-marketplace\n```\n\n"
        f"Before publishing it, add a LICENSE file and an `author` in `.claude-plugin/plugin.json`.\n"
    )
    (root / "README.md").write_text(readme, encoding="utf-8")
    return root


def zip_skill(archive: Path, name: str, text: str, files: dict[str, str] | None = None) -> Path:
    """A zip for claude.ai (Settings → Capabilities → Skills): the skill folder is the archive root, <name>/SKILL.md."""
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{name}/SKILL.md", text)
        for rel, content in (files or {}).items():
            info = zipfile.ZipInfo(f"{name}/{rel}", date_time=time.localtime()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if rel.startswith("scripts/") else 0o644) << 16
            z.writestr(info, content)
    return archive


def agent_dirs(home: Path) -> list[Path]:
    """The agents' skills folders that exist under `home`, each real folder once (one may be a symlink to another),
    without the shared folder itself."""
    found = [home / d for d in AGENT_DIRS] + [p for g in AGENT_GLOBS for p in sorted(home.glob(g))]
    seen = {os.path.realpath(home / SHARED_DIR)}
    dirs = []
    for d in found:
        real = os.path.realpath(d)
        if d.is_dir() and real not in seen:
            seen.add(real)
            dirs.append(d)
    return dirs


@dataclass
class InstallPlan:
    shared: Path
    links: list[Path]
    # Places that already hold something under the skill's name and would be replaced (moved to a backup).
    conflicts: list[Path] = field(default_factory=list)


def plan_install(name: str, home: Path) -> InstallPlan:
    shared = home / SHARED_DIR / name
    links = [d / name for d in agent_dirs(home)]
    # The shared copy is replaced whatever it is: written through, a symlink would overwrite the folder it points to
    # (a skill kept in a git repo). An agent's link that already points at the shared copy is kept.
    taken = [shared] if shared.exists() or shared.is_symlink() else []
    conflicts = taken + [p for p in links if (p.exists() or p.is_symlink()) and not _links_to(p, shared)]
    return InstallPlan(shared, links, conflicts)


def install_skill(name: str, text: str, files: dict[str, str], home: Path) -> InstallPlan:
    """Writes the skill to ~/.agents/skills/<name> and symlinks it into each agent's skills folder. Anything already
    there under that name is moved to ~/.agents/skills-backup, never deleted."""
    plan = plan_install(name, home)
    backup = home / ".agents" / "skills-backup" / time.strftime("%Y%m%d-%H%M%S")
    for i, path in enumerate(plan.conflicts):
        backup.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), backup / f"{name}-{i}-{path.parent.parent.name.lstrip('.') or 'home'}")
    write_folder(plan.shared, text, files)
    for link in plan.links:
        if not _links_to(link, plan.shared):
            link.symlink_to(plan.shared, target_is_directory=True)
    return plan


def _links_to(path: Path, target: Path) -> bool:
    return path.is_symlink() and Path(os.path.realpath(path)) == Path(os.path.realpath(target))
