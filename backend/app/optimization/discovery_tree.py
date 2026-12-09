"""RSI-inspired Discovery Tree Logger with versioned state snapshot references."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.context.assembler import StrategyConfig
from app.core.config import Settings
from app.models.models import DiscoveryNode


def _compute_state_hash(strategy: StrategyConfig, split: str, parent_id: Optional[str]) -> str:
    payload = json.dumps(
        {
            "strategy": asdict(strategy),
            "split": split,
            "parent_id": parent_id,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


class DiscoveryTreeLogger:
    """Logs parent-child exploration trajectories and compact versioned state snapshots."""

    @staticmethod
    def write_snapshot(
        settings: Settings,
        *,
        run_id: str,
        node_id: str,
        strategy: StrategyConfig,
        split: str,
        parent_id: Optional[str],
        reward_components: Dict[str, Any],
    ) -> str:
        run_dir = settings.snapshot_path / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / f"{node_id}.json"
        snapshot = {
            "node_id": node_id,
            "run_id": run_id,
            "parent_id": parent_id,
            "split": split,
            "strategy_config": asdict(strategy),
            "reward_components": reward_components,
        }
        path.write_text(json.dumps(snapshot, indent=2, sort_keys=True), encoding="utf-8")
        return f"snapshots/{run_id}/{node_id}.json"

    @staticmethod
    def record_node(
        db: Session,
        settings: Settings,
        *,
        run_id: str,
        user_id: str,
        parent_id: Optional[str],
        depth: int,
        action_taken: str,
        strategy: StrategyConfig,
        strategy_version_id: str,
        test_case_id: str,
        reward: float,
        reward_components: Dict[str, Any],
        wall_clock_sec: float,
        tokens_used: int,
        evaluation_status: str = "evaluated",
    ) -> DiscoveryNode:
        node_id = str(uuid.uuid4())
        state_hash = _compute_state_hash(strategy, test_case_id, parent_id)
        snapshot_ref = DiscoveryTreeLogger.write_snapshot(
            settings,
            run_id=run_id,
            node_id=node_id,
            strategy=strategy,
            split=test_case_id,
            parent_id=parent_id,
            reward_components=reward_components,
        )
        node = DiscoveryNode(
            node_id=node_id,
            run_id=run_id,
            user_id=user_id,
            parent_id=parent_id,
            depth=depth,
            state_snapshot_ref=snapshot_ref,
            state_hash=state_hash,
            action_taken=action_taken,
            strategy_version=strategy.version_tag,
            strategy_version_id=strategy_version_id,
            test_case_id=test_case_id,
            reward=reward,
            reward_components=reward_components,
            wall_clock_sec=round(wall_clock_sec, 4),
            tokens_used=tokens_used,
            evaluation_status=evaluation_status,
            visit_count=1,
        )
        db.add(node)
        db.commit()
        db.refresh(node)
        return node

    @staticmethod
    def get_run_tree(db: Session, user_id: str, run_id: str) -> List[DiscoveryNode]:
        return list(
            db.scalars(
                select(DiscoveryNode)
                .where(DiscoveryNode.run_id == run_id, DiscoveryNode.user_id == user_id)
                .order_by(DiscoveryNode.depth.asc(), DiscoveryNode.created_at.asc())
            ).all()
        )
