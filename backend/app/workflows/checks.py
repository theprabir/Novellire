"""Local, deterministic cleanup and checks for chapter drafts.

These checks cost no model requests. They remove model-added titles, scene
labels and notes, count words on prose only, and report simple problems the
author should see before approval.
"""

from __future__ import annotations

import re
from collections import Counter

_LEADING_TITLE = re.compile(
    r"^(?:#{1,6}\s*)?(?:\*\*)?(?:Title\s*:.*|Chapter\s+(?:\d+|[IVXLCDM]+)\b.*)$",
    re.I,
)
_LEADING_BOLD = re.compile(r"^\*\*[^*]{1,120}\*\*$")
_LABEL_LINE = re.compile(
    r"^(?:#{1,6}\s*)?(?:\*\*)?(?:Scene|Part)\s+(?:\d+|[IVXLCDM]+)\b\s*(?::.*)?"
    r"(?:\*\*)?$",
    re.I,
)
_ANY_HEADING = re.compile(r"^#{1,6}\s+\S")
_HR = re.compile(r"^(?:[-*_]\s*){3,}$")
_META_PARA = re.compile(
    r"^(?:#{1,6}\s*)?(?:\*\*)?(?:word count(?:\s+check)?|note to the author|"
    r"author'?s note to the author|as an ai\b|chapter summary|summary of the chapter|"
    r"this chapter (?:is|contains)\b|in this chapter,? i\b|draft length|length check)"
    r"\b.*$",
    re.I | re.S,
)
_META_RESIDUE = re.compile(
    r"\bword count\b|\bas an ai\b|\bnote to the author\b|\bend of chapter\b",
    re.I,
)
_POV_LINE = re.compile(r"(?im)^\s*POV\s*:\s*(.+?)\s*$")
_FIRST_PERSON = re.compile(r"\b(I|me|my|mine|myself)\b")


def strip_model_artifacts(text: str) -> str:
    """Remove model-added titles, labels and trailing notes from draft prose."""

    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").strip()
    lines = text.split("\n")
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        if _LEADING_TITLE.match(stripped) or _LABEL_LINE.match(stripped):
            index += 1
            continue
        if _LEADING_BOLD.match(stripped) and re.search(
            r"chapter|part|scene|title", stripped, re.I
        ):
            index += 1
            continue
        break
    kept: list[str] = []
    for line in lines[index:]:
        stripped = line.strip()
        if _LABEL_LINE.match(stripped) or _HR.match(stripped):
            continue
        if _ANY_HEADING.match(stripped) and re.match(
            r"^#{1,6}\s+(?:chapter|part|scene)\b", stripped, re.I
        ):
            continue
        kept.append(line.rstrip())
    cleaned = "\n".join(kept).strip()
    paragraphs = re.split(r"\n\s*\n", cleaned) if cleaned else []
    while paragraphs and _META_PARA.match(paragraphs[-1].strip()):
        paragraphs.pop()
    return "\n\n".join(p.strip() for p in paragraphs if p.strip()).strip()


def prose_word_count(text: str) -> int:
    """Count words on prose lines only (no headings, labels or rules)."""

    cleaned = strip_model_artifacts(text)
    words = 0
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _ANY_HEADING.match(stripped) or _HR.match(stripped):
            continue
        if _LABEL_LINE.match(stripped) or _LEADING_TITLE.match(stripped):
            continue
        words += len(stripped.split())
    return words


def tail_words(text: str, count: int = 250) -> str:
    """The last ``count`` words of a text, for continuing a draft."""

    words = (text or "").split()
    if len(words) <= count:
        return " ".join(words)
    return " ".join(words[-count:])


def outline_scene_count(outline: str) -> int:
    """How many scene headings the detailed outline has."""

    return len(
        re.findall(
            r"(?im)^\s*(?:#{1,6}\s*)?(?:\*\*)?Scene\s+\d+\b",
            outline or "",
        )
    )


_TITLE_WRAPPERS = (
    ("<", ">"), ('"', '"'), ("'", "'"), ("*", "*"), ("_", "_"),
    ("`", "`"), ("[", "]"), ("\u201c", "\u201d"),
)
_OUTLINE_FIELD = re.compile(
    r"^(?P<prefix>\s*(?:#{1,6}\s*)?(?:\*\*)?[A-Za-z][A-Za-z0-9 /_-]{0,30}\s*:\s*)"
    r"<(?P<value>[^<>\n]*)>\s*$"
)


def clean_title(value: str) -> str:
    """Remove model wrappers and placeholders from a chapter title."""

    text = " ".join(str(value or "").strip().split())
    text = re.sub(r"(?i)^title\s*:\s*", "", text).strip()
    changed = True
    while changed and text:
        changed = False
        for left, right in _TITLE_WRAPPERS:
            if len(text) >= 2 and text.startswith(left) and text.endswith(right):
                text = text[len(left):-len(right)].strip()
                changed = True
                break
        if text and text[0] in "<\"'*_`[":
            text = text[1:].strip()
            changed = True
        if text and text[-1] in ">\"'*_`]":
            text = text[:-1].strip()
            changed = True
    return text.strip(" .:-")[:200]


