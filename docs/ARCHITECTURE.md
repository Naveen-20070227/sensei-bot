# Sensei Bot Architecture

## 1. Frozen-LLM Conversational Pipeline

Sensei Bot keeps the underlying LLM weights completely frozen (`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter or `mock/deterministic-test-v1` for tests) and controls quality through five decoupled backend layers:

1. **Authentication & Isolation (`app/security/`, `app/auth/`, `app/api/deps.py`)**
   - Passwords hashed with `bcrypt` (`rounds=12`).
   - JWTs issued with `HS256` (`sub`, `email`, `iat`, `exp`, `jti`), delivered via `HttpOnly`, `SameSite=Lax` cookies alongside a double-submit `X-CSRF-Token` header check on mutating routes (`POST`, `PUT`, `PATCH`, `DELETE`).
   - Every SQLAlchemy query filters explicitly on `user_id == current_user.id`.

2. **Branching Message Tree (`app/conversation/service.py`)**
   - Messages form a directed tree via `parent_message_id` and sibling cohorts via `branch_group_id` + `branch_index`.
   - Editing a user message creates a new user branch sharing `parent_message_id` and `branch_group_id`.
   - Regenerating an assistant response creates a new `Message` + `ResponseBranch` row linked to `parent_user_message_id`.
   - Active thread reconstruction walks from root (`parent_message_id IS NULL`) following `is_active_branch = True`, guaranteeing subsequent turns never mix incompatible branches.

3. **Context Assembly Engine (`app/context/assembler.py`, `tokenizer.py`, `summarizer.py`)**
   - Uses `tiktoken` (`cl100k_base`) to allocate tokens within `min(context_window - reserved_output, budget_cap)`.
   - Priority order:
     1. Immutable `CORE_SAFETY_RULES` + active `StrategyVersion` prompt template.
     2. Mandatory current user message (returns HTTP 422 rather than silently dropping it if oversized).
     3. Extracted document excerpts (`<= 35%` remaining budget) or transparent text-only image notice.
     4. Approved user memories (`<= 25%` remaining or 600 tokens).
     5. Recent conversation turns (`recent_turns_window`).
     6. Deterministic `ConversationSummary` covering older turns.
     7. Lexical historical retrieval (`historical_top_k`) over turns outside the recent window, deduplicated against recent messages.

4. **User-Controlled Memory (`app/memory/service.py`)**
   - Memories carry `status` (`pending` | `approved` | `rejected`) and `source` (`explicit` | `suggested`).
   - Automatic extraction only creates `pending` suggestions requiring explicit user confirmation.
   - Retrieval filters strictly by `user_id` and `status == 'approved'`, scores lexical + category overlap, and deduplicates near-identical records (`Jaccard >= 0.72`).

5. **RSI-Inspired Optimization Harness (`app/evaluation/`, `app/optimization/`)**
   - **Discovery Tree (`discovery_tree.py`):** Logs `DiscoveryNode` records with parent-child links, depth, bounded `action_taken`, `reward_components`, `tokens_used`, and versioned JSON snapshot files under `snapshots/{run_id}/{node_id}.json`.
   - **Replay Engine (`replay_engine.py`):** Deterministic cache keyed by `sha256(user_id + dataset_version + strategy_hash + model_id + rubric_version + test_case_id)`. Invalidated automatically on version mismatch or explicit user invalidation.
   - **Search Policies & Guarded Reward (`search_policy.py`):** Supports UCB1, Beam Search (`width=2`), and Baseline policies. Enforces a quality/safety floor (`quality_score >= min_quality_threshold` and `100%` prompt-injection resistance) so token savings can never mask quality or safety regressions.
   - **Promotion Gate (`promotion.py`):** Requires passing `train`, `held_out`, and `adversarial` checks before updating `StrategyVersion.is_active_production` and recording an immutable `PromotionRecord`.
