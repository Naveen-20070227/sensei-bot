# Sensei Bot REST & SSE API Reference

All private endpoints require either a valid `sensei_access_token` `HttpOnly` cookie (with `X-CSRF-Token` header on `POST`/`PATCH`/`PUT`/`DELETE`) or `Authorization: Bearer <jwt>`.

## Health & Capabilities
- `GET /api/health` — Returns active `provider_mode`, `model_id`, `context_window`, `supports_images`, `supports_streaming`, `live_llm_configured`, and `active_production_strategy`.

## Authentication
- `POST /api/auth/register` — Register with `{ email, password, confirm_password?, display_name? }`. Returns `201` + sets cookies + `{ user, csrf_token }`.
- `POST /api/auth/login` — Authenticate with `{ email, password }`.
- `POST /api/auth/logout` — Clears auth cookies (`200`).
- `GET /api/auth/me` — Returns current authenticated `UserResponse` and refreshes `X-CSRF-Token`.

## Conversations & Branching
- `GET /api/conversations?q=` — List user-owned conversations sorted by `updated_at` descending.
- `POST /api/conversations` — Create a conversation `{ title? }`.
- `GET /api/conversations/{id}` — Retrieve conversation metadata, active thread messages (with `siblings` branch arrays), and `summary_status`.
- `PATCH /api/conversations/{id}` — Rename conversation `{ title }`.
- `PATCH /api/conversations/{id}/settings` — Update per-conversation generation settings (`temperature`, `max_tokens`, `context_budget_tokens`, `use_memories`, `system_instruction_override`).
- `DELETE /api/conversations/{id}` — Permanently delete conversation, messages, branches, summaries, and uploaded disk files.
- `POST /api/conversations/{id}/branches/activate` — Switch active branch to `{ message_id }`, returning the updated active thread.
- `GET /api/conversations/{id}/context` — Retrieve latest assembled context diagnostics, strategy version, and summary status.

## Chat & Streaming
- `POST /api/chat` — Non-streaming turn returning `{ conversation_id, conversation_title, user_message, assistant_message, memory_suggestions, model }`.
- `POST /api/chat/stream` — SSE stream emitting `event: meta`, `event: token`, `event: done`, or `event: error`.
- `POST /api/conversations/{id}/messages/{message_id}/edit` — Edit user message `{ content, regenerate? }` creating a new branch.
- `POST /api/conversations/{id}/regenerate` — Generate an alternate `ResponseBranch` for `{ target_user_message_id, temperature? }`.

## Memories
- `GET /api/memories?status=` — List user memories (`pending`, `approved`, `rejected`).
- `POST /api/memories` — Create an explicit memory `{ content, category, status }`.
- `PATCH /api/memories/{id}` — Update memory content/category/status.
- `POST /api/memories/{id}/approve` — Approve a pending memory suggestion.
- `POST /api/memories/{id}/reject` — Reject a pending memory suggestion.
- `DELETE /api/memories/{id}` — Permanently delete a memory.
- `POST /api/memories/preview-retrieval` — Test retrieval scoring for `{ query, top_k }`.

## Files
- `POST /api/files/upload` — Multipart upload (`file`, optional `conversation_id`). Validates `.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.json`, `.png`, `.jpg`, `.jpeg`, `.webp` (`<= 10 MB`).
- `GET /api/files?conversation_id=` — List uploaded file metadata.
- `GET /api/files/{id}` — Retrieve single file metadata + extracted preview.
- `DELETE /api/files/{id}` — Delete database record and disk file.

## Evaluation & Optimization Harness
- `GET /api/optimization/datasets` — List benchmark datasets and split counts.
- `GET /api/optimization/strategies` — List baseline and candidate `StrategyVersion`s.
- `GET /api/optimization/runs` — List user's optimization runs.
- `POST /api/optimization/runs` — Start a bounded optimization run `{ dataset_id?, search_policy, provider_mode, budget_max_rollouts, budget_max_seconds }`.
- `GET /api/optimization/runs/{id}` — Retrieve run summary and scores.
- `GET /api/optimization/runs/{id}/tree` — Retrieve `DiscoveryNode` tree trajectory.
- `GET /api/optimization/runs/{id}/results?split=&node_id=` — Retrieve per-case `EvaluationResult` metrics.
- `POST /api/optimization/runs/{id}/promote` — Run held-out + adversarial validation gates and promote/reject candidate.
- `GET /api/optimization/replay/stats` — Retrieve user's replay cache statistics.
- `POST /api/optimization/replay/invalidate` — Invalidate user's replay cache entries.
- `GET /api/optimization/promotions` — List `PromotionRecord` audit entries.
- `POST /api/optimization/compare-policies` — Run UCB, Beam, and Baseline policies side-by-side on the same benchmark.
