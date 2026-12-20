"""Prompts for the creative development workflow.

Each prompt states the author's control plainly, so the model proposes instead
of claiming it changed the novel. Output is Markdown because the author reads
it; the workflow never parses a model answer into fragile structured data.
"""

from __future__ import annotations

import re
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


def novel_targets(data: dict[str, Any]) -> str:
    """The author's per-chapter word limits and chapter-count limits as prompt text."""

    min_words = data.get("min_word_count")
    max_words = data.get("max_word_count")
    min_chapters = data.get("min_chapter_count")
    max_chapters = data.get("max_chapter_count")
    lines: list[str] = []
    if isinstance(min_words, int) and isinstance(max_words, int):
        if min_words == max_words:
            lines.append(f"Each chapter must be exactly {min_words:,} words long.")
        else:
            lines.append(
                f"Each chapter must be between {min_words:,} and {max_words:,} "
                "words long."
            )
    elif isinstance(min_words, int):
        lines.append(f"Each chapter must be at least {min_words:,} words long.")
    elif isinstance(max_words, int):
        lines.append(f"Each chapter must be at most {max_words:,} words long.")
    if isinstance(min_chapters, int) and isinstance(max_chapters, int):
        if min_chapters == max_chapters:
            lines.append(
                f"The novel must have exactly {min_chapters} chapters. Write exactly "
                f"{min_chapters} chapter blocks, numbered 1 to {min_chapters}, no more "
                "and no fewer."
            )
        else:
            lines.append(
                f"The novel must have between {min_chapters} and {max_chapters} chapters."
            )
    elif isinstance(min_chapters, int):
        lines.append(f"The novel must have at least {min_chapters} chapters.")
    elif isinstance(max_chapters, int):
        lines.append(f"The novel must have at most {max_chapters} chapters.")
    if not lines:
        return ""
    body = "\n".join(f"- {line}" for line in lines)
    return "Author's length and structure requirements (follow them strictly):\n" + body


def _chapter_length_note(data: dict[str, Any], *, outline: bool = False) -> str:
    """A strong length requirement for one chapter, when a limit is known."""

    raw_floor = data.get("chapter_min_words")
    raw_ceiling = data.get("chapter_max_words")
    goal = data.get("chapter_goal_words")
    floor = raw_floor if isinstance(raw_floor, int) and raw_floor > 0 else None
    ceiling = raw_ceiling if isinstance(raw_ceiling, int) and raw_ceiling > 0 else None
    if floor is None and ceiling is None:
        return ""
    if floor is not None and ceiling is not None and ceiling > floor:
        requirement = f"between {floor:,} and {ceiling:,} words"
        strict = (
            f"This range is strict: at least {floor:,} words and no more than "
            f"{ceiling:,} words."
        )
    elif floor is not None:
        requirement = f"at least {floor:,} words"
        strict = "This minimum is strict, not a suggestion."
    else:
        requirement = f"at most {ceiling:,} words"
        strict = "This maximum is strict, not a suggestion."
    in_range = (
        (floor is None or goal > floor) and (ceiling is None or goal <= ceiling)
        if isinstance(goal, int)
        else False
    )
    goal_text = f" (aim for about {goal:,} words)" if in_range else ""
    if outline:
        return (
            f" Length requirement: the finished chapter must be {requirement}{goal_text}. "
            "Plan enough scenes with enough story material to support a chapter of that "
            "length without going outside the limit."
        )
    expand = (
        f"Keep writing until the chapter reaches at least {floor:,} words, then end at a "
        if floor is not None
        else "Keep the chapter within the maximum length and end at a "
    )
    trim = (
        f" Do not go above {ceiling:,} words; tighten scenes that run long."
        if ceiling is not None
        else ""
    )
    return (
        f" Length requirement: this chapter must be {requirement}{goal_text}. {strict} "
        "Develop every scene in the approved outline with full dialogue, sensory detail, "
        "interior thought and action. Do not summarise scenes, do not skip ahead, and do "
        "not stop early at 2,000 to 3,000 words. "
        f"{expand} natural chapter ending.{trim} Before you finish, count the words you "
        "have written and expand any scene that is too thin."
    )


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
    targets: str = "",
) -> list[dict[str, str]]:
    parts = [
        _brief(idea, genre, tone, notes),
        f"The author chose this direction:\n{direction}",
        f"All brainstormed options, for reference:\n{brainstorm}",
    ]
    if targets:
        parts.append(targets)
    parts.append(
        "Task: develop the chosen direction into one coherent story concept. Use these "
        "headings, in this order: Title, Logline, Premise, Central conflict, Protagonist, "
        "Opposition, Stakes, Themes, Genre and tone, What makes it distinct, Planned "
        "ending. The logline is one sentence. The planned ending must be a real ending, "
        "not a promise of one.",
    )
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
    note = _revision_note(data, "the research and Story Bible plan")
    if note:
        parts.append(note)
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
    note = _revision_note(data, "the Story Bible")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def _bible_block(data: dict[str, Any]) -> str:
    parts: list[str] = []
    title = str(data.get("bible_title") or "")
    overview = str(data.get("bible_overview") or "")
    if title or overview:
        parts.append(f"Approved Story Bible: {title}\n{overview}".strip())
    for key in ("bible_characters", "bible_world", "bible_relationships", "bible_timeline"):
        text = str(data.get(key) or "")
        if text:
            label = key.removeprefix("bible_")
            parts.append(f"Story Bible section '{label}':\n{text}")
    dossier = str(data.get("bible_dossier") or "")
    if dossier:
        parts.append(f"Research dossier:\n{dossier}")
    concept = str(data.get("concept") or "")
    if concept:
        parts.append(f"Approved story concept:\n{concept}")
    return "\n\n".join(parts)


