from abc import ABC, abstractmethod
from ..models import Film, Screening


class BaseParser(ABC):
    @abstractmethod
    def parse(self, filepath: str) -> tuple[list[Film], list[Screening]]:
        """解析数据文件，返回去重后的影片列表和所有放映记录"""
