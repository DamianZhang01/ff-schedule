"""加载和校验用户偏好配置（YAML/JSON）"""
from __future__ import annotations
import json
import re
from datetime import date, datetime, time
from pathlib import Path
from typing import Optional, Union
import yaml
from .models import (
    DayStatus, Film, Priority, TimeSlot, TransportMode, UserPreferences, WatchlistEntry
)


def load_preferences(
    watchlist_path: Union[str, Path],
    availability_path: Union[str, Path],
    films: list[Film],
    match_json_path: Optional[Union[str, Path]] = None,
) -> UserPreferences:
    """从 YAML/JSON 文件加载用户偏好，并将片单与实际影片匹配。

    match_json_path: 可选的豆瓣匹配 JSON（如 bjiff_16th_match.json），
                     其中 mapping[douban_title].schedule_title 用于精确匹配。
                     优先级以 watchlist YAML 为准，match_json 的 want_index 仅作回退。
    """
    # 始终从 YAML 加载片单（标题+优先级为准）
    watchlist = _load_watchlist(watchlist_path, films)
    # 如果有 match_json，用其 schedule_title 修补未匹配的条目
    if match_json_path and Path(match_json_path).exists():
        watchlist = _enhance_with_match_json(watchlist, match_json_path, films)
    availability, settings = _load_availability(availability_path)
    return UserPreferences(
        watchlist=watchlist,
        availability=availability,
        **settings,
    )


def _load_watchlist(path: Union[str, Path], films: list[Film]) -> list[WatchlistEntry]:
    data = _load_file(path)
    entries = []
    unmatched = []

    for item in data.get("watchlist", []):
        title = str(item.get("title", "")).strip()
        priority = Priority.from_value(item.get("priority", 3))
        preferred_cinemas = item.get("preferred_cinemas", []) or []
        preferred_dates_raw = item.get("preferred_dates", []) or []
        preferred_dates = [
            date.fromisoformat(str(d)) for d in preferred_dates_raw if d
        ]
        notes = str(item.get("notes", ""))

        matched = _match_film(title, films)
        if matched is None:
            unmatched.append(title)

        entries.append(WatchlistEntry(
            film_title=title,
            priority=priority,
            preferred_cinemas=preferred_cinemas,
            preferred_dates=preferred_dates,
            notes=notes,
            matched_film=matched,
        ))

    if unmatched:
        print(f"⚠️  以下片单影片未能匹配到数据：{', '.join(unmatched)}")
        print("   提示：运行 `ff-schedule list-films` 查看所有影片名")

    return entries


def _load_availability(path: Union[str, Path]) -> tuple[list[TimeSlot], dict]:
    data = _load_file(path)
    slots: list[TimeSlot] = []
    settings_raw = data.get("settings", {})

    # workday_default: 工作日通勤默认配置（commute_partial 可继承）
    workday_default = data.get("availability", {}).get("workday_default", {})

    for day_cfg in data.get("availability", {}).get("days", []):
        d = date.fromisoformat(str(day_cfg["date"]))

        # 支持多时段格式：slots: [{status, hours}, ...]
        if "slots" in day_cfg:
            for slot_cfg in day_cfg["slots"]:
                _parse_slot_cfg(d, slot_cfg, slots, workday_default)
        else:
            # 兼容旧格式：单时段
            _parse_slot_cfg(d, day_cfg, slots, workday_default)

    settings = {
        "min_gap_minutes": int(settings_raw.get("min_gap_minutes", 15)),
        "commute_safe_gap_minutes": int(settings_raw.get("commute_safe_gap_minutes", 90)),
        "commute_buffer_minutes": int(settings_raw.get("commute_buffer_minutes", 15)),
        "max_budget": settings_raw.get("max_budget"),
        "prefer_activities": bool(settings_raw.get("prefer_activities", False)),
    }

    return slots, settings


def _parse_slot_cfg(
    d: "date", cfg: dict, slots: "list[TimeSlot]",
    workday_default: dict | None = None,
) -> None:
    """解析单个时段配置并追加到 slots 列表"""
    status = cfg.get("status", DayStatus.UNAVAILABLE)
    hours_str = cfg.get("hours", "")

    if status == DayStatus.AVAILABLE:
        start_t, end_t = _parse_hours(hours_str, "09:00", "23:00")
        slots.append(TimeSlot(
            date=d,
            start=datetime.combine(d, start_t),
            end=datetime.combine(d, end_t),
            status=status,
            override_for_p5=False,
        ))
    elif status == DayStatus.PARTIAL:
        start_t, end_t = _parse_hours(hours_str, "09:00", "23:00")
        slots.append(TimeSlot(
            date=d,
            start=datetime.combine(d, start_t),
            end=datetime.combine(d, end_t),
            status=status,
            override_for_p5=False,
        ))
    elif status == DayStatus.COMMUTE_PARTIAL:
        # 从当天配置或 workday_default 继承出发地和出发时间
        wd = workday_default or {}
        depart_from = cfg.get("depart_from") or wd.get("depart_from", "")
        depart_time_str = cfg.get("depart_time") or wd.get("depart_time", "18:00")
        end_time_str = cfg.get("end_time") or wd.get("end_time", "24:00")
        depart_t = _t(depart_time_str)
        end_t = _t(end_time_str)
        # transport_modes: 支持列表或单个字符串，兼容 transport_mode 单数写法
        modes_raw = (cfg.get("transport_modes") or cfg.get("transport_mode")
                     or wd.get("transport_modes") or wd.get("transport_mode") or "transit")
        transport_modes = TransportMode.parse_modes(modes_raw)
        slots.append(TimeSlot(
            date=d,
            start=datetime.combine(d, depart_t),
            end=datetime.combine(d, end_t),
            status=status,
            override_for_p5=False,
            depart_from=depart_from,
            depart_time=depart_t,
            transport_modes=transport_modes,
        ))
    elif status == DayStatus.UNAVAILABLE_UNLESS_P5:
        if hours_str:
            start_t, end_t = _parse_hours(hours_str, "09:00", "23:00")
        else:
            start_t, end_t = time(9, 0), time(23, 0)
        slots.append(TimeSlot(
            date=d,
            start=datetime.combine(d, start_t),
            end=datetime.combine(d, end_t),
            status=status,
            override_for_p5=True,
        ))
    # UNAVAILABLE: 不加 slot，等同于没有可用时间


