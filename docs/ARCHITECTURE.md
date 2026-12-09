# Sensei Bot Architecture

## 1. Modular Monolith & Scaling Design

Sensei Bot uses a **modular monolith** architecture by default so conversational state, context assembly, memory isolation, file ingestion, and evaluation share strict transactional consistency without microservice overhead, while scaling horizontally across multiple FastAPI workers/replicas behind a reverse proxy or load balancer:

- **Frontend:** React + TypeScript + Vite SPA served statically (CDN or reverse proxy) communicating over `/api/*`.
- **Stateless API Workers:** Multiple Uvicorn/Gunicorn FastAPI workers behind Nginx/ALB/Fly proxy (`TRUSTED_PROXIES` configured for real client IP extraction).
- **Database:** PostgreSQL with SQLAlchemy connection pooling (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `pool_pre_ping=True`) for multi-worker/multi-instance production; SQLite in WAL mode (`PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`) for single-node local development and tests.
- **Distributed Rate Limiting:** Pluggable `RateLimiterBackend` (`InMemoryRateLimiter` for single-process dev/tests; `RedisRateLimiter` using atomic Lua `EVAL` sliding-window checks over `REDIS_URL` for multi-instance production).
- **Concurrency & Backpressure:** Bounded `asyncio.Semaphore` pools for LLM inference (`MAX_CONCURRENT_LLM_REQUESTS`) and file uploads (`MAX_CONCURRENT_UPLOADS`) returning HTTP `503` when saturated.
- **File Storage Abstraction:** `FileStorageBackend` (`LocalFileStorage` with atomic temp-file writes and traversal guards) decoupled from routes for future object storage integration.

### Rate-Limit Fail-Open vs Fail-Closed Policy

| Policy | Scope | Failure Behavior (Redis Unavailable) | Rationale |
|---|---|---|---|
| `auth` | `/api/auth/register`, `/api/auth/login` | **Fail-closed (`503`)** (`RATE_LIMIT_AUTH_FAIL_OPEN=false`) | Brute-force and credential-stuffing protection must never silently disable under outage. |
| `upload` | `/api/files/upload` | **Fail-closed (`503`)** (`RATE_LIMIT_UPLOAD_FAIL_OPEN=false`) | Protects disk/CPU/memory from unbounded file ingestion during degraded state. |
| `optimization` | `/api/optimization/runs`, `/compare-policies` | **Fail-closed (`503`)** (`RATE_LIMIT_OPT_FAIL_OPEN=false`) | Prevents expensive multi-rollout LLM cost spikes during distributed store outages. |
| `chat` | `/api/chat`, `/chat/stream`, `/edit`, `/regenerate` | **Local fallback** (`RATE_LIMIT_CHAT_FAIL_OPEN=true`) | Falls back to per-worker `InMemoryRateLimiter` with warning logs and metrics (never completely unprotected). |

---

## 2. Frozen-LLM Conversational Pipeline