def _plot_block(data: dict[str, Any], *keys: str) -> str:
    parts: list[str] = []
    for key in keys:
        text = str(data.get(key) or "")
        if text:
            parts.append(f"Plot section '{key}':\n{text}")
    return "\n\n".join(parts)


def _revision_note(data: dict[str, Any], what: str) -> str:
    revisions = [str(item) for item in data.get("revisions") or []]
    if not revisions:
        return ""
    asks = "\n".join(f"- {item}" for item in revisions)
    return f"The author asked for these changes to {what}:\n{asks}"


def master_plot_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [_bible_block(data)]
    targets = novel_targets(data)
    if targets:
        parts.append(targets)
    parts.append(
        "Task: write the master plot for this novel from the approved Story Bible. "
        "Cover the acts in order and, for each major plot point, use exactly this format:\n\n"
        "## Plot point: <short title>\n"
        "Act: <>\nSequence: <>\nChapter: <>\nType: <>\nCharacters: <>\nDescription: <>\n\n"
        "Type is one of inciting, turning_point, midpoint, climax or resolution. "
        "Sequence numbers the plot points inside their act, from 1. Chapter is your "
        "planned chapter for the point, or 0 when you cannot place it yet. Characters "
        "lists the character names involved. Use only characters, places and rules "
        "from the Story Bible. Keep every chapter number inside the chapter count the "
        "author requires. End with a short paragraph on the central conflict and the "
        "planned ending."
    )
    note = _revision_note(data, "the plot")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def mystery_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [_bible_block(data), _plot_block(data, "master_plot")]
    parts.append(
        "Task: write the mystery architecture for this novel. For each clue use "
        "exactly this format:\n\n"
        "## Clue: <short label>\n"
        "Description: <>\nIntroduced chapter: <>\nIntroduced scene: <>\n"
        "Noticed by: <>\nUnderstood by: <>\nActual significance: <>\n"
        "Initial interpretation: <>\nAlternative interpretation: <>\n"
        "Red herring: <>\nResolved chapter: <>\n\n"
        "Red herring is yes or no. Chapter numbers are your planned chapters, or 0 "
        "when the clue cannot be placed yet. Then write short paragraphs on the "
        "main question the mystery asks, who knows the answer at each stage, and "
        "how the answer is earned before the climax. If the novel has no mystery, "
        "say so plainly and write no clue sections."
    )
    note = _revision_note(data, "the plot")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def plot_timeline_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [_bible_block(data), _plot_block(data, "master_plot", "mystery")]
    parts.append(
        "Task: write the planned story timeline: every important event in the order "
        "it happens in the story, from background events to the ending. For each "
        "event use exactly this format:\n\n"
        "## Timeline: <title>\n"
        "Date: <>\nDuration: <>\nLocation: <>\nChapter: <>\nCharacters: <>\n"
        "Description: <>\n\n"
        "Put the earliest event first. Use a flexible date such as 'Year 3, spring' "
        "when the fiction has no calendar date. Chapter is your planned chapter, or "
        "0 when the event cannot be placed yet. Check the master plot and the "
        "mystery dates against each other and name any clash you find."
    )
    note = _revision_note(data, "the plot")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def arcs_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [_bible_block(data), _plot_block(data, "master_plot", "mystery", "plot_timeline")]
    parts.append(
        "Task: write the character arcs for this plot. For each important character "
        "use exactly this format:\n\n"
        "## Arc: <character name>\n"
        "Start: <>\nTurns: <>\nEnd: <>\n\n"
        "Start is where the character stands at the opening, Turns lists the "
        "plot points that change them, and End is where they stand at the close. "
        "Use only characters from the Story Bible."
    )
    note = _revision_note(data, "the plot")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def _planned_chapter_count(master_plot: str) -> int | None:
    """How many chapters the master plot marks out, when it numbers them."""

    numbers = [int(match) for match in re.findall(r"Chapter:\s*(\d+)", master_plot)]
    return max(numbers) if numbers else None


