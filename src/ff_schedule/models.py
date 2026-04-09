"""核心数据模型"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import IntEnum
from typing import Optional


class Priority(IntEnum):
    P1 = 1  # 随缘
    P2 = 2  # 想看
    P3 = 3  # 比较想看
    P4 = 4  # 很想看
    P5 = 5  # 必看（可突破不可用时间）

    @classmethod
    def from_value(cls, v) -> "Priority":
        """从数字、字符串等解析优先级"""
        if isinstance(v, cls):
            return v
        try:
            return cls(int(v))
        except (ValueError, TypeError):
            mapping = {
                "必看": cls.P5, "must": cls.P5,
                "很想看": cls.P4, "强烈想看": cls.P4,
                "想看": cls.P3, "比较想看": cls.P3,
                "可以看": cls.P2,
                "随缘": cls.P1,
            }
            return mapping.get(str(v).strip(), cls.P3)

    def stars(self) -> str:
        return "★" * self.value + "☆" * (5 - self.value)

    def weight(self) -> int:
        """ILP 目标函数权重"""
        return {1: 10, 2: 25, 3: 50, 4: 100, 5: 300}[self.value]


@dataclass(frozen=True)
class Film:
    film_id: str          # 由 title_cn 规范化生成
    title_cn: str
    title_en: str
    year: Optional[int]
    duration: timedelta
    section: str          # 单元

    def __str__(self):
        return self.title_cn or self.title_en


@dataclass
class Screening:
    screening_id: str
    film: Film
    start_time: datetime
    end_time: datetime
    cinema: str
    hall: str
    price: int
    activity: Optional[str]
    source_sheet: str = "sheet1"

    @property
    def date(self) -> date:
        return self.start_time.date()

    @property
    def duration_minutes(self) -> int:
        return int((self.end_time - self.start_time).total_seconds() / 60)

    def __str__(self):
        return (f"{self.film.title_cn} "
                f"{self.start_time.strftime('%m-%d %H:%M')}-{self.end_time.strftime('%H:%M')} "
                f"@{self.cinema}")


@dataclass
class WatchlistEntry:
    film_title: str               # 匹配 title_cn 或 title_en
    priority: Priority
    preferred_cinemas: list[str] = field(default_factory=list)
    preferred_dates: list[date] = field(default_factory=list)
    notes: str = ""
    matched_film: Optional[Film] = field(default=None, compare=False)


class DayStatus:
    AVAILABLE = "available"
    PARTIAL = "partial"
    UNAVAILABLE_UNLESS_P5 = "unavailable_unless_p5"
    UNAVAILABLE = "unavailable"


@dataclass
class TimeSlot:
    date: date
    start: datetime
    end: datetime
    status: str           # DayStatus 常量
    override_for_p5: bool = False  # True = 本来不可用，P5 可突破


@dataclass
class UserPreferences:
    watchlist: list[WatchlistEntry]
    availability: list[TimeSlot]
    min_gap_minutes: int = 15
    commute_safe_gap_minutes: int = 90
    commute_buffer_minutes: int = 15   # 间隔 - 通勤 >= 此值才可行
    max_budget: Optional[int] = None
    prefer_activities: bool = False


@dataclass
class ScheduledScreening:
    screening: Screening
    priority: Priority
    is_p5_override: bool = False
    commute_from_prev_minutes: Optional[int] = None
    commute_warning: Optional[str] = None


@dataclass
class SchedulePlan:
    plan_id: str
    label: str
    description: str
    scheduled: list[ScheduledScreening]
    total_score: float
    films_covered: int
    films_missed: list[str]
    trade_off_notes: str
    warnings: list[str]

    @property
    def total_cost(self) -> int:
        return sum(s.screening.price for s in self.scheduled)

    def by_date(self) -> dict[date, list[ScheduledScreening]]:
        result: dict[date, list[ScheduledScreening]] = {}
        for ss in sorted(self.scheduled, key=lambda x: x.screening.start_time):
            d = ss.screening.date
            result.setdefault(d, []).append(ss)
        return result
