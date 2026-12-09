"""Tests for conversation CRUD, SSE streaming, editing, regeneration, branches, and file uploads."""

from __future__ import annotations

import io

from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from PIL import Image

from tests.conftest import csrf_headers


def _auth(client: TestClient) -> str:
    resp = client.post(
        "/api/auth/register",
        json={"email": "chat@example.com", "password": "Password123"},
    )
    assert resp.status_code == 201
    return resp.json()["csrf_token"]


def test_conversation_crud_streaming_edit_regenerate_and_branches(client: TestClient) -> None:
    csrf = _auth(client)

    # Stream first turn via SSE
    with client.stream(
        "POST",
        "/api/chat/stream",
        headers=csrf_headers(csrf),
        json={"message": "Our project codename is Aurora and target port is 9090."},
    ) as stream_resp:
        assert stream_resp.status_code == 200
        body = "".join(stream_resp.iter_text())
        assert "event: meta" in body
        assert "event: token" in body
        assert "event: done" in body

    convs = client.get("/api/conversations").json()
    assert len(convs) == 1
    conv_id = convs[0]["id"]

    # Rename conversation
    renamed = client.patch(
        f"/api/conversations/{conv_id}",
        headers=csrf_headers(csrf),
        json={"title": "Aurora Architecture"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Aurora Architecture"

    detail = client.get(f"/api/conversations/{conv_id}").json()
    msgs = detail["messages"]
    assert len(msgs) == 2
    user_m1, asst_m1 = msgs[0], msgs[1]

    # Regenerate assistant response -> creates branch 2 while keeping branch 1
    regen = client.post(
        f"/api/conversations/{conv_id}/regenerate",
        headers=csrf_headers(csrf),
        json={"target_user_message_id": user_m1["id"]},
    )
    assert regen.status_code == 200
    regen_msgs = regen.json()["messages"]
    asst_m2 = regen_msgs[1]
    assert asst_m2["id"] != asst_m1["id"]
    assert len(asst_m2["siblings"]) == 2
    assert asst_m2["branch_index"] == 2

    # Switch back to branch 1 and send a follow-up -> stays on branch 1 lineage
    switched = client.post(
        f"/api/conversations/{conv_id}/branches/activate",
        headers=csrf_headers(csrf),
        json={"message_id": asst_m1["id"]},
    )
    assert switched.status_code == 200
    assert switched.json()[1]["id"] == asst_m1["id"]

    # Edit user message -> creates edited user branch + fresh reply
    edited = client.post(
        f"/api/conversations/{conv_id}/messages/{user_m1['id']}/edit",
        headers=csrf_headers(csrf),
        json={"content": "Updated codename is Solis and port is 7777.", "regenerate": True},
    )
    assert edited.status_code == 200
    edited_msgs = edited.json()["messages"]
    assert len(edited_msgs) == 2
    assert edited_msgs[0]["is_edited"] is True
    assert len(edited_msgs[0]["siblings"]) == 2

    # Delete conversation
    deleted = client.delete(f"/api/conversations/{conv_id}", headers=csrf_headers(csrf))
    assert deleted.status_code == 204
    assert client.get("/api/conversations").json() == []


def test_file_uploads_txt_docx_image_and_chat_grounding(client: TestClient) -> None:
    csrf = _auth(client)

    # TXT upload
    r_txt = client.post(
        "/api/files/upload",
        headers=csrf_headers(csrf),
        files={"file": ("notes.txt", b"SLA latency limit is 180ms p95.", "text/plain")},
    )
    assert r_txt.status_code == 201
    txt_id = r_txt.json()["id"]
    assert r_txt.json()["extraction_status"] == "ready"

    # DOCX upload
    doc = DocxDocument()
    doc.add_paragraph("Deployment region is ap-south-1.")
    buf = io.BytesIO()
    doc.save(buf)
    r_docx = client.post(
        "/api/files/upload",
        headers=csrf_headers(csrf),
        files={
            "file": (
                "deploy.docx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert r_docx.status_code == 201
    assert "ap-south-1" in (r_docx.json()["extracted_preview"] or "")

    # Image upload on text-only Nemotron reports unsupported_vision cleanly
    img = Image.new("RGB", (32, 32), color=(184, 255, 92))
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    r_img = client.post(
        "/api/files/upload",
        headers=csrf_headers(csrf),
        files={"file": ("diagram.png", img_buf.getvalue(), "image/png")},
    )
    assert r_img.status_code == 201
    assert r_img.json()["extraction_status"] == "unsupported_vision"

    # Send chat referencing TXT attachment
    chat = client.post(
        "/api/chat",
        headers=csrf_headers(csrf),
        json={
            "message": "Summarize the SLA latency limit from the attached document.",
            "attachment_file_ids": [txt_id],
        },
    )
    assert chat.status_code == 200
    diag = chat.json()["assistant_message"]["context_diagnostics"]
    assert "notes.txt" in diag["attachments_included"]
    assert diag["attachment_tokens"] > 0

    # Unsupported extension rejected
    r_bad = client.post(
        "/api/files/upload",
        headers=csrf_headers(csrf),
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert r_bad.status_code == 422
