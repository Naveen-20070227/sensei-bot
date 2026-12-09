"""Tests for context token budgeting, long-history summarization, historical retrieval, and memory isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.context.assembler import ContextAssembler, StrategyConfig
from app.models.models import Memory, Message
from tests.conftest import csrf_headers


def test_context_assembler_respects_budget_and_summarizes() -> None:
    history = [
        Message(
            id=f"m-{i}",
            conversation_id="c1",
            user_id="u1",
            role="user" if i % 2 == 0 else "assistant",
            content=(
                "Earlier budget constraint: cap monthly cloud spend at $450."
                if i == 0
                else f"Turn {i}: general discussion about dark theme spacing tokens and padding " + ("x " * 30)
            ),
        )
        for i in range(14)
    ]
    strat = StrategyConfig(recent_turns_window=4, historical_top_k=2, max_tokens=512)
    assembled = ContextAssembler.assemble(
        current_user_message="What was our earlier monthly cloud spend budget cap?",
        history_messages=history,
        approved_memories=[],
        attachments=[],
        model_id="mock/deterministic-test-v1",
        context_window=2048,
        supports_images=False,
        strategy=strat,
        existing_summary_text="Earlier summary: cloud spend cap $450.",
        existing_summary_covered=10,
        custom_budget_cap=1100,
    )
    diag = assembled.diagnostics
    assert diag["total_input_tokens"] <= diag["available_input_budget"]
    assert diag["summary_used"] is True
    assert "m-0" in diag["historical_message_ids"]


def test_memory_approval_retrieval_exclusion_and_deletion(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"email": "mem@example.com", "password": "Password123"},
    )
    csrf = reg.json()["csrf_token"]

    # Create approved relevant memory, approved irrelevant memory, and pending memory
    m_rel = client.post(
        "/api/memories",
        headers=csrf_headers(csrf),
        json={"content": "I prefer TypeScript and Tailwind for frontend code", "category": "preference"},
    ).json()
    client.post(
        "/api/memories",
        headers=csrf_headers(csrf),
        json={"content": "My dog's favorite toy is a red tennis ball", "category": "personal"},
    )
    m_pend = client.post(
        "/api/memories",
        headers=csrf_headers(csrf),
        json={
            "content": "Unapproved pending Python memory",
            "category": "preference",
            "status": "pending",
        },
    ).json()

    # Retrieval preview for frontend TypeScript query includes relevant only
    prev = client.post(
        "/api/memories/preview-retrieval",
        headers=csrf_headers(csrf),
        json={"query": "Write a TypeScript frontend component using my preferences", "top_k": 5},
    ).json()
    matched_contents = [item["memory"]["content"] for item in prev["matches"]]
    assert any("TypeScript" in c for c in matched_contents)
    assert all("tennis ball" not in c for c in matched_contents)
    assert all("Unapproved pending" not in c for c in matched_contents)

    # Chat with memory uses it; after deletion it cannot be retrieved
    chat_with = client.post(
        "/api/chat",
        headers=csrf_headers(csrf),
        json={"message": "Recommend a frontend component style matching my preference."},
    ).json()
    assert m_rel["id"] in chat_with["assistant_message"]["context_diagnostics"]["memory_ids_used"]

    # Delete memory and verify exclusion
    del_resp = client.delete(f"/api/memories/{m_rel['id']}", headers=csrf_headers(csrf))
    assert del_resp.status_code == 204
    chat_without = client.post(
        "/api/chat",
        headers=csrf_headers(csrf),
        json={"message": "Recommend a frontend component style matching my preference."},
    ).json()
    assert m_rel["id"] not in chat_without["assistant_message"]["context_diagnostics"]["memory_ids_used"]

    # Pending memory can be approved via endpoint
    app_resp = client.post(f"/api/memories/{m_pend['id']}/approve", headers=csrf_headers(csrf))
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "approved"
