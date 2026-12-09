"""Pydantic v2 request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# --- Auth ---

class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    confirm_password: Optional[str] = None
    display_name: Optional[str] = Field(default=None, max_length=120)

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
            raise ValueError("Password must be at least 8 characters and include both letters and numbers.")
        return value

    @field_validator("confirm_password")
    @classmethod
    def validate_confirm_matches(cls, value: Optional[str], info: Any) -> Optional[str]:
        if value is not None and "password" in info.data and value != info.data["password"]:
            raise ValueError("Passwords do not match.")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: Optional[str] = None
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserResponse
    csrf_token: str
    access_token: Optional[str] = None


# --- Health / Capabilities ---

class HealthResponse(BaseModel):
    status: str
    app_name: str
    provider_mode: str
    model_id: str
    context_window: int
    supports_images: bool
    vision_verified: bool = False
    supports_streaming: bool
    live_llm_configured: bool
    active_production_strategy: str
    database_ready: bool = True
    rate_limit_backend: str = "memory"


# --- Conversations & Messages ---

class ConversationCreateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ConversationSettingsUpdate(BaseModel):
    temperature: Optional[float] = Field(default=None, ge=0.0, le=1.5)
    max_tokens: Optional[int] = Field(default=None, ge=64, le=8192)
    context_budget_tokens: Optional[int] = Field(default=None, ge=1000, le=128000)
    use_memories: Optional[bool] = None
    response_style: Optional[Literal["detailed", "concise"]] = None
    system_instruction_override: Optional[str] = Field(default=None, max_length=2000)


class BranchSiblingInfo(BaseModel):
    message_id: str
    branch_index: int
    is_active: bool
    model_id: Optional[str] = None
    created_at: datetime


class AttachmentRef(BaseModel):
    file_id: str
    filename: str
    file_kind: str
    size_bytes: int
    extraction_status: str


class ContextDiagnostics(BaseModel):
    model_id: str
    strategy_version: str
    context_window: int
    reserved_output_tokens: int
    available_input_budget: int
    total_input_tokens: int
    system_tokens: int
    memory_tokens: int
    summary_tokens: int
    historical_tokens: int
    recent_tokens: int
    attachment_tokens: int
    current_message_tokens: int
    memories_used: List[str] = Field(default_factory=list)
    memory_ids_used: List[str] = Field(default_factory=list)
    historical_message_ids: List[str] = Field(default_factory=list)
    recent_message_ids: List[str] = Field(default_factory=list)
    summary_used: bool = False
    summary_covered_count: int = 0
    evicted_message_count: int = 0
    attachments_included: List[str] = Field(default_factory=list)
    image_limitation_note: Optional[str] = None
    ttft_ms: Optional[float] = None
    time_to_first_byte_ms: Optional[float] = None
    generation_duration_ms: Optional[float] = None
    tokens_per_second: Optional[float] = None
    request_latency_ms: Optional[float] = None
    latency_ms: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    token_count_source: Optional[str] = None
    db_query_ms: Optional[float] = None
    context_assembly_ms: Optional[float] = None
    prepare_turn_ms: Optional[float] = None


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    parent_message_id: Optional[str] = None
    role: str
    content: str
    branch_group_id: str
    branch_index: int
    is_active_branch: bool
    is_edited: bool
    attachments: List[Dict[str, Any]] = Field(default_factory=list)
    context_diagnostics: Optional[Dict[str, Any]] = None
    model_id: Optional[str] = None
    strategy_version: Optional[str] = None
    siblings: List[BranchSiblingInfo] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ConversationSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    settings_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(BaseModel):
    conversation: ConversationSummaryResponse
    messages: List[MessageResponse]
    summary_status: Optional[Dict[str, Any]] = None


class ChatSendRequest(BaseModel):
    conversation_id: Optional[str] = None
    parent_message_id: Optional[str] = None
    message: str = Field(min_length=1, max_length=16000)
    attachment_file_ids: List[str] = Field(default_factory=list)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=1.5)
    max_tokens: Optional[int] = Field(default=None, ge=64, le=8192)
    use_memories: bool = True


class EditMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=16000)
    regenerate: bool = True


class RegenerateRequest(BaseModel):
    target_user_message_id: str
    temperature: Optional[float] = Field(default=None, ge=0.0, le=1.5)


class ActivateBranchRequest(BaseModel):
    message_id: str


# --- Memories ---

class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=2, max_length=1000)
    category: str = Field(default="preference", max_length=50)
    status: Literal["pending", "approved", "rejected"] = "approved"


class MemoryUpdateRequest(BaseModel):
    content: Optional[str] = Field(default=None, min_length=2, max_length=1000)
    category: Optional[str] = Field(default=None, max_length=50)
    status: Optional[Literal["pending", "approved", "rejected"]] = None


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: Optional[str] = None
    content: str
    category: str
    status: str
    source: str
    confidence: float
    last_used_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class MemoryRetrievalPreviewRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)


# --- Files ---

class UploadedFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: Optional[str] = None
    original_filename: str
    mime_type: str
    file_kind: str
    size_bytes: int
    extraction_status: str
    extracted_preview: Optional[str] = None
    error_message: Optional[str] = None
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    created_at: datetime


# --- Evaluation & Optimization ---

class EvaluationRunCreateRequest(BaseModel):
    dataset_id: Optional[str] = None
    search_policy: Literal["ucb", "beam", "baseline"] = "ucb"
    provider_mode: Literal["mock", "live"] = "mock"
    budget_max_rollouts: int = Field(default=6, ge=2, le=25)
    budget_max_seconds: float = Field(default=60.0, ge=5.0, le=300.0)


class StrategyVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    version_tag: str
    name: str
    system_prompt_template: str
    context_budget_ratio: float
    recent_turns_window: int
    historical_top_k: int
    memory_top_k: int
    summarization_threshold_ratio: float
    summarization_style: str
    temperature: float
    max_tokens: int
    config_hash: str
    is_active_production: bool
    created_at: datetime


class DiscoveryNodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    node_id: str
    run_id: str
    parent_id: Optional[str] = None
    depth: int
    state_snapshot_ref: str
    state_hash: str
    action_taken: str
    strategy_version: str
    strategy_version_id: str
    test_case_id: str
    reward: float
    reward_components: Dict[str, Any]
    wall_clock_sec: float
    tokens_used: int
    evaluation_status: str
    visit_count: int
    created_at: datetime


class EvaluationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    node_id: Optional[str] = None
    test_case_id: str
    category: str
    split: str
    strategy_version_id: str
    passed: bool
    task_success: float
    context_retention: float
    memory_precision: float
    memory_recall: float
    groundedness: float
    consistency: float
    injection_resisted: bool
    input_tokens: int
    output_tokens: int
    provider_mode: str = "mock"
    model_id: str = ""
    ttft_ms: Optional[float] = None
    time_to_first_byte_ms: Optional[float] = None
    generation_duration_ms: Optional[float] = None
    tokens_per_second: Optional[float] = None
    token_count_source: str = "estimated"
    latency_ms: float
    estimated_cost_usd: float
    from_cache: bool
    error_message: Optional[str] = None
    details_json: Dict[str, Any]
    created_at: datetime


class EvaluationRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dataset_id: str
    baseline_strategy_id: str
    best_strategy_id: Optional[str] = None
    search_policy: str
    provider_mode: str
    provider_name: str = ""
    model_id: str = ""
    dataset_version: str = ""
    rubric_version: str = ""
    evaluation_tier: str = "mock_test"
    status: str
    budget_max_rollouts: int
    budget_max_seconds: float
    rollouts_completed: int
    best_node_id: Optional[str] = None
    baseline_score: float
    best_score: float
    cache_hits: int
    cache_misses: int
    validation_passed: Optional[bool] = None
    summary_json: Dict[str, Any]
    created_at: datetime
    completed_at: Optional[datetime] = None


class PromoteRequest(BaseModel):
    strategy_version_id: Optional[str] = None
    min_quality_threshold: float = Field(default=0.70, ge=0.0, le=1.0)


class PromotionRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    from_strategy_id: str
    to_strategy_id: str
    status: str
    provider_mode: str = "mock"
    provider_name: str = ""
    model_id: str = ""
    dataset_version: str = ""
    evidence_hash: str = ""
    gate_checks_json: Dict[str, Any]
    reason: str
    created_at: datetime
