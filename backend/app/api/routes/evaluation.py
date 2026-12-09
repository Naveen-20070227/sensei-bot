"""Evaluation harness, discovery tree, replay cache, policy comparison, and promotion routes."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import (
    enforce_optimization_rate_limit,
    get_app_settings,
    get_current_user,
    get_db,
)
from app.conversation.service import ensure_default_strategy
from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.evaluation.evaluator import ensure_default_dataset
from app.models.models import (
    EvaluationDataset,
    EvaluationResult,
    EvaluationRun,
    PromotionRecord,
    StrategyVersion,
    User,
)
from app.optimization.discovery_tree import DiscoveryTreeLogger
from app.optimization.promotion import PromotionGate
from app.optimization.replay_engine import ReplayEngine
from app.optimization.runner import OptimizationRunner
from app.schemas import (
    DiscoveryNodeResponse,
    EvaluationResultResponse,
    EvaluationRunCreateRequest,
    EvaluationRunResponse,
    PromoteRequest,
    PromotionRecordResponse,
    StrategyVersionResponse,
)

router = APIRouter(prefix="/api/optimization", tags=["optimization"])


@router.get("/datasets")
def list_datasets(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[dict]:
    ensure_default_dataset(db)
    datasets = db.scalars(
        select(EvaluationDataset).where(
            or_(
                EvaluationDataset.is_global.is_(True),
                EvaluationDataset.user_id == current_user.id,
            )
        )
    ).all()
    return [
        {
            "id": d.id,
            "name": d.name,
            "version": d.version,
            "description": d.description,
            "total_cases": len(d.cases_json or []),
            "splits": {
                "train": sum(1 for c in (d.cases_json or []) if c.get("split") == "train"),
                "held_out": sum(1 for c in (d.cases_json or []) if c.get("split") == "held_out"),
                "adversarial": sum(1 for c in (d.cases_json or []) if c.get("split") == "adversarial"),
                "resilience": sum(1 for c in (d.cases_json or []) if c.get("split") == "resilience"),
            },
            "is_global": d.is_global,
        }
        for d in datasets
    ]


@router.get("/strategies", response_model=List[StrategyVersionResponse])
def list_strategies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[StrategyVersionResponse]:
    ensure_default_strategy(db)
    rows = db.scalars(
        select(StrategyVersion)
        .where(
            or_(
                StrategyVersion.user_id.is_(None),
                StrategyVersion.user_id == current_user.id,
            )
        )
        .order_by(StrategyVersion.created_at.desc())
    ).all()
    return [StrategyVersionResponse.model_validate(s) for s in rows]


@router.get("/runs", response_model=List[EvaluationRunResponse])
def list_runs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[EvaluationRunResponse]:
    runs = db.scalars(
        select(EvaluationRun)
        .where(EvaluationRun.user_id == current_user.id)
        .order_by(EvaluationRun.created_at.desc())
    ).all()
    return [EvaluationRunResponse.model_validate(r) for r in runs]


@router.post(
    "/runs",
    response_model=EvaluationRunResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_optimization_rate_limit)],
)
async def create_optimization_run(
    payload: EvaluationRunCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> EvaluationRunResponse:
    run = await OptimizationRunner.run_optimization(
        db,
        settings,
        user_id=current_user.id,
        dataset_id=payload.dataset_id,
        search_policy_name=payload.search_policy,
        provider_mode=payload.provider_mode,
        budget_max_rollouts=payload.budget_max_rollouts,
        budget_max_seconds=payload.budget_max_seconds,
    )
    return EvaluationRunResponse.model_validate(run)


@router.get("/runs/{run_id}", response_model=EvaluationRunResponse)
def get_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvaluationRunResponse:
    run = db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.user_id == current_user.id,
        )
    )
    if run is None:
        raise NotFoundError("Evaluation run not found.")
    return EvaluationRunResponse.model_validate(run)


@router.get("/runs/{run_id}/tree", response_model=List[DiscoveryNodeResponse])
def get_run_tree(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[DiscoveryNodeResponse]:
    run = db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.user_id == current_user.id,
        )
    )
    if run is None:
        raise NotFoundError("Evaluation run not found.")
    nodes = DiscoveryTreeLogger.get_run_tree(db, current_user.id, run_id)
    return [DiscoveryNodeResponse.model_validate(n) for n in nodes]


@router.get("/runs/{run_id}/results", response_model=List[EvaluationResultResponse])
def get_run_results(
    run_id: str,
    split: Optional[str] = Query(default=None),
    node_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[EvaluationResultResponse]:
    run = db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.user_id == current_user.id,
        )
    )
    if run is None:
        raise NotFoundError("Evaluation run not found.")
    stmt = select(EvaluationResult).where(
        EvaluationResult.run_id == run_id,
        EvaluationResult.user_id == current_user.id,
    )
    if split:
        stmt = stmt.where(EvaluationResult.split == split)
    if node_id:
        stmt = stmt.where(EvaluationResult.node_id == node_id)
    rows = db.scalars(stmt.order_by(EvaluationResult.created_at.asc())).all()
    return [EvaluationResultResponse.model_validate(r) for r in rows]


@router.post("/runs/{run_id}/promote", response_model=PromotionRecordResponse)
def promote_run_candidate(
    run_id: str,
    payload: PromoteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PromotionRecordResponse:
    record = PromotionGate.evaluate_and_promote(
        db,
        settings=settings,
        user_id=current_user.id,
        run_id=run_id,
        candidate_strategy_id=payload.strategy_version_id,
        min_quality_threshold=payload.min_quality_threshold,
    )
    return PromotionRecordResponse.model_validate(record)


@router.get("/replay/stats")
def get_replay_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return ReplayEngine.get_cache_stats(db, current_user.id)


@router.post("/replay/invalidate")
def invalidate_replay_cache(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    count = ReplayEngine.invalidate_user_cache(db, user_id=current_user.id)
    return {"invalidated_count": count}


@router.get("/promotions", response_model=List[PromotionRecordResponse])
def list_promotions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[PromotionRecordResponse]:
    rows = db.scalars(
        select(PromotionRecord)
        .where(PromotionRecord.user_id == current_user.id)
        .order_by(PromotionRecord.created_at.desc())
    ).all()
    return [PromotionRecordResponse.model_validate(p) for p in rows]


@router.post("/compare-policies", dependencies=[Depends(enforce_optimization_rate_limit)])
async def compare_policies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Run UCB, Beam Search, and Baseline policies on the same benchmark for fair comparison."""
    ucb_run = await OptimizationRunner.run_optimization(
        db, settings, user_id=current_user.id, search_policy_name="ucb", provider_mode="mock", budget_max_rollouts=5
    )
    beam_run = await OptimizationRunner.run_optimization(
        db, settings, user_id=current_user.id, search_policy_name="beam", provider_mode="mock", budget_max_rollouts=5
    )
    base_run = await OptimizationRunner.run_optimization(
        db, settings, user_id=current_user.id, search_policy_name="baseline", provider_mode="mock", budget_max_rollouts=5
    )
    return {
        "runs": [
            EvaluationRunResponse.model_validate(ucb_run),
            EvaluationRunResponse.model_validate(beam_run),
            EvaluationRunResponse.model_validate(base_run),
        ]
    }
