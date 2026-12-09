"""CLI benchmark script for running Sensei Bot's evaluation & optimization harness."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.database.session import Base, create_db_engine, create_session_factory  # noqa: E402
from app.optimization.promotion import PromotionGate  # noqa: E402
from app.optimization.runner import OptimizationRunner  # noqa: E402
from app.auth.service import AuthService  # noqa: E402


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run Sensei Bot LLM Optimization Benchmark")
    parser.add_argument("--policy", choices=["ucb", "beam", "baseline"], default="ucb")
    parser.add_argument("--provider", choices=["mock", "live"], default="mock")
    parser.add_argument("--rollouts", type=int, default=6)
    parser.add_argument("--db-path", default="benchmark_tmp.db")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    settings = Settings(
        DATABASE_URL=f"sqlite:///{Path(args.db_path).resolve().as_posix()}",
        JWT_SECRET="benchmark-runner-secret-key-0123456789abcdef",
        LLM_PROVIDER_MODE=args.provider,
        SNAPSHOT_DIR=str((BACKEND_DIR / "snapshots").resolve()),
    )
    engine = create_db_engine(settings.DATABASE_URL)
    Base.metadata.create_all(bind=engine)
    SessionLocal = create_session_factory(engine)

    with SessionLocal() as db:
        user = AuthService.register_user(db, email="bench@example.com", password="Password123") if not db.query(
            __import__("app.models.models", fromlist=["User"]).User
        ).filter_by(email="bench@example.com").first() else db.query(
            __import__("app.models.models", fromlist=["User"]).User
        ).filter_by(email="bench@example.com").first()

        run = await OptimizationRunner.run_optimization(
            db,
            settings,
            user_id=user.id,
            search_policy_name=args.policy,
            provider_mode=args.provider,
            budget_max_rollouts=args.rollouts,
        )
        promo = PromotionGate.evaluate_and_promote(
            db, user_id=user.id, run_id=run.id, min_quality_threshold=0.70
        )

        report = {
            "run_id": run.id,
            "policy": run.search_policy,
            "provider_mode": run.provider_mode,
            "rollouts_completed": run.rollouts_completed,
            "baseline_score": run.baseline_score,
            "best_score": run.best_score,
            "cache_hits": run.cache_hits,
            "cache_misses": run.cache_misses,
            "validation_passed": run.validation_passed,
            "promotion_status": promo.status,
            "promotion_reason": promo.reason,
            "summary": run.summary_json,
        }
        print(json.dumps(report, indent=2))
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
