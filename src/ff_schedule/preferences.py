"""加载和校验用户偏好配置（YAML/JSON）"""
from __future__ import annotations
import json
import re
from datetime import date, datetime, time
from pathlib import Path
from typing import Optional, Union
import yaml
from .models import (
    DayStatus, Film, Priority, TimeSlot, UserPreferences, WatchlistEntry
)


def load_preferences(
    watchlist_path: Union[str, Path],
    availability_path: Union[str, Path],
    films: list[Film],
    match_json_path: Optional[Union[str, Path]] = None,
) -> UserPreferences:
    """从 YAML/JSON 文件加载用户偏好，并将片单与实际影片匹配。

    match_json_path: 可选的豆瓣匹配 JSON（如 bjiff_16th_match.json），
                     其中 mapping[douban_title].schedule_title 用于精确匹配，
                     优先级来自 want_index 字段。
    """
    if match_json_path and Path(match_json_path).exists():
        watchlist = _load_watchlist_from_match_json(match_json_path, films)
    else:
        watchlist = _load_watchlist(watchlist_path, films)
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

    for day_cfg in data.get("availability", {}).get("days", []):
        d = date.fromisoformat(str(day_cfg["date"]))

        # 支持多时段格式：slots: [{status, hours}, ...]
        if "slots" in day_cfg:
            for slot_cfg in day_cfg["slots"]:
                _parse_slot_cfg(d, slot_cfg, slots)
        else:
            # 兼容旧格式：单时段
            _parse_slot_cfg(d, day_cfg, slots)

    settings = {
        "min_gap_minutes": int(settings_raw.get("min_gap_minutes", 15)),
        "commute_safe_gap_minutes": int(settings_raw.get("commute_safe_gap_minutes", 90)),
        "commute_buffer_minutes": int(settings_raw.get("commute_buffer_minutes", 15)),
        "max_budget": settings_raw.get("max_budget"),
        "prefer_activities": bool(settings_raw.get("prefer_activities", False)),
    }

    return slots, settings


def _parse_slot_cfg(d: "date", cfg: dict, slots: "list[TimeSlot]") -> None:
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


def _load_watchlist_from_match_json(
    json_path: Union[str, Path],
    films: list[Film],
) -> list[WatchlistEntry]:
    """从豆瓣匹配 JSON 加载片单，用 schedule_title 精确匹配排片表。"""
    data = _load_file(json_path)
    mapping = data.get("mapping", {})
    entries = []
    unmatched = []

    for douban_title, info in mapping.items():
        schedule_title = info.get("schedule_title", "").strip()
        priority_val = info.get("want_index", 3)
        priority = Priority.from_value(priority_val)
        notes = info.get("notes", "")

        # 优先用 schedule_title 精确匹配
        matched = _match_film(schedule_title, films) if schedule_title else None
        # 回退到豆瓣原始标题
        if matched is None:
            matched = _match_film(douban_title, films)
        if matched is None:
            unmatched.append(f"{douban_title}（排片表标题: {schedule_title}）")

        entries.append(WatchlistEntry(
            film_title=schedule_title or douban_title,
            priority=priority,
            notes=notes,
            matched_film=matched,
        ))

    if unmatched:
        print(f"⚠️  以下影片未能匹配：{', '.join(unmatched)}")

    not_in_schedule = data.get("not_in_schedule", [])
    if not_in_schedule:
        titles = [x.get("douban_title", "") for x in not_in_schedule]
        print(f"ℹ️  以下影片不在排片表中，已跳过：{', '.join(titles)}")

    return entries


def _load_file(path: Union[str, Path]) -> dict:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".yaml", ".yml"):
        return yaml.safe_load(text) or {}
    return json.loads(text)
