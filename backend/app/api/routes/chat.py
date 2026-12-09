"""Chat messaging, SSE streaming, message editing, and response regeneration routes."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import AsyncIterator, Dict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_current_user, get_db, get_provider
from app.conversation.service import ConversationService
from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.llm.provider import LLMProvider
from app.models.models import Message, User
from app.schemas import (
    ChatSendRequest,
    EditMessageRequest,
    MemoryResponse,
    MessageResponse,
    RegenerateRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])


def _sse(event: str, payload: Dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"


@router.post("/chat")
async def send_chat(
    payload: ChatSendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> dict:
    prep = ConversationService.prepare_turn(
        db,
        settings,
        provider,
        user_id=current_user.id,
        conversation_id=payload.conversation_id,
        user_text=payload.message,
        parent_message_id=payload.parent_message_id,
        attachment_file_ids=payload.attachment_file_ids,
        use_memories=payload.use_memories,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
    )
    conv = prep["conversation"]
    user_msg = prep["user_message"]
    assembled = prep["assembled"]
    cfg = prep["strategy_cfg"]

    llm_res = await provider.generate(
        assembled.messages,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
    )
    assistant_msg = ConversationService.commit_assistant_turn(
        db,
        user_id=current_user.id,
        conversation=conv,
        parent_user_message=user_msg,
        llm_result=llm_res,
        diagnostics=assembled.diagnostics,
        strategy_version=cfg.version_tag,
    )
    _, siblings_map = ConversationService.get_active_thread_with_siblings(
        db, current_user.id, conv.id
    )
    return {
        "conversation_id": conv.id,
        "conversation_title": conv.title,
        "user_message": MessageResponse.model_validate(
            ConversationService.serialize_message(user_msg, siblings_map)
        ),
        "assistant_message": MessageResponse.model_validate(
            ConversationService.serialize_message(assistant_msg, siblings_map)
        ),
        "memory_suggestions": [
            MemoryResponse.model_validate(m) for m in prep["suggestions"]
        ],
        "model": llm_res.model_id,
    }


@router.post("/chat/stream")
async def stream_chat(
    payload: ChatSendRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> StreamingResponse:
    prep = ConversationService.prepare_turn(
        db,
        settings,
        provider,
        user_id=current_user.id,
        conversation_id=payload.conversation_id,
        user_text=payload.message,
        parent_message_id=payload.parent_message_id,
        attachment_file_ids=payload.attachment_file_ids,
        use_memories=payload.use_memories,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
    )
    conv = prep["conversation"]
    user_msg = prep["user_message"]
    assembled = prep["assembled"]
    cfg = prep["strategy_cfg"]
    suggestions = prep["suggestions"]

    async def event_generator() -> AsyncIterator[str]:
        yield _sse(
            "meta",
            {
                "conversation_id": conv.id,
                "conversation_title": conv.title,
                "model": provider.capabilities.model_id,
                "is_mock": provider.capabilities.is_mock,
                "user_message": ConversationService.serialize_message(
                    user_msg, {user_msg.branch_group_id: [user_msg]}
                ),
                "diagnostics": assembled.diagnostics,
            },
        )
        try:
            async for evt in provider.stream(
                assembled.messages,
                temperature=cfg.temperature,
                max_tokens=cfg.max_tokens,
            ):
                if await request.is_disconnected():
                    logger.info("Client disconnected mid-stream", extra={"conversation_id": conv.id})
                    return
                if evt.event_type == "token":
                    yield _sse("token", {"delta": evt.delta})
                elif evt.event_type == "done" and evt.result is not None:
                    assistant_msg = ConversationService.commit_assistant_turn(
                        db,
                        user_id=current_user.id,
                        conversation=conv,
                        parent_user_message=user_msg,
                        llm_result=evt.result,
                        diagnostics=assembled.diagnostics,
                        strategy_version=cfg.version_tag,
                    )
                    _, siblings_map = ConversationService.get_active_thread_with_siblings(
                        db, current_user.id, conv.id
                    )
                    yield _sse(
                        "done",
                        {
                            "conversation_id": conv.id,
                            "conversation_title": conv.title,
                            "user_message": ConversationService.serialize_message(
                                user_msg, siblings_map
                            ),
                            "assistant_message": ConversationService.serialize_message(
                                assistant_msg, siblings_map
                            ),
                            "memory_suggestions": [
                                MemoryResponse.model_validate(m).model_dump(mode="json")
                                for m in suggestions
                            ],
                            "model": evt.result.model_id,
                        },
                    )
        except asyncio.CancelledError:
            logger.info("Stream cancelled by client", extra={"conversation_id": conv.id})
            return
        except AppError as exc:
            yield _sse("error", {"detail": exc.message, "status_code": exc.status_code})
        except Exception:
            logger.exception("Unexpected streaming error")
            yield _sse(
                "error",
                {"detail": "Response streaming was interrupted.", "status_code": 502},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/conversations/{conversation_id}/messages/{message_id}/edit")
async def edit_message(
    conversation_id: str,
    message_id: str,
    payload: EditMessageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> dict:
    ConversationService.get_conversation(db, current_user.id, conversation_id)
    edited_user_msg = ConversationService.create_edited_user_branch(
        db,
        user_id=current_user.id,
        conversation_id=conversation_id,
        target_message_id=message_id,
        new_content=payload.content,
    )

    if payload.regenerate:
        prep = ConversationService.prepare_turn(
            db,
            settings,
            provider,
            user_id=current_user.id,
            conversation_id=conversation_id,
            user_text=edited_user_msg.content,
            existing_user_message=edited_user_msg,
        )
        llm_res = await provider.generate(
            prep["assembled"].messages,
            temperature=prep["strategy_cfg"].temperature,
            max_tokens=prep["strategy_cfg"].max_tokens,
        )
        ConversationService.commit_assistant_turn(
            db,
            user_id=current_user.id,
            conversation=prep["conversation"],
            parent_user_message=edited_user_msg,
            llm_result=llm_res,
            diagnostics=prep["assembled"].diagnostics,
            strategy_version=prep["strategy_cfg"].version_tag,
        )

    thread, siblings_map = ConversationService.get_active_thread_with_siblings(
        db, current_user.id, conversation_id
    )
    return {
        "conversation_id": conversation_id,
        "messages": [
            MessageResponse.model_validate(ConversationService.serialize_message(m, siblings_map))
            for m in thread
        ],
    }


@router.post("/conversations/{conversation_id}/regenerate")
async def regenerate_response(
    conversation_id: str,
    payload: RegenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> dict:
    ConversationService.get_conversation(db, current_user.id, conversation_id)
    target_user_msg = db.scalar(
        select(Message).where(
            Message.id == payload.target_user_message_id,
            Message.conversation_id == conversation_id,
            Message.user_id == current_user.id,
            Message.role == "user",
        )
    )
    if target_user_msg is None:
        raise NotFoundError("Target user message for regeneration was not found.")

    prep = ConversationService.prepare_turn(
        db,
        settings,
        provider,
        user_id=current_user.id,
        conversation_id=conversation_id,
        user_text=target_user_msg.content,
        temperature=payload.temperature,
        regenerate_from_user_msg=target_user_msg,
    )
    llm_res = await provider.generate(
        prep["assembled"].messages,
        temperature=prep["strategy_cfg"].temperature,
        max_tokens=prep["strategy_cfg"].max_tokens,
    )
    assistant_msg = ConversationService.commit_assistant_turn(
        db,
        user_id=current_user.id,
        conversation=prep["conversation"],
        parent_user_message=target_user_msg,
        llm_result=llm_res,
        diagnostics=prep["assembled"].diagnostics,
        strategy_version=prep["strategy_cfg"].version_tag,
    )
    # Ensure target user message branch is active
    ConversationService.activate_branch(db, current_user.id, conversation_id, assistant_msg.id)
    thread, siblings_map = ConversationService.get_active_thread_with_siblings(
        db, current_user.id, conversation_id
    )
    return {
        "conversation_id": conversation_id,
        "assistant_message": MessageResponse.model_validate(
            ConversationService.serialize_message(assistant_msg, siblings_map)
        ),
        "messages": [
            MessageResponse.model_validate(ConversationService.serialize_message(m, siblings_map))
            for m in thread
        ],
    }