def clean_outline_fields(text: str) -> str:
    """Remove angle-bracket placeholders around 'Field: <value>' lines."""

    if not text:
        return ""
    lines: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        match = _OUTLINE_FIELD.match(line)
        if match:
            value = match.group("value").strip()
            lines.append(match.group("prefix") + value if value else line)
        else:
            lines.append(line)
    return "\n".join(lines)


def split_names(value: str) -> list[str]:
    """Split a name list on top-level commas or semicolons only.

    Commas inside parentheses stay part of one name, so a role such as
    ``Jabez (turnkey, sleeping)`` is not split into two characters.
    """

    raw = str(value or "").strip()
    if not raw or raw.lower() in ("none", "n/a"):
        return []
    parts: list[str] = []
    buffer: list[str] = []
    depth = 0
    for char in raw:
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        if char in ",;" and depth == 0:
            piece = "".join(buffer).strip()
            if piece:
                parts.append(piece)
            buffer = []
        else:
            buffer.append(char)
    piece = "".join(buffer).strip()
    if piece:
        parts.append(piece)
    return parts


def _normalize_space(text: str) -> str:
    return " ".join(str(text or "").lower().split())


def _split_sentences(text: str) -> list[str]:
    cleaned = strip_model_artifacts(text or "")
    return [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+", cleaned)
        if part.strip()
    ]


