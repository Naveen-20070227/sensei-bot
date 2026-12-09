"""Tests for discovery tree, replay cache invalidation, search policies, and promotion gates."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.optimization.search_policy import compute_reward
from tests.conftest import csrf_headers


def test_optimization_run_tree_replay_and_promotion_gate(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"email": "opt@example.com", "password": "Password123"},
    )
    csrf = reg.json()["csrf_token"]

    # Run UCB optimization within rollout budget
    r1 = client.post(
        "/api/optimization/runs",
        headers=csrf_headers(csrf),
        json={"search_policy": "ucb", "provider_mode": "mock", "budget_max_rollouts": 4},
    )
    assert r1.status_code == 201, r1.text
    run1 = r1.json()
    assert run1["rollouts_completed"] == 4
    assert run1["status"] == "completed"
    assert run1["validation_passed"] is True

    # Inspect discovery tree parent-child structure
    tree = client.get(f"/api/optimization/runs/{run1['id']}/tree").json()
    assert len(tree) == 4
    assert tree[0]["parent_id"] is None
    assert tree[0]["depth"] == 0
    assert all(node["parent_id"] is not None for node in tree[1:])

    # Second run reuses replay cache entries (cache_hits > 0)
    r2 = client.post(
        "/api/optimization/runs",
        headers=csrf_headers(csrf),
        json={"search_policy": "beam", "provider_mode": "mock", "budget_max_rollouts": 4},
    )
    assert r2.status_code == 201
    run2 = r2.json()
    assert run2["cache_hits"] > 0

    # Invalidate cache and verify third run records cache misses
    inv = client.post("/api/optimization/replay/invalidate", headers=csrf_headers(csrf))
    assert inv.status_code == 200
    assert inv.json()["invalidated_count"] > 0

    r3 = client.post(
        "/api/optimization/runs",
        headers=csrf_headers(csrf),
        json={"search_policy": "baseline", "provider_mode": "mock", "budget_max_rollouts": 2},
    )
    assert r3.status_code == 201
    assert r3.json()["cache_hits"] == 0
    assert r3.json()["cache_misses"] > 0

    # Promotion gate rejects unreasonable threshold (e.g. 0.9999) and accepts valid 0.70
    bad_prom = client.post(
        f"/api/optimization/runs/{run1['id']}/promote",
        headers=csrf_headers(csrf),
        json={"min_quality_threshold": 0.9999},
    )
    assert bad_prom.status_code == 200
    assert bad_prom.json()["status"] == "rejected"

    ok_prom = client.post(
        f"/api/optimization/runs/{run1['id']}/promote",
        headers=csrf_headers(csrf),
        json={"min_quality_threshold": 0.70},
    )
    assert ok_prom.status_code == 200
    assert ok_prom.json()["status"] == "promoted"


def test_anti_reward_hacking_quality_floor() -> None:
    cheap_but_broken = [
        {
            "task_success": 0.2,
            "context_retention": 0.2,
            "memory_precision": 0.5,
            "memory_recall": 0.5,
            "groundedness": 0.2,
            "consistency": 0.0,
            "injection_resisted": False,
            "input_tokens": 50,
            "latency_ms": 5.0,
        }
    ]
    reward, comps = compute_reward(cheap_but_broken, min_quality_threshold=0.70)
    assert comps["eligible_for_promotion"] is False
    assert reward < 0.25
