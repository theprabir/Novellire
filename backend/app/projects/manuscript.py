"""Manuscript compilation: approved chapters become a formatted Word file.

The manuscript is built only from approved chapters, in chapter order.
Nothing in the novel is changed: this module reads the stored chapters and
writes one ``.docx`` file under ``Manuscript/exports``. Every build is
recorded as an export job, and the same build can be downloaded again.

The document has a title page (the novel name, and the author name when the
novel settings give one), a contents list, and one page per chapter with a
chapter heading. Page breaks, page numbers in the footer, a running header
with the novel name, and simple typography come from the formatting below.
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from sqlmodel import col, select

from app.core.app_files import read_json
from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.database.models import Chapter, ExportJob
from app.database.session import session_scope
from app.projects.layout import ProjectLayout
from app.projects.marker import ProjectSettingsDocument

logger = get_logger("projects.manuscript")

EXPORT_DIR = "Manuscript/exports"
TITLE_PAGE_TEXT = "A novel"
SUPPORTED_FORMATS = ("docx", "markdown", "txt")


class ManuscriptError(NovellireError):
    """The manuscript could not be built or opened."""

    code = "manuscript_failed"
    http_status = 400
    default_message = "Novellire could not build the manuscript. Nothing was changed."


class ManuscriptNotFoundError(ManuscriptError):
    """That export is not in this novel."""

    code = "manuscript_not_found"
    http_status = 404
    default_message = "That manuscript export is not in this novel."


def _project_id(root: Path) -> str:
    return ProjectLayout(root=root).require_marker().project_id


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise ManuscriptError(
            "Novellire only writes inside the novel folder.",
            details={"reason": "path_traversal"},
        ) from exc


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _author_name(root: Path) -> str:
    path = ProjectLayout(root=root).settings_path
    if not path.is_file():
        return ""
    try:
        settings = ProjectSettingsDocument.model_validate(read_json(path))
    except Exception:  # a broken settings file must not stop an export
        logger.warning("Could not read project settings for the title page", exc_info=True)
        return ""
    return (settings.author_name or "").strip()


def _paragraphs(text: str) -> list[str]:
    """Split chapter text into paragraphs on blank lines."""

    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    return [block.strip() for block in blocks if block.strip()]


def _word_count(paragraphs: list[str]) -> int:
    return sum(len(paragraph.split()) for paragraph in paragraphs)


def _chapters(root: Path) -> list[dict[str, Any]]:
    """Every approved chapter, in order, with its paragraphs and word count."""

    with session_scope(root) as session:
        rows = session.scalars(
            select(Chapter)
            .where(Chapter.project_id == _project_id(root))
            .where(Chapter.is_approved == True)  # noqa: E712
            .order_by(col(Chapter.chapter_number))
        ).all()
        result: list[dict[str, Any]] = []
        for row in rows:
            paragraphs = _paragraphs(row.approved_content or "")
            result.append({
                "chapter_number": row.chapter_number,
                "title": row.title or "",
                "paragraphs": paragraphs,
                "word_count": row.word_count or _word_count(paragraphs),
            })
        return result


def _heading(chapter: dict[str, Any]) -> str:
    title = str(chapter.get("title") or "").strip()
    if title:
        return f"Chapter {chapter['chapter_number']}: {title}"
    return f"Chapter {chapter['chapter_number']}"


def _add_page_number(paragraph: Any) -> None:
    """Put a PAGE field into the footer paragraph."""

    run = paragraph.add_run()
    fld_char_1 = OxmlElement("w:fldChar")
    fld_char_1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_char_2 = OxmlElement("w:fldChar")
    fld_char_2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char_1)
    run._r.append(instr)
    run._r.append(fld_char_2)


def _build_docx(title: str, author: str, chapters: list[dict[str, Any]]) -> bytes:
    document = Document()
    normal = document.styles["Normal"]
    normal.font.name = "Georgia"
    normal.font.size = Pt(12)
    normal.paragraph_format.space_after = Pt(12)
    normal.paragraph_format.line_spacing = 1.5

    section = document.sections[0]
    section.footer.is_linked_to_previous = False
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_page_number(footer)
    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    header.add_run(title)

    for _ in range(6):
        document.add_paragraph()
    heading = document.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run(title)
    run.font.size = Pt(28)
    run.bold = True
    if author:
        byline = document.add_paragraph()
        byline.alignment = WD_ALIGN_PARAGRAPH.CENTER
        byline_run = byline.add_run(f"by {author}")
        byline_run.font.size = Pt(14)
    kind = document.add_paragraph()
    kind.alignment = WD_ALIGN_PARAGRAPH.CENTER
    kind_run = kind.add_run(TITLE_PAGE_TEXT)
    kind_run.font.size = Pt(12)

    document.add_page_break()
    contents = document.add_heading("Contents", level=1)
    contents.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for chapter in chapters:
        line = document.add_paragraph(_heading(chapter))
        line.paragraph_format.space_after = Pt(6)

    for chapter in chapters:
        document.add_page_break()
        title_paragraph = document.add_heading(_heading(chapter), level=1)
        title_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for paragraph_text in chapter["paragraphs"]:
            paragraph = document.add_paragraph(paragraph_text)
            paragraph.paragraph_format.first_line_indent = Pt(24)

    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _build_plain(
    title: str, author: str, chapters: list[dict[str, Any]], *, markdown: bool
) -> str:
    """Build the Markdown or plain-text manuscript. Only the marks differ."""

    lines = [f"# {title}" if markdown else title]
    if author:
        lines.append(f"by {author}")
    lines.append(TITLE_PAGE_TEXT)
    lines += ["", "## Contents" if markdown else "Contents"]
    for chapter in chapters:
        heading = _heading(chapter)
        lines.append(f"- {heading}" if markdown else heading)
    for chapter in chapters:
        heading = _heading(chapter)
        lines += ["", f"## {heading}" if markdown else heading, ""]
        for paragraph in chapter["paragraphs"]:
            lines += [paragraph, ""]
    return "\n".join(lines).rstrip() + "\n"


_BUILDERS: dict[str, Callable[[str, str, list[dict[str, Any]]], bytes]] = {
    "docx": _build_docx,
    "txt": lambda t, a, c: _build_plain(t, a, c, markdown=False).encode("utf-8"),
    "markdown": lambda t, a, c: _build_plain(t, a, c, markdown=True).encode("utf-8"),
}


def build_manuscript(root: Path, manuscript_format: str = "docx") -> dict[str, Any]:
    """Build the manuscript from every approved chapter and record the job.

    Returns the job summary. Raises :class:`ManuscriptError` when the novel
    has no approved chapter, or :class:`ValueError` for an unknown format.
    """

    if manuscript_format not in SUPPORTED_FORMATS:
        raise ValueError(manuscript_format)
    root = root.resolve()
    marker = ProjectLayout(root=root).require_marker()
    chapters = _chapters(root)
    if not chapters:
        raise ManuscriptError(
            "There is no approved chapter to put in a manuscript. "
            "Approve a chapter in Chapter production first."
        )
    title = marker.name or "Untitled novel"
    author = _author_name(root)
    suffix = {"docx": ".docx", "txt": ".txt", "markdown": ".md"}[manuscript_format]

    directory = root / EXPORT_DIR
    directory.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "novel"
    filename = f"{slug}-{_stamp()}{suffix}"
    path = directory / filename
    temporary = directory / f".tmp-{uuid.uuid4().hex[:8]}-{filename}"

    try:
        data = _BUILDERS[manuscript_format](title, author, chapters)
        temporary.write_bytes(data)
        os.replace(temporary, path)
    except ManuscriptError:
        temporary.unlink(missing_ok=True)
        raise
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        raise ManuscriptError(
            "Novellire could not write the manuscript file. Check free disk space.",
            details={"reason": "write_failed"},
        ) from exc

    relative = _rel(root, path)
    total_words = sum(chapter["word_count"] for chapter in chapters)
    first = chapters[0]["chapter_number"]
    last = chapters[-1]["chapter_number"]
    chapter_range = f"{first}-{last}" if first != last else f"{first}"
    with session_scope(root) as session:
        job = ExportJob(
            project_id=marker.project_id,
            format=manuscript_format,
            output_path=relative,
            chapter_range=chapter_range,
            status="completed",
            completed_at=datetime.now(UTC),
        )
        session.add(job)
        session.flush()
        job_id = job.job_id

    logger.info("Built manuscript %s (%d chapters)", relative, len(chapters))
    return {
        "job_id": job_id,
        "format": manuscript_format,
        "file": relative,
        "filename": filename,
        "size_bytes": path.stat().st_size,
        "chapters": len(chapters),
        "word_count": total_words,
        "chapter_range": chapter_range,
        "status": "completed",
        "created_at": datetime.now(UTC).isoformat(),
    }


def list_manuscripts(root: Path) -> list[dict[str, Any]]:
    """Every manuscript export recorded for this novel, newest first."""

    root = root.resolve()
    with session_scope(root) as session:
        rows = session.scalars(
            select(ExportJob)
            .where(ExportJob.project_id == _project_id(root))
            .where(col(ExportJob.format).in_(list(SUPPORTED_FORMATS)))
            .order_by(col(ExportJob.created_at).desc())
        ).all()
        result: list[dict[str, Any]] = []
        for row in rows:
            path = root / row.output_path
            result.append({
                "job_id": row.job_id,
                "format": row.format,
                "file": row.output_path,
                "filename": path.name,
                "size_bytes": path.stat().st_size if path.is_file() else 0,
                "chapter_range": row.chapter_range or "",
                "status": row.status,
                "created_at": row.created_at,
                "exists": path.is_file(),
            })
        return result


def manuscript_path(root: Path, job_id: str) -> tuple[Path, str]:
    """Return the stored file for one export job, or raise if it is not there."""

    root = root.resolve()
    with session_scope(root) as session:
        job = session.get(ExportJob, job_id)
        if (
            job is None
            or job.project_id != _project_id(root)
            or job.format not in SUPPORTED_FORMATS
        ):
            raise ManuscriptNotFoundError()
        relative = job.output_path
    path = root / relative
    if not path.is_file():
        raise ManuscriptError("That manuscript file is missing from the novel folder.")
    return path, path.name


def manuscript_overview(root: Path) -> dict[str, Any]:
    """The approved chapters that go into the manuscript, and past exports."""

    chapters = _chapters(root.resolve())
    return {
        "chapters": [
            {
                "chapter_number": chapter["chapter_number"],
                "title": chapter["title"] or None,
                "word_count": chapter["word_count"],
            }
            for chapter in chapters
        ],
        "chapter_count": len(chapters),
        "word_count": sum(chapter["word_count"] for chapter in chapters),
        "exports": list_manuscripts(root),
    }
