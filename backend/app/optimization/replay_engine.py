"""Deterministic Replay Engine with user-isolated cache invalidation and surrogate interface."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.context.assembler import StrategyConfig
from app.models.models import ReplayCache


@dataclass
class SurrogateEstimate:
    """Optional surrogate prediction (never treated as verified evaluation)."""
    predicted_quality: float
    predicted_tokens: int
    predicted_latency_ms: float
    is_calibrated: bool = False


class SurrogatePredictor:
    """Extensible interface for a future learned surrogate predictor.

    By default, returns None (uncalibrated) so promotion and evaluation never
    rely on unverified surrogate predictions.
    """

    def predict(self, _strategy: StrategyConfig, _case_category: str) -> Optional[SurrogateEstimate]:
        return None


class ReplayEngine:
    """User-isolated deterministic evaluation replay cache with strict version-key invalidation."""

    @staticmethod
    def compute_cache_key(
        *,
        user_id: str,
        dataset_version: str,
        strategy_hash: str,
        model_id: str,
        rubric_version: str,
        test_case_id: str,
    ) -> str:
        raw = json.dumps(
            {
                "user_id": user_id,
                "dataset_version": dataset_version,
                "strategy_hash": strategy_hash,
                "model_id": model_id,
                "rubric_version": rubric_version,
                "test_case_id": test_case_id,
            },
            sort_keys=True,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def lookup(
        db: Session,
        *,
        user_id: str,
        dataset_version: str,
        strategy_hash: str,
        model_id: str,
        rubric_version: str,
        test_case_id: str,
    ) -> Optional[Dict[str, Any]]:
        key = ReplayEngine.compute_cache_key(
            user_id=user_id,
            dataset_version=dataset_version,
            strategy_hash=strategy_hash,
            model_id=model_id,
            rubric_version=rubric_version,
            test_case_id=test_case_id,
        )
        entry = db.scalar(
            select(ReplayCache).where(
                ReplayCache.user_id == user_id,
                ReplayCache.cache_key == key,
                ReplayCache.invalidated.is_(False),
            )
        )
        if entry is None:
            return None
        # Verify exact version metadata match (never approximate)
        if (
            entry.dataset_version != dataset_version
            or entry.strategy_hash != strategy_hash
            or entry.model_id != model_id
            or entry.rubric_version != rubric_version
            or entry.test_case_id != test_case_id
        ):
            return None

        entry.hit_count += 1
        db.add(entry)
        db.commit()
        return dict(entry.result_json)

    @staticmethod
    def store(
        db: Session,
        *,
        user_id: str,
        dataset_version: str,
        strategy_hash: str,
        model_id: str,
        rubric_version: str,
        test_case_id: str,
        result: Dict[str, Any],
    ) -> ReplayCache:
        key = ReplayEngine.compute_cache_key(
            user_id=user_id,
            dataset_version=dataset_version,
            strategy_hash=strategy_hash,
            model_id=model_id,
            rubric_version=rubric_version,
            test_case_id=test_case_id,
        )
        existing = db.scalar(
            select(ReplayCache).where(
                ReplayCache.user_id == user_id,
                ReplayCache.cache_key == key,
            )
        )
        if existing is not None:
            existing.result_json = result
            existing.invalidated = False
            db.add(existing)
            db.commit()
            db.refresh(existing)
            return existing

        entry = ReplayCache(
            user_id=user_id,
            cache_key=key,
            dataset_version=dataset_version,
            strategy_hash=strategy_hash,
            model_id=model_id,
            rubric_version=rubric_version,
            test_case_id=test_case_id,
            result_json=result,
            hit_count=0,
            invalidated=False,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry

    @staticmethod
    def invalidate_user_cache(
        db: Session,
        *,
        user_id: str,
        dataset_version: Optional[str] = None,
        model_id: Optional[str] = None,
    ) -> int:
        stmt = update(ReplayCache).where(
            ReplayCache.user_id == user_id,
            ReplayCache.invalidated.is_(False),
        )
        if dataset_version:
            stmt = stmt.where(ReplayCache.dataset_version == dataset_version)
        if model_id:
            stmt = stmt.where(ReplayCache.model_id == model_id)
        res = db.execute(stmt.values(invalidated=True))
        db.commit()
        return int(res.rowcount or 0)

    @staticmethod
    def get_cache_stats(db: Session, user_id: str) -> Dict[str, Any]:
        entries = list(db.scalars(select(ReplayCache).where(ReplayCache.user_id == user_id)).all())
        active = [e for e in entries if not e.invalidated]
        total_hits = sum(e.hit_count for e in entries)
        return {
            "total_entries": len(entries),
            "active_entries": len(active),
            "invalidated_entries": len(entries) - len(active),
            "total_replay_hits": total_hits,
        }
