"""Conversation storage and prompt building for the chat interface.

A conversation belongs to one novel and lives in that novel's database, so
reopening a novel folder restores its chats. The assistant is only given the
novel title, the recent messages of this conversation and the text of any
attached files — nothing else leaves the project.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import UploadFile, status
from sqlmodel import select

from app.core.exceptions import NovellireError
from app.core.logging import get_logger
from app.database.models import Attachment, Conversation, Message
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
        rows = session.scalars(query.order_by(Conversation.updated_at.desc())).all()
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
            .order_by(Message.created_at)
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


def build_prompt(root: Path, conversation_id: str) -> list[dict[str, str]]:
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

    with session_scope(root) as session:
        rows = session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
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

    prompt = build_prompt(root, conversation_id)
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
    "add_message",
    "attachment_path",
    "attachment_text",
    "build_prompt",
    "create_conversation",
    "delete_conversation",
    "get_conversation",
    "list_conversations",
    "list_messages",
    "reply_stream",
    "save_attachment",
    "update_conversation",
]
