"""约束构建：冲突对预计算、可用性过滤、通勤校验"""
from __future__ import annotations
from datetime import timedelta
from typing import Optional
from ..models import DayStatus, Priority, Screening, TimeSlot, WatchlistEntry
from ..commute.base import BaseCommuteProvider


def filter_candidates(
    screenings: list[Screening],
    watchlist: list[WatchlistEntry],
    availability: list[TimeSlot],
    commute: Optional[BaseCommuteProvider] = None,
    commute_buffer_minutes: int = 15,
) -> list[tuple[Screening, WatchlistEntry]]:
    """
    返回候选 (Screening, WatchlistEntry) 对：
    - 只保留片单中的影片
    - 按可用时间过滤（P5 可使用 override 时段）
    - commute_partial 时段使用通勤时间动态判断可达性
    """
    # 构建 film_id -> entry 映射
    film_map: dict[str, WatchlistEntry] = {}
    for entry in watchlist:
        if entry.matched_film:
            film_map[entry.matched_film.film_id] = entry

    # 构建可用时段查找结构
    avail_by_date: dict = {}
    for slot in availability:
        avail_by_date.setdefault(slot.date, []).append(slot)

    candidates = []
    for s in screenings:
        entry = film_map.get(s.film.film_id)
        if entry is None:
            continue

        slots_today = avail_by_date.get(s.date, [])
        if not _is_time_available(s, slots_today, entry.priority,
                                  commute, commute_buffer_minutes):
            continue

        # 偏好影院过滤（软过滤：有偏好但不符合时仍保留，只是不优先）
        candidates.append((s, entry))

    return candidates


def _is_time_available(
    s: Screening,
    slots: list[TimeSlot],
    priority: Priority,
    commute: Optional[BaseCommuteProvider] = None,
    buffer_minutes: int = 15,
) -> bool:
    """判断某场次是否在可用时间内"""
    for slot in slots:
        if slot.status == DayStatus.COMMUTE_PARTIAL:
            # 动态通勤计算：出发时间 + 通勤 + buffer <= 开场时间
            if commute is None or not slot.depart_from:
                continue  # 无通勤 provider，跳过此 slot
            if s.end_time > slot.end:
                continue  # 散场超过截止时间
            # 多交通方式：逐一查询，取最短通勤时间
            times = []
            for mode in slot.transport_modes:
                t = commute.get_commute_minutes(slot.depart_from, s.cinema, mode)
                if t is not None:
                    times.append(t)
            if not times:
                continue  # 所有模式均未知，跳过
            commute_mins = min(times)
            earliest_arrival = slot.start + timedelta(minutes=commute_mins + buffer_minutes)
            if s.start_time >= earliest_arrival:
                return True
            continue

        # 原有逻辑：场次必须完全在时段内
        if s.start_time >= slot.start and s.end_time <= slot.end:
            if slot.status == DayStatus.UNAVAILABLE:
                return False
            if slot.override_for_p5 and priority < Priority.P5:
                return False
            return True
    return False


def build_conflict_pairs(
    candidates: list[tuple[Screening, WatchlistEntry]],
    commute: BaseCommuteProvider,
    safe_gap_minutes: int,
    buffer_minutes: int,
    min_gap_minutes: int,
) -> list[tuple[int, int]]:
    """
    预计算不能同时选中的 (i, j) 索引对。
    包含两种冲突：
    1. 时间重叠（含 min_gap buffer）
    2. 通勤不可行（间隔 - 通勤 < buffer_minutes）
    """
    conflicts = []
    n = len(candidates)

    for i in range(n):
        for j in range(i + 1, n):
            si = candidates[i][0]
            sj = candidates[j][0]

            # 确定先后顺序
            if si.start_time <= sj.start_time:
                earlier, later = si, sj
            else:
                earlier, later = sj, si

            # 不同日期的场次不冲突（通勤不跨日）
            if earlier.date != later.date:
                continue

            gap = (later.start_time - earlier.end_time).total_seconds() / 60

            # 时间重叠或间隔不足 min_gap
            if gap < min_gap_minutes:
                conflicts.append((i, j))
                continue

            # 通勤可行性检查
            feasible, _ = commute.is_feasible(
                gap_minutes=gap,
                from_cinema=earlier.cinema,
                to_cinema=later.cinema,
                safe_gap=safe_gap_minutes,
                buffer=buffer_minutes,
            )
            if not feasible:
                conflicts.append((i, j))

    return conflicts
