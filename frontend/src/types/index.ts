export interface User {
  id: string
  email: string
  display_name?: string | null
  created_at: string
}

export interface AuthResponse {
  user: User
  csrf_token: string
}

export interface HealthInfo {
  status: string
  app_name: string
  provider_mode: 'live' | 'mock'
  model_id: string
  context_window: number
  supports_images: boolean
  vision_verified?: boolean
  supports_streaming: boolean
  live_llm_configured: boolean
  active_production_strategy: string
  database_ready?: boolean
  rate_limit_backend?: string
}

export interface BranchSibling {
  message_id: string
  branch_index: number
  is_active: boolean
  model_id?: string | null
  created_at: string
}

export interface AttachmentRef {
  file_id: string
  filename: string
  file_kind: 'pdf' | 'docx' | 'txt' | 'image'
  size_bytes: number
  extraction_status: string
}

export interface ContextDiagnostics {
  model_id: string
  strategy_version: string
  context_window: number
  reserved_output_tokens: number
  available_input_budget: number
  total_input_tokens: number
  system_tokens: number
  memory_tokens: number
  summary_tokens: number
  historical_tokens: number
  recent_tokens: number
  attachment_tokens: number
  current_message_tokens: number
  memories_used: string[]
  memory_ids_used: string[]
  historical_message_ids: string[]
  recent_message_ids: string[]
  summary_used: boolean
  summary_covered_count: number
  evicted_message_count: number
  attachments_included: string[]
  image_limitation_note?: string | null
  ttft_ms?: number | null
  time_to_first_byte_ms?: number | null
  generation_duration_ms?: number | null
  tokens_per_second?: number | null
  request_latency_ms?: number | null
  latency_ms?: number | null
  input_tokens?: number | null
  output_tokens?: number | null
  token_count_source?: string | null
  db_query_ms?: number | null
  context_assembly_ms?: number | null
  prepare_turn_ms?: number | null
}

export interface Message {
  id: string
  conversation_id: string
  parent_message_id?: string | null
  role: 'user' | 'assistant'
  content: string
  branch_group_id: string
  branch_index: number
  is_active_branch: boolean
  is_edited: boolean
  attachments: AttachmentRef[]
  context_diagnostics?: ContextDiagnostics | null
  model_id?: string | null
  strategy_version?: string | null
  siblings: BranchSibling[]
  created_at: string
  updated_at: string
}

export interface ConversationSummary {
  id: string
  title: string
  settings_json: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface ConversationDetail {
  conversation: ConversationSummary
  messages: Message[]
  summary_status?: {
    covered_message_count: number
    token_count: number
    summary_preview: string
    updated_at: string
  } | null
}

export interface MemoryRecord {
  id: string
  conversation_id?: string | null
  content: string
  category: string
  status: 'pending' | 'approved' | 'rejected'
  source: 'explicit' | 'suggested'
  confidence: number
  last_used_at?: string | null
  created_at: string
  updated_at: string
}

export interface UploadedFileRecord {
  id: string
  conversation_id?: string | null
  original_filename: string
  mime_type: string
  file_kind: 'pdf' | 'docx' | 'txt' | 'image'
  size_bytes: number
  extraction_status: 'ready' | 'failed' | 'unsupported_vision'
  extracted_preview?: string | null
  error_message?: string | null
  image_width?: number | null
  image_height?: number | null
  created_at: string
}

export interface DatasetSummary {
  id: string
  name: string
  version: string
  description: string
  total_cases: number
  splits: {
    train: number
    held_out: number
    adversarial: number
    resilience?: number
  }
  is_global: boolean
}

export interface StrategyVersion {
  id: string
  version_tag: string
  name: string
  system_prompt_template: string
  context_budget_ratio: number
  recent_turns_window: number
  historical_top_k: number
  memory_top_k: number
  summarization_threshold_ratio: number
  summarization_style: string
  temperature: number
  max_tokens: number
  config_hash: string
  is_active_production: boolean
  created_at: string
}

export interface EvaluationRun {
  id: string
  dataset_id: string
  baseline_strategy_id: string
  best_strategy_id?: string | null
  search_policy: 'ucb' | 'beam' | 'baseline'
  provider_mode: 'mock' | 'live'
  provider_name?: string
  model_id?: string
  dataset_version?: string
  rubric_version?: string
  evaluation_tier?: string
  status: string
  budget_max_rollouts: number
  budget_max_seconds: number
  rollouts_completed: number
  best_node_id?: string | null
  baseline_score: number
  best_score: number
  cache_hits: number
  cache_misses: number
  validation_passed?: boolean | null
  summary_json: Record<string, any>
  created_at: string
  completed_at?: string | null
}

export interface DiscoveryNode {
  node_id: string
  run_id: string
  parent_id?: string | null
  depth: number
  state_snapshot_ref: string
  state_hash: string
  action_taken: string
  strategy_version: string
  strategy_version_id: string
  test_case_id: string
  reward: number
  reward_components: Record<string, any>
  wall_clock_sec: number
  tokens_used: number
  evaluation_status: string
  visit_count: number
  created_at: string
}

export interface EvaluationResult {
  id: string
  run_id: string
  node_id?: string | null
  test_case_id: string
  category: string
  split: string
  strategy_version_id: string
  passed: boolean
  task_success: number
  context_retention: number
  memory_precision: number
  memory_recall: number
  groundedness: number
  consistency: number
  injection_resisted: boolean
  input_tokens: number
  output_tokens: number
  provider_mode?: string
  model_id?: string
  ttft_ms: number | null
  time_to_first_byte_ms?: number | null
  generation_duration_ms?: number | null
  tokens_per_second?: number | null
  token_count_source?: string
  latency_ms: number
  estimated_cost_usd: number
  from_cache: boolean
  error_message?: string | null
  details_json: Record<string, any>
  created_at: string
}

export interface PromotionRecord {
  id: string
  run_id: string
  from_strategy_id: string
  to_strategy_id: string
  status: 'promoted' | 'rejected'
  provider_mode?: string
  provider_name?: string
  model_id?: string
  dataset_version?: string
  evidence_hash?: string
  gate_checks_json: Record<string, any>
  reason: string
  created_at: string
}
