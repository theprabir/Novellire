"""Chat endpoints: conversations, messages, attachments and the model link.

A conversation belongs to the open novel. The assistant answer is streamed as
server-sent events so the interface can show the text as it arrives.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Response, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse

from app.api.dependencies import OpenProjectDep, SettingsDep
from app.api.schemas import (
    AttachmentSummary,
    ChapterContextSummary,
    ChatContextResponse,
    ChatMessageSummary,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationRequest,
    ConversationSummary,
    ConversationUpdateRequest,
    MessageUpdateRequest,
    RegenerateRequest,
    SendMessageRequest,
    StopAnswerResponse,
    StoryContextSummary,
)
from app.chat import service
from app.models import selection as model_selection

router = APIRouter(tags=["chat"])

#: The answer being written, one per conversation, so it can be stopped.
_running: dict[str, asyncio.Event] = {}





def _conversation(summary: dict[str, Any]) -> ConversationSummary:
    return ConversationSummary(**summary)


def _message(message: dict[str, Any]) -> ChatMessageSummary:
    return ChatMessageSummary(**message)


# -- conversations ------------------------------------------------------------


@router.get(
    "/chat/conversations",
    response_model=ConversationListResponse,
    summary="List conversations",
)
def list_conversations(
    project: OpenProjectDep, include_archived: bool = False
) -> ConversationListResponse:
    """Return this novel's conversations, most recently used first."""

    items = service.list_conversations(project.layout.root, include_archived=include_archived)
    return ConversationListResponse(conversations=[_conversation(item) for item in items])


@router.post(
    "/chat/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Start a conversation",
)
def create_conversation(
    project: OpenProjectDep, payload: ConversationRequest | None = None
) -> ConversationSummary:
    """Start a new, empty conversation in the open novel."""

    title = payload.title if payload else None
    return _conversation(service.create_conversation(project.layout.root, title))


@router.get(
    "/chat/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Read a conversation",
)
def get_conversation(project: OpenProjectDep, conversation_id: str) -> ConversationDetailResponse:
    """Return one conversation with its messages, oldest first."""

    detail = service.get_conversation(project.layout.root, conversation_id)
    summary = {key: value for key, value in detail.items() if key != "messages"}
    return ConversationDetailResponse(
        conversation=_conversation(summary),
        messages=[_message(item) for item in detail["messages"]],
    )


@router.patch(
    "/chat/conversations/{conversation_id}",
    response_model=ConversationSummary,
    summary="Rename or archive a conversation",
)
def update_conversation(
    project: OpenProjectDep,
    conversation_id: str,
    payload: ConversationUpdateRequest,
) -> ConversationSummary:
    """Change the title, or archive the conversation without deleting it."""

    updated = service.update_conversation(
        project.layout.root,
        conversation_id,
        title=payload.title,
        is_archived=payload.is_archived,
    )
    return _conversation(updated)


@router.delete(
    "/chat/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a conversation",
)
def delete_conversation(project: OpenProjectDep, conversation_id: str) -> Response:
    """Delete the conversation, its messages and its attachments."""

    service.delete_conversation(project.layout.root, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# -- messages -----------------------------------------------------------------


def _json_default(value: object) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _server_event(event: dict[str, Any]) -> str:
    data = json.dumps(event["data"], default=_json_default)
    return f"event: {event['event']}\ndata: {data}\n\n"


@router.post(
    "/chat/conversations/{conversation_id}/messages",
    summary="Send a message",
    response_class=StreamingResponse,
)
async def send_message(
    project: OpenProjectDep,
    settings: SettingsDep,
    conversation_id: str,
    payload: SendMessageRequest,
) -> StreamingResponse:
    """Store the message and stream the assistant answer as server-sent events."""

    root = project.layout.root
    role = payload.role or "chat"
    chosen = model_selection.select_for_role(
        settings.data_dir, role, model_key=payload.model_key
    )
    stop = asyncio.Event()
    _running[conversation_id] = stop

    async def events() -> AsyncIterator[str]:
        try:
            async for event in service.reply_stream(
                root,
                conversation_id,
                payload.content,
                payload.attachment_ids,
                chosen,
                settings.data_dir,
                role,
                stop,
            ):
                yield _server_event(event)
        finally:
            if _running.get(conversation_id) is stop:
                _running.pop(conversation_id, None)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/chat/context",
    response_model=ChatContextResponse,
    summary="Approved novel context for the chat side panel",
)
def chat_context(project: OpenProjectDep) -> ChatContextResponse:
    """Return compact Story Bible and latest approved chapter context."""

    context = service.novel_context(project.layout.root)
    bible = context.get("story_bible")
    chapter = context.get("latest_chapter")
    return ChatContextResponse(
        novel_name=str(context["novel_name"]),
        story_bible=StoryContextSummary(**bible) if isinstance(bible, dict) else None,
        latest_chapter=ChapterContextSummary(**chapter) if isinstance(chapter, dict) else None,
        approved_chapter_count=int(context["approved_chapter_count"]),
    )


