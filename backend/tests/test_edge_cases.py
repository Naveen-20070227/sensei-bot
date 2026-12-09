"""Additional tests covering PDF upload extraction, memory vs no-memory comparison, and interrupted stream resilience."""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Dict, List

from fastapi.testclient import TestClient

from app.core.exceptions import ProviderError
from app.llm.provider import LLMCapabilities, LLMProvider, LLMResult, LLMStreamEvent
from tests.conftest import csrf_headers


def _make_minimal_pdf(text: str) -> bytes:
    """Build a valid minimal single-page PDF containing selectable text."""
    stream_body = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_body)} >> stream\n".encode("latin-1") + stream_body + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)


def test_pdf_upload_extraction_and_chat_context(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"email": "pdf@example.com", "password": "Password123"},
    )
    csrf = reg.json()["csrf_token"]
    pdf_bytes = _make_minimal_pdf("Sensei Bot SLA Uptime 99.99 Percent")

    up = client.post(
        "/api/files/upload",
        headers=csrf_headers(csrf),
        files={"file": ("sla.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    data = up.json()
    assert data["file_kind"] == "pdf"
    assert data["extraction_status"] == "ready"
    assert "99.99" in (data["extracted_preview"] or "")


def test_memory_personalization_comparison(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"email": "memcmp@example.com", "password": "Password123"},
    )
    csrf = reg.json()["csrf_token"]

    # Baseline response WITHOUT relevant memory
    r_no_mem = client.post(
        "/api/chat",
        headers=csrf_headers(csrf),
        json={"message": "Explain my preferred coding style and language."},
    )
    assert r_no_mem.status_code == 200
    assert r_no_mem.json()["assistant_message"]["context_diagnostics"]["memory_tokens"] == 0

    # Add relevant preference memory
    client.post(
        "/api/memories",
        headers=csrf_headers(csrf),
        json={"content": "I prefer Python with strict type hints and Pytest", "category": "preference"},
    )

    # Response WITH relevant memory injects it into context and response
    r_with_mem = client.post(
        "/api/chat",
        headers=csrf_headers(csrf),
        json={"message": "Explain my preferred coding style and language."},
    )
    assert r_with_mem.status_code == 200
    asst = r_with_mem.json()["assistant_message"]
    assert asst["context_diagnostics"]["memory_tokens"] > 0
    assert "Pytest" in asst["content"]


class _InterruptingProvider(LLMProvider):
    @property
    def capabilities(self) -> LLMCapabilities:
        return LLMCapabilities("test-fault", "mock/fault", 8192, False, True, is_mock=True)

    async def generate(self, messages: List[Dict[str, Any]], *, temperature: float = 0.6, max_tokens: int = 1536) -> LLMResult:
        raise ProviderError("Simulated failure", status_code=502)

    async def stream(self, messages: List[Dict[str, Any]], *, temperature: float = 0.6, max_tokens: int = 1536) -> AsyncIterator[LLMStreamEvent]:
        yield LLMStreamEvent(event_type="token", delta="partial ")
        await asyncio.sleep(0)
        raise ProviderError("Upstream connection dropped mid-stream.", status_code=502)


def test_interrupted_stream_emits_error_event_without_corrupt_assistant_row(client: TestClient) -> None:
    from app.api.deps import get_provider

    reg = client.post(
        "/api/auth/register",
        json={"email": "streamerr@example.com", "password": "Password123"},
    )
    csrf = reg.json()["csrf_token"]

    client.app.dependency_overrides[get_provider] = lambda: _InterruptingProvider()
    try:
        with client.stream(
            "POST",
            "/api/chat/stream",
            headers=csrf_headers(csrf),
            json={"message": "Trigger interrupted stream."},
        ) as resp:
            assert resp.status_code == 200
            body = "".join(resp.iter_text())
            assert "event: token" in body
            assert "event: error" in body
            assert "dropped mid-stream" in body
    finally:
        client.app.dependency_overrides.clear()

    convs = client.get("/api/conversations").json()
    assert len(convs) == 1
    detail = client.get(f"/api/conversations/{convs[0]['id']}").json()
    # Only the user message was saved; no corrupted/empty assistant message persisted
    assert len(detail["messages"]) == 1
    assert detail["messages"][0]["role"] == "user"
