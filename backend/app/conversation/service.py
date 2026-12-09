"""Conversation CRUD, branching message trees, streaming orchestration, and diagnostics."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.context.assembler import ContextAssembler, StrategyConfig
from app.context.summarizer import get_or_update_conversation_summary
from app.core.config import Settings
from app.core.exceptions import NotFoundError, ValidationAppError
from app.files.processor import FileService
from app.llm.provider import LLMProvider, LLMResult
from app.memory.service import MemoryService
from app.models.models import (
    Conversation,
    ConversationSummary,
    Message,
    ResponseBranch,
    StrategyVersion,
    UploadedFile,
)

DEFAULT_SYSTEM_TEMPLATE = (
    "You are Sensei Bot, a precise, context-aware conversational AI assistant powered by NVIDIA Nemotron 3 Ultra. "
    "Reason clearly, preserve established facts, respect approved user preferences, and format structured answers with Markdown."
)


def compute_strategy_hash(cfg: StrategyConfig) -> str:
    payload = json.dumps(
        {
            "system_prompt_template": cfg.system_prompt_template,
            "context_budget_ratio": cfg.context_budget_ratio,
            "recent_turns_window": cfg.recent_turns_window,
            "historical_top_k": cfg.historical_top_k,
            "memory_top_k": cfg.memory_top_k,
            "summarization_threshold_ratio": cfg.summarization_threshold_ratio,
            "summarization_style": cfg.summarization_style,
            "temperature": cfg.temperature,
            "max_tokens": cfg.max_tokens,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def ensure_default_strategy(db: Session) -> StrategyVersion:
    """Ensure a global baseline production StrategyVersion exists."""
    active = db.scalar(
        select(StrategyVersion).where(
            StrategyVersion.user_id.is_(None),
            StrategyVersion.is_active_production.is_(True),
        )
    )
    if active is not None:
        return active

    existing = db.scalar(select(StrategyVersion).where(StrategyVersion.version_tag == "baseline-v1"))
    if existing is not None:
        existing.is_active_production = True
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    cfg = StrategyConfig(version_tag="baseline-v1", system_prompt_template=DEFAULT_SYSTEM_TEMPLATE)
    strat = StrategyVersion(
        version_tag="baseline-v1",
        user_id=None,
        name="Baseline Context Strategy v1",
        system_prompt_template=cfg.system_prompt_template,
        context_budget_ratio=cfg.context_budget_ratio,
        recent_turns_window=cfg.recent_turns_window,
        historical_top_k=cfg.historical_top_k,
        memory_top_k=cfg.memory_top_k,
        summarization_threshold_ratio=cfg.summarization_threshold_ratio,
        summarization_style=cfg.summarization_style,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
        config_hash=compute_strategy_hash(cfg),
        is_active_production=True,
    )
    db.add(strat)
    db.commit()
    db.refresh(strat)
    return strat


def get_active_strategy(db: Session, user_id: str) -> StrategyVersion:
    """Return user's active promoted strategy if any, else the global active baseline."""
    user_active = db.scalar(
        select(StrategyVersion)
        .where(StrategyVersion.user_id == user_id, StrategyVersion.is_active_production.is_(True))
        .order_by(StrategyVersion.created_at.desc())
    )
    if user_active is not None:
        return user_active
    return ensure_default_strategy(db)


def strategy_to_config(strat: StrategyVersion) -> StrategyConfig:
    return StrategyConfig(
        version_tag=strat.version_tag,
        system_prompt_template=strat.system_prompt_template,
        context_budget_ratio=strat.context_budget_ratio,
        recent_turns_window=strat.recent_turns_window,
        historical_top_k=strat.historical_top_k,
        memory_top_k=strat.memory_top_k,
        summarization_threshold_ratio=strat.summarization_threshold_ratio,
        summarization_style=strat.summarization_style,
        temperature=strat.temperature,
        max_tokens=strat.max_tokens,
    )


def _derive_title(text: str) -> str:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return "New chat"
    if len(cleaned) <= 52:
        return cleaned
    return cleaned[:49].rstrip() + "..."


