"""Prompts for the creative development workflow.

Each prompt states the author's control plainly, so the model proposes instead
of claiming it changed the novel. Output is Markdown because the author reads
it; the workflow never parses a model answer into fragile structured data.
"""

from __future__ import annotations

from typing import Any

_BASE = (
    "You work inside Novellire, a novel-writing studio. The author is the creative "
    "director. You suggest; you never claim to have changed the story, and you never "
    "say a decision is approved. Answer in plain Markdown with short paragraphs and "
    "useful headings. Be concrete, not flattering."
)


def _brief(idea: str, genre: str, tone: str, notes: str) -> str:
    lines = [f"Story idea from the author:\n{idea}"]
    if genre:
        lines.append(f"Genre: {genre}")
    if tone:
        lines.append(f"Wanted tone: {tone}")
    if notes:
        lines.append(f"Author notes: {notes}")
    return "\n\n".join(lines)


def brainstorm_messages(idea: str, genre: str, tone: str, notes: str) -> list[dict[str, str]]:
    user = (
        f"{_brief(idea, genre, tone, notes)}\n\n"
        "Task: propose four clearly different directions this novel could take. "
        "One direction may stay close to the author's idea; at least two must be "
        "distinct alternatives. For each direction write exactly this format:\n\n"
        "## Option 1: <short title>\n"
        "<2 to 4 short paragraphs: premise, central conflict, what is distinctive, "
        "what could go wrong>\n\n"
        "Repeat with Option 2, Option 3 and Option 4. Do not add an introduction or a "
        "closing summary."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": user},
    ]


def concept_messages(
    idea: str,
    genre: str,
    tone: str,
    notes: str,
    *,
    direction: str,
    brainstorm: str,
    revisions: list[str],
) -> list[dict[str, str]]:
    parts = [
        _brief(idea, genre, tone, notes),
        f"The author chose this direction:\n{direction}",
        f"All brainstormed options, for reference:\n{brainstorm}",
        "Task: develop the chosen direction into one coherent story concept. Use these "
        "headings, in this order: Title, Logline, Premise, Central conflict, Protagonist, "
        "Opposition, Stakes, Themes, Genre and tone, What makes it distinct, Planned "
        "ending. The logline is one sentence. The planned ending must be a real ending, "
        "not a promise of one.",
    ]
    if revisions:
        asks = "\n".join(f"- {item}" for item in revisions)
        parts.append(
            "The author asked for these changes to an earlier version. Apply them and "
            f"keep everything else that still works:\n{asks}"
        )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def critique_messages(concept: str) -> list[dict[str, str]]:
    user = (
        f"Story concept to review:\n{concept}\n\n"
        "Task: review as an independent creative critic. Do not rewrite the concept. "
        "Find what weakens it: clichés, thin motivation, unclear conflict, logic gaps, "
        "unsustainable plot, missed opportunities, an ending that does not earn itself. "
        "Write one numbered finding per problem with a severity of Critical, High, Medium "
        "or Low and one sentence of evidence from the concept. End with a short "
        "'What already works' list."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": user},
    ]


def validation_messages(concept: str, critique: str) -> list[dict[str, str]]:
    user = (
        f"Story concept:\n{concept}\n\nIndependent critique:\n{critique}\n\n"
        "Task: judge whether this concept can carry a complete novel. Score each item "
        "from 1 to 5 with one sentence of reasoning: premise strength, conflict, "
        "character potential, plot sustainability, originality, genre fit, emotional "
        "depth, mystery potential, ending potential. Then give a verdict of 'Ready to "
        "develop' or 'Needs work', and the three most important changes. Do not rewrite "
        "the concept."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": user},
    ]


def messages_for_step(step_key: str, data: dict[str, Any]) -> list[dict[str, str]]:
    """Build the messages for one workflow step from stored inputs and results."""

    idea = str(data.get("idea") or "")
    genre = str(data.get("genre") or "")
    tone = str(data.get("tone") or "")
    notes = str(data.get("notes") or "")

    if step_key == "brainstorm":
        return brainstorm_messages(idea, genre, tone, notes)
    if step_key == "concept":
        return concept_messages(
            idea,
            genre,
            tone,
            notes,
            direction=str(data.get("direction") or ""),
            brainstorm=str(data.get("brainstorm") or ""),
            revisions=[str(item) for item in data.get("revisions") or []],
        )
    if step_key == "critique":
        return critique_messages(str(data.get("concept") or ""))
    if step_key == "validation":
        return validation_messages(
            str(data.get("concept") or ""), str(data.get("critique") or "")
        )
    raise KeyError(step_key)


__all__ = [
    "brainstorm_messages",
    "concept_messages",
    "critique_messages",
    "messages_for_step",
    "validation_messages",
]
