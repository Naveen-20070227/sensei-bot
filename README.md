<p align="center">
  <img src="frontend/public/sensei-logo.png" alt="Sensei Bot Logo" width="140" />
</p>

# Sensei Bot

**Enterprise-Grade Stateful Conversational AI Platform & LLM Optimization Harness**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)](https://www.sqlalchemy.org/)
[![Alembic](https://img.shields.io/badge/Alembic-Migrations-6BA81E)](https://alembic.sqlalchemy.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3.4-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

Sensei Bot is a full-stack conversational AI platform and LLM engineering harness built around a **frozen large language model** (**NVIDIA Nemotron 3 Ultra** via OpenRouter or any OpenAI-compatible inference endpoint). Rather than fine-tuning model weights or relying on unconstrained autonomous agents, Sensei Bot achieves reliability through deterministic token-budgeted context assembly, strict per-user persistent memory, tree-structured branchable conversations, horizontally scalable rate limiting, and a strict live-only strategy promotion gate.

---

## Table of Contents

- [Architecture & Scaling Strategy](#architecture--scaling-strategy)
- [Core Capabilities](#core-capabilities)
- [Project Structure](#project-structure)
- [Quick Start](#quick-start)
- [Production Deployment & Operations](#production-deployment--operations)
- [Database Migrations & Rollback](#database-migrations--rollback)
- [Configuration Reference](#configuration-reference)
- [API & Documentation](#api--documentation)
- [Security Model](#security-model)
- [Known Limitations](#known-limitations)

---

## Architecture & Scaling Strategy

Sensei Bot is structured as a **horizontally scalable modular monolith** backed by PostgreSQL (production) or SQLite WAL (local development) and optional Redis coordination:

```mermaid
flowchart LR
    UI["React + TypeScript SPA<br/>(Static CDN / Reverse Proxy)"]
    LB["Reverse Proxy / Load Balancer<br/>(TRUSTED_PROXIES, TLS Termination)"]
    API["FastAPI Workers<br/>(Correlation IDs, Auth, CSRF, Bounded Semaphores)"]
    RL["Rate Limiter<br/>(InMemory / Redis Atomic Lua)"]
    CTX["Context Assembly Engine<br/>(Warmed tiktoken + LRU Cache, Summarizer, Retrieval)"]
    DB["PostgreSQL (Prod Pool) / SQLite WAL (Dev)<br/>(14 User-Isolated Tables, Alembic Head)"]
    LLM["Pluggable LLMProvider<br/>(Nemotron 3 Ultra / MockTestProvider)"]
    OPT["Optimization Harness<br/>(UCB1 / Beam / Baseline, ReplayCache, Live PromotionGate)"]

    UI <-->|"REST + SSE (/api/*)"| LB
    LB <--> API
    API <--> RL
    API --> CTX
    API <--> DB
    CTX --> LLM
    API --> OPT
    OPT <--> DB
    OPT --> LLM
```

- **Database Strategy:** PostgreSQL with SQLAlchemy connection pooling (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `pool_pre_ping=True`) for multi-worker/multi-instance production; SQLite in WAL mode (`PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`) for single-node local development.
- **Distributed Rate Limiting:** Pluggable `RateLimiterBackend` (`InMemoryRateLimiter` for single-process dev; `RedisRateLimiter` using atomic Lua `EVAL` sliding-window checks over `REDIS_URL` for multi-instance production).
  - High-risk routes (`auth`, `upload`, `optimization`) are **fail-closed (`503`)** when Redis is unavailable.
  - Conversational generation (`chat`) defaults to `RATE_LIMIT_CHAT_FAIL_OPEN=true`, falling back to per-worker `InMemoryRateLimiter` with structured warnings and counters rather than disabling protection.
- **Concurrency & Backpressure:** Bounded `asyncio.Semaphore` pools (`MAX_CONCURRENT_LLM_REQUESTS`, `MAX_CONCURRENT_UPLOADS`) protect workers from unbounded queue growth and return HTTP `503` under saturation.
- **Connection Reuse:** Shared `httpx.AsyncClient` connection pool (`max_connections=100`, `max_keepalive_connections=25`) with explicit connect/read/write/pool timeouts and transient retry with jitter & `Retry-After` support.
- **Storage Abstraction:** `FileStorageBackend` (`LocalFileStorage` with atomic temp-file writes and traversal guards) decouples upload routes from underlying storage.

---

## Core Capabilities

### Authentication & Multi-Tenant Isolation
- `bcrypt` (`rounds=12`) password hashing and `PyJWT` (`HS256`) session tokens via `HttpOnly`, `SameSite=Lax` cookies (`COOKIE_SECURE=true` enforced in `production`), with optional `JWT_ISSUER` and `JWT_AUDIENCE` claim validation.
- Double-submit `X-CSRF-Token` validation on mutating routes (`POST`, `PUT`, `PATCH`, `DELETE`) and `TRUSTED_PROXIES`-aware client IP extraction.
- Explicit `user_id == current_user.id` row-level isolation across conversations, messages, branches, memories, uploaded files, summaries, replay cache entries, and optimization runs.

### Branchable Conversations & Streaming Telemetry
- Real-time SSE streaming (`POST /api/chat/stream`) with `AbortController` cancellation and clean interrupted-stream error recovery (never persists partial/corrupt assistant rows).
- Directed message lineage (`parent_message_id`, `branch_group_id`, `branch_index`) supporting inline user message editing and assistant regeneration (`ResponseBranch` siblings with `< 1 / N >` switching).
- Honest telemetry: `request_latency_ms`, `time_to_first_byte_ms`, `ttft_ms` (measured only during streaming; `null` on non-streaming requests), `generation_duration_ms`, `tokens_per_second`, and explicit `token_count_source` (`provider_usage` via `stream_options.include_usage` vs `estimated`).

### Context Engineering Engine
- Pre-warmed `tiktoken` (`cl100k_base`) at startup with bounded LRU memoization and single-pass `prepare_turn` DB preparation to minimize per-turn overhead.
- Prioritized slot allocation within `min(context_window - reserved_output, budget_cap)`:
  1. Immutable `CORE_SAFETY_RULES` + active `StrategyVersion` system prompt.
  2. Mandatory current user prompt (HTTP `422` if oversized — never silently dropped).
  3. Extracted document excerpts (`<= 35%` remaining) or verified multimodal `image_url` base64 parts.
  4. Approved user memories (`<= 25%` or `600` tokens).
  5. Recent conversation turns (`recent_turns_window`).
  6. Deterministic `ConversationSummary` covering older turns.
  7. Lexical historical retrieval (`historical_top_k`) outside the recent window.

### User-Controlled Persistent Memory
- Suggested memories enter as `pending` (`source="suggested"`), exclude sensitive key/token/password patterns, and never enter prompt assembly until explicitly approved (`status="approved"`).
- Full CRUD, retrieval preview (`POST /api/memories/preview-retrieval`), and Jaccard deduplication (`>= 0.72`).

### Document & Image Processing
- Streaming upload enforcement (`64 KiB` chunks) aborts immediately with HTTP `413` when `> MAX_UPLOAD_BYTES` without buffering arbitrarily large payloads in RAM.
- Magic-byte and content-integrity checks for `.pdf` (`pypdf`), `.docx` (`python-docx` with `50 MB` / `2000`-entry ZIP-bomb limits), `.txt`/`.md`/`.csv`/`.json` (null-byte rejection), and images (`.png`, `.jpg`, `.jpeg`, `.webp` with `25 MP` `Pillow` ceiling).
- **Honest Multimodal Capability Alignment:** Vision support requires `NEMOTRON_SUPPORTS_IMAGES=true` **and** model verification (`vision_verified=true`). On text-only models (`nvidia/nemotron-3-ultra-550b-a55b:free`), image uploads and attachments are explicitly rejected (`422`) rather than faked via filename placeholders; on verified multimodal models, genuine base64 `image_url` parts are transmitted.

### Evaluation & Optimization Harness
- Discovery Tree logging (`DiscoveryNode` + versioned JSON snapshots), deterministic `ReplayCache` with strict version-key invalidation, and `UCB1`, `Beam Search` (`width=2`), and `Baseline` search policies.
- Fault-injection evaluation exercises real [`OpenRouterNemotronProvider`](backend/app/llm/nemotron.py) error handling and scores resilience separately without awarding fake `1.0` answer quality.
- **Strict Server-Side Promotion Gate:** Enforces `provider_mode == "live"`, `evaluation_tier == "qualifying_live"`, verified `model_id`, `run.status == "completed"`, disjoint/complete dataset splits, zero unexpected errors, `100%` adversarial & resilience safety, server-enforced `OPT_MIN_QUALITY_THRESHOLD`, and immutable `evidence_hash` audit records. Mock runs can never be promoted.

---

## Project Structure

```text
sensei-bot/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py               # Auth, DB session, rate-limit policies, bounded semaphores
│   │   │   └── routes/               # auth, chat, conversations, evaluation, files, health, memories
│   │   ├── auth/                     # Registration & credential verification service
│   │   ├── context/                  # ContextAssembler, warmed tokenizer, deterministic summarizer
│   │   ├── conversation/             # Conversation CRUD, single-pass turn prep & branching service
│   │   ├── core/                     # Typed settings, correlation-ID JSON logging, MetricsRegistry, AppError
│   │   ├── database/                 # SQLAlchemy pooling/pragmas & Alembic readiness checks
│   │   ├── evaluation/               # Benchmark loader & EvaluationEngine
│   │   ├── files/                    # Streaming upload bounds, magic-byte validation, FileStorageBackend
│   │   ├── llm/                      # LLMProvider ABC, Nemotron OpenRouter adapter, MockTestProvider
│   │   ├── memory/                   # User-isolated memory CRUD, suggestions & lexical retrieval
│   │   ├── models/                   # 14 SQLAlchemy ORM tables
│   │   ├── optimization/             # DiscoveryTreeLogger, ReplayEngine, SearchPolicies, PromotionGate, Runner
│   │   ├── schemas/                  # Pydantic v2 request/response schemas
│   │   └── security/                 # bcrypt, PyJWT (iss/aud), CSRF, InMemory & Redis Lua rate limiters
│   ├── migrations/                   # Alembic environment & schema revisions
│   ├── alembic.ini
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── public/sensei-logo.png
│   ├── src/
│   │   ├── components/               # Chat bubbles, composer, markdown renderer, layout, settings modal
│   │   ├── contexts/                 # AuthContext, ToastContext
│   │   ├── features/
│   │   │   ├── evaluation/           # OptimizationDashboard (tier provenance, discovery tree, results)
│   │   │   └── memories/             # MemoryWorkspace (CRUD, approval queue, retrieval preview)
│   │   ├── pages/                    # LoginPage, RegisterPage, WorkspacePage
│   │   ├── services/                 # Typed REST + SSE client
│   │   └── types/                    # TypeScript interfaces
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   ├── vercel.json                   # Vercel SPA fallback rewrites
│   └── vite.config.ts
├── docs/
│   ├── API.md                        # REST & SSE endpoint reference
│   ├── ARCHITECTURE.md               # Architecture, scaling & migration/rollback guide
│   └── VERIFICATION_REPORT.md        # Test, benchmark & acceptance evidence summary
├── .env.example
├── .gitignore
└── render.yaml                       # Render Web Service blueprint (FastAPI + Alembic)
```

> **Note:** Standalone evaluation scripts/datasets and automated test suites (`evaluation/`, `backend/tests/`, `frontend/tests/`) are excluded from the main source repository via `.gitignore`.

---

## Quick Start

### Prerequisites

- **Python** `3.11+`
- **Node.js** `18+` and `npm`
- **OpenRouter / NVIDIA API key** (optional — set `LLM_PROVIDER_MODE=mock` for offline deterministic development)

### 1. Configure Environment Variables

```bash
cp .env.example backend/.env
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

### 2. Run Migrations & Start the Backend

Application startup verifies Alembic schema state via `verify_database_ready()` and refuses to boot against an unmigrated database:

```bash
cd backend
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Verify liveness (`http://127.0.0.1:8000/api/health/live`) and readiness (`http://127.0.0.1:8000/api/health/ready`).

### 3. Build or Run the Frontend

```bash
cd frontend
npm install
npm run dev      # Development server on http://localhost:5173
npm run build    # TypeScript check + production bundle in frontend/dist/
```

---

## Production Deployment & Operations

### Cloud Stack: Render (Backend) + Vercel (Frontend) + Neon DB (PostgreSQL)

This repository includes [`render.yaml`](render.yaml) and [`frontend/vercel.json`](frontend/vercel.json) pre-configured for split cloud hosting:

1. **Neon DB (PostgreSQL):**
   - Create a Neon project/database and copy the **Pooled connection string** (`postgresql://...?sslmode=require`).
   - `postgres://` prefixes and URL-encoded passwords containing `%` are handled cleanly by `Settings`, SQLAlchemy (`psycopg2-binary` + `pool_pre_ping=True` + `pool_recycle=280`), and Alembic.

2. **Render (FastAPI Backend):**
   - Connect this repository on Render (either via Blueprint using [`render.yaml`](render.yaml) or manually as a Python Web Service with **Root Directory** `backend`).
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python -m alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/api/health/ready`
   - Set these Environment Variables on Render:
     - `ENVIRONMENT=production`
     - `DATABASE_URL=<your-neon-pooled-postgresql-url>`
     - `JWT_SECRET=<random-secret-32+-chars>` (auto-generated via `render.yaml`)
     - `COOKIE_SECURE=true`
     - `COOKIE_SAMESITE=none` *(required when frontend is on `*.vercel.app` and API is on `*.onrender.com`; use `lax` if both share the same root custom domain)*
     - `CORS_ALLOWED_ORIGINS=https://<your-project>.vercel.app`
     - `TRUSTED_PROXIES=10.0.0.0/8,100.64.0.0/10,127.0.0.1,::1`
     - `LLM_PROVIDER_MODE=live` and `NVIDIA_API_KEY=<your-openrouter-api-key>`
     - *(Optional multi-instance scaling)* `RATE_LIMIT_BACKEND=redis` and `REDIS_URL=<your-redis-url>`

3. **Vercel (React + Vite Frontend):**
   - Import the repository on Vercel and set **Root Directory** to `frontend` (Vite preset is auto-detected; [`frontend/vercel.json`](frontend/vercel.json) handles SPA route fallbacks).
   - Set **Environment Variable:** `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` *(no trailing slash)*.
   - Deploy, then confirm your exact Vercel URL matches `CORS_ALLOWED_ORIGINS` on Render.
   - **Important browser note:** Because `*.vercel.app` and `*.onrender.com` are cross-site origins, `SameSite=None; Secure` cookies require third-party cookies to be allowed by the browser (Safari/Incognito often block third-party cookies). For strict cross-browser cookie compatibility in production, attach custom subdomains on the same root domain (e.g. `app.yourdomain.com` on Vercel + `api.yourdomain.com` on Render) and set `COOKIE_SAMESITE=lax`.

### General Self-Hosted / Multi-Worker Operations

1. **Environment Hardening:**
   - Set `ENVIRONMENT=production`, `COOKIE_SECURE=true`, and a `>= 32`-char `JWT_SECRET` (validated on startup).
   - Configure `CORS_ALLOWED_ORIGINS` and `TRUSTED_PROXIES` for your reverse proxy / load balancer.
   - Optionally enforce `JWT_ISSUER` and `JWT_AUDIENCE`.
2. **PostgreSQL & Redis:**
   - Set `DATABASE_URL=postgresql://user:pass@host:5432/sensei_bot?sslmode=require` (`psycopg2-binary` included) and tune `DB_POOL_SIZE` / `DB_MAX_OVERFLOW`.
   - Set `RATE_LIMIT_BACKEND=redis` and `REDIS_URL=redis://:pass@host:6379/0`.
3. **Workers & Health Probes:**
   - Run multiple workers behind TLS termination: `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4`.
   - Point orchestrator liveness to `GET /api/health/live` and readiness to `GET /api/health/ready`.
   - Serve `frontend/dist/` via CDN or Nginx with SSE buffering disabled (`X-Accel-Buffering: no`) on `/api/*`.

---

## Database Migrations & Rollback

- **Apply Migrations:**
  ```bash
  cd backend
  python -m alembic upgrade head
  python -m alembic current
  python -m alembic check
  ```
- **Rollback Procedure:**
  1. Drain backend workers and confirm a pre-upgrade database backup exists.
  2. Downgrade cleanly to the prior revision (e.g. `a9a143c76371`):
     ```bash
     cd backend
     python -m alembic downgrade a9a143c76371
     ```
  3. Restart the previous application build and verify `GET /api/health/ready`.

---

## Configuration Reference

All settings are defined in [`backend/app/core/config.py`](backend/app/core/config.py) and templated in [`.env.example`](.env.example).

| Variable | Default | Description |
|---|---|---|
| `ENVIRONMENT` | `development` | `development`, `test`, or `production` (enforces `COOKIE_SECURE=true` & 32+ char `JWT_SECRET` in prod) |
| `DATABASE_URL` | `sqlite:///./sensei_bot.db` | SQLAlchemy connection string (SQLite WAL for dev; PostgreSQL for multi-worker prod) |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `10` / `20` | PostgreSQL connection pool sizing |
| `JWT_SECRET` | *(required)* | Secret key (`>= 16` chars dev, `>= 32` chars prod) for `HS256` JWT signing |
| `JWT_ISSUER` / `JWT_AUDIENCE` | `""` | Optional JWT `iss` and `aud` validation |
| `COOKIE_SECURE` | `false` | Must be `true` in `production` |
| `TRUSTED_PROXIES` | `127.0.0.1,::1` | Trusted proxy IPs/CIDRs allowed to supply `X-Forwarded-For` |
| `RATE_LIMIT_BACKEND` | `memory` | `memory` (single-process) or `redis` (atomic Lua multi-instance) |
| `REDIS_URL` | `""` | Redis connection URL when `RATE_LIMIT_BACKEND=redis` |
| `MAX_CONCURRENT_LLM_REQUESTS` | `16` | Per-worker bounded semaphore for LLM inference |
| `MAX_CONCURRENT_UPLOADS` | `8` | Per-worker bounded semaphore for multipart uploads |
| `LLM_PROVIDER_MODE` | `live` | `live` (OpenRouter / NVIDIA endpoint) or `mock` |
| `NVIDIA_API_KEY` | `""` | API key for OpenRouter or compatible inference endpoint |
| `NEMOTRON_MODEL` | `nvidia/nemotron-3-ultra-550b-a55b:free` | Target model identifier |
| `NEMOTRON_SUPPORTS_IMAGES` | `false` | Requires verified multimodal model; text-only models disable vision |
| `OPT_MIN_QUALITY_THRESHOLD` | `0.70` | Server-enforced minimum held-out quality floor for promotion |

---

## API & Documentation

- **System Architecture & Scaling:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- **REST & SSE API Reference:** [`docs/API.md`](docs/API.md)
- **Verification & Benchmark Report:** [`docs/VERIFICATION_REPORT.md`](docs/VERIFICATION_REPORT.md)
- **Interactive OpenAPI Docs:** Available at `http://127.0.0.1:8000/docs` while the backend is running.

---

## Security Model

- Passwords hashed with `bcrypt` (cost factor `12`); JWT (`HS256`) delivered via `HttpOnly` cookie + `X-CSRF-Token` double-submit validation (or explicit `Authorization: Bearer <jwt>`).
- Startup enforces `Settings.validate_critical()` and `verify_database_ready()`.
- `CORE_SAFETY_RULES` are locked into the top priority slot of `ContextAssembler`.
- Multipart uploads stream in `64 KiB` chunks with immediate `413` abort, magic-byte/ZIP-bomb/pixel-bomb checks, and atomic storage outside static web roots.
- Structured JSON logs propagate `correlation_id` (`X-Request-ID`) and redact bearer tokens, session cookies, and API keys.

---

## Known Limitations

- **Text-Only Default Model:** `nvidia/nemotron-3-ultra-550b-a55b:free` on OpenRouter supports `text` input modalities only. Image uploads and attachments are explicitly rejected (`422`) when running text-only models; switching to a verified vision-capable model enables genuine base64 `image_url` forwarding.
- **Live Free-Tier Rate & Reasoning Budgets:** OpenRouter `:free` tiers exhibit upstream latency variance, and reasoning models consume `max_tokens` during internal reasoning (recovered automatically on empty-content streams via a pre-token retry without reasoning); production SLAs should use a dedicated endpoint and `max_tokens >= 512`.
- **Single-Node SQLite vs Multi-Worker Production:** Local SQLite WAL is suitable for single-node development; multi-worker production requires PostgreSQL and Redis.
- **Surrogate Predictor Interface:** `SurrogatePredictor` in [`backend/app/optimization/replay_engine.py`](backend/app/optimization/replay_engine.py) remains an uncalibrated stub returning `None`; strategy promotion always requires real live evaluation and validation gates.
