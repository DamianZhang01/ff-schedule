"""ILP 排片求解器（PuLP/CBC）"""
from __future__ import annotations
from datetime import date
from typing import Optional
import pulp
from ..models import (
    CommuteDetail, Priority, ScheduledScreening, SchedulePlan, Screening, WatchlistEntry
)
from ..commute.base import BaseCommuteProvider

# 覆盖不同影片的奖励分（鼓励覆盖更多片目）
UNIQUE_FILM_BONUS = 500


def solve(
    candidates: list[tuple[Screening, WatchlistEntry]],
    conflict_pairs: list[tuple[int, int]],
    commute: BaseCommuteProvider,
    safe_gap: int,
    buffer: int,
    plan_id: str = "plan_A",
    label: str = "最大覆盖方案",
    description: str = "在可用时间内覆盖最多不同影片",
    priority_multipliers: Optional[dict[int, float]] = None,
    unique_bonus: float = UNIQUE_FILM_BONUS,
    activity_bonus: float = 0.0,
    budget_penalty: float = 0.0,
    forbidden_solutions: Optional[list[set[int]]] = None,
    max_budget: Optional[int] = None,
    cinema_max_count: Optional[dict[str, int]] = None,
) -> Optional[SchedulePlan]:
    """
    求解一个排片方案。

    priority_multipliers: 各优先级的额外乘数（默认全为1.0）
    unique_bonus: 覆盖一部新影片的额外奖励
    activity_bonus: 有映后活动的场次额外奖励
    budget_penalty: 每元票价的扣分
    forbidden_solutions: 禁止的选择集（用于多方案生成）
    """
    if not candidates:
        return None

    n = len(candidates)
    mults = priority_multipliers or {}

    prob = pulp.LpProblem(f"ff_schedule_{plan_id}", pulp.LpMaximize)

    # 决策变量：x[i] = 1 表示选中第 i 个候选场次
    x = [pulp.LpVariable(f"x_{i}", cat="Binary") for i in range(n)]

    # 辅助变量：y[film_id] = 1 表示该影片被覆盖（至少一场被选中）
    film_ids = list({c[0].film.film_id for c in candidates})
    y = {fid: pulp.LpVariable(f"y_{fid}", cat="Binary") for fid in film_ids}

    # 目标函数
    obj_terms = []
    for i, (s, entry) in enumerate(candidates):
        base_score = entry.priority.weight() * mults.get(entry.priority.value, 1.0)
        if activity_bonus and s.activity:
            base_score += activity_bonus
        if budget_penalty:
            base_score -= s.price * budget_penalty
        obj_terms.append(x[i] * base_score)

    for fid in film_ids:
        obj_terms.append(y[fid] * unique_bonus)

    prob += pulp.lpSum(obj_terms)

    # 约束1: 时间冲突对
    for i, j in conflict_pairs:
        prob += x[i] + x[j] <= 1

    # 约束2: 每部影片至多选一场
    film_to_indices: dict[str, list[int]] = {}
    for i, (s, _) in enumerate(candidates):
        film_to_indices.setdefault(s.film.film_id, []).append(i)
    for fid, indices in film_to_indices.items():
        prob += pulp.lpSum(x[i] for i in indices) <= 1
        # y[fid] = 1 当且仅当该影片有场次被选中
        prob += y[fid] <= pulp.lpSum(x[i] for i in indices)
        prob += y[fid] >= pulp.lpSum(x[i] for i in indices) / len(indices)

    # 约束3: 预算
    if max_budget:
        prob += pulp.lpSum(x[i] * candidates[i][0].price for i in range(n)) <= max_budget

    # 约束4: 影院场次上限
    if cinema_max_count:
        cinema_to_indices: dict[str, list[int]] = {}
        for i, (s, _) in enumerate(candidates):
            cinema_to_indices.setdefault(s.cinema, []).append(i)
        for cinema_keyword, max_cnt in cinema_max_count.items():
            matching_indices = []
            for cinema_name, indices in cinema_to_indices.items():
                if cinema_keyword in cinema_name:
                    matching_indices.extend(indices)
            if matching_indices:
                prob += pulp.lpSum(x[i] for i in matching_indices) <= max_cnt

    # 约束5: 禁止之前已有的解（多方案生成用）
    if forbidden_solutions:
        for forbidden in forbidden_solutions:
            prob += pulp.lpSum(x[i] for i in forbidden) <= len(forbidden) - 1

    # 求解
    solver = pulp.PULP_CBC_CMD(msg=0)
    prob.solve(solver)

    if prob.status != 1:  # 无可行解
        return None

    # 收集结果
    selected_indices = [i for i in range(n) if pulp.value(x[i]) > 0.5]
    selected = [candidates[i] for i in selected_indices]

    scheduled = _build_scheduled(selected, commute, safe_gap, buffer)
    scheduled.sort(key=lambda ss: ss.screening.start_time)

    covered_films = {ss.screening.film.film_id for ss in scheduled}
    all_watchlist_films = {
        e.matched_film.film_id for _, e in candidates if e.matched_film
    }
    missed = [
        c[1].film_title for c in candidates
        if c[0].film.film_id not in covered_films
        and c[1].matched_film is not None
    ]
    missed = list(dict.fromkeys(missed))  # 去重保序

    missed_p5 = list(dict.fromkeys(
        c[1].film_title for c in candidates
        if c[0].film.film_id not in covered_films
        and c[1].matched_film is not None
        and c[1].priority == Priority.P5
    ))

    total_score = sum(
        e.priority.weight() * mults.get(e.priority.value, 1.0)
        for _, e in selected
    ) + len(covered_films) * unique_bonus

    warnings = []
    for ss in scheduled:
        if ss.commute_warning:
            warnings.append(ss.commute_warning)

    return SchedulePlan(
        plan_id=plan_id,
        label=label,
        description=description,
        scheduled=scheduled,
        total_score=total_score,
        films_covered=len(covered_films),
        films_missed=missed,
        trade_off_notes="",
        warnings=warnings,
        films_missed_p5=missed_p5,
    )