def _parse_hours(hours_str: str, default_start: str, default_end: str) -> tuple[time, time]:
    """解析 '14:00-23:00' 格式"""
    if not hours_str:
        return _t(default_start), _t(default_end)
    m = re.match(r"(\d{1,2}:\d{2})\s*[-~]\s*(\d{1,2}:\d{2})", str(hours_str))
    if m:
        return _t(m.group(1)), _t(m.group(2))
    return _t(default_start), _t(default_end)


def _t(s: str) -> time:
    h, m = map(int, s.split(":"))
    if h == 24:
        h, m = 23, 59  # 24:00 → 当天结束
    return time(h, m)


def _normalize_for_match(s: str) -> str:
    """统一化处理：全角转半角、去除标点空格差异"""
    import unicodedata
    s = unicodedata.normalize("NFKC", s)   # 全角→半角，含冒号、逗号、空格
    s = re.sub(r"[\s·・•\-_]", "", s)       # 去除空格和常见分隔符
    return s.lower()


def _match_film(title: str, films: list[Film]) -> Film | None:
    """按优先级匹配：精确 > 规范化精确 > 子串（规范化后）> 反向子串"""
    title_norm = title.strip()
    # 1. 精确匹配
    for f in films:
        if f.title_cn == title_norm or f.title_en == title_norm:
            return f
    # 2. 规范化后精确匹配（处理全角冒号、空格等差异）
    title_key = _normalize_for_match(title_norm)
    for f in films:
        if _normalize_for_match(f.title_cn) == title_key or \
           _normalize_for_match(f.title_en) == title_key:
            return f
    # 3. 规范化子串匹配
    for f in films:
        cn_key = _normalize_for_match(f.title_cn)
        en_key = _normalize_for_match(f.title_en)
        if title_key in cn_key or title_key in en_key:
            return f
    # 4. 反向子串（排片表标题包含用户写的片名）
    for f in films:
        cn_key = _normalize_for_match(f.title_cn)
        if cn_key and cn_key in title_key:
            return f
    return None


def _enhance_with_match_json(
    watchlist: list[WatchlistEntry],
    json_path: Union[str, Path],
    films: list[Film],
) -> list[WatchlistEntry]:
    """用 match.json 的 schedule_title 修补 YAML 片单中未匹配的条目。

    YAML 中的优先级保持不变，仅利用 match.json 提供的标题映射。
    """
    data = _load_file(json_path)
    mapping = data.get("mapping", {})

    # 建立映射：豆瓣标题 / 排片表标题 -> schedule_title
    title_to_schedule: dict[str, str] = {}
    for douban_title, info in mapping.items():
        st = info.get("schedule_title", "").strip()
        if st:
            title_to_schedule[douban_title] = st
            title_to_schedule[st] = st
            # 也加规范化版本
            title_to_schedule[_normalize_for_match(douban_title)] = st
            title_to_schedule[_normalize_for_match(st)] = st

    fixed = 0
    for entry in watchlist:
        if entry.matched_film is not None:
            continue
        # 尝试用 match.json 找到正确的排片表标题
        schedule_title = (
            title_to_schedule.get(entry.film_title)
            or title_to_schedule.get(_normalize_for_match(entry.film_title))
        )
        if schedule_title:
            matched = _match_film(schedule_title, films)
            if matched:
                entry.matched_film = matched
                entry.film_title = schedule_title
                fixed += 1

    if fixed:
        print(f"🔗 通过匹配 JSON 修补了 {fixed} 部影片的标题映射")

    not_in_schedule = data.get("not_in_schedule", [])
    if not_in_schedule:
        titles = [x.get("douban_title", "") for x in not_in_schedule]
        print(f"ℹ️  以下影片不在排片表中，已跳过：{', '.join(titles)}")

    return watchlist


def _load_file(path: Union[str, Path]) -> dict:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".yaml", ".yml"):
        return yaml.safe_load(text) or {}
    return json.loads(text)
