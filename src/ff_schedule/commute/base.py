from abc import ABC, abstractmethod
from typing import Optional


class BaseCommuteProvider(ABC):
    @abstractmethod
    def get_commute_minutes(self, from_cinema: str, to_cinema: str, transport_mode: str = "transit") -> Optional[int]:
        """返回通勤时间（分钟），None 表示未知"""

    def is_feasible(
        self,
        gap_minutes: float,
        from_cinema: str,
        to_cinema: str,
        safe_gap: int,
        buffer: int,
    ) -> tuple[bool, Optional[str]]:
        """
        判断通勤是否可行。
        返回 (可行, 警告信息)
        规则: gap - commute >= buffer 才可行
        """
        if from_cinema == to_cinema:
            return gap_minutes >= buffer, None
        if gap_minutes >= safe_gap:
            return True, None

        commute = self.get_commute_minutes(from_cinema, to_cinema)
        if commute is None:
            # 通勤未知且间隔 < safe_gap：视为不可行（保守策略）
            # 若需要允许，请提供通勤数据（Amap 或 CSV）
            return False, None

        feasible = (gap_minutes - commute) >= buffer
        return feasible, None
