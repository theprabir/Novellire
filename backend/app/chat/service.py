"""Conversation storage and prompt building for the chat interface.

A conversation belongs to one novel and lives in that novel's database, so
reopening a novel folder restores its chats. The assistant is only given the
novel title, the recent messages of this conversation and the text of any
attached files — nothing else leaves the project.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import UploadFile, status
from sqlmodel import col, select

from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.database.models import (
    Attachment,
    Chapter,
    ChapterSummary,
    Conversation,
    Message,
    StoryBibleRecord,
)
from app.database.session import session_scope
from app.models import client as model_client
from app.models.profiles import Profile
from app.models.selection import Selection
from app.models.usage import estimate_tokens, record
from app.projects.layout import ProjectLayout

logger = get_logger("chat.service")

ATTACHMENT_DIR = ".novellire/attachments"

#: Largest attachment Novellire accepts (bytes) and reads as text (characters).
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024
MAX_ATTACHMENT_CHARS = 60_000
MAX_MESSAGE_CHARS = 20_000
MAX_CONTEXT_MESSAGES = 20

#: Files whose text Novellire can read in Phase 4.
TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".json", ".csv", ".log", ".yaml", ".yml"}


class ConversationNotFoundError(NovellireError):
    """That conversation is not in this novel."""

    code = "conversation_not_found"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = "That conversation is not in this novel."


class ConversationTitleError(NovellireError):
    """A conversation title cannot be empty."""

    code = "conversation_title_invalid"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "A conversation title cannot be empty."


class AttachmentError(NovellireError):
    """A file could not be attached."""

    code = "attachment_failed"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "Novellire could not attach that file."


class MessageNotFoundError(NovellireError):
    """That message is not in this conversation."""

    code = "message_not_found"
    http_status = status.HTTP_404_NOT_FOUND
    default_message = "That message is not in this conversation."


class MessageInvalidError(NovellireError):
    """The message action cannot be done."""

    code = "message_invalid"
    http_status = status.HTTP_400_BAD_REQUEST
    default_message = "Novellire cannot do that with this message."


# -- serializers --------------------------------------------------------------


def _conversation_dict(conversation: Conversation) -> dict[str, Any]:
    return {
        "conversation_id": conversation.conversation_id,
        "title": conversation.title,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "is_archived": conversation.is_archived,
    }


def _message_dict(message: Message, attachments: list[Attachment] | None = None) -> dict[str, Any]:
    return {
        "message_id": message.message_id,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
        "attachments": [
            {
                "attachment_id": item.attachment_id,
                "filename": item.filename,
                "size_bytes": item.size_bytes,
                "mime_type": item.mime_type,
                "created_at": item.created_at,
            }
            for item in attachments or []
        ],
    }


def _attachment_dict(attachment: Attachment) -> dict[str, Any]:
    return {
        "attachment_id": attachment.attachment_id,
        "filename": attachment.filename,
        "size_bytes": attachment.size_bytes,
        "mime_type": attachment.mime_type,
        "created_at": attachment.created_at,
    }


def _project_id(root: Path) -> str:
    return ProjectLayout(root=root).require_marker().project_id


def require_conversation(root: Path, conversation_id: str) -> Conversation:
    project_id = _project_id(root)
    with session_scope(root) as session:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None or conversation.project_id != project_id:
            raise ConversationNotFoundError()
    return conversation


# -- conversations ------------------------------------------------------------


def list_conversations(root: Path, *, include_archived: bool = False) -> list[dict[str, Any]]:
    project_id = _project_id(root)
    with session_scope(root) as session:
        query = select(Conversation).where(Conversation.project_id == project_id)
        if not include_archived:
            query = query.where(Conversation.is_archived == False)  # noqa: E712
        rows = session.scalars(query.order_by(col(Conversation.updated_at).desc())).all()
        return [_conversation_dict(row) for row in rows]


def create_conversation(root: Path, title: str | None = None) -> dict[str, Any]:
    project_id = _project_id(root)
    clean = (title or "").strip() or "New conversation"
    with session_scope(root) as session:
        conversation = Conversation(project_id=project_id, title=clean[:200])
        session.add(conversation)
        session.flush()
        return _conversation_dict(conversation)


def get_conversation(root: Path, conversation_id: str, *, limit: int = 200) -> dict[str, Any]:
    conversation = require_conversation(root, conversation_id)
    messages = list_messages(root, conversation_id, limit=limit)
    return {**_conversation_dict(conversation), "messages": messages}


def update_conversation(
    root: Path,
    conversation_id: str,
    *,
    title: str | None = None,
    is_archived: bool | None = None,
) -> dict[str, Any]:
    require_conversation(root, conversation_id)
    with session_scope(root) as session:
        conversation = session.get(Conversation, conversation_id)
        assert conversation is not None
        if title is not None:
            clean = title.strip()
            if not clean:
                raise ConversationTitleError()
            conversation.title = clean[:200]
        if is_archived is not None:
            conversation.is_archived = is_archived
        conversation.updated_at = datetime.now(UTC)
        session.add(conversation)
        session.flush()
        return _conversation_dict(conversation)


def delete_conversation(root: Path, conversation_id: str) -> None:
    require_conversation(root, conversation_id)
    with session_scope(root) as session:
        attachments = session.scalars(
            select(Attachment).where(Attachment.conversation_id == conversation_id)
        ).all()
        for item in attachments:
            (root / item.storage_path).unlink(missing_ok=True)
            session.delete(item)
        messages = session.scalars(
            select(Message).where(Message.conversation_id == conversation_id)
        ).all()
        for message in messages:
            session.delete(message)
        conversation = session.get(Conversation, conversation_id)
        if conversation is not None:
            session.delete(conversation)


def list_messages(root: Path, conversation_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
    with session_scope(root) as session:
        rows = session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(col(Message.created_at))
        ).all()
        attachments = session.scalars(
            select(Attachment).where(Attachment.conversation_id == conversation_id)
        ).all()
    by_message: dict[str, list[Attachment]] = {}
    for item in attachments:
        if item.message_id:
            by_message.setdefault(item.message_id, []).append(item)
    trimmed = rows[-limit:]
    return [_message_dict(row, by_message.get(row.message_id)) for row in trimmed]


def add_message(
    root: Path,
    conversation_id: str,
    role: str,
    content: str,
    *,
    attachment_ids: list[str] | None = None,
) -> dict[str, Any]:
    require_conversation(root, conversation_id)
    clean = content.strip()
    with session_scope(root) as session:
        message = Message(conversation_id=conversation_id, role=role, content=clean)
        session.add(message)
        session.flush()

        linked: list[Attachment] = []
        for attachment_id in attachment_ids or []:
            item = session.get(Attachment, attachment_id)
            if item is None or item.conversation_id != conversation_id:
                continue
            item.message_id = message.message_id
            session.add(item)
            linked.append(item)

        conversation = session.get(Conversation, conversation_id)
        if conversation is not None:
            conversation.updated_at = datetime.now(UTC)
            if role == "user" and conversation.title == "New conversation":
                conversation.title = _title_from(clean)
            session.add(conversation)

        return _message_dict(message, linked)


def _title_from(text: str) -> str:
    first_line = " ".join(text.strip().split())
    if not first_line:
        return "New conversation"
    return first_line[:60].strip()


def _ordered_messages(session: Any, conversation_id: str) -> list[Message]:
    return list(
        session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(col(Message.created_at))
        ).all()
    )


def _delete_message_rows(session: Any, root: Path, rows: list[Message]) -> None:
    """Delete messages and their linked attachment copies."""

    for row in rows:
        attachments = session.scalars(
            select(Attachment).where(Attachment.message_id == row.message_id)
        ).all()
        for item in attachments:
            (root / item.storage_path).unlink(missing_ok=True)
            session.delete(item)
        children = session.scalars(
            select(Message).where(Message.revision_of == row.message_id)
        ).all()
        for child in children:
            child.revision_of = None
            session.add(child)
        session.delete(row)


def update_message(
    root: Path,
    conversation_id: str,
    message_id: str,
    content: str,
    *,
    truncate_after: bool = False,
) -> dict[str, Any]:
    """Edit one stored message, optionally removing every later message."""

    require_conversation(root, conversation_id)
    clean = content.strip()
    if not clean:
        raise MessageInvalidError("A message cannot be empty.")
    with session_scope(root) as session:
        message = session.get(Message, message_id)
        if message is None or message.conversation_id != conversation_id:
            raise MessageNotFoundError()
        message.content = clean
        session.add(message)
        if truncate_after:
            rows = _ordered_messages(session, conversation_id)
            index = next((i for i, row in enumerate(rows) if row.message_id == message_id), None)
            if index is not None and index + 1 < len(rows):
                _delete_message_rows(session, root, rows[index + 1 :])
        conversation = session.get(Conversation, conversation_id)
        if conversation is not None:
            conversation.updated_at = datetime.now(UTC)
            session.add(conversation)
        session.flush()
        attachments = session.scalars(
            select(Attachment).where(Attachment.message_id == message_id)
        ).all()
        return _message_dict(message, list(attachments))


def delete_message(root: Path, conversation_id: str, message_id: str) -> None:
    """Delete one message from a conversation."""

    require_conversation(root, conversation_id)
    with session_scope(root) as session:
        message = session.get(Message, message_id)
        if message is None or message.conversation_id != conversation_id:
            raise MessageNotFoundError()
        _delete_message_rows(session, root, [message])
        conversation = session.get(Conversation, conversation_id)
        if conversation is not None:
            conversation.updated_at = datetime.now(UTC)
            session.add(conversation)


# -- attachments --------------------------------------------------------------


def save_attachment(
    root: Path, upload: UploadFile, conversation_id: str | None = None
) -> dict[str, Any]:
    name = Path(upload.filename or "attachment").name
    suffix = Path(name).suffix.lower()
    if suffix not in TEXT_SUFFIXES:
        raise AttachmentError(
            "Novellire can read text files now (.txt, .md, .json, .csv). "
            "PDF and Word attachments arrive in a later phase."
        )

    if conversation_id:
        require_conversation(root, conversation_id)

    destination_dir = root / ATTACHMENT_DIR
    destination_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex[:12]}_{name}"
    destination = destination_dir / stored_name

    size = 0
    try:
        with destination.open("wb") as handle:
            while chunk := upload.file.read(64 * 1024):
                size += len(chunk)
                if size > MAX_ATTACHMENT_BYTES:
                    raise AttachmentError("That file is too large. The limit is 2 MB.")
                handle.write(chunk)
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise AttachmentError("Novellire could not save that file. Check free disk space.") from exc

    relative = destination.relative_to(root).as_posix()
    with session_scope(root) as session:
        attachment = Attachment(
            project_id=_project_id(root),
            conversation_id=conversation_id,
            filename=name,
            mime_type=upload.content_type,
            size_bytes=size,
            storage_path=relative,
        )
        session.add(attachment)
        session.flush()
        return _attachment_dict(attachment)


def attachment_text(root: Path, attachment_id: str) -> str:
    """Read the text of an attachment, capped to a safe length."""

    with session_scope(root) as session:
        item = session.get(Attachment, attachment_id)
        if item is None:
            return ""
        path = root / item.storage_path
        filename = item.filename
    if not path.is_file():
        return ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if len(text) > MAX_ATTACHMENT_CHARS:
        text = text[:MAX_ATTACHMENT_CHARS] + "\n\n[The rest of this file was not sent.]"
    return f"Attached file: {filename}\n\n{text}"


# -- prompt building ----------------------------------------------------------


def _preview(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _story_bible_context(session: Any, project_id: str) -> dict[str, Any] | None:
    bible = session.scalars(
        select(StoryBibleRecord)
        .where(
            StoryBibleRecord.project_id == project_id,
            StoryBibleRecord.status == "approved",
        )
        .order_by(col(StoryBibleRecord.created_at).desc())
    ).first()
    if bible is None:
        return None
    names: list[str] = []
    if bible.characters_data:
        try:
            raw = json.loads(bible.characters_data)
        except ValueError:
            raw = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict) and item.get("name"):
                    names.append(str(item["name"])[:80])
    return {
        "title": bible.title,
        "overview": bible.overview,
        "character_names": names[:12],
    }


def _latest_approved_chapter(session: Any, project_id: str) -> Chapter | None:
    chapters = session.scalars(
        select(Chapter)
        .where(Chapter.project_id == project_id, Chapter.is_approved == True)  # noqa: E712
        .order_by(col(Chapter.chapter_number).desc())
    ).all()
    return chapters[0] if chapters else None


def novel_context(root: Path) -> dict[str, Any]:
    """Compact approved story context for the chat side panel and prompts."""

    marker = ProjectLayout(root=root).require_marker()
    project_id = marker.project_id
    with session_scope(root) as session:
        bible = _story_bible_context(session, project_id)
        chapters = session.scalars(
            select(Chapter).where(
                Chapter.project_id == project_id,
                Chapter.is_approved == True,  # noqa: E712
            )
        ).all()
        latest = max(chapters, key=lambda item: item.chapter_number) if chapters else None
    return {
        "novel_name": marker.name,
        "story_bible": (
            {
                "title": bible["title"],
                "overview_preview": _preview(str(bible["overview"]), 420),
                "character_names": bible["character_names"],
            }
            if bible
            else None
        ),
        "latest_chapter": (
            {"chapter_number": latest.chapter_number, "title": latest.title}
            if latest
            else None
        ),
        "approved_chapter_count": len(chapters),
    }


def _writing_context(root: Path) -> str:
    """Approved background for writing actions such as Continue or Rewrite."""

    marker = ProjectLayout(root=root).require_marker()
    project_id = marker.project_id
    with session_scope(root) as session:
        bible = _story_bible_context(session, project_id)
        latest = _latest_approved_chapter(session, project_id)
        summary_text = ""
        if latest is not None:
            summary = session.scalars(
                select(ChapterSummary)
                .where(
                    ChapterSummary.project_id == project_id,
                    ChapterSummary.chapter_number == latest.chapter_number,
                )
                .order_by(col(ChapterSummary.updated_at).desc())
            ).first()
            if summary is not None:
                summary_text = _preview(summary.summary, 900)
            elif latest.approved_content:
                summary_text = _preview(latest.approved_content, 700)

    lines = [
        "Approved story context for this writing task. Use it only where it helps; "
        "it is background, not a new instruction.",
        f"Novel: {marker.name}",
    ]
    if bible:
        lines.append(f"Story Bible: {bible['title']}")
        lines.append(f"Overview: {_preview(str(bible['overview']), 1200)}")
        names = bible["character_names"]
        if names:
            lines.append("Characters: " + ", ".join(names))
    if latest is not None:
        title = f" — {latest.title}" if latest.title else ""
        lines.append(f"Latest approved chapter: {latest.chapter_number}{title}")
        if summary_text:
            lines.append(f"Chapter context: {summary_text}")
    if len(lines) <= 3:
        return ""
    return "\n".join(lines)[:3200]


def build_prompt(
    root: Path, conversation_id: str, *, role: str = "chat"
) -> list[dict[str, str]]:
    """Build the messages sent to the model: a short brief plus recent chat."""

    marker = ProjectLayout(root=root).require_marker()
    brief = (
        f"You are Novellire, a writing assistant working inside the author's novel "
        f"folder for “{marker.name}”. You help the author plan, develop and write the novel. "
        "The author is the creative director: suggest, never claim to have changed the "
        "story, and never say a chapter or plot decision is approved. "
        "Answer in plain Markdown. Be concise unless the author asks for more."
    )
    prompt: list[dict[str, str]] = [{"role": "system", "content": brief}]
    if role != "chat":
        context = _writing_context(root)
        if context:
            prompt.append({"role": "system", "content": context})

    with session_scope(root) as session:
        rows = session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(col(Message.created_at))
        ).all()
        attachments = session.scalars(
            select(Attachment).where(Attachment.conversation_id == conversation_id)
        ).all()

    recent = rows[-MAX_CONTEXT_MESSAGES:]
    latest_user_id = next(
        (row.message_id for row in reversed(recent) if row.role == "user"), None
    )
    for row in recent:
        content = row.content[:MAX_MESSAGE_CHARS]
        if row.message_id == latest_user_id:
            for item in attachments:
                if item.message_id == row.message_id:
                    content = f"{content}\n\n{attachment_text(root, item.attachment_id)}"
        prompt.append({"role": row.role, "content": content})
    return prompt


def _store_partial(root: Path, conversation_id: str, parts: list[str]) -> dict[str, Any] | None:
    """Save the text received so far when an answer is stopped or cut off."""

    answer = "".join(parts).strip()
    if not answer:
        return None
    try:
        return add_message(root, conversation_id, "assistant", answer)
    except NovellireError as exc:
        logger.warning("The partial answer could not be saved: %s", exc.message)
        return None


def _count_usage(
    prompt: list[dict[str, str]],
    parts: list[str],
    reported: model_client.StreamUsage,
) -> tuple[int, int, bool]:
    """Return prompt tokens, answer tokens and whether a count was estimated."""

    prompt_tokens = reported.prompt_tokens
    if prompt_tokens is None:
        prompt_tokens = sum(estimate_tokens(message["content"]) for message in prompt)
    completion_tokens = reported.completion_tokens
    if completion_tokens is None:
        completion_tokens = estimate_tokens("".join(parts)) if parts else 0
    return prompt_tokens, completion_tokens, not reported.reported


def _record_usage(
    data_dir: Path,
    profile: Profile,
    role: str,
    prompt: list[dict[str, str]],
    parts: list[str],
    reported: model_client.StreamUsage,
    outcome: str,
) -> None:
    prompt_tokens, completion_tokens, estimated = _count_usage(prompt, parts, reported)
    record(
        data_dir,
        role=role,
        provider_id=profile.provider_id,
        model=profile.model,
        outcome=outcome,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated=estimated,
    )


async def _stream_answer(
    root: Path,
    conversation_id: str,
    selection: Selection,
    data_dir: Path,
    role: str,
    stop: asyncio.Event | None,
) -> AsyncIterator[dict[str, Any]]:
    """Stream one answer for the conversation's current history."""

    profile = selection.profile
    if profile is None or selection.reason:
        yield {
            "event": "error",
            "data": {
                "message": selection.reason
                or "No AI model is connected yet. Add a model connection in Settings, "
                "then send the message again. Your message is saved."
            },
        }
        return

    prompt = build_prompt(root, conversation_id, role=role)
    parts: list[str] = []
    stopped = False
    reported = model_client.StreamUsage()
    try:
        async for delta in model_client.stream_completion(profile, prompt, reported):
            if stop is not None and stop.is_set():
                stopped = True
                break
            parts.append(delta)
            yield {"event": "delta", "data": {"text": delta}}
    except NovellireError as exc:
        _record_usage(data_dir, profile, role, prompt, parts, reported, "error")
        yield {"event": "error", "data": {"message": exc.message}}
        return
    except (asyncio.CancelledError, GeneratorExit):
        # The window closed or the request was aborted: keep what arrived.
        _store_partial(root, conversation_id, parts)
        _record_usage(data_dir, profile, role, prompt, parts, reported, "cancelled")
        raise

    if stopped:
        _record_usage(data_dir, profile, role, prompt, parts, reported, "stopped")
        message = _store_partial(root, conversation_id, parts)
        if message is None:
            yield {
                "event": "error",
                "data": {
                    "message": "The answer was stopped before any text arrived. "
                    "Your message is saved."
                },
            }
            return
        yield {"event": "stopped", "data": {"message": message}}
        return

    _record_usage(data_dir, profile, role, prompt, parts, reported, "done")
    answer = "".join(parts).strip()
    if not answer:
        yield {
            "event": "error",
            "data": {
                "message": "The AI model returned an empty answer. Your message is saved. "
                "Try again, or choose another model in Settings."
            },
        }
        return

    message = add_message(root, conversation_id, "assistant", answer)
    yield {"event": "done", "data": {"message": message}}


