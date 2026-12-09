"""SQLAlchemy database models for Sensei Bot."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    conversations: Mapped[List["Conversation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    memories: Mapped[List["Memory"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    uploaded_files: Mapped[List["UploadedFile"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_user_updated", "user_id", "updated_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="New chat", nullable=False)
    settings_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[List["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.created_at"
    )
    summaries: Mapped[List["ConversationSummary"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )
    uploaded_files: Mapped[List["UploadedFile"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_conv_parent", "conversation_id", "parent_message_id"),
        Index("ix_messages_conv_group", "conversation_id", "branch_group_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_message_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # "user" | "assistant"
    content: Mapped[str] = mapped_column(Text, nullable=False)
    branch_group_id: Mapped[str] = mapped_column(String(36), default=_uuid, nullable=False)
    branch_index: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active_branch: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_edited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attachments_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    context_diagnostics_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    model_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    strategy_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")


class ResponseBranch(Base):
    __tablename__ = "response_branches"
    __table_args__ = (
        Index("ix_response_branches_parent", "conversation_id", "parent_user_message_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_user_message_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    branch_index: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    model_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    strategy_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Memory(Base):
    __tablename__ = "memories"
    __table_args__ = (Index("ix_memories_user_status", "user_id", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="preference", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="approved", nullable=False)  # pending|approved|rejected
    source: Mapped[str] = mapped_column(String(20), default="explicit", nullable=False)  # explicit|suggested
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="memories")


class ConversationSummary(Base):
    __tablename__ = "conversation_summaries"
    __table_args__ = (Index("ix_conv_summary_conv", "conversation_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_anchor_message_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True
    )
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    covered_message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    conversation: Mapped["Conversation"] = relationship(back_populates="summaries")


class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    __table_args__ = (Index("ix_uploaded_files_user_conv", "user_id", "conversation_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    original_filename: Mapped[str] = mapped_column(String(260), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_kind: Mapped[str] = mapped_column(String(20), nullable=False)  # pdf|docx|txt|image
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(20), default="ready", nullable=False)  # ready|failed|unsupported_vision
    extracted_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    image_height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="uploaded_files")
    conversation: Mapped[Optional["Conversation"]] = relationship(back_populates="uploaded_files")


class StrategyVersion(Base):
    __tablename__ = "strategy_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    version_tag: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    system_prompt_template: Mapped[str] = mapped_column(Text, nullable=False)
    context_budget_ratio: Mapped[float] = mapped_column(Float, default=0.75, nullable=False)
    recent_turns_window: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    historical_top_k: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    memory_top_k: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    summarization_threshold_ratio: Mapped[float] = mapped_column(Float, default=0.65, nullable=False)
    summarization_style: Mapped[str] = mapped_column(String(40), default="structured_facts", nullable=False)
    temperature: Mapped[float] = mapped_column(Float, default=0.6, nullable=False)
    max_tokens: Mapped[int] = mapped_column(Integer, default=1536, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    is_active_production: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EvaluationDataset(Base):
    __tablename__ = "evaluation_datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cases_json: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    is_global: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (Index("ix_eval_runs_user_created", "user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False
    )
    baseline_strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategy_versions.id", ondelete="CASCADE"), nullable=False
    )
    best_strategy_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("strategy_versions.id", ondelete="SET NULL"), nullable=True
    )
    search_policy: Mapped[str] = mapped_column(String(40), default="ucb", nullable=False)  # ucb|beam|baseline
    provider_mode: Mapped[str] = mapped_column(String(20), default="mock", nullable=False)  # mock|live
    provider_name: Mapped[str] = mapped_column(String(60), default="mock-test-provider", server_default="mock-test-provider", nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), default="mock/deterministic-test-v1", server_default="mock/deterministic-test-v1", nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(40), default="1.0.0", server_default="1.0.0", nullable=False)
    rubric_version: Mapped[str] = mapped_column(String(40), default="rubric-v1.0", server_default="rubric-v1.0", nullable=False)
    evaluation_tier: Mapped[str] = mapped_column(String(30), default="mock_test", server_default="mock_test", nullable=False)  # mock_test|dev_eval|qualifying_live
    status: Mapped[str] = mapped_column(String(30), default="completed", nullable=False)
    budget_max_rollouts: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    budget_max_seconds: Mapped[float] = mapped_column(Float, default=60.0, nullable=False)
    rollouts_completed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    best_node_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    baseline_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    best_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cache_hits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cache_misses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    validation_passed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    summary_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class DiscoveryNode(Base):
    __tablename__ = "discovery_nodes"
    __table_args__ = (Index("ix_discovery_nodes_run_depth", "run_id", "depth"),)

    node_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("discovery_nodes.node_id", ondelete="SET NULL"), nullable=True
    )
    depth: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    state_snapshot_ref: Mapped[str] = mapped_column(String(260), nullable=False)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    action_taken: Mapped[str] = mapped_column(String(80), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategy_versions.id", ondelete="CASCADE"), nullable=False
    )
    test_case_id: Mapped[str] = mapped_column(String(120), default="suite:train", nullable=False)
    reward: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reward_components: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    wall_clock_sec: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    evaluation_status: Mapped[str] = mapped_column(String(30), default="evaluated", nullable=False)
    visit_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (Index("ix_eval_results_run_node", "run_id", "node_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    node_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("discovery_nodes.node_id", ondelete="CASCADE"), nullable=True
    )
    test_case_id: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    split: Mapped[str] = mapped_column(String(20), default="train", nullable=False)
    strategy_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategy_versions.id", ondelete="CASCADE"), nullable=False
    )
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    task_success: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    context_retention: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    memory_precision: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    memory_recall: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    groundedness: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    consistency: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    injection_resisted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    provider_mode: Mapped[str] = mapped_column(String(20), default="mock", server_default="mock", nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), default="mock/deterministic-test-v1", server_default="mock/deterministic-test-v1", nullable=False)
    ttft_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    time_to_first_byte_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    generation_duration_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tokens_per_second: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    token_count_source: Mapped[str] = mapped_column(String(20), default="estimated", server_default="estimated", nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    from_cache: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    details_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ReplayCache(Base):
    __tablename__ = "replay_cache"
    __table_args__ = (
        UniqueConstraint("user_id", "cache_key", name="uq_replay_cache_user_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cache_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    dataset_version: Mapped[str] = mapped_column(String(40), nullable=False)
    strategy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), nullable=False)
    rubric_version: Mapped[str] = mapped_column(String(40), nullable=False)
    test_case_id: Mapped[str] = mapped_column(String(120), nullable=False)
    result_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    invalidated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class PromotionRecord(Base):
    __tablename__ = "promotion_records"
    __table_args__ = (Index("ix_promotions_user_created", "user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False
    )
    from_strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategy_versions.id", ondelete="CASCADE"), nullable=False
    )
    to_strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("strategy_versions.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # promoted | rejected
    provider_mode: Mapped[str] = mapped_column(String(20), default="mock", server_default="mock", nullable=False)
    provider_name: Mapped[str] = mapped_column(String(60), default="", server_default="", nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), default="", server_default="", nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(40), default="", server_default="", nullable=False)
    evidence_hash: Mapped[str] = mapped_column(String(64), default="", server_default="", nullable=False)
    gate_checks_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
