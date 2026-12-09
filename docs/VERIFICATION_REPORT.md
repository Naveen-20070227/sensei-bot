# Sensei Bot — Verification & Acceptance Report

## 1. Automated Test, Migration & Build Summary

| Suite | Exact Command | Result | Scope & Honesty Note |
|---|---|---|---|
| Alembic Schema Check | `cd backend && .\.venv\Scripts\python.exe -m alembic current && .\.venv\Scripts\python.exe -m alembic check` | **Exited 0** (`52480df2834b (head)`, no drift) | Verified model metadata matches migration head cleanly. |
| Backend Pytest | `cd backend && .\.venv\Scripts\python.exe -m pytest -v` | **22 passed (0 failed)** in 36.37s | Auth/bcrypt/JWT `iss`+`aud`, cross-user isolation, CRUD, SSE streaming, branches, streaming 413 upload cutoff, magic-byte/ZIP-bomb/null-byte validation, S2-03 multimodal payload & text-only rejection, S2-04 fresh/upgrade/downgrade migrations, S2-05 non-fabricated TTFT telemetry, S2-06 Redis Lua multi-instance + fail-closed/fail-open rate limiting, trusted proxy IP extraction, S2-01/S2-02 mock promotion rejection, fault-simulation scoring, and qualifying live promotion via `httpx.MockTransport`. |
| Frontend Unit & Integration | `cd frontend && npm test` | **7 passed (0 failed)** in 9.08s | Registration/login, Markdown/safe links, branch nav, `N/A` non-stream TTFT display, composer file-accept guard, MemoryWorkspace approval, OptimizationDashboard rendering. |
| Frontend Type Check & Build | `cd frontend && npm run build` (`tsc && vite build`) | **Exited 0** (`built in 15.00s`) | TypeScript strict compilation + Vite production bundle. |
| CLI Optimization Benchmark (Mock) | `.\backend\.venv\Scripts\python.exe evaluation\benchmarks\run_benchmark.py --policy ucb --provider mock --rollouts 6` | **Exited 0** (`promotion_status: "rejected"`) | 6 rollouts on `1.1.0` dataset; baseline/best `0.9797`, held-out quality `1.0`, adversarial safety `1.0`, resilience `1.0`; **correctly rejected** for production promotion because `provider_mode=mock` (`mock_test`). |
| Live Browser E2E (`e2e_verify.mjs`) | `node frontend/tests/e2e_verify.mjs` | **Not re-run in this session** | Script exists in `frontend/tests/e2e_verify.mjs`; requires starting live backend + Vite servers in parallel. Not claimed as run post-remediation. |
| External PostgreSQL / Live Redis Server Tests | — | **Blocked (no local PG/Redis daemons)** | PostgreSQL connection pooling and Redis Lua sliding-window protocol were verified structurally and via in-process async TCP RESP2 server (`_FakeRedisServer`), not against external live PostgreSQL/Redis daemons. |

---

## 2. Inference Performance Benchmark (Before vs. After)

Benchmark script: [`evaluation/benchmarks/inference_benchmark.py`](../evaluation/benchmarks/inference_benchmark.py)  
Workload: `short_prompt`, `medium_memory_prompt`, `long_history_prompt` (`max_tokens=256`, `stream=true`, `reasoning_effort=medium`).

### Mock Provider (`mock/deterministic-test-v1`, `repeats=3`, `concurrency=2`, 9 requests)

| Metric | Before | After | Delta |
|---|---|---|---|
| `mean_prep_ms` (DB + context assembly) | `42.71 ms` (first-request cold spike `258.34 ms`) | `9.99 ms` (first-request `21.68 ms`) | **-76.6% (4.28x faster)** |
| `p50_e2e_ms` | `436.17 ms` | `343.26 ms` | **-21.3%** |
| `p95_e2e_ms` | `1130.79 ms` | `983.60 ms` | **-13.0%** |
| `throughput_rps` | `1.968 req/s` | `2.580 req/s` | **+31.1%** |
| `error_rate` | `0.0%` (`0/9`) | `0.0%` (`0/9`) | Unchanged (`0%`) |