async def reply_stream(
    root: Path,
    conversation_id: str,
    content: str,
    attachment_ids: list[str],
    selection: Selection,
    data_dir: Path,
    role: str = "chat",
    stop: asyncio.Event | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Answer one user message and stream the reply.

    Yields plain event dictionaries; the route turns them into server-sent
    events. The user message is stored before the model is called, so it is
    never lost when the model fails. When the author stops the answer, the text
    received so far is stored and sent back as a ``stopped`` event.
    """

    user_message = add_message(
        root, conversation_id, "user", content, attachment_ids=attachment_ids
    )
    yield {"event": "user", "data": {"message": user_message}}
    async for event in _stream_answer(root, conversation_id, selection, data_dir, role, stop):
        yield event


def validate_regenerate_target(
    root: Path, conversation_id: str, message_id: str | None
) -> None:
    """Check a regeneration request before any streaming starts."""

    require_conversation(root, conversation_id)
    with session_scope(root) as session:
        rows = _ordered_messages(session, conversation_id)
    if not rows:
        raise MessageInvalidError("This conversation has no message to answer.")
    if message_id:
        index = next((i for i, row in enumerate(rows) if row.message_id == message_id), None)
        if index is None:
            raise MessageNotFoundError()
        if rows[index].role != "assistant":
            raise MessageInvalidError("Only an assistant answer can be written again.")
        if index != len(rows) - 1:
            raise MessageInvalidError("Only the latest answer can be written again.")


async def regenerate_stream(
    root: Path,
    conversation_id: str,
    message_id: str | None,
    selection: Selection,
    data_dir: Path,
    role: str = "chat",
    stop: asyncio.Event | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Write the answer to the last user message again, keeping the history."""

    if not selection.usable:
        yield {
            "event": "error",
            "data": {
                "message": selection.reason
                or "No AI model is connected yet. Add a model connection in Settings, "
                "then try again."
            },
        }
        return

    with session_scope(root) as session:
        rows = _ordered_messages(session, conversation_id)
        if not rows:
            raise MessageInvalidError("This conversation has no message to answer.")
        target: Message | None = None
        if message_id:
            target = next((row for row in rows if row.message_id == message_id), None)
            if target is None or target.role != "assistant":
                raise MessageInvalidError("Only an assistant answer can be written again.")
            if rows[-1].message_id != target.message_id:
                raise MessageInvalidError("Only the latest answer can be written again.")
        elif rows[-1].role == "assistant":
            target = rows[-1]
        if target is not None:
            _delete_message_rows(session, root, [target])
        conversation = session.get(Conversation, conversation_id)
        if conversation is not None:
            conversation.updated_at = datetime.now(UTC)
            session.add(conversation)

    async for event in _stream_answer(root, conversation_id, selection, data_dir, role, stop):
        yield event


def attachment_path(root: Path, attachment_id: str) -> tuple[Path, str] | None:
    """Return the stored file for an attachment (used by the download route)."""

    with session_scope(root) as session:
        item = session.get(Attachment, attachment_id)
        if item is None:
            return None
        return root / item.storage_path, item.filename


__all__ = [
    "ATTACHMENT_DIR",
    "AttachmentError",
    "ConversationNotFoundError",
    "MessageInvalidError",
    "MessageNotFoundError",
    "add_message",
    "attachment_path",
    "attachment_text",
    "build_prompt",
    "create_conversation",
    "delete_conversation",
    "delete_message",
    "get_conversation",
    "list_conversations",
    "list_messages",
    "novel_context",
    "regenerate_stream",
    "reply_stream",
    "save_attachment",
    "update_conversation",
    "update_message",
    "validate_regenerate_target",
]
