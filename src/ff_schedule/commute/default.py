"""默认通勤提供者：同影院返回0，不同影院返回 None"""
from typing import Optional
from .base import BaseCommuteProvider


class DefaultCommuteProvider(BaseCommuteProvider):
    def get_commute_minutes(self, from_cinema: str, to_cinema: str, transport_mode: str = "transit") -> Optional[int]:
        if from_cinema == to_cinema:
            return 0
        return None