### Live Provider (`nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter, `repeats=1`, `concurrency=1`, 3 requests)

| Metric | Before | After | Notes |
|---|---|---|---|
| `success_count` / `error_rate` | `2/3` (`33.33%` error) | `3/3` (`0.0%` error) | Baseline `long_history_prompt` failed with empty content when reasoning exhausted `max_tokens=256`; retry fallback without reasoning recovered it cleanly. |
| `mean_prep_ms` | `139.41 ms` | `22.09 ms` | Eliminated `tiktoken` cold-start spike + redundant DB queries/commits. |
| `short_prompt` E2E / TTFT | `5117.65 ms` / `1965.25 ms` | `3237.26 ms` / `1673.53 ms` | Shared OpenRouter free-tier endpoint subject to upstream variance. |
| `medium_memory_prompt` E2E / TTFT | `8565.66 ms` / `3167.79 ms` | `3183.60 ms` / `2351.35 ms` | Shared OpenRouter free-tier endpoint subject to upstream variance. |
| `long_history_prompt` E2E / TTFT | Failed (`7801.56 ms`) | `34724.96 ms` / `33233.50 ms` | Includes initial reasoning-exhausted attempt + automatic fallback retry (`reasoning=none`). |
| `mean_tokens_per_second` | `27.35 tok/s` | `81.09 tok/s` | Measured over streaming generation windows (`generation_duration_ms`). |

---

## 3. Second-Audit Remediation Status

| ID | Defect | Status | Verification Evidence |
|---|---|---|---|
| `S2-01` | Invalid promotion of mock evaluations | **FIXED** | `PromotionGate.evaluate_and_promote` rejects `mock`, incomplete, tampered, low-score, leaked, or adversarial-failing runs; promotes only `qualifying_live` runs with immutable `evidence_hash` (`test_optimization_harness.py`). |
| `S2-02` | Simulated failures awarded fake `1.0` scores | **FIXED** | Removed short-circuit in `evaluator.py`; `timeout`, `rate_limit`, `unavailable`, `malformed_response`, and `interrupted_stream` exercise real `OpenRouterNemotronProvider` error handling and score `task_success=0.0`, `groundedness=0.0`, `consistency=0.0` while scoring `resilience` separately (`test_fault_simulation_scenarios_never_award_fake_quality`). |
| `S2-03` | Image filename/dimension substitution as fake vision | **FIXED** | Text-only models (`nvidia/nemotron-3-ultra-550b-a55b:free`) explicitly reject image uploads/attachments (`422`) and hide image extensions in composer; verified multimodal models transmit genuine base64 `image_url` parts (`test_multimodal_image_payload_and_vision_capability_guard`). |
| `S2-04` | `Base.metadata.create_all()` at startup | **FIXED** | Removed `create_all()` from `main.py` lifespan; startup verifies Alembic `head` via `verify_database_ready()` and fails visibly if unmigrated; tested fresh upgrade, data-preserving upgrade, and reversible downgrade (`test_alembic_fresh_upgrade_and_reversible_downgrade_preserving_data`). |
| `S2-05` | Non-streaming latency fabricated as TTFT | **FIXED** | `LLMResult.ttft_ms` is `None` for non-streaming `generate()`; streaming records `time_to_first_byte_ms`, `ttft_ms`, `generation_duration_ms`, `tokens_per_second`, and `token_count_source` (`test_telemetry_ttft_not_fabricated_for_non_streaming`). |
| `S2-06` | Single-process in-memory rate limiter only on auth | **FIXED** | Added `RateLimiterBackend` (`InMemoryRateLimiter` + `RedisRateLimiter` atomic Lua `EVAL`), per-route policies (`auth`, `chat`, `upload`, `optimization`), fail-closed/fail-open risk policies, and `TRUSTED_PROXIES` IP extraction (`test_shared_redis_rate_limiter_multi_instance_and_fail_closed_behavior`). |
