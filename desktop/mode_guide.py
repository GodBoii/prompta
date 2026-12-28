"""The text of the empty request field, per mode: one short paragraph, what to type and what you get.

The second sentence carries the difference between the modes: when the result is used and by whom
(once in a chat, every session in this project, whenever a task matches, a job handed over).
"""

from __future__ import annotations

# mode key (skill_mode.py) → what to type, then what the user gets and when it is used
GUIDES = {
    "prompt": (
        "Describe the task in your own words, rough is fine. "
        "You'll get a prompt for this one task: paste it into any chat."
    ),
    "skill": (
        "Describe a procedure you repeat: what it does, when to use it, its steps and limits. "
        "You'll get SKILL.md: an agent loads it whenever a task matches, in any project."
        "\n\nThen click Save as folder… and pick ~/.claude/skills for Claude Code, "
        "or zip the saved folder and upload it in the Claude app."
    ),
    "skillCheck": (
        "Paste a SKILL.md here, or drop the skill's folder and say in a line what it is for. "
        "You'll get what breaks the official skill rules, each with a quote from the file and a fix."
    ),
}


def placeholder(mode: str) -> str:
    return GUIDES.get(mode, GUIDES["prompt"])
