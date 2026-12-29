"""What the window sends to the bridge for a prompt and what the status line says when the answer comes back.

Plain data in and out, no widgets: PromptaWindow reads its controls and passes the values here.
"""

from __future__ import annotations

from collections.abc import Sequence


def prompt_request(
    thoughts: str,
    generator: dict,
    target: dict,
    variants: int,
    files: dict,
    profile: str,
    agent_capabilities: Sequence[str],
    technique_keys: Sequence[str],
    revised_brief: dict | None = None,
) -> dict:
    """The bridge request for Prompt mode (apps/desktop/bridge/bridge.ts BridgeRequest)."""
    payload = {
        "thoughts": thoughts,
        **generator,  # provider, model, key and URL
        **target,  # the "Written for" choice; nothing for any LLM
        "variants": variants,
        **files,
        "executionProfile": profile,
    }
    if profile == "agent":
        payload["agentCapabilities"] = list(agent_capabilities)
    if len(technique_keys) == 1:
        payload["manualTechnique"] = technique_keys[0]
    elif technique_keys:
        payload["manualTechniques"] = list(technique_keys)
    if revised_brief is not None:
        payload["brief"] = revised_brief  # edited assumptions: rebuild from this brief, not a new one
    return payload


def document_status(ready_name: str, file_name: str, check: dict | None) -> str:
    """SKILL.md, AGENTS.md or a subagent: ready, or how many validation problems are left."""
    check = check or {}
    if check.get("valid"):
        return f"{ready_name} · ready"
    return f"{file_name} · {len(check.get('errors') or [])} problem(s) left"


def manual_status(manual: dict) -> str:
    built, failed = len(manual.get("variants") or []), len(manual.get("failed") or [])
    if built > 1:
        return f"{built} techniques built" + (f" · {failed} failed, see below the prompt" if failed else "")
    return f"{manual['technique']['name']} · built using this method"


def pipeline_status(name: str, warnings: int) -> str:
    if not warnings:
        return f"{name} · ready"
    return f"{name} · {warnings} warning{'s' if warnings != 1 else ''} below the prompt"


def skill_review_request(thoughts: str, files: Sequence[dict], surface: str) -> tuple[dict | None, str]:
    """The skillReview request for Skill mode's Check task, or (None, what is missing).

    The skill is the request text when it starts with frontmatter (pasted SKILL.md); the attached files then ship
    with it. Otherwise it is the attached SKILL.md nearest the top, its folder's files ship with it, and the request
    text, if any, says what the skill is for. `surface` "auto" leaves it to the skill's own frontmatter."""
    text = thoughts.strip()
    texts = {str(f.get("path", "")): str(f.get("content", "")) for f in files if isinstance(f, dict)}
    if text.startswith("---"):
        skill, shipped, intent = text, texts, ""
    else:
        found = sorted((p for p in texts if p.rsplit("/", 1)[-1] == "SKILL.md"), key=lambda p: (p.count("/"), p))
        if not found:
            return None, "Paste a SKILL.md into the request, or drop the skill's folder"
        root = found[0][: -len("SKILL.md")]
        skill, intent = texts[found[0]], text
        shipped = {p[len(root) :]: t for p, t in texts.items() if p.startswith(root) and p != found[0]}
    request: dict = {"skill": skill, "files": {p: t for p, t in shipped.items() if p != "SKILL.md"}}
    if surface in ("portable", "claudeCode"):
        request["surface"] = surface
    if intent:
        request["intent"] = intent
    return request, ""
