"""核心数据模型"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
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
    COMMUTE_PARTIAL = "commute_partial"  # 通勤动态计算可用时间
    UNAVAILABLE_UNLESS_P5 = "unavailable_unless_p5"
    UNAVAILABLE = "unavailable"


class TransportMode:
    TRANSIT = "transit"      # 公交地铁（默认）
    DRIVING = "driving"      # 打车/驾车
    BICYCLING = "bicycling"  # 骑行
    WALKING = "walking"      # 步行

    _ALIASES = {
        "transit": "transit", "公交": "transit", "地铁": "transit", "公交地铁": "transit",
        "driving": "driving", "打车": "driving", "驾车": "driving",
        "bicycling": "bicycling", "骑行": "bicycling", "自行车": "bicycling",
        "walking": "walking", "步行": "walking",
    }

    @staticmethod
    def parse_modes(v) -> "list[str]":
        """解析 transport_modes 配置，支持字符串或列表，支持中文别名"""
        if isinstance(v, str):
            v = [v]
        if not v:
            return ["transit"]
        return list(dict.fromkeys(
            TransportMode._ALIASES.get(str(m).strip().lower(), "transit") for m in v
        ))


@dataclass
class TimeSlot:
    date: date
    start: datetime
    end: datetime
    status: str           # DayStatus 常量
    override_for_p5: bool = False  # True = 本来不可用，P5 可突破
    depart_from: Optional[str] = None   # 出发地名称/地址（commute_partial 用）
    depart_time: Optional[time] = None  # 最早出发时间（commute_partial 用）
    transport_modes: list[str] = field(default_factory=lambda: ["transit"])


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
class CommuteDetail:
    """转场通勤详情"""
    from_cinema: str
    to_cinema: str
    gap_minutes: int                     # 散场到开场的间隔
    best_mode: Optional[str] = None      # 最快交通方式
    best_minutes: Optional[int] = None   # 最快通勤时间
    mode_times: dict[str, int] = field(default_factory=dict)  # {mode: minutes}


@dataclass
class ScheduledScreening:
    screening: Screening
    priority: Priority
    is_p5_override: bool = False
    commute_from_prev_minutes: Optional[int] = None
    commute_warning: Optional[str] = None
    commute_detail: Optional[CommuteDetail] = None
    commute_from_origin: Optional[CommuteDetail] = None  # 出发地→影院（工作日首场）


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
    films_missed_p5: list[str] = field(default_factory=list)

    @property
    def total_cost(self) -> int:
        return sum(s.screening.price for s in self.scheduled)

    def by_date(self) -> dict[date, list[ScheduledScreening]]:
        result: dict[date, list[ScheduledScreening]] = {}
        for ss in sorted(self.scheduled, key=lambda x: x.screening.start_time):
            d = ss.screening.date
            result.setdefault(d, []).append(ss)
        return result