@router.patch(
    "/chat/conversations/{conversation_id}/messages/{message_id}",
    response_model=ChatMessageSummary,
    summary="Edit a message",
)
def edit_message(
    project: OpenProjectDep,
    conversation_id: str,
    message_id: str,
    payload: MessageUpdateRequest,
) -> ChatMessageSummary:
    """Change one message, optionally removing every later message."""

    changed = service.update_message(
        project.layout.root,
        conversation_id,
        message_id,
        payload.content,
        truncate_after=payload.truncate_after,
    )
    return _message(changed)


@router.delete(
    "/chat/conversations/{conversation_id}/messages/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a message",
)
def remove_message(
    project: OpenProjectDep, conversation_id: str, message_id: str
) -> Response:
    """Remove one message and its attached file copies."""

    service.delete_message(project.layout.root, conversation_id, message_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/chat/conversations/{conversation_id}/regenerate",
    summary="Write the latest answer again",
    response_class=StreamingResponse,
)
async def regenerate_answer(
    project: OpenProjectDep,
    settings: SettingsDep,
    conversation_id: str,
    payload: RegenerateRequest,
) -> StreamingResponse:
    """Replace the latest answer, or answer the last user message, as a stream."""

    root = project.layout.root
    service.validate_regenerate_target(root, conversation_id, payload.message_id)
    role = payload.role or "chat"
    chosen = model_selection.select_for_role(
        settings.data_dir, role, model_key=payload.model_key
    )
    stop = asyncio.Event()
    _running[conversation_id] = stop

    async def events() -> AsyncIterator[str]:
        try:
            async for event in service.regenerate_stream(
                root,
                conversation_id,
                payload.message_id,
                chosen,
                settings.data_dir,
                role,
                stop,
            ):
                yield _server_event(event)
        finally:
            if _running.get(conversation_id) is stop:
                _running.pop(conversation_id, None)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/chat/conversations/{conversation_id}/stop",
    response_model=StopAnswerResponse,
    summary="Stop a running answer",
)
async def stop_answer(project: OpenProjectDep, conversation_id: str) -> StopAnswerResponse:
    """Ask the running answer to stop. The text received so far is kept."""

    service.require_conversation(project.layout.root, conversation_id)
    stop = _running.get(conversation_id)
    if stop is None:
        return StopAnswerResponse(stopping=False)
    stop.set()
    return StopAnswerResponse(stopping=True)


# -- attachments --------------------------------------------------------------


@router.post(
    "/chat/attachments",
    response_model=AttachmentSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a text file",
)
def upload_attachment(
    project: OpenProjectDep,
    file: Annotated[UploadFile, File()],
    conversation_id: Annotated[str | None, Form()] = None,
) -> AttachmentSummary:
    """Store a text file inside the novel and return its identity."""

    saved = service.save_attachment(project.layout.root, file, conversation_id)
    return AttachmentSummary(**saved)


@router.get(
    "/chat/attachments/{attachment_id}",
    summary="Download an attachment",
)
def download_attachment(project: OpenProjectDep, attachment_id: str) -> FileResponse:
    """Return the stored copy of an attached file."""

    found = service.attachment_path(project.layout.root, attachment_id)
    if found is None:
        raise service.AttachmentError("That attachment is not in this novel.")
    path, filename = found
    if not path.is_file():
        raise service.AttachmentError("That attachment file is missing from the novel folder.")
    return FileResponse(path, filename=filename)


__all__ = ["router"]
