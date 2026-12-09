"""Conversation CRUD, settings, context diagnostics, and branch selection routes."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_current_user, get_db, get_provider
from app.conversation.service import ConversationService, get_active_strategy
from app.core.config import Settings
from app.llm.provider import LLMProvider
from app.models.models import ConversationSummary, User
from app.schemas import (
    ActivateBranchRequest,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationRenameRequest,
    ConversationSettingsUpdate,
    ConversationSummaryResponse,
    MessageResponse,
)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("", response_model=List[ConversationSummaryResponse])
def list_conversations(
    q: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ConversationSummaryResponse]:
    items = ConversationService.list_conversations(db, current_user.id, query=q)
    return [ConversationSummaryResponse.model_validate(c) for c in items]


@router.post("", response_model=ConversationDetailResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    conv = ConversationService.create_conversation(db, current_user.id, title=payload.title)
    return ConversationDetailResponse(
        conversation=ConversationSummaryResponse.model_validate(conv),
        messages=[],
        summary_status=None,
    )


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    conv = ConversationService.get_conversation(db, current_user.id, conversation_id)
    thread, siblings_map = ConversationService.get_active_thread_with_siblings(
        db, current_user.id, conv.id
    )
    summary = db.scalar(
        select(ConversationSummary)
        .where(
            ConversationSummary.conversation_id == conv.id,
            ConversationSummary.user_id == current_user.id,
        )
        .order_by(ConversationSummary.updated_at.desc())
    )
    summary_status = (
        {
            "covered_message_count": summary.covered_message_count,
            "token_count": summary.token_count,
            "summary_preview": summary.summary_text[:300],
            "updated_at": summary.updated_at.isoformat(),
        }
        if summary
        else None
    )
    return ConversationDetailResponse(
        conversation=ConversationSummaryResponse.model_validate(conv),
        messages=[
            MessageResponse.model_validate(ConversationService.serialize_message(m, siblings_map))
            for m in thread
        ],
        summary_status=summary_status,
    )


@router.patch("/{conversation_id}", response_model=ConversationSummaryResponse)
def rename_conversation(
    conversation_id: str,
    payload: ConversationRenameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    conv = ConversationService.rename_conversation(db, current_user.id, conversation_id, payload.title)
    return ConversationSummaryResponse.model_validate(conv)


@router.patch("/{conversation_id}/settings", response_model=ConversationSummaryResponse)
def update_conversation_settings(
    conversation_id: str,
    payload: ConversationSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    conv = ConversationService.update_settings(
        db, current_user.id, conversation_id, payload.model_dump(exclude_none=True)
    )
    return ConversationSummaryResponse.model_validate(conv)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> None:
    ConversationService.delete_conversation(db, settings, current_user.id, conversation_id)


@router.post("/{conversation_id}/branches/activate", response_model=List[MessageResponse])
def activate_branch(
    conversation_id: str,
    payload: ActivateBranchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[MessageResponse]:
    ConversationService.activate_branch(db, current_user.id, conversation_id, payload.message_id)
    thread, siblings_map = ConversationService.get_active_thread_with_siblings(
        db, current_user.id, conversation_id
    )
    return [
        MessageResponse.model_validate(ConversationService.serialize_message(m, siblings_map))
        for m in thread
    ]


@router.get("/{conversation_id}/context")
def get_context_diagnostics(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provider: LLMProvider = Depends(get_provider),
) -> dict:
    conv = ConversationService.get_conversation(db, current_user.id, conversation_id)
    thread, _ = ConversationService.get_active_thread_with_siblings(db, current_user.id, conv.id)
    last_diag = None
    for m in reversed(thread):
        if m.role == "assistant" and m.context_diagnostics_json:
            last_diag = m.context_diagnostics_json
            break
    summary = db.scalar(
        select(ConversationSummary)
        .where(
            ConversationSummary.conversation_id == conv.id,
            ConversationSummary.user_id == current_user.id,
        )
        .order_by(ConversationSummary.updated_at.desc())
    )
    active_strat = get_active_strategy(db, current_user.id)
    caps = provider.capabilities
    return {
        "conversation_id": conv.id,
        "model_id": caps.model_id,
        "context_window": caps.context_window,
        "supports_images": caps.supports_images,
        "strategy_version": active_strat.version_tag,
        "settings": conv.settings_json or {},
        "last_diagnostics": last_diag,
        "summary": {
            "covered_message_count": summary.covered_message_count,
            "token_count": summary.token_count,
            "summary_text": summary.summary_text,
        }
        if summary
        else None,
    }