def chapters_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [
        _bible_block(data),
        _plot_block(data, "master_plot", "mystery", "plot_timeline", "arcs"),
    ]
    targets = novel_targets(data)
    if targets:
        parts.append(targets)
    planned = _planned_chapter_count(str(data.get("master_plot") or ""))
    min_c = data.get("min_chapter_count")
    max_c = data.get("max_chapter_count")
    if isinstance(min_c, int) and isinstance(max_c, int) and min_c == max_c:
        count_line = (
            f"The author requires exactly {min_c} chapters. Write exactly {min_c} blocks, "
            f"numbered 1 to {min_c}, no more and no fewer. Do not stop early.\n\n"
        )
    elif isinstance(min_c, int) or isinstance(max_c, int):
        low = min_c if isinstance(min_c, int) else 1
        high = max_c if isinstance(max_c, int) else (planned or low)
        count_line = (
            f"The author requires between {low} and {high} chapters. Write {low} to "
            f"{high} blocks, numbered 1 upward. Do not stop early.\n\n"
        )
    else:
        count_line = (
            f"The master plot plans {planned} chapters. Write exactly {planned} blocks, "
            f"numbered 1 to {planned}, and do not stop early.\n\n"
            if planned and planned > 1
            else ""
        )
    parts.append(
        "Task: write the chapter outlines for the whole novel, in chapter order. "
        f"{count_line}"
        "For each chapter use exactly this format:\n\n"
        "## Chapter: <number>\n"
        "Title: <>\nPurpose: <>\nOpening: <>\nConflict: <>\nScenes: <>\n"
        "Characters: <>\nObjectives: <>\nClues introduced: <>\nClues reinforced: <>\n"
        "Emotion: <>\nHook: <>\nTransition: <>\n\n"
        "Scenes is a short numbered scene list in one line each, joined by ' | '. "
        "Objectives gives each character's aim in this chapter, joined by ' | '. "
        "Clues introduced and clues reinforced list clue labels from the mystery "
        "section, joined by ', '. Keep every chapter tied to a plot point from the "
        "master plot."
    )
    note = _revision_note(data, "the plot")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def plot_validation_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [
        _bible_block(data),
        _plot_block(data, "master_plot", "mystery", "plot_timeline", "arcs", "chapters"),
    ]
    targets = novel_targets(data)
    if targets:
        parts.append(targets)
    parts.append(
        "Task: validate this plot plan as an independent reviewer. Do not rewrite "
        "the plan. Check: does the number of chapter outlines match the author's "
        "chapter count requirement, does every Story Bible character arc appear, does every "
        "clue resolve, do the timeline dates agree, does each chapter serve the "
        "master plot, are stakes and pacing sustainable, and does the ending earn "
        "itself? Write one numbered finding per problem with a severity of "
        "Critical, High, Medium or Low and one sentence of evidence. End with a "
        "verdict of 'Ready to write' or 'Needs work' and a short 'What already "
        "works' list."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def _chapter_context_block(data: dict[str, Any]) -> str:
    return str(data.get("chapter_context") or "")


def _outline_scene_guidance(data: dict[str, Any]) -> str:
    """Scene count and per-scene word target for the author's chapter range."""

    goal = data.get("chapter_goal_words")
    if not isinstance(goal, int) or goal <= 0:
        goal = data.get("chapter_min_words")
    if not isinstance(goal, int) or goal <= 0:
        return (
            "Plan 2 to 6 scenes and give each scene a 'Target words' number; the "
            "scene targets must add up to the chapter goal."
        )
    count = max(2, min(6, round(goal / 1150)))
    per_scene = max(300, round(goal / count))
    return (
        f"Plan {count} scenes (between 2 and 6), each with a 'Target words' "
        f"number of about {per_scene:,} words. The scene targets must add up to "
        f"the chapter goal of about {goal:,} words."
    )


_CONTINUITY_RULES = (
    "Continuity rules (must follow): Do not copy, repeat or paraphrase any "
    "sentence or paragraph from the previous approved chapter. The previous "
    "chapter text is for continuity only; begin after its final sentence with "
    "new action. Never retell a scene or encounter that an earlier approved "
    "chapter already showed. Keep every object, sample, clue and piece of "
    "evidence separate and exact: use the same name, material and origin, "
    "never merge two objects into one, and never invent a duplicate of an "
    "object already taken. If a new item appears, make it clearly different "
    "and distinct. Keep the exact story day, time of day and remaining-day "
    "count from the approved outline and earlier approved chapters. Never "
    "write a different day or a different number of days left. Do not rename "
    "characters or change established facts."
)


def chapter_outline_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [_chapter_context_block(data)]
    parts.append(
        f"Task: write the detailed outline for chapter "
        f"{data.get('chapter_number') or '?'}, scene by scene, "
        "before any prose is written. First line: write the real chapter title "
        "as 'Title: The chapter title'. Never write angle brackets, quotes, "
        "Markdown or placeholder text around any value. Then for each scene use "
        "this format, writing the actual value after each colon:\n\n"
        "## Scene 1\n"
        "Location: The place\nTime: The story day and time\n"
        "Characters: Full names\nPOV: The point-of-view character\n"
        "Target words: A number\nObjective: What the POV character wants\n"
        "Conflict: What blocks them\nNew information: What changes or is learned\n"
        "Outcome: What happens\nTransition: How the scene moves to the next\n\n"
        "Repeat with Scene 2, Scene 3 and so on. "
        + _outline_scene_guidance(data)
        + " Group the scenes so scenes 1 to the midpoint are part 1 "
        "and the rest are part 2. Keep every scene tied to the approved outline. Do "
        "not write the chapter prose. Continue from where the latest previous "
        "approved chapter ends; do not plan scenes that retell events it already "
        "shows. Keep the same story day, time of day and remaining-day count as the "
        "previous approved chapter, and never move the clock backwards without a "
        "stated reason. Treat every object, sample, clue and piece of evidence as "
        "one fixed object; do not change its material, origin or name, and do not "
        "invent a second copy. If the author asked for changes that conflict with "
        "the plot-plan outline, follow the author's changes."
        + _chapter_length_note(data, outline=True)
    )
    note = _revision_note({**data, "revisions": data.get("outline_revisions")}, "the outline")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def chapter_draft_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [_chapter_context_block(data)]
    outline = str(data.get("approved_outline") or data.get("chapter_outline") or "")
    if outline:
        parts.append(
            "The approved detailed outline. Follow it scene by scene. If the story "
            "context contains a different chapter outline from the plot plan, the "
            "approved detailed outline wins. Continue from the end of the latest "
            "previous approved chapter and do not repeat events it already shows:\n"
            + outline
        )
    target = data.get("word_count_target")
    length_hint = _chapter_length_note(data)
    if not length_hint and isinstance(target, int) and target > 0:
        length_hint = _chapter_length_note({"chapter_min_words": target})
    parts.append(
        f"Task: write the complete draft of chapter "
        f"{data.get('chapter_number') or '?'}.{length_hint} "
        "Write natural prose only: no scene labels, no notes to the author, no "
        "summary of the plan. Respect the approved outline, the writing style "
        "guide (point of view, tense and voice) and the Story Bible. Keep mystery "
        "information boundaries: a character must not know what they have not "
        "learned yet.\n\n"
        + _CONTINUITY_RULES
    )
    note = _revision_note(data, "the draft")
    if note:
        parts.append(note)
    retry = data.get("length_retry")
    if isinstance(retry, dict):
        if retry.get("direction") == "long":
            parts.append(
                f"Your previous draft was {retry.get('words')} words, above the maximum of "
                f"{retry.get('maximum')} words. Write the chapter again and keep it at or "
                f"below {retry.get('maximum')} words. Tighten scenes and remove repetition "
                "instead of cutting the plot or the ending."
            )
        else:
            previous = str(data.get("previous_draft") or "").strip()
            ceiling = retry.get("maximum")
            floor = retry.get("minimum")
            limit_text = (
                f" and no more than {ceiling} words"
                if isinstance(ceiling, int) and ceiling > 0
                else ""
            )
            if previous:
                target = floor
                if (
                    isinstance(floor, int) and isinstance(ceiling, int)
                    and ceiling > floor
                ):
                    target = floor + max(1, (ceiling - floor) // 5)
                old_words = retry.get("words")
                old_words = old_words if isinstance(old_words, int) else 0
                needed = max((target if isinstance(target, int) else 1) - old_words, 1)
                parts.append(
                    f"Your previous draft was {retry.get('words')} words, below the required "
                    f"minimum of {floor} words. Expand the previous draft below to at least "
                    f"{target} words{limit_text} (the minimum is {floor} words). This is a hard "
                    f"requirement: add at least {needed} words of new material. Write at least "
                    "three new paragraphs of 150 words or more each that do not appear in the "
                    "previous draft, spread across the scenes (more dialogue, sensory detail, "
                    "interior thought and action). Keep every event, fact, name and detail of "
                    "the previous draft unless the author's change requests say otherwise. Do "
                    "not rewrite it from scratch, do not repeat scenes, and do not contradict "
                    "earlier chapters.\n\n"
                    f"Previous draft:\n{previous}\n\n"
                    f"Now write the complete expanded chapter text. It must be at least "
                    f"{floor} words long{limit_text}; aim for about {target} words, which is "
                    f"about {needed} words longer than the previous draft. Do not copy the "
                    "previous draft with small edits; write substantial new passages."
                )
            else:
                parts.append(
                    f"Your previous draft was only {retry.get('words')} words, below the required "
                    f"minimum of {floor} words. Write the chapter again from the start "
                    f"and make it at least {floor} words long. Expand every scene with "
                    "full dialogue, description and interior thought instead of summarising it."
                )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def _draft_outline_parts(data: dict[str, Any]) -> list[str]:
    parts = [_chapter_context_block(data)]
    outline = str(data.get("approved_outline") or data.get("chapter_outline") or "")
    if outline:
        parts.append(
            "The approved detailed outline. Follow it scene by scene. If the story "
            "context contains a different chapter outline from the plot plan, the "
            "approved detailed outline wins. Continue from the end of the latest "
            "previous approved chapter and do not repeat events it already shows:\n"
            + outline
        )
    parts.append(_CONTINUITY_RULES)
    return parts


def _part_length_phrase(data: dict[str, Any]) -> str:
    target = data.get("part_target_words")
    floor = data.get("part_min_words")
    if not isinstance(target, int) or target <= 0:
        return ""
    text = f" Aim for about {target:,} words"
    if isinstance(floor, int) and floor > 0:
        text += (
            f". This part has a hard minimum of {floor:,} words; do not stop "
            f"below {floor:,} words"
        )
    else:
        text += ". Do not stop early"
    return text + "."


def chapter_draft_part1_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _draft_outline_parts(data)
    scene_text = str(
        data.get("part_scenes") or "the first half of the approved outline"
    )
    parts.append(
        f"Task: write part 1 of 2 of the draft of chapter "
        f"{data.get('chapter_number') or '?'}. Write only this first part: "
        f"{scene_text}.{_part_length_phrase(data)} Start directly in the story "
        "where the approved outline begins. Write continuous natural prose for "
        "these scenes only: no chapter title, no scene labels, no part numbers, "
        "no notes to the author, no word counts and no summary of the plan. Stop "
        "after the last beat of the final scene for this part and do not write "
        "the later scenes. Respect the approved outline, the writing style guide "
        "(point of view, tense and voice) and the Story Bible. Keep mystery "
        "information boundaries: a character must not know what they have not "
        "learned yet. Start directly in new action after the previous approved "
        "chapter ending; do not reopen with its last paragraphs, setting summary "
        "or repeated scene."
    )
    note = _revision_note(data, "the draft")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def chapter_draft_part2_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _draft_outline_parts(data)
    tail = str(data.get("previous_part_text") or "").strip()
    if tail:
        parts.append(
            "The last words already written in part 1. Continue directly from "
            "this ending; do not repeat it:\n" + tail
        )
    scene_text = str(
        data.get("part_scenes") or "the rest of the chapter from the approved outline"
    )
    parts.append(
        f"Task: write part 2 of 2 of the draft of chapter "
        f"{data.get('chapter_number') or '?'}. Part 1 is already written. Write "
        f"only this second part: {scene_text}.{_part_length_phrase(data)} "
        "Continue directly from the last sentence of part 1, without repeating "
        "it, and cover the remaining scenes of the approved outline through the "
        "chapter's final beat and ending. Write continuous natural prose only: no "
        "chapter title, no scene labels, no part numbers, no notes to the author, "
        "no word counts and no summary of the plan. Respect the approved outline, "
        "the writing style guide (point of view, tense and voice) and the Story "
        "Bible. Keep mystery information boundaries: a character must not know "
        "what they have not learned yet."
    )
    note = _revision_note(data, "the draft")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def chapter_draft_extension_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _draft_outline_parts(data)
    draft = str(data.get("previous_draft") or "").strip()
    needed = data.get("length_needed")
    if isinstance(needed, int) and needed > 0:
        need_text = (
            f"You must write at least {needed:,} new words. Do not stop until "
            f"you pass {needed:,} words."
        )
    else:
        need_text = "Write enough new words to reach the required length."
    if draft:
        parts.append("The chapter text so far:\n" + draft)
    parts.append(
        "Task: the chapter text above is too short. Write ONLY new prose that "
        "continues from its final sentence. "
        + need_text
        + " Add several full paragraphs with new dialogue, sensory detail, "
        "interior thought and action. Do not repeat text already written, do not "
        "rewrite the draft, do not add notes, labels, word counts or a summary, "
        "and keep every established fact and name. The new prose will be added "
        "directly after the text."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def chapter_draft_trim_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _draft_outline_parts(data)
    draft = str(data.get("previous_draft") or "").strip()
    maximum = data.get("chapter_max_words")
    limit = (
        f" to at most {maximum:,} words"
        if isinstance(maximum, int) and maximum > 0
        else ""
    )
    if draft:
        parts.append("The chapter draft to tighten:\n" + draft)
    parts.append(
        f"Task: tighten the chapter draft above{limit}. Remove repetition and "
        "excess description, but keep every scene, every plot event, key dialogue "
        "and the ending. Do not add new plot. Write the complete tightened chapter "
        "text only as natural prose: no chapter title, no scene labels, no notes "
        "to the author, no word counts and no summary of the plan."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def chapter_draft_repair_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _draft_outline_parts(data)
    draft = str(data.get("previous_draft") or "").strip()
    findings = data.get("local_findings") or []
    finding_lines: list[str] = []
    for item in findings:
        if isinstance(item, dict):
            check = str(item.get("check") or "problem").replace("_", " ")
            message = str(item.get("message") or "").strip()
            if message:
                finding_lines.append(f"- {check}: {message}")
    if finding_lines:
        parts.append("Problems found by local checks:\n" + "\n".join(finding_lines))
    if draft:
        parts.append("The chapter draft to repair:\n" + draft)
    parts.append(
        "Task: repair the chapter draft above. Fix only the listed local problems. "
        "Remove copied or repeated text from earlier chapters and replace it with "
        "new prose that moves the story forward after the previous approved chapter. "
        "If the point of view is wrong, rewrite in the outline's point of view. Keep "
        "every scene, plot event, name, object, fact and the ending, and keep the "
        "chapter length inside the author's range. Do not copy from earlier chapters, "
        "do not add new plot and do not add notes, titles, labels or word counts. "
        "Write the complete repaired chapter text only as natural prose."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def _editorial_parts(data: dict[str, Any]) -> list[str]:
    parts = [_chapter_context_block(data)]
    text = str(data.get("chapter_text") or "")
    if text:
        parts.append(f"The chapter text under review:\n{text}")
    return parts


def _audit_messages(data: dict[str, Any], task: str) -> list[dict[str, str]]:
    parts = _editorial_parts(data)
    parts.append(task)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


_RULE = (
    "Write one numbered finding per problem. Each finding has exactly this "
    "form on one line: 'N. Severity (Critical, High, Medium, Low or Advisory) "
    "— Category: one sentence of evidence from the chapter text.' Then one "
    "line 'Verdict: Ready' or 'Verdict: Needs work'. Then a short 'What "
    "already works' list. If you find no problem, write 'No problems found.' "
    "Style preferences are Advisory at most, never Critical. Do not rewrite "
    "the chapter."
)


def audit_plot_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    return _audit_messages(
        data,
        "Task: audit this chapter against the approved master plot and the "
        "chapter outline as an independent reviewer. Do not use the writer's "
        "reasoning. Check plot function, conflict, stakes and pacing. Flag any "
        f"scene that retells events already shown in an earlier approved chapter. {_RULE}",
    )


def audit_continuity_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    return _audit_messages(
        data,
        "Task: audit this chapter for continuity as an independent reviewer. "
        "Do not use the writer's reasoning. Check facts, names, dates, places, "
        "objects, each object's material and origin, and what each character can "
        "know, against the context. Flag any sentence or paragraph copied or closely "
        "repeated from an earlier approved chapter, any day, time or remaining-day "
        "count that conflicts with earlier approved chapters, and any object, sample "
        f"or clue described differently or merged with another. {_RULE}",
    )


def audit_mystery_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    return _audit_messages(
        data,
        "Task: audit this chapter for mystery fairness as an independent "
        "reviewer. Check that clues are planted fairly, that no character "
        f"knows what they have not learned, and that no clue contradicts the plan. {_RULE}",
    )


def audit_character_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    return _audit_messages(
        data,
        "Task: audit this chapter for character as an independent reviewer. "
        "Check motivation, voice, growth and relationships against the Story "
        f"Bible and the chapter outline. {_RULE}",
    )


def audit_style_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    return _audit_messages(
        data,
        "Task: audit this chapter for style as an independent reviewer. Check "
        "point of view, tense, tone and readability. Style preferences are "
        f"Advisory only, never continuity violations. {_RULE}",
    )


def _repair_parts(data: dict[str, Any]) -> list[str]:
    parts = _editorial_parts(data)
    for key, label in (
        ("audit_plot", "Plot audit"),
        ("audit_continuity", "Continuity audit"),
        ("audit_mystery", "Mystery audit"),
        ("audit_character", "Character audit"),
        ("audit_style", "Style audit"),
    ):
        text = str(data.get(key) or "")
        if text:
            parts.append(f"{label}:\n{text}")
    return parts


def repair_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _repair_parts(data)
    finding_lines: list[str] = []
    for item in data.get("local_findings") or []:
        if not isinstance(item, dict):
            continue
        check = str(item.get("check") or "problem").replace("_", " ")
        message = str(item.get("message") or "").strip()
        if message:
            finding_lines.append(f"- {check}: {message}")
    if finding_lines:
        parts.append(
            "Problems found by local checks:\n" + "\n".join(finding_lines)
        )
    parts.append(
        "Task: repair this chapter. Fix only the problems the audits name. "
        "Keep every unaffected line word for word. Do not add new scenes, "
        "characters or plot points. Do not change the meaning of correct "
        "passages. Write the complete repaired chapter text only: no labels, "
        "no notes, no summary of the changes."
    )
    note = _revision_note(data, "the repaired chapter")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def recheck_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _repair_parts(data)
    repaired = str(data.get("repair2") or data.get("repair") or "")
    if repaired:
        parts.append(f"The repaired chapter to recheck:\n{repaired}")
    parts.append(
        "Task: recheck this repaired chapter against the audits above as an "
        "independent reviewer. For each numbered finding, write one line: "
        "'N. Fixed' or 'N. Still open: one short reason'. Do not rewrite the "
        "chapter. End with a verdict of 'Ready' or 'Needs work'."
    )
    recheck = str(data.get("recheck") or "")
    if recheck:
        parts.append(f"Previous recheck:\n{recheck}")
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def proofreading_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = _editorial_parts(data)
    repaired = str(data.get("repair2") or data.get("repair") or data.get("chapter_text") or "")
    if repaired:
        parts.append(f"The repaired chapter to proofread:\n{repaired}")
    parts.append(
        "Task: proofread this chapter. Fix only spelling, grammar and "
        "punctuation. Do not rewrite prose, do not change meaning, do not "
        "add or remove sentences. Write the complete proofread chapter text "
        "only."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
    ]


def memory_update_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [_chapter_context_block(data)]
    final_text = str(
        data.get("final_text")
        or data.get("chapter_draft")
        or data.get("proofreading")
        or data.get("chapter_text")
        or ""
    )
    if final_text:
        parts.append(f"The approved chapter text:\n{final_text}")
    parts.append(
        "Task: update the story memory for chapter "
        f"{data.get('chapter_number') or '?'} from the approved text only.\n\n"
        "Accuracy rules:\n"
        "- Record only what the approved text shows. Do not invent facts, do not "
        "rewrite the chapter, and do not add new plot.\n"
        "- Copy the exact story day, time of day and remaining-day count from the "
        "approved text. In the Summary, Event Date and Thread Detail, never write a "
        "different day or a different number of days left. If the chapter does not "
        "name a day, use the latest known day from the story memory and the time "
        "shown in the chapter.\n"
        "- Keep every object, sample, clue and piece of evidence separate and exact. "
        "Do not merge two objects into one fact, and do not give an object a material "
        "or origin the approved text does not give it.\n"
        "- Characters: write full names separated by semicolons. Keep roles or "
        "descriptions inside parentheses; do not split a parenthetical description "
        "at a comma into another character.\n"
        "- Use Clue update Action: resolved only when the approved text actually "
        "answers the clue in this chapter; otherwise use introduced or advanced.\n\n"
        "Write exactly these sections, in this order:\n\n"
        "## Summary\n"
        "One short paragraph: what happens in this chapter from beginning to end, "
        "in story order. Cover the whole chapter, including the ending and every "
        "major death, revelation or change of location.\n\n"
        "## Fact: <subject>\n"
        "Predicate: ...\nObject: ...\nCategory: ...\n\n"
        "## Knowledge: <character name, or Reader>\n"
        "Type: knows, believes, suspects or false belief\nFact: one short sentence\n\n"
        "## Event: <title>\n"
        "Date: ...\nDuration: ...\nLocation: ...\n"
        "Characters: Full Name; Second Full Name (role, detail)\nDescription: ...\n\n"
        "## Thread: <open question>\n"
        "Status: open or resolved\nDetail: ...\n\n"
        "## Clue update: <clue label already used in the story>\n"
        "Action: introduced, advanced or resolved\nDetail: ...\n\n"
        "Repeat the Fact, Knowledge, Event, Thread and Clue update blocks as "
        "needed. Write 'None.' under a heading when the chapter has nothing of "
        "that kind."
    )
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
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


def whole_novel_review_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    parts = [str(data.get("novel_context") or "")]
    count = data.get("chapter_count")
    count_text = (
        f"The novel has {count} approved chapter(s). "
        if isinstance(count, int) and count > 0 else ""
    )
    targets = novel_targets(data)
    if targets:
        parts.append(targets)
    parts.append(
        "Task: review the finished novel as a whole. " + count_text +
        "Check the overall plot, character arcs and endings, narrative "
        "consistency, whether mysteries are resolved, still-open questions, "
        "the timeline, pacing, repetition, dialogue, tone, chapter "
        "transitions, the opening and the ending, and language quality. "
        "Write one numbered finding per issue, each in the form "
        "'N. <severity>: <category>: <what is wrong>'. Severity is one of "
        "critical, high, medium, low or advisory. End with a verdict of "
        "'Ready to publish' or 'Needs work', then one short paragraph on the "
        "three most important remaining changes. Do not rewrite any chapter, "
        "do not invent new plot, and do not claim anything is approved."
    )
    note = _revision_note(data, "the whole-novel review")
    if note:
        parts.append(note)
    return [
        {"role": "system", "content": _BASE},
        {"role": "user", "content": "\n\n".join(p for p in parts if p)},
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
            targets=novel_targets(data),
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
    if step_key == "master_plot":
        return master_plot_messages(data)
    if step_key == "mystery":
        return mystery_messages(data)
    if step_key == "plot_timeline":
        return plot_timeline_messages(data)
    if step_key == "arcs":
        return arcs_messages(data)
    if step_key == "chapters":
        return chapters_messages(data)
    if step_key == "plot_validation":
        return plot_validation_messages(data)
    if step_key == "chapter_outline":
        return chapter_outline_messages(data)
    if step_key == "chapter_draft":
        return chapter_draft_messages(data)
    if step_key == "chapter_draft_part1":
        return chapter_draft_part1_messages(data)
    if step_key == "chapter_draft_part2":
        return chapter_draft_part2_messages(data)
    if step_key == "chapter_draft_extension":
        return chapter_draft_extension_messages(data)
    if step_key == "chapter_draft_trim":
        return chapter_draft_trim_messages(data)
    if step_key == "chapter_draft_repair":
        return chapter_draft_repair_messages(data)
    if step_key == "audit_plot":
        return audit_plot_messages(data)
    if step_key == "audit_continuity":
        return audit_continuity_messages(data)
    if step_key == "audit_mystery":
        return audit_mystery_messages(data)
    if step_key == "audit_character":
        return audit_character_messages(data)
    if step_key == "audit_style":
        return audit_style_messages(data)
    if step_key in ("repair", "repair2"):
        return repair_messages(data)
    if step_key in ("recheck", "recheck2"):
        return recheck_messages(data)
    if step_key == "proofreading":
        return proofreading_messages(data)
    if step_key == "memory_update":
        return memory_update_messages(data)
    if step_key == "whole_novel_review":
        return whole_novel_review_messages(data)
    raise KeyError(step_key)


__all__ = [
    "arcs_messages",
    "audit_character_messages",
    "audit_continuity_messages",
    "audit_mystery_messages",
    "audit_plot_messages",
    "audit_style_messages",
    "bible_section_messages",
    "brainstorm_messages",
    "chapter_draft_extension_messages",
    "chapter_draft_messages",
    "chapter_draft_part1_messages",
    "chapter_draft_part2_messages",
    "chapter_draft_repair_messages",
    "chapter_draft_trim_messages",
    "chapter_outline_messages",
    "chapters_messages",
    "concept_messages",
    "critique_messages",
    "dossier_messages",
    "master_plot_messages",
    "memory_update_messages",
    "messages_for_step",
    "more_facts",
    "novel_targets",
    "mystery_messages",
    "overview_messages",
    "plot_timeline_messages",
    "plot_validation_messages",
    "proofreading_messages",
    "recheck_messages",
    "repair_messages",
    "scenario_messages",
    "validation_messages",
    "whole_novel_review_messages",
]