def _sentence_key(sentence: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", sentence.lower()).strip()


def strip_previous_chapter_repeats(text: str, previous_text: str = "") -> str:
    """Drop exact repeated paragraphs at the start copied from an old chapter."""

    cleaned = strip_model_artifacts(text)
    previous = strip_model_artifacts(previous_text or "")
    if not cleaned or not previous:
        return cleaned
    previous_paragraphs = {
        _normalize_space(part)
        for part in re.split(r"\n\s*\n", previous)
        if len(_normalize_space(part)) >= 60
    }
    previous_all = _normalize_space(previous)
    paragraphs = [
        part.strip() for part in re.split(r"\n\s*\n", cleaned) if part.strip()
    ]
    while paragraphs:
        key = _normalize_space(paragraphs[0])
        if (
            len(key) >= 60
            and (key in previous_paragraphs or key in previous_all)
        ):
            paragraphs.pop(0)
        else:
            break
    return "\n\n".join(paragraphs).strip()


def _previous_copy_finding(text: str, previous_text: str) -> str:
    previous = strip_model_artifacts(previous_text or "")
    if not previous or not text:
        return ""
    previous_sentences = {
        _sentence_key(sentence)
        for sentence in _split_sentences(previous)
        if len(_sentence_key(sentence).split()) >= 8
    }
    copied = [
        sentence for sentence in _split_sentences(text)
        if _sentence_key(sentence) in previous_sentences
    ]
    if copied:
        words = sum(len(sentence.split()) for sentence in copied)
        return (
            f"{len(copied)} sentence(s) ({words:,} words) repeat text from "
            "an earlier approved chapter."
        )
    previous_all = _normalize_space(previous)
    copied_paragraphs = [
        part for part in re.split(r"\n\s*\n", text)
        if len(_normalize_space(part)) >= 100
        and _normalize_space(part) in previous_all
    ]
    if copied_paragraphs:
        words = sum(len(part.split()) for part in copied_paragraphs)
        return (
            f"{len(copied_paragraphs)} paragraph(s) ({words:,} words) repeat "
            "text from an earlier approved chapter."
        )
    previous_tokens = re.findall(r"[a-z0-9']+", previous.lower())
    current_tokens = re.findall(r"[a-z0-9']+", text.lower())
    if len(previous_tokens) >= 10 and len(current_tokens) >= 10:
        previous_shingles = {
            tuple(previous_tokens[index:index + 10])
            for index in range(len(previous_tokens) - 9)
        }
        current_shingles = {
            tuple(current_tokens[index:index + 10])
            for index in range(len(current_tokens) - 9)
        }
        shared = current_shingles & previous_shingles
        if len(shared) >= 2:
            return (
                f"{len(shared)} long phrase(s) repeat wording from an "
                "earlier approved chapter."
            )
    return ""


PROMPT_CUSHION = 1.15
DEFAULT_GOAL_SHARE = 0.35


def chapter_length_plan(
    minimum: int | None, maximum: int | None, *, parts: int = 2
) -> dict[str, object]:
    """Split the author's chapter range into two concrete writing parts.

    ``floor`` is the per-part minimum, so all floors add up to the chapter
    minimum. ``ceiling`` is the per-part maximum, so all ceilings add up to the
    chapter maximum. ``target`` is the number sent to the model: it sits above
    the working goal so normal model under-shooting still lands inside the
    author's range. It is capped at the part ceiling.
    """

    low = minimum if isinstance(minimum, int) and minimum > 0 else None
    high = maximum if isinstance(maximum, int) and maximum > 0 else None
    if low is not None and high is not None and high < low:
        low, high = high, low
    count = max(1, parts)
    if low is not None and high is not None:
        goal = low + round((high - low) * DEFAULT_GOAL_SHARE)
    elif low is not None:
        goal = round(low * 1.18)
    elif high is not None:
        goal = round(high * 0.85)
    else:
        return {
            "minimum": None,
            "maximum": None,
            "goal": None,
            "parts": [
                {"desired": None, "target": None, "floor": None, "ceiling": None}
                for _ in range(count)
            ],
        }
    goal = max(goal, 1)
    base, rem = divmod(goal, count)
    desired = [base + (1 if index < rem else 0) for index in range(count)]
    if low is not None:
        floor_base, floor_rem = divmod(low, count)
        floors: list[int | None] = [
            floor_base + (1 if index < floor_rem else 0) for index in range(count)
        ]
    else:
        floors = [None] * count
    if high is not None:
        ceil_base, ceil_rem = divmod(high, count)
        ceilings: list[int | None] = [
            ceil_base + (1 if index < ceil_rem else 0) for index in range(count)
        ]
    else:
        ceilings = [None] * count
    result_parts: list[dict[str, int | None]] = []
    for index in range(count):
        target = max(1, round(desired[index] * PROMPT_CUSHION))
        item_ceiling = ceilings[index]
        if item_ceiling is not None:
            target = min(target, item_ceiling)
        item_floor = floors[index]
        if item_floor is not None:
            target = max(target, item_floor)
        result_parts.append({
            "desired": desired[index],
            "target": target,
            "floor": floors[index],
            "ceiling": ceilings[index],
        })
    return {"minimum": low, "maximum": high, "goal": goal, "parts": result_parts}


def check_chapter(
    text: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    outline: str = "",
    previous_text: str = "",
) -> list[dict[str, str]]:
    """Report simple problems in a chapter draft without using a model."""

    cleaned = strip_model_artifacts(text)
    findings: list[dict[str, str]] = []

    def add(severity: str, name: str, message: str) -> None:
        findings.append({"severity": severity, "check": name, "message": message})

    words = prose_word_count(cleaned)
    if _META_RESIDUE.search(cleaned):
        add("high", "meta_text", "A model note or word-count comment is still in the text.")
    for line in cleaned.splitlines():
        stripped = line.strip()
        if (
            _ANY_HEADING.match(stripped)
            or _LABEL_LINE.match(stripped)
            or _LEADING_TITLE.match(stripped)
        ):
            add("medium", "heading", "A heading, title or scene label is still in the text.")
            break
    if isinstance(minimum, int) and minimum > 0 and words < minimum:
        add(
            "high",
            "word_count",
            f"The draft has {words:,} words, below the minimum of {minimum:,} words.",
        )
    if isinstance(maximum, int) and maximum > 0 and words > maximum:
        add(
            "medium",
            "word_count",
            f"The draft has {words:,} words, above the maximum of {maximum:,} words.",
        )

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    seen: Counter[str] = Counter()
    for paragraph in paragraphs:
        if len(paragraph) >= 100:
            seen[" ".join(paragraph.lower().split())] += 1
    repeats = [key for key, count in seen.items() if count > 1]
    if repeats:
        add(
            "medium",
            "repeated_paragraph",
            f"{len(repeats)} paragraph(s) repeat earlier text.",
        )

    tokens = re.findall(r"[a-z0-9']+", cleaned.lower())
    if len(tokens) >= 24:
        shingles = Counter(
            tuple(tokens[index : index + 8]) for index in range(len(tokens) - 7)
        )
        worst = [(phrase, count) for phrase, count in shingles.items() if count >= 3]
        if worst:
            phrase, _count = max(worst, key=lambda item: item[1])
            add("medium", "repeated_phrase", 'Repeated phrase: "' + " ".join(phrase) + '".')

    if previous_text:
        previous_problem = _previous_copy_finding(cleaned, previous_text)
        if previous_problem:
            add("high", "previous_chapter_copy", previous_problem)

    povs = [match.strip() for match in _POV_LINE.findall(outline or "")]
    if povs and words >= 200:
        joined = " | ".join(povs).lower()
        first_count = len(_FIRST_PERSON.findall(cleaned))
        rate = first_count * 1000 / words
        if "first person" in joined or joined.strip() == "i":
            if rate < 5:
                add(
                    "medium",
                    "point_of_view",
                    "The outline is first person, but the draft seldom uses "
                    "first-person pronouns.",
                )
        elif not any(term in joined for term in ("first", "second")) and rate > 35:
            add(
                "medium",
                "point_of_view",
                "First-person pronouns are frequent although the outline's point of "
                "view is not first person.",
            )
    return findings


__all__ = [
    "chapter_length_plan",
    "check_chapter",
    "clean_outline_fields",
    "clean_title",
    "outline_scene_count",
    "prose_word_count",
    "split_names",
    "strip_model_artifacts",
    "strip_previous_chapter_repeats",
    "tail_words",
]
