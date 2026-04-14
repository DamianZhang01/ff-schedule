"""贪心排片求解器（ILP 不可用时的备选）"""
from __future__ import annotations
from datetime import date
from ..models import Priority, ScheduledScreening, SchedulePlan, Screening, WatchlistEntry
from ..commute.base import BaseCommuteProvider


def solve_greedy(
    candidates: list[tuple[Screening, WatchlistEntry]],
    conflict_pairs: list[tuple[int, int]],
    commute: BaseCommuteProvider,
    safe_gap: int,
    buffer: int,
    plan_id: str = "plan_greedy",
    label: str = "贪心方案",
    description: str = "快速贪心近似，非全局最优",
) -> SchedulePlan:
    n = len(candidates)
    conflict_set: set[tuple[int, int]] = set(conflict_pairs)

    # 排序：优先级高 > 是该影片唯一场次 > 开始时间早
    film_count: dict[str, int] = {}
    for s, _ in candidates:
        film_count[s.film.film_id] = film_count.get(s.film.film_id, 0) + 1

    def sort_key(idx):
        s, e = candidates[idx]
        return (-e.priority.value, film_count[s.film.film_id], s.start_time)

    order = sorted(range(n), key=sort_key)

    selected_indices: set[int] = set()
    selected_films: set[str] = set()
    blocked: set[int] = set()

    for i in order:
        if i in blocked:
            continue
        s, e = candidates[i]
        if s.film.film_id in selected_films:
            continue

        selected_indices.add(i)
        selected_films.add(s.film.film_id)

        # 阻断与 i 冲突的候选
        for j in range(n):
            if (min(i, j), max(i, j)) in conflict_set:
                blocked.add(j)
        # 阻断同一影片的其他场次
        for j in range(n):
            if candidates[j][0].film.film_id == s.film.film_id:
                blocked.add(j)

    from .ilp_solver import _build_scheduled
    selected = [candidates[i] for i in selected_indices]
    scheduled = _build_scheduled(selected, commute, safe_gap, buffer)
    scheduled.sort(key=lambda ss: ss.screening.start_time)

    covered = {ss.screening.film.film_id for ss in scheduled}
    missed = list(dict.fromkeys(
        e.film_title for _, e in candidates
        if e.matched_film and e.matched_film.film_id not in covered
    ))
    missed_p5 = list(dict.fromkeys(
        e.film_title for _, e in candidates
        if e.matched_film and e.matched_film.film_id not in covered
        and e.priority == Priority.P5
    ))

    total_score = sum(
        ss.priority.weight() for ss in scheduled
    ) + len(covered) * 500

    warnings = [ss.commute_warning for ss in scheduled if ss.commute_warning]

    return SchedulePlan(
        plan_id=plan_id,
        label=label,
        description=description,
        scheduled=scheduled,
        total_score=total_score,
        films_covered=len(covered),
        films_missed=missed,
        trade_off_notes="贪心算法，速度快但非全局最优",
        warnings=warnings,
        films_missed_p5=missed_p5,
    )
