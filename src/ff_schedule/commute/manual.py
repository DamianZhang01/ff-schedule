"""手动 CSV 通勤查询"""
from __future__ import annotations
import csv
from pathlib import Path
from typing import Optional
from .base import BaseCommuteProvider


class ManualCommuteProvider(BaseCommuteProvider):
    """从 CSV 文件加载影院间通勤时间"""

    def __init__(self, csv_path: str | Path):
        self._table: dict[tuple[str, str], int] = {}
        self._load(csv_path)

    def _load(self, path: str | Path):
        path = Path(path)
        if not path.exists():
            return
        with open(path, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                from_c = row.get("from_cinema", "").strip()
                to_c = row.get("to_cinema", "").strip()
                minutes = row.get("minutes", "").strip()
                if from_c and to_c and minutes:
                    try:
                        self._table[(from_c, to_c)] = int(minutes)
                    except ValueError:
                        pass

    def get_commute_minutes(self, from_cinema: str, to_cinema: str, transport_mode: str = "transit") -> Optional[int]:
        if from_cinema == to_cinema:
            return 0
        return self._table.get((from_cinema, to_cinema)) or self._table.get((to_cinema, from_cinema))
