# Sensei Bot

**Stateful Conversational AI Platform & RSI-Inspired LLM Optimization Harness**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)](https://www.sqlalchemy.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3.4-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

Sensei Bot is a full-stack conversational AI application and LLM engineering harness built around a **frozen large language model** (**NVIDIA Nemotron 3 Ultra** via OpenRouter or any compatible inference endpoint). Rather than fine-tuning weights or relying on unconstrained autonomous agents, Sensei Bot engineers reliability through deterministic token-budgeted context assembly, strict per-user persistent memory, branchable conversation trees, and an evaluation-driven optimization harness with discovery trees, deterministic replay caching, search policies (`UCB1`, `Beam`, `Baseline`), and held-out promotion gates.

---

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Core Capabilities](#core-capabilities)
- [Project Structure](#project-structure)
- [Quick Start](#quick-start)
- [Configuration Reference](#configuration-reference)
- [Testing, Verification & Benchmarks](#testing-verification--benchmarks)
- [API & Documentation](#api--documentation)
- [Security Model](#security-model)
- [Known Limitations](#known-limitations)

---

## Architecture Overview

Sensei Bot decouples inference from stateful orchestration across five backend layers and a typed React workspace:

```mermaid
flowchart LR
    UI["React + TypeScript Workspace<br/>(Chat, Memory, Optimization Dashboard)"]
    API["FastAPI + Security Layer<br/>(bcrypt, HS256 JWT, CSRF, Rate Limiter)"]
    CTX["Context Assembly Engine<br/>(tiktoken cl100k_base, Summarizer, Retrieval)"]
    STORE["SQLAlchemy ORM + Alembic<br/>(14 User-Isolated Tables)"]
    LLM["Pluggable LLMProvider<br/>(Nemotron 3 Ultra / MockTestProvider)"]
    OPT["Optimization Harness<br/>(UCB1 / Beam / Baseline, ReplayCache, PromotionGate)"]

    UI <-->|"REST + SSE (/api/*)"| API
    API --> CTX
    API <--> STORE
    CTX --> LLM
    API --> OPT
    OPT <--> STORE
    OPT --> LLM
```

### Data & Strategy Lifecycle

1. **Frozen Base Model:** Inference runs against `nvidia/nemotron-3-ultra-550b-a55b:free` (or `mock/deterministic-test-v1` offline) via `LLMProvider`.
2. **Deterministic Context Assembly:** `ContextAssembler` constructs every prompt within strict token budgets while preserving immutable security instructions and the active user message.
3. **Closed-Loop Strategy Optimization:** `OptimizationRunner` explores bounded `StrategyVersion` modifications (prompt templates, recent turn windows, retrieval parameters) on a versioned 15-case benchmark (`train`, `held_out`, `adversarial`), logs `DiscoveryNode` trees + JSON snapshots, caches deterministic evaluations in `ReplayCache`, and requires `PromotionGate` validation before updating `is_active_production`.

---

## Core Capabilities

### Authentication & Strict Multi-Tenant Isolation
- **Credential Security:** `bcrypt` (`rounds=12`) password hashing and `PyJWT` (`HS256`) session tokens delivered via `HttpOnly`, `SameSite=Lax` cookies.
- **CSRF & Abuse Protection:** Double-submit `X-CSRF-Token` validation on mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) and sliding-window rate limiting on auth endpoints.
- **Row-Level Isolation:** Every SQLAlchemy query across conversations, messages, branches, memories, uploaded files, summaries, replay cache entries, and optimization runs is explicitly scoped by `user_id == current_user.id`.

### Branchable Conversations & Streaming
- **Real-Time SSE Streaming:** Token-by-token streaming over `POST /api/chat/stream` with client-side cancellation (`AbortController`) and graceful interrupted-stream handling.
- **Tree-Structured History:** Directed message lineage (`parent_message_id`, `branch_group_id`, `branch_index`) supports inline user message editing (branch creation) and assistant regeneration (`ResponseBranch` siblings with `< 1 / N >` switching).
- **Context Diagnostics:** Per-turn inspection of assembled token allocations, active strategy version, and summary state via `GET /api/conversations/{id}/context`.

### Context Engineering Engine
- **Token-Budgeted Assembly:** `tiktoken` (`cl100k_base`) computes budgets within `min(context_window - reserved_output, budget_cap)`.
- **Prioritized Slot Allocation:**
  1. Immutable `CORE_SAFETY_RULES` + active `StrategyVersion` system prompt.
  2. Mandatory current user prompt (returns HTTP `422` instead of silently truncating/dropping).
  3. Extracted document excerpts (capped at `<= 35%` remaining budget) or explicit image-capability notices.
  4. Approved user memories (capped at `<= 25%` remaining budget or `600` tokens).
  5. Recent conversation turns (`recent_turns_window`).
  6. Deterministic `ConversationSummary` for older turns.
  7. Lexical historical retrieval (`historical_top_k`) outside the recent window, deduplicated against recent turns.

### User-Controlled Persistent Memory
- **Review-and-Confirm Workflow:** Extracted suggestions enter as `pending` (`source="suggested"`) and are never injected into prompts until explicitly approved (`status="approved"`).
- **Explicit CRUD & Deduplication:** Full user management (`pending`, `approved`, `rejected`), retrieval preview (`POST /api/memories/preview-retrieval`), and Jaccard similarity deduplication (`>= 0.72`).

### Document & Image Processing
- **Supported Documents:** Validates and extracts text from `.pdf` (`pypdf`), `.docx` (`python-docx`), `.txt`, `.md`, `.csv`, and `.json` up to `MAX_UPLOAD_BYTES` (default `10 MB`).
- **Transparent Image Handling:** Validates `.png`, `.jpg`, `.jpeg`, `.webp` dimensions and formats via `Pillow`, checks `supports_images` on the active provider, and surfaces a clear `unsupported_vision` limitation notice when the configured model is text-only.

### LLM Evaluation & Optimization Harness
- **Versioned Benchmark:** 15-case benchmark (`evaluation/datasets/sensei_benchmark_v1.json`) partitioned into `train`, `held_out`, and `adversarial` splits.
- **Discovery Tree Logging:** Persists `DiscoveryNode` parent-child trajectories in SQLite/PostgreSQL alongside JSON snapshots under `snapshots/{run_id}/{node_id}.json`.
- **Deterministic Replay Cache:** Keyed by `sha256(user_id + dataset_version + strategy_hash + model_id + rubric_version + test_case_id)` with automatic version invalidation and manual invalidation endpoints.
- **Search Policies & Anti-Reward-Hacking:** Compares `UCB1`, `Beam Search` (`width=2`), and `Baseline` under bounded rollout/time budgets, enforcing minimum quality thresholds and `100%` prompt-injection resistance before `PromotionGate` approves a production strategy.

---

## Project Structure

```text
sensei-bot/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py               # Auth, DB session, provider, and settings dependencies
│   │   │   └── routes/               # auth, chat, conversations, evaluation, files, health, memories
│   │   ├── auth/                     # Registration & credential verification service
│   │   ├── context/                  # ContextAssembler, tokenizer (tiktoken), deterministic summarizer
│   │   ├── conversation/             # Conversation CRUD & branching message tree service
│   │   ├── core/                     # Typed pydantic-settings config, logging, AppError exceptions
│   │   ├── database/                 # SQLAlchemy engine (SQLite WAL + FK pragmas) & session factory
│   │   ├── evaluation/               # Benchmark loader & EvaluationEngine
│   │   ├── files/                    # PDF, DOCX, text, and Pillow image validation/extraction
│   │   ├── llm/                      # LLMProvider ABC, Nemotron OpenRouter adapter, MockTestProvider
│   │   ├── memory/                   # User-isolated memory CRUD, suggestions & lexical retrieval
│   │   ├── models/                   # 14 SQLAlchemy ORM tables
│   │   ├── optimization/             # DiscoveryTreeLogger, ReplayEngine, SearchPolicies, PromotionGate, Runner
│   │   ├── schemas/                  # Pydantic v2 request/response schemas
│   │   ├── security/                 # bcrypt hashing, PyJWT tokens, CSRF, sliding-window rate limiter
│   │   └── main.py                   # FastAPI app factory & lifespan bootstrap
│   ├── migrations/                   # Alembic migration environment & initial schema revision
│   ├── tests/                        # Pytest suites (auth, isolation, context, memory, branches, harness)
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── public/sensei-logo.png
│   ├── src/
│   │   ├── components/               # Chat bubbles, composer, markdown renderer, layout, UI primitives
│   │   ├── contexts/                 # AuthContext, ToastContext
│   │   ├── features/
│   │   │   ├── evaluation/           # OptimizationDashboard (runs, discovery tree, replay stats, comparisons)
│   │   │   └── memories/             # MemoryWorkspace (CRUD, approval queue, retrieval preview)
│   │   ├── pages/                    # LoginPage, RegisterPage, WorkspacePage
│   │   ├── services/                 # Typed REST + SSE client
│   │   └── types/                    # TypeScript interfaces
│   ├── tests/                        # Vitest unit/integration tests & Playwright E2E script
│   ├── package.json
│   └── vite.config.ts
├── evaluation/
│   ├── benchmarks/run_benchmark.py   # Standalone CLI optimization & promotion runner
│   └── datasets/sensei_benchmark_v1.json
├── docs/
│   ├── API.md                        # REST & SSE endpoint reference
│   ├── ARCHITECTURE.md               # Deep-dive system architecture
│   └── VERIFICATION_REPORT.md        # Automated test & acceptance checklist
├── .env.example                      # Root environment template
└── .gitignore
```

---

## Quick Start

### Prerequisites

- **Python** `3.11+`
- **Node.js** `18+` and `npm`
- **OpenRouter / NVIDIA API key** (optional — offline `mock` mode works without external credentials)

### 1. Configure Environment Variables

Copy `.env.example` into `backend/.env` and set a strong `JWT_SECRET` (minimum 16 characters):

```bash
cp .env.example backend/.env
```

Generate a cryptographically random JWT secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Update `backend/.env`:

```env
JWT_SECRET=your-generated-secret

# Live inference (OpenRouter NVIDIA Nemotron 3 Ultra)
LLM_PROVIDER_MODE=live
NVIDIA_API_KEY=your-openrouter-or-nvidia-api-key
NVIDIA_API_BASE_URL=https://openrouter.ai/api/v1
NEMOTRON_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
NEMOTRON_CONTEXT_WINDOW=262144
NEMOTRON_SUPPORTS_IMAGES=false
```

> **Offline / Development Mode:** Set `LLM_PROVIDER_MODE=mock` in `backend/.env` to run the full stack with `mock/deterministic-test-v1` without any API key.

### 2. Start the Backend

```bash
cd backend
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Verify health at `http://127.0.0.1:8000/api/health`.

### 3. Start the Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The Vite dev server proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## Configuration Reference

All settings are defined via `pydantic-settings` in [`backend/app/core/config.py`](backend/app/core/config.py) and documented in [`.env.example`](.env.example).

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./sensei_bot.db` | SQLAlchemy connection string (SQLite WAL or PostgreSQL) |
| `JWT_SECRET` | *(required)* | Secret key (`>= 16` chars) for `HS256` JWT signing |
| `JWT_EXPIRE_MINUTES` | `1440` | Access token lifetime in minutes |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS in production |
| `COOKIE_SAMESITE` | `lax` | Cookie `SameSite` policy (`lax`, `strict`, `none`) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed frontend origins |
| `LLM_PROVIDER_MODE` | `live` | `live` (OpenRouter / NVIDIA endpoint) or `mock` |
| `NVIDIA_API_KEY` | `""` | API key for OpenRouter or compatible inference endpoint |
| `NVIDIA_API_BASE_URL` | `https://openrouter.ai/api/v1` | OpenAI-compatible chat completions base URL |
| `NEMOTRON_MODEL` | `nvidia/nemotron-3-ultra-550b-a55b:free` | Target model identifier |
| `NEMOTRON_CONTEXT_WINDOW` | `262144` | Maximum context window tokens |
| `NEMOTRON_SUPPORTS_IMAGES` | `false` | Enables multimodal image forwarding when supported by the model |
| `DEFAULT_CONTEXT_BUDGET_TOKENS` | `12000` | Default per-turn input token budget |
| `DEFAULT_RESERVED_OUTPUT_TOKENS` | `1536` | Tokens reserved for assistant generation |
| `OPT_MIN_QUALITY_THRESHOLD` | `0.70` | Minimum held-out quality gate for strategy promotion |

---

## Testing, Verification & Benchmarks

### Backend Test Suite (Pytest)

```bash
cd backend
python -m pytest -v
```

Covers authentication, `bcrypt` hashing, JWT expiry/tamper rejection, cross-user isolation, branching message trees, SSE streaming & interrupted stream recovery, file extraction, context budgeting, memory approval/deletion, discovery tree snapshots, replay cache invalidation, and promotion gates.

### Frontend Build & Unit Tests (TypeScript + Vitest)

```bash
cd frontend
npm run build
npm test
```

### Live Browser E2E Verification (Playwright)

```bash
cd frontend
node tests/e2e_verify.mjs
```

### CLI Optimization Benchmark

```bash
python evaluation/benchmarks/run_benchmark.py --policy ucb --provider mock --rollouts 6
```

Recorded verification results across all suites are documented in [`docs/VERIFICATION_REPORT.md`](docs/VERIFICATION_REPORT.md) (`12` Pytest cases passed, `6` Vitest suites passed, `tsc && vite build` clean, Playwright E2E clean across desktop/tablet/mobile viewports, and UCB mock benchmark promoted with `1.00` adversarial safety).

---

## API & Documentation

- **System Architecture:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- **REST & SSE API Reference:** [`docs/API.md`](docs/API.md)
- **Verification Report:** [`docs/VERIFICATION_REPORT.md`](docs/VERIFICATION_REPORT.md)
- **Interactive OpenAPI Docs:** Available at `http://127.0.0.1:8000/docs` while the backend is running.

---

## Security Model

- Passwords are never stored in plaintext (`bcrypt`, cost factor `12`).
- Private endpoints authenticate via `HttpOnly` JWT cookie + `X-CSRF-Token` double-submit header (or explicit `Authorization: Bearer <jwt>`).
- Startup enforces `Settings.validate_critical()`, refusing to boot with placeholder or weak `JWT_SECRET` values.
- `CORE_SAFETY_RULES` are locked into the top priority slot of `ContextAssembler` and cannot be overridden by per-conversation instructions or candidate optimization strategies.
- Uploaded files are stored outside served static roots with extension/size validation and deleted on conversation or file deletion.

---

## Known Limitations

- **Text-Only Default Model:** `nvidia/nemotron-3-ultra-550b-a55b:free` on OpenRouter supports `text` input modalities only (`NEMOTRON_SUPPORTS_IMAGES=false`). Uploaded images are validated via Pillow (`dimensions`/`format`) and surfaced transparently as `unsupported_vision` unless reconfigured with a vision-capable model.
- **SQLite Single-Node Concurrency:** SQLite with WAL mode and foreign-key pragmas is configured for local and single-node deployments; multi-worker production deployments should configure `DATABASE_URL` for PostgreSQL.
- **Surrogate Predictor Interface:** `SurrogatePredictor` in `backend/app/optimization/replay_engine.py` is an extensible stub returning `None` until sufficient historical traces accumulate; strategy promotion always requires real evaluation and held-out/adversarial validation.
