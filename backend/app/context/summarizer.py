"""Deterministic conversation summarization and persistence."""

from __future__ import annotations

from typing import List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.context.tokenizer import estimate_tokens, truncate_to_tokens
from app.models.models import ConversationSummary, Message


def summarize_messages_deterministic(
    messages: Sequence[Message],
    *,
    style: str = "structured_facts",
    max_summary_tokens: int = 450,
) -> str:
    """Produce a compact, factual summary of older conversation turns without losing key constraints."""
    if not messages:
        return ""

    user_points: List[str] = []
    assistant_points: List[str] = []

    for msg in messages:
        text = " ".join(msg.content.strip().split())
        if not text:
            continue
        snippet = text[:180] + ("..." if len(text) > 180 else "")
        if msg.role == "user":
            user_points.append(f"- User asked/stated: {snippet}")
        else:
            assistant_points.append(f"- Assistant noted: {snippet}")

    if style == "compact_bullets":
        combined = user_points[-4:] + assistant_points[-4:]
        raw = "Earlier conversation summary:\n" + "\n".join(combined)
    else:
        sections = ["Earlier conversation summary (factual digest):"]
        if user_points:
            sections.append("User topics & constraints:\n" + "\n".join(user_points[-5:]))
        if assistant_points:
            sections.append("Assistant key points:\n" + "\n".join(assistant_points[-5:]))
        raw = "\n".join(sections)

    return truncate_to_tokens(raw, max_summary_tokens)


def get_or_update_conversation_summary(
    db: Session,
    *,
    conversation_id: str,
    user_id: str,
    older_messages: Sequence[Message],
    style: str = "structured_facts",
    max_summary_tokens: int = 450,
    commit: bool = True,
) -> Optional[ConversationSummary]:
    """Return a valid ConversationSummary for older messages, regenerating only when needed."""
    if not older_messages:
        return None

    anchor_id = older_messages[-1].id
    existing = db.scalar(
        select(ConversationSummary)
        .where(
            ConversationSummary.conversation_id == conversation_id,
            ConversationSummary.user_id == user_id,
        )
        .order_by(ConversationSummary.updated_at.desc())
    )

    if (
        existing is not None
        and existing.branch_anchor_message_id == anchor_id
        and existing.covered_message_count == len(older_messages)
    ):
        return existing

    summary_text = summarize_messages_deterministic(
        older_messages, style=style, max_summary_tokens=max_summary_tokens
    )
    toks = estimate_tokens(summary_text)

    if existing is None:
        existing = ConversationSummary(
            conversation_id=conversation_id,
            user_id=user_id,
            branch_anchor_message_id=anchor_id,
            summary_text=summary_text,
            covered_message_count=len(older_messages),
            token_count=toks,
        )
    else:
        existing.branch_anchor_message_id = anchor_id
        existing.summary_text = summary_text
        existing.covered_message_count = len(older_messages)
        existing.token_count = toks

    db.add(existing)
    if commit:
        db.commit()
        db.refresh(existing)
    else:
        db.flush()
    return existing
