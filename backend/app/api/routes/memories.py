"""User-controlled memory CRUD, approval workflow, and retrieval preview routes."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.memory.service import MemoryService
from app.models.models import User
from app.schemas import (
    MemoryCreateRequest,
    MemoryResponse,
    MemoryRetrievalPreviewRequest,
    MemoryUpdateRequest,
)

router = APIRouter(prefix="/api/memories", tags=["memories"])


@router.get("", response_model=List[MemoryResponse])
def list_memories(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[MemoryResponse]:
    items = MemoryService.list_memories(db, current_user.id, status=status_filter)
    return [MemoryResponse.model_validate(m) for m in items]


@router.post("", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
def create_memory(
    payload: MemoryCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    mem = MemoryService.create_memory(
        db,
        current_user.id,
        content=payload.content,
        category=payload.category,
        status=payload.status,
        source="explicit",
    )
    return MemoryResponse.model_validate(mem)


@router.patch("/{memory_id}", response_model=MemoryResponse)
def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    mem = MemoryService.update_memory(
        db,
        current_user.id,
        memory_id,
        content=payload.content,
        category=payload.category,
        status=payload.status,
    )
    return MemoryResponse.model_validate(mem)


@router.post("/{memory_id}/approve", response_model=MemoryResponse)
def approve_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    mem = MemoryService.update_memory(db, current_user.id, memory_id, status="approved")
    return MemoryResponse.model_validate(mem)


@router.post("/{memory_id}/reject", response_model=MemoryResponse)
def reject_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemoryResponse:
    mem = MemoryService.update_memory(db, current_user.id, memory_id, status="rejected")
    return MemoryResponse.model_validate(mem)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    MemoryService.delete_memory(db, current_user.id, memory_id)


@router.post("/preview-retrieval")
def preview_memory_retrieval(
    payload: MemoryRetrievalPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    matches = MemoryService.retrieve_relevant_memories(
        db,
        current_user.id,
        payload.query,
        top_k=payload.top_k,
        mark_used=False,
    )
    return {
        "query": payload.query,
        "matches": [
            {
                "memory": MemoryResponse.model_validate(mem),
                "relevance_score": score,
            }
            for mem, score in matches
        ],
    }
