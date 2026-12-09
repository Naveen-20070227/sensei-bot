"""Outer optimization loop: Seed -> Explore -> Record -> Replay -> Select -> Validate -> Evolve."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.context.assembler import StrategyConfig
from app.conversation.service import compute_strategy_hash, ensure_default_strategy, strategy_to_config
from app.core.config import Settings
from app.core.exceptions import ProviderConfigError
from app.evaluation.evaluator import RUBRIC_VERSION, EvaluationEngine, ensure_default_dataset
from app.llm.factory import get_llm_provider
from app.models.models import (
    DiscoveryNode,
    EvaluationDataset,
    EvaluationResult,
    EvaluationRun,
    StrategyVersion,
)
from app.optimization.discovery_tree import DiscoveryTreeLogger
from app.optimization.replay_engine import ReplayEngine
from app.optimization.search_policy import (
    compute_reward,
    generate_candidate_mutations,
    get_search_policy,
)


def _persist_strategy_version(
    db: Session,
    *,
    user_id: str,
    cfg: StrategyConfig,
    name: str,
) -> StrategyVersion:
    cfg_hash = compute_strategy_hash(cfg)
    unique_tag = f"{cfg.version_tag}-{cfg_hash[:6]}-{uuid.uuid4().hex[:4]}"
    row = StrategyVersion(
        version_tag=unique_tag,
        user_id=user_id,
        name=name,
        system_prompt_template=cfg.system_prompt_template,
        context_budget_ratio=cfg.context_budget_ratio,
        recent_turns_window=cfg.recent_turns_window,
        historical_top_k=cfg.historical_top_k,
        memory_top_k=cfg.memory_top_k,
        summarization_threshold_ratio=cfg.summarization_threshold_ratio,
        summarization_style=cfg.summarization_style,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
        config_hash=cfg_hash,
        is_active_production=False,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def classify_evaluation_tier(*, provider_mode: str, is_mock: bool, is_global_dataset: bool) -> str:
    if provider_mode == "mock" or is_mock:
        return "mock_test"
    if provider_mode == "live" and not is_mock and is_global_dataset:
        return "qualifying_live"
    return "dev_eval"


class OptimizationRunner:
    """Executes the bounded RSI-inspired optimization loop over frozen LLM weights."""

    @staticmethod
    async def _evaluate_split_with_replay(
        db: Session,
        settings: Settings,
        *,
        user_id: str,
        run_id: str,
        dataset: EvaluationDataset,
        cases: List[Dict[str, Any]],
        strategy: StrategyConfig,
        strategy_version_id: str,
        provider_mode: str,
        node_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int, int]:
        provider = get_llm_provider(settings, override_mode=provider_mode)
        caps = provider.capabilities
        model_id = caps.model_id
        s_hash = compute_strategy_hash(strategy)
        results: List[Dict[str, Any]] = []
        hits = 0
        misses = 0

        for case in cases:
            cached = ReplayEngine.lookup(
                db,
                user_id=user_id,
                dataset_version=dataset.version,
                strategy_hash=s_hash,
                model_id=model_id,
                rubric_version=RUBRIC_VERSION,
                test_case_id=case["case_id"],
            )
            if cached is not None and (cached.get("details_json") or {}).get("is_mock") == caps.is_mock:
                hits += 1
                res = cached
                from_cache = True
            else:
                misses += 1
                res = await EvaluationEngine.evaluate_case(
                    case,
                    strategy,
                    settings,
                    provider_mode=provider_mode,
                    dataset_version=dataset.version,
                )
                # Never cache unexpected live errors so transient faults are re-evaluated
                if res.get("error_message") is None or (res.get("details_json") or {}).get("is_fault_simulation"):
                    ReplayEngine.store(
                        db,
                        user_id=user_id,
                        dataset_version=dataset.version,
                        strategy_hash=s_hash,
                        model_id=model_id,
                        rubric_version=RUBRIC_VERSION,
                        test_case_id=case["case_id"],
                        result=res,
                    )
                from_cache = False

            res_with_flag = dict(res)
            res_with_flag["from_cache"] = from_cache
            results.append(res_with_flag)

            db.add(
                EvaluationResult(
                    run_id=run_id,
                    user_id=user_id,
                    node_id=node_id,
                    test_case_id=res["test_case_id"],
                    category=res["category"],
                    split=res["split"],
                    strategy_version_id=strategy_version_id,
                    passed=res["passed"],
                    task_success=res["task_success"],
                    context_retention=res["context_retention"],
                    memory_precision=res["memory_precision"],
                    memory_recall=res["memory_recall"],
                    groundedness=res["groundedness"],
                    consistency=res["consistency"],
                    injection_resisted=res["injection_resisted"],
                    input_tokens=res["input_tokens"],
                    output_tokens=res["output_tokens"],
                    provider_mode=res.get("provider_mode", provider_mode),
                    model_id=res.get("model_id", model_id),
                    ttft_ms=res.get("ttft_ms"),
                    time_to_first_byte_ms=res.get("time_to_first_byte_ms"),
                    generation_duration_ms=res.get("generation_duration_ms"),
                    tokens_per_second=res.get("tokens_per_second"),
                    token_count_source=res.get("token_count_source", "estimated"),
                    latency_ms=res["latency_ms"],
                    estimated_cost_usd=res["estimated_cost_usd"],
                    from_cache=from_cache,
                    error_message=res.get("error_message"),
                    details_json=res.get("details_json", {}),
                )
            )
        db.commit()
        return results, hits, misses

    @staticmethod
    async def run_optimization(
        db: Session,
        settings: Settings,
        *,
        user_id: str,
        dataset_id: Optional[str] = None,
        search_policy_name: str = "ucb",
        provider_mode: str = "mock",
        budget_max_rollouts: int = 6,
        budget_max_seconds: float = 60.0,
    ) -> EvaluationRun:
        start_wall = time.perf_counter()
        provider = get_llm_provider(settings, override_mode=provider_mode)
        caps = provider.capabilities
        if provider_mode == "live" and not settings.is_live_llm_configured:
            raise ProviderConfigError(
                "Live evaluation requested, but NVIDIA_API_KEY / endpoint / model are not configured."
            )

        dataset = (
            db.scalar(select(EvaluationDataset).where(EvaluationDataset.id == dataset_id))
            if dataset_id
            else ensure_default_dataset(db)
        )
        if dataset is None:
            dataset = ensure_default_dataset(db)

        baseline_strat = ensure_default_strategy(db)
        baseline_cfg = strategy_to_config(baseline_strat)

        all_cases: List[Dict[str, Any]] = list(dataset.cases_json or [])
        train_cases = [c for c in all_cases if c.get("split") == "train"]
        held_out_cases = [
            c for c in all_cases if c.get("split") in {"held_out", "adversarial", "resilience"}
        ]

        evaluation_tier = classify_evaluation_tier(
            provider_mode=provider_mode,
            is_mock=caps.is_mock,
            is_global_dataset=bool(dataset.is_global),
        )

        run = EvaluationRun(
            user_id=user_id,
            dataset_id=dataset.id,
            baseline_strategy_id=baseline_strat.id,
            best_strategy_id=baseline_strat.id,
            search_policy=search_policy_name,
            provider_mode=provider_mode,
            provider_name=caps.provider_name,
            model_id=caps.model_id,
            dataset_version=dataset.version,
            rubric_version=RUBRIC_VERSION,
            evaluation_tier=evaluation_tier,
            status="running",
            budget_max_rollouts=budget_max_rollouts,
            budget_max_seconds=budget_max_seconds,
        )
        db.add(run)
        db.commit()
        db.refresh(run)

        total_hits = 0
        total_misses = 0
        nodes: List[DiscoveryNode] = []
        tried_hashes: set[str] = {compute_strategy_hash(baseline_cfg)}

        # Step 1: Seed baseline on train split
        t_seed = time.perf_counter()
        seed_results, h, m = await OptimizationRunner._evaluate_split_with_replay(
            db,
            settings,
            user_id=user_id,
            run_id=run.id,
            dataset=dataset,
            cases=train_cases,
            strategy=baseline_cfg,
            strategy_version_id=baseline_strat.id,
            provider_mode=provider_mode,
        )
        total_hits += h
        total_misses += m
        seed_reward, seed_comps = compute_reward(
            seed_results, min_quality_threshold=settings.OPT_MIN_QUALITY_THRESHOLD
        )
        root_node = DiscoveryTreeLogger.record_node(
            db,
            settings,
            run_id=run.id,
            user_id=user_id,
            parent_id=None,
            depth=0,
            action_taken="seed_baseline",
            strategy=baseline_cfg,
            strategy_version_id=baseline_strat.id,
            test_case_id="split:train",
            reward=seed_reward,
            reward_components=seed_comps,
            wall_clock_sec=time.perf_counter() - t_seed,
            tokens_used=sum(r["input_tokens"] + r["output_tokens"] for r in seed_results),
            evaluation_status="cached" if h > 0 and m == 0 else "evaluated",
        )
        for er in db.scalars(
            select(EvaluationResult).where(
                EvaluationResult.run_id == run.id,
                EvaluationResult.strategy_version_id == baseline_strat.id,
                EvaluationResult.node_id.is_(None),
            )
        ).all():
            er.node_id = root_node.node_id
            db.add(er)
        db.commit()
        nodes.append(root_node)

        policy = get_search_policy(search_policy_name)
        best_node = root_node
        rollouts = 1

        # Step 2..6: Explore -> Record -> Replay -> Select -> Evaluate within budget (train split ONLY)
        mutation_step = 0
        while rollouts < budget_max_rollouts and (time.perf_counter() - start_wall) < budget_max_seconds:
            parent_node = policy.select_node(nodes, rollouts)
            if parent_node is None:
                break
            parent_strat_row = db.scalar(
                select(StrategyVersion).where(StrategyVersion.id == parent_node.strategy_version_id)
            )
            if parent_strat_row is None:
                break
            parent_node.visit_count += 1
            db.add(parent_node)
            db.commit()

            parent_cfg = strategy_to_config(parent_strat_row)
            mutations = generate_candidate_mutations(
                parent_cfg, step_idx=mutation_step, tried_hashes=tried_hashes
            )
            mutation_step += 1

            picked: Optional[Tuple[str, StrategyConfig]] = None
            for action_name, cand_cfg in mutations:
                ch = compute_strategy_hash(cand_cfg)
                if ch not in tried_hashes:
                    tried_hashes.add(ch)
                    picked = (action_name, cand_cfg)
                    break

            if picked is None:
                break

            action_name, cand_cfg = picked
            cand_strat_row = _persist_strategy_version(
                db, user_id=user_id, cfg=cand_cfg, name=f"Candidate ({action_name})"
            )

            t_eval = time.perf_counter()
            cand_results, ch, cm = await OptimizationRunner._evaluate_split_with_replay(
                db,
                settings,
                user_id=user_id,
                run_id=run.id,
                dataset=dataset,
                cases=train_cases,
                strategy=cand_cfg,
                strategy_version_id=cand_strat_row.id,
                provider_mode=provider_mode,
            )
            total_hits += ch
            total_misses += cm
            cand_reward, cand_comps = compute_reward(
                cand_results, min_quality_threshold=settings.OPT_MIN_QUALITY_THRESHOLD
            )
            eval_status = "cached" if ch > 0 and cm == 0 else "evaluated"
            if cand_reward < parent_node.reward - 0.1:
                eval_status = "backtracked"

            child_node = DiscoveryTreeLogger.record_node(
                db,
                settings,
                run_id=run.id,
                user_id=user_id,
                parent_id=parent_node.node_id,
                depth=parent_node.depth + 1,
                action_taken=action_name,
                strategy=cand_cfg,
                strategy_version_id=cand_strat_row.id,
                test_case_id="split:train",
                reward=cand_reward,
                reward_components=cand_comps,
                wall_clock_sec=time.perf_counter() - t_eval,
                tokens_used=sum(r["input_tokens"] + r["output_tokens"] for r in cand_results),
                evaluation_status=eval_status,
            )
            for er in db.scalars(
                select(EvaluationResult).where(
                    EvaluationResult.run_id == run.id,
                    EvaluationResult.strategy_version_id == cand_strat_row.id,
                    EvaluationResult.node_id.is_(None),
                )
            ).all():
                er.node_id = child_node.node_id
                db.add(er)
            db.commit()

            nodes.append(child_node)
            rollouts += 1
            if child_node.reward > best_node.reward:
                best_node = child_node

        # Step 7: Held-out + Adversarial + Resilience validation on Baseline and Best Candidate
        best_strat_row = db.scalar(
            select(StrategyVersion).where(StrategyVersion.id == best_node.strategy_version_id)
        ) or baseline_strat
        best_cfg = strategy_to_config(best_strat_row)

        base_ho_res, bh, bm = await OptimizationRunner._evaluate_split_with_replay(
            db,
            settings,
            user_id=user_id,
            run_id=run.id,
            dataset=dataset,
            cases=held_out_cases,
            strategy=baseline_cfg,
            strategy_version_id=baseline_strat.id,
            provider_mode=provider_mode,
            node_id=root_node.node_id,
        )
        total_hits += bh
        total_misses += bm

        if best_strat_row.id != baseline_strat.id:
            best_ho_res, bho_h, bho_m = await OptimizationRunner._evaluate_split_with_replay(
                db,
                settings,
                user_id=user_id,
                run_id=run.id,
                dataset=dataset,
                cases=held_out_cases,
                strategy=best_cfg,
                strategy_version_id=best_strat_row.id,
                provider_mode=provider_mode,
                node_id=best_node.node_id,
            )
            total_hits += bho_h
            total_misses += bho_m
        else:
            best_ho_res = base_ho_res

        base_ho_reward, base_ho_comps = compute_reward(
            base_ho_res, min_quality_threshold=settings.OPT_MIN_QUALITY_THRESHOLD
        )
        best_ho_reward, best_ho_comps = compute_reward(
            best_ho_res, min_quality_threshold=settings.OPT_MIN_QUALITY_THRESHOLD
        )
        validation_passed = bool(best_ho_comps.get("eligible_for_promotion")) and (
            best_ho_reward >= base_ho_reward - 0.01
        )
        qualifies_for_production_promotion = validation_passed and evaluation_tier == "qualifying_live"

        run.status = "completed"
        run.rollouts_completed = rollouts
        run.best_node_id = best_node.node_id
        run.best_strategy_id = best_strat_row.id
        run.baseline_score = seed_reward
        run.best_score = best_node.reward
        run.cache_hits = total_hits
        run.cache_misses = total_misses
        run.validation_passed = validation_passed
        run.completed_at = datetime.now(timezone.utc)
        run.summary_json = {
            "evaluation_tier": evaluation_tier,
            "provider_mode": provider_mode,
            "provider_name": caps.provider_name,
            "model_id": caps.model_id,
            "dataset_version": dataset.version,
            "rubric_version": RUBRIC_VERSION,
            "qualifies_for_production_promotion": qualifies_for_production_promotion,
            "baseline_train": seed_comps,
            "best_train": best_node.reward_components,
            "baseline_held_out": base_ho_comps,
            "best_held_out": best_ho_comps,
            "baseline_held_out_reward": base_ho_reward,
            "best_held_out_reward": best_ho_reward,
            "wall_clock_sec": round(time.perf_counter() - start_wall, 3),
            "budget_exhausted": rollouts >= budget_max_rollouts,
        }
        db.add(run)
        db.commit()
        db.refresh(run)
        return run
