"""User-isolated persistent memory creation, suggestion, retrieval, and deduplication."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Iterable, List, Optional, Set, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.models import Memory

logger = logging.getLogger(__name__)

_STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has",
    "have", "he", "her", "his", "how", "i", "in", "is", "it", "its", "me", "my",
    "of", "on", "or", "our", "she", "so", "that", "the", "their", "them", "they",
    "this", "to", "us", "was", "we", "what", "when", "where", "which", "who",
    "will", "with", "you", "your", "can", "could", "would", "should", "please",
}

_SUGGESTION_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:i prefer|my preference is|please always|always respond)\b[^.!?\n]{4,140}", re.IGNORECASE), "preference"),
    (re.compile(r"\b(?:remember that|keep in mind that|note that)\b[^.!?\n]{4,160}", re.IGNORECASE), "fact"),
    (re.compile(r"\b(?:my (?:tech )?stack is|i work with|i am building|our project)\b[^.!?\n]{4,140}", re.IGNORECASE), "project"),
    (re.compile(r"\b(?:call me|my name is)\b[^.!?\n]{2,80}", re.IGNORECASE), "profile"),
]

# Never automatically suggest saving secrets/credentials into persistent memory
_SENSITIVE_SNIPPET_RE = re.compile(
    r"(?:password|secret|api[_\s-]?key|token|bearer|sk-or-|private[_\s-]?key|jwt)",
    re.IGNORECASE,
)


def _tokenize(text: str) -> Set[str]:
    words = re.findall(r"[a-z0-9_+#.-]{2,}", text.lower())
    return {w for w in words if w not in _STOPWORDS}


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class MemoryService:
    """Strict user-scoped memory CRUD, suggestion extraction, and lexical retrieval."""

    @staticmethod
    def list_memories(
        db: Session,
        user_id: str,
        *,
        status: Optional[str] = None,
    ) -> List[Memory]:
        stmt = select(Memory).where(Memory.user_id == user_id)
        if status:
            stmt = stmt.where(Memory.status == status)
        stmt = stmt.order_by(Memory.updated_at.desc())
        return list(db.scalars(stmt).all())

    @staticmethod
    def create_memory(
        db: Session,
        user_id: str,
        *,
        content: str,
        category: str = "preference",
        status: str = "approved",
        source: str = "explicit",
        conversation_id: Optional[str] = None,
        confidence: float = 1.0,
    ) -> Memory:
        cleaned = content.strip()
        existing = db.scalars(
            select(Memory).where(Memory.user_id == user_id, Memory.status != "rejected")
        ).all()
        new_tokens = _tokenize(cleaned)
        for item in existing:
            if item.content.strip().lower() == cleaned.lower() or _jaccard(new_tokens, _tokenize(item.content)) >= 0.85:
                item.content = cleaned
                item.category = category
                if status == "approved":
                    item.status = "approved"
                db.add(item)
                db.commit()
                db.refresh(item)
                logger.info("Memory deduplicated/updated", extra={"user_id": user_id, "memory_id": item.id, "action": "memory_upsert"})
                return item

        mem = Memory(
            user_id=user_id,
            conversation_id=conversation_id,
            content=cleaned,
            category=category,
            status=status,
            source=source,
            confidence=confidence,
        )
        db.add(mem)
        db.commit()
        db.refresh(mem)
        logger.info("Memory created", extra={"user_id": user_id, "memory_id": mem.id, "action": f"memory_create:{status}"})
        return mem

    @staticmethod
    def update_memory(
        db: Session,
        user_id: str,
        memory_id: str,
        *,
        content: Optional[str] = None,
        category: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Memory:
        mem = db.scalar(select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id))
        if mem is None:
            raise NotFoundError("Memory record not found.")
        if content is not None:
            mem.content = content.strip()
        if category is not None:
            mem.category = category
        if status is not None:
            mem.status = status
        db.add(mem)
        db.commit()
        db.refresh(mem)
        logger.info("Memory updated", extra={"user_id": user_id, "memory_id": mem.id, "action": f"memory_update:{mem.status}"})
        return mem

    @staticmethod
    def delete_memory(db: Session, user_id: str, memory_id: str) -> None:
        mem = db.scalar(select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id))
        if mem is None:
            raise NotFoundError("Memory record not found.")
        db.delete(mem)
        db.commit()
        logger.info("Memory deleted", extra={"user_id": user_id, "memory_id": memory_id, "action": "memory_delete"})

    @staticmethod
    def suggest_memories_from_turn(
        db: Session,
        user_id: str,
        conversation_id: Optional[str],
        user_message: str,
        *,
        commit: bool = True,
    ) -> List[Memory]:
        """Extract candidate preferences/facts as pending suggestions requiring user approval."""
        matched_candidates: List[Tuple[str, str]] = []
        for pattern, category in _SUGGESTION_PATTERNS:
            match = pattern.search(user_message)
            if not match:
                continue
            snippet = match.group(0).strip().rstrip(".,;")
            if len(snippet) < 8 or _SENSITIVE_SNIPPET_RE.search(snippet):
                continue
            matched_candidates.append((snippet, category))

        if not matched_candidates:
            return []

        # Query existing user memories once (avoid repeating inside the pattern loop)
        existing = list(db.scalars(select(Memory).where(Memory.user_id == user_id)).all())
        existing_tokens = [(e.content.lower(), _tokenize(e.content)) for e in existing]

        suggestions: List[Memory] = []
        for snippet, category in matched_candidates:
            snippet_lower = snippet.lower()
            snippet_tokens = _tokenize(snippet)
            if any(
                e_low == snippet_lower or _jaccard(snippet_tokens, e_toks) >= 0.78
                for e_low, e_toks in existing_tokens
            ):
                continue
            mem = Memory(
                user_id=user_id,
                conversation_id=conversation_id,
                content=snippet,
                category=category,
                status="pending",
                source="suggested",
                confidence=0.82,
            )
            db.add(mem)
            suggestions.append(mem)
            existing_tokens.append((snippet_lower, snippet_tokens))

        if suggestions:
            if commit:
                db.commit()
                for s in suggestions:
                    db.refresh(s)
            else:
                db.flush()
        return suggestions

    @staticmethod
    def score_memory_candidates(
        query: str,
        candidates: Iterable[Memory],
        *,
        top_k: int = 5,
        min_score: float = 0.08,
    ) -> List[Tuple[Memory, float]]:
        """Score and deduplicate candidate memories for a query (pure function for eval & runtime)."""
        q_tokens = _tokenize(query)
        q_lower = query.lower()
        scored: List[Tuple[Memory, float]] = []

        for mem in candidates:
            if mem.status != "approved":
                continue
            m_tokens = _tokenize(mem.content)
            if not m_tokens:
                continue
            overlap = len(q_tokens & m_tokens)
            recall_ratio = overlap / max(1, len(m_tokens))
            query_ratio = overlap / max(1, len(q_tokens))
            jacc = _jaccard(q_tokens, m_tokens)
            score = 0.45 * query_ratio + 0.35 * recall_ratio + 0.20 * jacc

            if mem.category in {"preference", "profile"} and any(
                w in q_lower
                for w in (
                    "explain", "write", "code", "style", "prefer", "format", "language", "help", "recommend", "stack"
                )
            ):
                score += 0.12

            if score >= min_score:
                scored.append((mem, round(score, 4)))

        scored.sort(
            key=lambda pair: (pair[1], pair[0].updated_at or datetime.min.replace(tzinfo=timezone.utc)),
            reverse=True,
        )

        selected: List[Tuple[Memory, float]] = []
        selected_tokens: List[Set[str]] = []
        for mem, score in scored:
            toks = _tokenize(mem.content)
            if any(_jaccard(toks, prev) >= 0.72 for prev in selected_tokens):
                continue
            selected.append((mem, score))
            selected_tokens.append(toks)
            if len(selected) >= top_k:
                break
        return selected

    @staticmethod
    def retrieve_relevant_memories(
        db: Session,
        user_id: str,
        query: str,
        *,
        top_k: int = 5,
        mark_used: bool = True,
        commit: bool = True,
    ) -> List[Tuple[Memory, float]]:
        """Strictly user-isolated retrieval over approved memories only."""
        approved = db.scalars(
            select(Memory).where(Memory.user_id == user_id, Memory.status == "approved")
        ).all()
        selected = MemoryService.score_memory_candidates(query, approved, top_k=top_k)
        if mark_used and selected:
            now = datetime.now(timezone.utc)
            for mem, _score in selected:
                mem.last_used_at = now
                db.add(mem)
            if commit:
                db.commit()
            else:
                db.flush()
        return selected
