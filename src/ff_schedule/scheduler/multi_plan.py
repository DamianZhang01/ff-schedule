"""多方案生成器：通过调整权重生成差异化排片方案"""
from __future__ import annotations
from typing import Optional
from ..models import SchedulePlan, Screening, WatchlistEntry
from ..commute.base import BaseCommuteProvider
from .constraints import build_conflict_pairs, filter_candidates
from .ilp_solver import solve


PLAN_CONFIGS = [
    {
        "plan_id": "plan_A",
        "label": "方案A：最大覆盖",
        "description": "覆盖最多不同影片，兼顾优先级",
        "priority_multipliers": {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0},
        "unique_bonus": 500,
        "activity_bonus": 0,
        "budget_penalty": 0,
    },
    {
        "plan_id": "plan_B",
        "label": "方案B：优先级优先",
        "description": "优先保障高优先级影片，牺牲覆盖广度",
        "priority_multipliers": {1: 0.5, 2: 1.0, 3: 2.0, 4: 5.0, 5: 10.0},
        "unique_bonus": 100,
        "activity_bonus": 0,
        "budget_penalty": 0,
    },
    {
        "plan_id": "plan_C",
        "label": "方案C：周末优先",
        "description": "尽量集中在周末，减少占用工作日",
        "priority_multipliers": {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0},
        "unique_bonus": 500,
        "activity_bonus": 0,
        "budget_penalty": 0,
        "weekend_only": True,
    },
    {
        "plan_id": "plan_D",
        "label": "方案D：省钱方案",
        "description": "在保证优先级的前提下，降低总花费",
        "priority_multipliers": {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0},
        "unique_bonus": 300,
        "activity_bonus": 0,
        "budget_penalty": 0,
    },
    {
        "plan_id": "plan_E",
        "label": "方案E：映后活动优先",
        "description": "偏好有映后交流活动的场次",
        "priority_multipliers": {1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0},
        "unique_bonus": 400,
        "activity_bonus": 80,
        "budget_penalty": 0,
    },
]

WEEKDAYS = {0, 1, 2, 3, 4}  # Mon=0..Fri=4


def generate_plans(
    candidates: list[tuple[Screening, WatchlistEntry]],
    conflict_pairs: list[tuple[int, int]],
    commute: BaseCommuteProvider,
    safe_gap: int,
    buffer: int,
    n_plans: int = 5,
    max_budget: Optional[int] = None,
    min_gap: int = 15,
    cinema_max_count: Optional[dict[str, int]] = None,
) -> list[SchedulePlan]:
    """生成多个差异化方案"""
    plans: list[SchedulePlan] = []
    # 记录每个方案选中的候选索引集合，用于排斥约束
    previous_selections: list[set[int]] = []

    # 建立 screening_id -> index 映射
    screening_id_to_idx = {s.screening_id: i for i, (s, _) in enumerate(candidates)}

    for cfg in PLAN_CONFIGS[:n_plans]:
        cfg = dict(cfg)
        weekend_only = cfg.pop("weekend_only", False)

        if weekend_only:
            effective_candidates = [
                (s, e) for s, e in candidates
                if s.start_time.weekday() not in WEEKDAYS or e.priority.value == 5
            ]
            effective_conflict_pairs = build_conflict_pairs(
                effective_candidates, commute, safe_gap, buffer, min_gap
            )
            # 为 weekend-only 候选重新建立索引映射
            eff_id_to_idx = {s.screening_id: i for i, (s, _) in enumerate(effective_candidates)}
            # 把之前方案的禁止解转换到新候选空间
            forbidden = []
            for sel in previous_selections:
                prev_sids = {candidates[i][0].screening_id for i in sel}
                mapped = {eff_id_to_idx[sid] for sid in prev_sids if sid in eff_id_to_idx}
                if mapped:
                    forbidden.append(mapped)
        else:
            effective_candidates = candidates
            effective_conflict_pairs = conflict_pairs
            forbidden = [s for s in previous_selections if s]

        plan = solve(
            candidates=effective_candidates,
            conflict_pairs=effective_conflict_pairs,
            commute=commute,
            safe_gap=safe_gap,
            buffer=buffer,
            forbidden_solutions=forbidden if forbidden else None,
            max_budget=max_budget,
            cinema_max_count=cinema_max_count,
            **cfg,
        )

        if plan:
            plans.append(plan)
            # 记录本方案选中的原始候选索引（用于下一方案的排斥）
            selected_sids = {ss.screening.screening_id for ss in plan.scheduled}
            sel_indices = {
                screening_id_to_idx[sid]
                for sid in selected_sids
                if sid in screening_id_to_idx
            }
            if sel_indices:
                previous_selections.append(sel_indices)

    return plans
