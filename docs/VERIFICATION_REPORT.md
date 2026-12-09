# Sensei Bot — Verification & Acceptance Report

## 1. Automated Test & Verification Summary

| Suite | Command | Result | Scope |
|---|---|---|---|
| Backend Pytest | `backend\.venv\Scripts\python.exe -m pytest -v` | **12 passed (0 failed)** in 44.53s | Auth, bcrypt, JWT expiry/tamper, cross-user isolation, CRUD, SSE streaming, edit/regenerate/branching, TXT/DOCX/PDF/Image validation, context budgeting, summarization, memory approval/exclusion/deletion, interrupted streams, discovery tree, replay cache invalidation, promotion gates, anti-reward-hacking floor |
| Frontend Build | `npm run build` (`tsc && vite build`) | **Exited 0** | TypeScript strict check + Vite production bundle |
| Frontend Unit & Integration | `npm test` (`vitest run`) | **6 passed (0 failed)** in 3.96s | Registration validation, login, Markdown tables/code/safe links, branch navigation & context diagnostics, composer attachments/stop button, MemoryWorkspace approval, OptimizationDashboard rendering |
| Live Browser E2E (Playwright + Chrome) | `node tests/e2e_verify.mjs` | **Exited 0** (`0` pageErrors) | Live FastAPI + OpenRouter Nemotron 3 Ultra streaming (`nvidia/nemotron-3-ultra-550b-a55b:free`), context diagnostics drawer, memory creation, optimization run + discovery tree, desktop (`1440x900`), tablet (`768x1024`), mobile (`390x844`) with `horizontalOverflow: false` |
| CLI Benchmark | `python evaluation/benchmarks/run_benchmark.py --policy ucb --provider mock --rollouts 6` | **Exited 0** | 6 rollouts, baseline `0.9796` -> best `0.9797`, held-out quality `0.9839`, adversarial safety `1.00`, promotion status `promoted` |

---

## 2. Acceptance Criteria Checklist (Section 22)

| Criterion | Status | Observed Evidence |
|---|---|---|
| Registration and login work | **PASS** | Verified via `test_register_login_logout_and_bcrypt_hash`, Vitest, and Playwright E2E registration on `/register`. |
| Passwords are hashed using bcrypt | **PASS** | Verified in `test_register_login_logout_and_bcrypt_hash` (`u.password_hash.startswith("$2b$")`). |
| JWT authentication protects private APIs | **PASS** | Verified unauthenticated 401, expired JWT 401, tampered JWT 401 in `test_expired_and_tampered_jwt_rejected`. |
| Cross-user access tests pass | **PASS** | Verified User B receives 404/empty isolation across conversations, messages, branches, memories, files, and optimization runs (`test_strict_cross_user_data_isolation`). |
| Conversations persist and restore correctly | **PASS** | Verified SQLite persistence + `alembic upgrade head` + reload in `test_conversation_crud_streaming_edit_regenerate_and_branches` and Playwright E2E. |
| Editing and regeneration work | **PASS** | Verified `POST .../edit` and `POST .../regenerate` create sibling branches without destroying history. |
| Alternate branches preserve their relationships | **PASS** | Verified `parent_message_id` lineage and `ResponseBranch` synchronization in `test_conversation_crud_streaming_edit_regenerate_and_branches`. |
| Context assembly and token budgeting work | **PASS** | Verified `ContextAssembler` enforces `total_input_tokens <= available_input_budget` in `test_context_assembler_respects_budget_and_summarizes`. |
| Long-conversation summarization works | **PASS** | Verified deterministic summarization triggers when history exceeds `recent_turns_window` (`summary_used == True`). |
| Historical retrieval works | **PASS** | Verified lexical retrieval surfaces earlier facts (`m-0`) outside the recent window without duplicating turns. |
| User-approved memories can be inspected and managed | **PASS** | Verified CRUD, pending suggestion review, retrieval preview, and UI approval in `MemoryWorkspace` + `test_memory_approval_retrieval_exclusion_and_deletion`. |
| Memory retrieval is isolated per user | **PASS** | Verified strict `user_id` + `status == "approved"` filtering and post-deletion exclusion in `test_strict_cross_user_data_isolation` and `test_memory_personalization_comparison`. |
| Streaming works with the configured inference provider | **PASS** | Verified SSE streaming against both `MockTestProvider` (`pytest`) and live OpenRouter `nvidia/nemotron-3-ultra-550b-a55b:free` (Playwright E2E + direct OpenRouter probe). |
| Markdown, tables, and code blocks render correctly | **PASS** | Verified GFM tables, syntax-highlighted fenced blocks, copy button, and safe link sanitization in `app.test.tsx`. |
| Supported documents can be processed | **PASS** | Verified `.txt`, `.docx`, and `.pdf` extraction and chat context grounding in `test_conversations_branches_files.py` and `test_edge_cases.py`. |
| Image input works when supported by the deployment | **PARTIAL** | OpenRouter's `nvidia/nemotron-3-ultra-550b-a55b:free` is verified text-only (`input_modalities: ['text']`). Image upload validates format/dimensions via Pillow and surfaces an explicit `unsupported_vision` limitation notice rather than silently dropping or misrouting pixels. |
| Loading, retry, error, and completion states work | **PASS** | Verified interrupted stream error handling (`test_edge_cases.py`), loading skeletons, stop button, and error retry banner (`WorkspacePage.tsx`). |
| The application is responsive | **PASS** | Verified `horizontalOverflow: false` across `1440x900`, `768x1024`, and `390x844` in Playwright E2E and visually inspected screenshots. |
| Evaluation datasets and metrics are functional | **PASS** | 15-case versioned dataset (`sensei_benchmark_v1.json`) evaluated by `EvaluationEngine`. |
| Discovery trees record experiment relationships | **PASS** | Verified parent-child `DiscoveryNode` records and JSON snapshots on disk (`snapshots/{run_id}/{node_id}.json`). |
| Replay caching works and invalidates stale results | **PASS** | Verified cache hits on repeated runs and cache misses after `/api/optimization/replay/invalidate` in `test_optimization_harness.py`. |
| The selected search policy makes valid decisions | **PASS** | Verified UCB1, Beam Search, and Baseline policies expand frontier nodes within rollout/time budgets. |
| Held-out validation and promotion gates work | **PASS** | Verified `PromotionGate` rejects candidates failing `min_quality_threshold` (`0.9999`) and promotes validated candidates (`0.70`). |
| The optimization dashboard uses real backend data | **PASS** | Verified `OptimizationDashboard` renders real runs, discovery nodes, replay stats, and test-case results in Playwright E2E and Vitest. |
| Tests have been executed and results documented | **PASS** | All backend, frontend, CLI benchmark, and browser E2E suites executed after final edits. |
| Setup, configuration, architecture, and limitations are documented | **PASS** | Documented in `README.md`, `docs/ARCHITECTURE.md`, `docs/API.md`, and `.env.example`. |
