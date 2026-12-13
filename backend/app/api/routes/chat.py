"""Chat endpoints: conversations, messages, attachments and the model link.

A conversation belongs to the open novel. The assistant answer is streamed as
server-sent events so the interface can show the text as it arrives.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse

from app.api.dependencies import OpenProjectDep, SettingsDep
from app.api.schemas import (
    AttachmentSummary,
    ChatMessageSummary,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationRequest,
    ConversationSummary,
    ConversationUpdateRequest,
    ProviderSettingsResponse,
    ProviderSettingsUpdate,
    ProviderTestResponse,
    SendMessageRequest,
    StopAnswerResponse,
)
from app.chat import providers, service

router = APIRouter(tags=["chat"])

#: The answer being written, one per conversation, so it can be stopped.
_running: dict[str, asyncio.Event] = {}





def _conversation(summary: dict) -> ConversationSummary:
    return ConversationSummary(**summary)


def _message(message: dict) -> ChatMessageSummary:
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


def _server_event(event: dict) -> str:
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
    config = providers.load_provider(settings.data_dir)
    stop = asyncio.Event()
    _running[conversation_id] = stop

    async def events() -> AsyncIterator[str]:
        try:
            async for event in service.reply_stream(
                root,
                conversation_id,
                payload.content,
                payload.attachment_ids,
                config,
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


# -- model connection ---------------------------------------------------------


@router.get(
    "/settings/provider",
    response_model=ProviderSettingsResponse,
    summary="Read the model connection",
)
def read_provider(settings: SettingsDep) -> ProviderSettingsResponse:
    """Describe the saved model connection. The key itself is never returned."""

    config = providers.load_provider(settings.data_dir)
    return ProviderSettingsResponse(**config.public())


@router.put(
    "/settings/provider",
    response_model=ProviderSettingsResponse,
    summary="Change the model connection",
)
def write_provider(
    settings: SettingsDep, payload: ProviderSettingsUpdate
) -> ProviderSettingsResponse:
    """Save the address, model and optional key used by the chat interface."""

    current = providers.load_provider(settings.data_dir)
    updated = providers.ProviderConfig(
        base_url=payload.base_url.strip(),
        model=payload.model.strip(),
        api_key=current.api_key if payload.api_key is None else payload.api_key.strip(),
        temperature=payload.temperature,
        max_output_tokens=payload.max_output_tokens,
        timeout_seconds=payload.timeout_seconds,
    )
    providers.save_provider(settings.data_dir, updated)
    return ProviderSettingsResponse(**updated.public())


@router.post(
    "/settings/provider/test",
    response_model=ProviderTestResponse,
    summary="Test the model connection",
)
async def test_provider(settings: SettingsDep) -> ProviderTestResponse:
    """Ask the configured provider for its model list."""

    config = providers.load_provider(settings.data_dir)
    models = await providers.list_models(config)
    return ProviderTestResponse(reachable=True, models=models)


__all__ = ["router"]
