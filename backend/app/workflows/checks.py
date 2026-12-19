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


def check_chapter(
    text: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    outline: str = "",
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
    "check_chapter",
    "outline_scene_count",
    "prose_word_count",
    "strip_model_artifacts",
    "tail_words",
]