class ConversationService:
    """Manages user-isolated conversations, branching message trees, and LLM turns."""

    @staticmethod
    def list_conversations(db: Session, user_id: str, query: Optional[str] = None) -> List[Conversation]:
        stmt = select(Conversation).where(Conversation.user_id == user_id)
        if query and query.strip():
            pattern = f"%{query.strip()}%"
            stmt = stmt.where(Conversation.title.ilike(pattern))
        stmt = stmt.order_by(Conversation.updated_at.desc())
        return list(db.scalars(stmt).all())

    @staticmethod
    def create_conversation(
        db: Session, user_id: str, title: Optional[str] = None
    ) -> Conversation:
        conv = Conversation(
            user_id=user_id,
            title=(title or "New chat").strip()[:200] or "New chat",
            settings_json={},
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)
        return conv

    @staticmethod
    def get_conversation(db: Session, user_id: str, conversation_id: str) -> Conversation:
        conv = db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )
        if conv is None:
            raise NotFoundError("Conversation not found.")
        return conv

    @staticmethod
    def rename_conversation(
        db: Session, user_id: str, conversation_id: str, title: str
    ) -> Conversation:
        conv = ConversationService.get_conversation(db, user_id, conversation_id)
        conv.title = title.strip()[:200]
        conv.updated_at = datetime.now(timezone.utc)
        db.add(conv)
        db.commit()
        db.refresh(conv)
        return conv

    @staticmethod
    def update_settings(
        db: Session, user_id: str, conversation_id: str, patch: Dict[str, Any]
    ) -> Conversation:
        conv = ConversationService.get_conversation(db, user_id, conversation_id)
        merged = dict(conv.settings_json or {})
        for k, v in patch.items():
            if v is not None:
                merged[k] = v
        conv.settings_json = merged
        conv.updated_at = datetime.now(timezone.utc)
        db.add(conv)
        db.commit()
        db.refresh(conv)
        return conv

    @staticmethod
    def delete_conversation(
        db: Session, settings: Settings, user_id: str, conversation_id: str
    ) -> None:
        conv = ConversationService.get_conversation(db, user_id, conversation_id)
        FileService.cleanup_conversation_files(db, settings, user_id, conversation_id)
        db.delete(conv)
        db.commit()

    @staticmethod
    def _build_thread_from_messages(
        all_msgs: List[Message],
    ) -> Tuple[List[Message], Dict[str, List[Message]], Dict[str, Message]]:
        by_parent: Dict[Optional[str], List[Message]] = {}
        siblings_by_group: Dict[str, List[Message]] = {}
        by_id: Dict[str, Message] = {}
        for m in all_msgs:
            by_id[m.id] = m
            by_parent.setdefault(m.parent_message_id, []).append(m)
            siblings_by_group.setdefault(m.branch_group_id, []).append(m)

        for grp_list in siblings_by_group.values():
            grp_list.sort(key=lambda m: m.branch_index)

        thread: List[Message] = []
        visited = set()
        current_parent: Optional[str] = None
        while True:
            children = by_parent.get(current_parent, [])
            if not children:
                break
            active = next((c for c in children if c.is_active_branch), children[-1])
            if active.id in visited:
                break
            visited.add(active.id)
            thread.append(active)
            current_parent = active.id

        return thread, siblings_by_group, by_id

    @staticmethod
    def _ancestors_from_map(
        by_id: Dict[str, Message], leaf_message_id: Optional[str]
    ) -> List[Message]:
        if not leaf_message_id:
            return []
        chain: List[Message] = []
        curr_id: Optional[str] = leaf_message_id
        seen = set()
        while curr_id and curr_id in by_id and curr_id not in seen:
            seen.add(curr_id)
            msg = by_id[curr_id]
            chain.append(msg)
            curr_id = msg.parent_message_id
        chain.reverse()
        return chain

    @staticmethod
    def get_active_thread_with_siblings(
        db: Session, user_id: str, conversation_id: str
    ) -> Tuple[List[Message], Dict[str, List[Message]]]:
        """Walk the active branch path from root to leaf and return sibling map per branch_group_id."""
        all_msgs = list(
            db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
                .order_by(Message.created_at.asc())
            ).all()
        )
        thread, siblings_by_group, _ = ConversationService._build_thread_from_messages(all_msgs)
        return thread, siblings_by_group

    @staticmethod
    def get_ancestors(
        db: Session, user_id: str, conversation_id: str, leaf_message_id: Optional[str]
    ) -> List[Message]:
        """Return ordered ancestor messages ending at leaf_message_id."""
        if not leaf_message_id:
            return []
        all_msgs = {
            m.id: m
            for m in db.scalars(
                select(Message).where(
                    Message.conversation_id == conversation_id,
                    Message.user_id == user_id,
                )
            ).all()
        }
        chain: List[Message] = []
        curr_id: Optional[str] = leaf_message_id
        seen = set()
        while curr_id and curr_id in all_msgs and curr_id not in seen:
            seen.add(curr_id)
            msg = all_msgs[curr_id]
            chain.append(msg)
            curr_id = msg.parent_message_id
        chain.reverse()
        return chain

    @staticmethod
    def activate_branch(
        db: Session, user_id: str, conversation_id: str, message_id: str
    ) -> List[Message]:
        ConversationService.get_conversation(db, user_id, conversation_id)
        target = db.scalar(
            select(Message).where(
                Message.id == message_id,
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
        )
        if target is None:
            raise NotFoundError("Branch message not found.")

        # Activate target and its ancestors, deactivating siblings at each level
        all_msgs = {
            m.id: m
            for m in db.scalars(
                select(Message).where(
                    Message.conversation_id == conversation_id,
                    Message.user_id == user_id,
                )
            ).all()
        }
        group_map: Dict[str, List[Message]] = {}
        for m in all_msgs.values():
            group_map.setdefault(m.branch_group_id, []).append(m)

        curr: Optional[Message] = target
        seen = set()
        while curr is not None and curr.id not in seen:
            seen.add(curr.id)
            siblings = group_map.get(curr.branch_group_id, [])
            for sib in siblings:
                sib.is_active_branch = sib.id == curr.id
                db.add(sib)
                rb = db.scalar(
                    select(ResponseBranch).where(
                        ResponseBranch.message_id == sib.id,
                        ResponseBranch.user_id == user_id,
                    )
                )
                if rb is not None:
                    rb.is_active = sib.id == curr.id
                    db.add(rb)
            curr = all_msgs.get(curr.parent_message_id) if curr.parent_message_id else None

        db.commit()
        thread, _ = ConversationService.get_active_thread_with_siblings(
            db, user_id, conversation_id
        )
        return thread

    @staticmethod
    def serialize_message(
        msg: Message, siblings_by_group: Dict[str, List[Message]]
    ) -> Dict[str, Any]:
        sibs = siblings_by_group.get(msg.branch_group_id, [msg])
        return {
            "id": msg.id,
            "conversation_id": msg.conversation_id,
            "parent_message_id": msg.parent_message_id,
            "role": msg.role,
            "content": msg.content,
            "branch_group_id": msg.branch_group_id,
            "branch_index": msg.branch_index,
            "is_active_branch": msg.is_active_branch,
            "is_edited": msg.is_edited,
            "attachments": msg.attachments_json or [],
            "context_diagnostics": msg.context_diagnostics_json,
            "model_id": msg.model_id,
            "strategy_version": msg.strategy_version,
            "siblings": [
                {
                    "message_id": s.id,
                    "branch_index": s.branch_index,
                    "is_active": s.is_active_branch,
                    "model_id": s.model_id,
                    "created_at": s.created_at,
                }
                for s in sibs
            ],
            "created_at": msg.created_at,
            "updated_at": msg.updated_at,
        }

    @staticmethod
    def prepare_turn(
        db: Session,
        settings: Settings,
        provider: LLMProvider,
        *,
        user_id: str,
        conversation_id: Optional[str],
        user_text: str,
        parent_message_id: Optional[str] = None,
        attachment_file_ids: Optional[List[str]] = None,
        use_memories: bool = True,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        existing_user_message: Optional[Message] = None,
        regenerate_from_user_msg: Optional[Message] = None,
    ) -> Dict[str, Any]:
        """Prepare persistence & assembled context before invoking the LLM in minimal DB round-trips."""
        t_prep_start = time.perf_counter()
        if len(user_text.strip()) == 0:
            raise ValidationAppError("Message cannot be empty.")
        if len(user_text) > settings.MAX_MESSAGE_CHARS:
            raise ValidationAppError(
                f"Message exceeds maximum allowed length of {settings.MAX_MESSAGE_CHARS} characters."
            )

        is_new_conv = False
        if conversation_id:
            conv = ConversationService.get_conversation(db, user_id, conversation_id)
        else:
            is_new_conv = True
            conv = Conversation(
                user_id=user_id,
                title=_derive_title(user_text),
                settings_json={},
            )
            db.add(conv)
            db.flush()

        # Resolve attachments scoped strictly to current user
        files: List[UploadedFile] = []
        if attachment_file_ids:
            files = FileService.get_files_by_ids(db, user_id, attachment_file_ids)
            for f in files:
                if f.conversation_id is None:
                    f.conversation_id = conv.id
                    db.add(f)

        # Single message query for existing conversations instead of repeated scans
        t_db_start = time.perf_counter()
        if is_new_conv:
            all_msgs: List[Message] = []
        else:
            all_msgs = list(
                db.scalars(
                    select(Message)
                    .where(Message.conversation_id == conv.id, Message.user_id == user_id)
                    .order_by(Message.created_at.asc())
                ).all()
            )
        active_thread, _sibs, msg_by_id = ConversationService._build_thread_from_messages(all_msgs)

        # Resolve active thread history prior to this turn
        if regenerate_from_user_msg is not None:
            user_msg = regenerate_from_user_msg
            history = ConversationService._ancestors_from_map(msg_by_id, user_msg.parent_message_id)
            if not files and user_msg.attachments_json:
                ids = [a["file_id"] for a in user_msg.attachments_json if "file_id" in a]
                if ids:
                    files = FileService.get_files_by_ids(db, user_id, ids)
        elif existing_user_message is not None:
            user_msg = existing_user_message
            history = ConversationService._ancestors_from_map(msg_by_id, user_msg.parent_message_id)
        else:
            effective_parent_id = parent_message_id or (active_thread[-1].id if active_thread else None)
            history = ConversationService._ancestors_from_map(msg_by_id, effective_parent_id)

            attachments_payload = [
                {
                    "file_id": f.id,
                    "filename": f.original_filename,
                    "file_kind": f.file_kind,
                    "size_bytes": f.size_bytes,
                    "extraction_status": f.extraction_status,
                }
                for f in files
            ]
            user_msg = Message(
                conversation_id=conv.id,
                user_id=user_id,
                parent_message_id=effective_parent_id,
                role="user",
                content=user_text.strip(),
                branch_group_id=str(uuid.uuid4()),
                branch_index=1,
                is_active_branch=True,
                attachments_json=attachments_payload,
            )
            db.add(user_msg)
            if conv.title == "New chat" and len(history) == 0:
                conv.title = _derive_title(user_text)
            conv.updated_at = datetime.now(timezone.utc)
            db.add(conv)
            db.flush()

        # Load strategy & conversation overrides
        strat = get_active_strategy(db, user_id)
        cfg = strategy_to_config(strat)
        conv_settings = conv.settings_json or {}
        if temperature is not None:
            cfg.temperature = temperature
        elif isinstance(conv_settings.get("temperature"), (int, float)):
            cfg.temperature = float(conv_settings["temperature"])
        if max_tokens is not None:
            cfg.max_tokens = max_tokens
        elif isinstance(conv_settings.get("max_tokens"), int):
            cfg.max_tokens = int(conv_settings["max_tokens"])

        effective_use_memories = use_memories and bool(conv_settings.get("use_memories", True))
        memories = (
            MemoryService.retrieve_relevant_memories(
                db, user_id, user_msg.content, top_k=cfg.memory_top_k, commit=False
            )
            if effective_use_memories
            else []
        )

        # Summarize older turns when history exceeds recent window
        summary_text: Optional[str] = None
        summary_covered = 0
        if len(history) > cfg.recent_turns_window:
            older = history[: -cfg.recent_turns_window]
            summary_obj = get_or_update_conversation_summary(
                db,
                conversation_id=conv.id,
                user_id=user_id,
                older_messages=older,
                style=cfg.summarization_style,
                commit=False,
            )
            if summary_obj is not None:
                summary_text = summary_obj.summary_text
                summary_covered = summary_obj.covered_message_count

        db_query_ms = round((time.perf_counter() - t_db_start) * 1000, 2)

        t_ctx_start = time.perf_counter()
        caps = provider.capabilities
        assembled = ContextAssembler.assemble(
            current_user_message=user_msg.content,
            history_messages=history,
            approved_memories=memories,
            attachments=files,
            model_id=caps.model_id,
            context_window=caps.context_window,
            supports_images=caps.supports_images and caps.vision_verified,
            strategy=cfg,
            existing_summary_text=summary_text,
            existing_summary_covered=summary_covered,
            custom_budget_cap=conv_settings.get("context_budget_tokens"),
            system_instruction_override=conv_settings.get("system_instruction_override"),
        )
        context_assembly_ms = round((time.perf_counter() - t_ctx_start) * 1000, 2)

        # Extract memory suggestions (pending user confirmation; never auto-approved)
        suggestions: List[Any] = []
        if regenerate_from_user_msg is None:
            suggestions = MemoryService.suggest_memories_from_turn(
                db, user_id, conv.id, user_msg.content, commit=False
            )

        # Single atomic commit for user message + memory last_used + summary + suggestions
        db.commit()
        db.refresh(user_msg)
        for s in suggestions:
            db.refresh(s)

        assembled.diagnostics["db_query_ms"] = db_query_ms
        assembled.diagnostics["context_assembly_ms"] = context_assembly_ms
        assembled.diagnostics["prepare_turn_ms"] = round((time.perf_counter() - t_prep_start) * 1000, 2)

        return {
            "conversation": conv,
            "user_message": user_msg,
            "assembled": assembled,
            "strategy_cfg": cfg,
            "suggestions": suggestions,
        }

    @staticmethod
    def commit_assistant_turn(
        db: Session,
        *,
        user_id: str,
        conversation: Conversation,
        parent_user_message: Message,
        llm_result: LLMResult,
        diagnostics: Dict[str, Any],
        strategy_version: str,
    ) -> Message:
        """Persist an assistant reply and its ResponseBranch record, deactivating older siblings."""
        existing_branches = list(
            db.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.user_id == user_id,
                    Message.parent_message_id == parent_user_message.id,
                    Message.role == "assistant",
                )
                .order_by(Message.branch_index.asc())
            ).all()
        )
        if existing_branches:
            group_id = existing_branches[0].branch_group_id
            next_idx = max(m.branch_index for m in existing_branches) + 1
            for prev in existing_branches:
                prev.is_active_branch = False
                db.add(prev)
                prev_rb = db.scalar(
                    select(ResponseBranch).where(
                        ResponseBranch.message_id == prev.id,
                        ResponseBranch.user_id == user_id,
                    )
                )
                if prev_rb is not None:
                    prev_rb.is_active = False
                    db.add(prev_rb)
        else:
            group_id = str(uuid.uuid4())
            next_idx = 1

        enriched_diag = dict(diagnostics)
        req_lat = llm_result.request_latency_ms if llm_result.request_latency_ms is not None else llm_result.latency_ms
        enriched_diag["ttft_ms"] = llm_result.ttft_ms
        enriched_diag["time_to_first_byte_ms"] = llm_result.time_to_first_byte_ms
        enriched_diag["generation_duration_ms"] = llm_result.generation_duration_ms
        enriched_diag["tokens_per_second"] = llm_result.tokens_per_second
        enriched_diag["request_latency_ms"] = req_lat
        enriched_diag["latency_ms"] = req_lat
        enriched_diag["input_tokens"] = llm_result.input_tokens
        enriched_diag["output_tokens"] = llm_result.output_tokens
        enriched_diag["token_count_source"] = llm_result.token_count_source

        assistant_msg = Message(
            conversation_id=conversation.id,
            user_id=user_id,
            parent_message_id=parent_user_message.id,
            role="assistant",
            content=llm_result.content,
            branch_group_id=group_id,
            branch_index=next_idx,
            is_active_branch=True,
            context_diagnostics_json=enriched_diag,
            model_id=llm_result.model_id,
            strategy_version=strategy_version,
        )
        db.add(assistant_msg)
        db.flush()

        branch_row = ResponseBranch(
            conversation_id=conversation.id,
            user_id=user_id,
            parent_user_message_id=parent_user_message.id,
            message_id=assistant_msg.id,
            branch_index=next_idx,
            is_active=True,
            model_id=llm_result.model_id,
            strategy_version=strategy_version,
        )
        db.add(branch_row)

        conversation.updated_at = datetime.now(timezone.utc)
        db.add(conversation)
        db.commit()
        db.refresh(assistant_msg)
        return assistant_msg

    @staticmethod
    def create_edited_user_branch(
        db: Session,
        *,
        user_id: str,
        conversation_id: str,
        target_message_id: str,
        new_content: str,
    ) -> Message:
        """Create a new branch version of a user message while preserving prior branches."""
        orig = db.scalar(
            select(Message).where(
                Message.id == target_message_id,
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
                Message.role == "user",
            )
        )
        if orig is None:
            raise NotFoundError("User message not found.")

        siblings = list(
            db.scalars(
                select(Message).where(
                    Message.conversation_id == conversation_id,
                    Message.user_id == user_id,
                    Message.branch_group_id == orig.branch_group_id,
                )
            ).all()
        )
        next_idx = max((s.branch_index for s in siblings), default=1) + 1
        for s in siblings:
            s.is_active_branch = False
            db.add(s)

        edited_msg = Message(
            conversation_id=conversation_id,
            user_id=user_id,
            parent_message_id=orig.parent_message_id,
            role="user",
            content=new_content.strip(),
            branch_group_id=orig.branch_group_id,
            branch_index=next_idx,
            is_active_branch=True,
            is_edited=True,
            attachments_json=orig.attachments_json or [],
        )
        db.add(edited_msg)
        db.commit()
        db.refresh(edited_msg)
        return edited_msg