Sensei Bot keeps underlying LLM weights completely frozen (`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter or `mock/deterministic-test-v1` for offline tests) and controls quality across five decoupled backend layers:

1. **Authentication, Isolation & Observability (`app/security/`, `app/api/deps.py`, `app/core/`)**
   - Passwords hashed with `bcrypt` (`rounds=12`).
   - JWTs issued with `HS256` (`sub`, `email`, `iat`, `exp`, `jti`, plus optional `iss` and `aud`), delivered via `HttpOnly`, `SameSite=Lax` cookies (`COOKIE_SECURE=true` enforced in `production`) with double-submit `X-CSRF-Token` validation on mutating requests.
   - Correlation ID middleware (`X-Request-ID`) attaches `correlation_id` to structured JSON logs (with bearer/key/cookie redaction) and error responses.
   - Every SQLAlchemy query filters explicitly on `user_id == current_user.id`.

2. **Branching Message Tree (`app/conversation/service.py`)**
   - Messages form a directed tree via `parent_message_id` and sibling cohorts via `branch_group_id` + `branch_index`.
   - `prepare_turn` fetches conversation messages in a single query and flushes/commits atomically to minimize database round-trips.
   - Editing a user message creates a new user branch; regenerating an assistant response creates a new `Message` + `ResponseBranch` row linked to `parent_user_message_id`.

3. **Context Assembly & Multimodal Capabilities (`app/context/assembler.py`, `tokenizer.py`, `summarizer.py`)**
   - Pre-warms `tiktoken` (`cl100k_base`) at startup and memoizes bounded token counts (`lru_cache`) to eliminate cold-start spikes.
   - Priority order within `min(context_window - reserved_output, budget_cap)`:
     1. Immutable `CORE_SAFETY_RULES` + active `StrategyVersion` prompt template.
     2. Mandatory current user message (HTTP `422` if oversized).
     3. Extracted document excerpts (`<= 35%` remaining budget) or verified multimodal `image_url` base64 parts when `supports_images && vision_verified` (text-only deployments explicitly reject image uploads/attachments with HTTP `422` rather than faking vision via filenames).
     4. Approved user memories (`<= 25%` remaining or `600` tokens).
     5. Recent conversation turns (`recent_turns_window`).
     6. Deterministic `ConversationSummary` covering older turns.
     7. Lexical historical retrieval (`historical_top_k`) outside the recent window.

4. **User-Controlled Memory (`app/memory/service.py`)**
   - Suggested memories enter as `pending` (`source="suggested"`), never auto-approved, and sensitive patterns (keys/tokens/secrets/passwords) are filtered out from auto-suggestion.
   - Retrieval filters strictly by `user_id` and `status == "approved"`, deduplicates (`Jaccard >= 0.72`), and logs non-sensitive audit IDs.

5. **Trustworthy Evaluation & Promotion Gate (`app/evaluation/`, `app/optimization/`)**
   - **Dataset (`v1.1.0`):** 20 versioned cases across pairwise-disjoint `train` (8), `held_out` (4), `adversarial` (3), and `resilience` (5 fault-injection scenarios: `timeout`, `rate_limit`, `unavailable`, `malformed_response`, `interrupted_stream`) splits.
   - **Honest Fault Scoring:** Simulated provider errors exercise `OpenRouterNemotronProvider` via `httpx.MockTransport` and score `resilience` separately from answer quality (`task_success=0.0`, `groundedness=0.0`, `consistency=0.0`).
   - **Strict Server-Side Promotion Gate (`promotion.py`):** Requires `provider_mode == "live"`, `evaluation_tier == "qualifying_live"`, verified expected `model_id`, `run.status == "completed"`, disjoint/complete splits, zero unexpected errors, `100%` adversarial & resilience pass rates, server-enforced `OPT_MIN_QUALITY_THRESHOLD`, and immutable `evidence_hash` persistence. Mock runs can never be promoted.

---

## 3. Authoritative Migrations & Rollback Strategy

- **No Automatic `create_all()`:** Application startup calls `verify_database_ready()` to assert `alembic_version` matches Alembic `head` and fails visibly with an actionable error if unmigrated.
- **Upgrade Procedure (Staging / Production):**
  1. Take a database snapshot/backup (`pg_dump` or SQLite `.backup`).
  2. Run `cd backend && python -m alembic upgrade head`.
  3. Verify `python -m alembic current` matches head and `/api/health/ready` returns HTTP `200`.
- **Rollback Procedure:**
  1. Stop traffic / drain API workers.
  2. Run `cd backend && python -m alembic downgrade <previous_revision>` (e.g., `a9a143c76371`). Note: `52480df2834b` safely backfills `NULL` `ttft_ms` rows to `0.0` before restoring `nullable=False`, and drops only the newly added telemetry/provenance columns while preserving all users, conversations, messages, memories, and files.
  3. Restore from pre-upgrade database backup if data-level rollback is required.
