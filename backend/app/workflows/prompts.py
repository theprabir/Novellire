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


def _source_block(sources: list[dict[str, Any]], notes: list[dict[str, Any]]) -> str:
    if not sources and not notes:
        return ""
    parts: list[str] = []
    if sources:
        lines = []
        for source in sources:
            label = str(source.get("title") or "Untitled")
            detail = str(source.get("notes") or "")
            url = str(source.get("url") or "")
            suffix = f" ({url})" if url else ""
            lines.append(f"- {label}{suffix}" + (f": {detail}" if detail else ""))
        parts.append("Sources the author recorded:\n" + "\n".join(lines))
    if notes:
        lines = []
        for note in notes:
            topic = str(note.get("topic") or "Note")
            content = str(note.get("content") or "")
            lines.append(f"- {topic}: {content}")
        parts.append("Research notes the author recorded:\n" + "\n".join(lines))
    return "\n\n".join(parts)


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


def _concept_block(data: dict[str, Any], concept_block: str) -> str:
    parts = [f"Approved story concept:\n{concept_block}"]
    title = str(data.get("concept_title") or "")
    logline = str(data.get("concept_logline") or "")
    if title or logline:
        parts.append(f"Approved title: {title}\nApproved logline: {logline}")
    return "\n\n".join(parts)


def _research_block(data: dict[str, Any]) -> str:
    sources = [item for item in data.get("research_sources") or [] if isinstance(item, dict)]
    notes = [item for item in data.get("research_notes") or [] if isinstance(item, dict)]
    return _source_block(sources, notes)


def more_facts(data: dict[str, Any]) -> str:
    """The author's sources and notes as text, or a plain "none yet" sentence."""

    return _research_block(data) or "The author has not recorded any sources or notes yet."


def scenario_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [
        _concept_block(data, str(data.get("concept") or "")),
        "Task: plan the research this novel needs before its world can be built. "
        "List the questions that must be answered about the real world, the period, "
        "places, professions, technologies and social rules the story touches. For "
        "each topic write what to verify, why it matters for this story, and what kind "
        "of source would settle it. Also list the scenario facts the story must get "
        "right (dates, distances, procedures, terms). Do not invent facts; name what "
        "has to be checked.",
    ]
    research = _research_block(data)
    if research:
        parts.append(f"Research the author already recorded, for reference:\n{research}")
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def dossier_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [
        _concept_block(data, str(data.get("concept") or "")),
        f"Research plan:\n{data.get('scenario') or ''}",
    ]
    research = _research_block(data)
    if research:
        parts.append(
            "Use the author's recorded research to ground the dossier. "
            f"Where it covers a topic, rely on it and say which source it came from:\n{research}"
        )
    else:
        parts.append(
            "The author has not recorded any sources or notes for this story yet. "
            "Write the dossier from the plan only, and mark every point that rests on "
            "general knowledge as unverified, so the author knows what to check."
        )
    parts.append(
        "Task: write the research dossier. For each topic from the plan write the "
        "verified facts that matter to the novel, what the novel will use, and the "
        "risks of getting it wrong. End with a short 'Still to check' list. Never "
        "present a guess as a verified fact."
    )
    revisions = [str(item) for item in data.get("revisions") or []]
    if revisions:
        asks = "\n".join(f"- {item}" for item in revisions)
        parts.append(f"The author asked for these changes to the bible:\n{asks}")
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def bible_section_messages(data: dict[str, Any], section: str) -> list[dict[str, str]]:
    section_prompts = {
        "characters": (
            "Task: develop the Story Bible characters from the approved concept: the "
            "protagonist, the main opposition and every important supporting character. "
            "For each character write exactly this format:\n\n"
            "## Character: <name>\n"
            "Role: <>\nAge: <>\nAppearance: <>\nPersonality: <>\nBackground: <>\n"
            "Motivations: <>\nGoals: <>\nFears: <>\nSecrets: <>\nSpeech patterns: <>\n"
            "Behaviour: <>\nArc: <>\n"
            "Write 'Not yet decided' where the concept is silent. Do not add another "
            "heading before the first character."
        ),
        "world": (
            "Task: build the Story Bible world from the approved concept and the "
            "research dossier. First write locations in exactly this format:\n\n"
            "## Location: <name>\n"
            "Description: <>\nType: <>\n\n"
            "Then write world rules in exactly this format:\n\n"
            "## Rule: <short name>\n"
            "Category: <>\nDescription: <>\n\n"
            "Rules cover how the world works: technology, law, money, customs and "
            "anything the plot depends on."
        ),
        "relationships": (
            "Task: describe the relationships between the Story Bible characters. "
            "For each relationship write exactly this format:\n\n"
            "## Relationship: <character A> and <character B>\n"
            "Type: <>\nStatus: <>\nDescription: <>\n\n"
            "Use only the characters named in the character section."
        ),
        "timeline": (
            "Task: write the story timeline: the background events and the story's "
            "chronology before and during the novel. For each event write exactly "
            "this format:\n\n"
            "## Timeline: <title>\n"
            "Date: <>\nDescription: <>\n\n"
            "Put the earliest event first. Use a flexible date such as 'Year 3, spring' "
            "when the fiction has no calendar date."
        ),
    }
    parts = [
        _concept_block(data, str(data.get("concept") or "")),
        f"Research dossier:\n{data.get('dossier') or ''}",
    ]
    for key in ("characters", "world", "relationships"):
        text = str(data.get(key) or "")
        if text:
            parts.append(f"Story Bible section '{key}':\n{text}")
    parts.append(section_prompts[section])
    revisions = [str(item) for item in data.get("revisions") or []]
    if revisions:
        asks = "\n".join(f"- {item}" for item in revisions)
        parts.append(f"The author asked for these changes to the bible:\n{asks}")
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def overview_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [
        _concept_block(data, str(data.get("concept") or "")),
        f"Research dossier:\n{data.get('dossier') or ''}",
    ]
    for key in ("characters", "world", "relationships", "timeline"):
        text = str(data.get(key) or "")
        if text:
            parts.append(f"Story Bible section '{key}':\n{text}")
    parts.append(
        "Task: write a one-page overview of this Story Bible for the author: the "
        "premise, the main characters in one line each, the world in a few lines, "
        "the central tensions and the period the story covers. End with a short "
        "'Open questions' list naming anything the sections left undecided."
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
    if step_key == "scenario":
        return scenario_messages(data)
    if step_key == "dossier":
        return dossier_messages(data)
    if step_key in ("characters", "world", "relationships", "timeline"):
        return bible_section_messages(data, step_key)
    if step_key == "overview":
        return overview_messages(data)
    raise KeyError(step_key)


__all__ = [
    "bible_section_messages",
    "brainstorm_messages",
    "concept_messages",
    "critique_messages",
    "dossier_messages",
    "messages_for_step",
    "more_facts",
    "overview_messages",
    "scenario_messages",
    "validation_messages",
]