def _build_scheduled(
    selected: list[tuple[Screening, WatchlistEntry]],
    commute: BaseCommuteProvider,
    safe_gap: int,
    buffer: int,
) -> list[ScheduledScreening]:
    """构建 ScheduledScreening 列表，标注通勤信息"""
    # 按日期 + 时间排序
    selected_sorted = sorted(selected, key=lambda x: x[0].start_time)

    result = []
    prev_by_date: dict[date, Screening] = {}

    MODES = ["transit", "driving", "bicycling", "walking"]

    for s, entry in selected_sorted:
        prev = prev_by_date.get(s.date)
        commute_mins = None
        warning = None
        detail = None

        if prev:
            gap = int((s.start_time - prev.end_time).total_seconds() / 60)
            if prev.cinema != s.cinema:
                # 查询所有交通方式
                mode_times: dict[str, int] = {}
                for mode in MODES:
                    t = commute.get_commute_minutes(prev.cinema, s.cinema, mode)
                    if t is not None:
                        mode_times[mode] = t
                if mode_times:
                    best_mode = min(mode_times, key=mode_times.get)
                    commute_mins = mode_times[best_mode]
                else:
                    best_mode = None
                detail = CommuteDetail(
                    from_cinema=prev.cinema,
                    to_cinema=s.cinema,
                    gap_minutes=gap,
                    best_mode=best_mode,
                    best_minutes=commute_mins,
                    mode_times=mode_times,
                )
                _, warning = commute.is_feasible(
                    gap_minutes=gap,
                    from_cinema=prev.cinema,
                    to_cinema=s.cinema,
                    safe_gap=safe_gap,
                    buffer=buffer,
                )
            else:
                # 同影院转场
                detail = CommuteDetail(
                    from_cinema=prev.cinema,
                    to_cinema=s.cinema,
                    gap_minutes=gap,
                    best_mode=None,
                    best_minutes=0,
                    mode_times={},
                )

        result.append(ScheduledScreening(
            screening=s,
            priority=entry.priority,
            is_p5_override=False,
            commute_from_prev_minutes=commute_mins,
            commute_warning=warning,
            commute_detail=detail,
        ))
        prev_by_date[s.date] = s

    return result
