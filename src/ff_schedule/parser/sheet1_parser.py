"""Sheet1「北京展映」解析器"""
from __future__ import annotations
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Optional
import openpyxl
from ..models import Film, Screening
from .base import BaseParser


def _normalize_title(title: str) -> str:
    """规范化片名，用于生成 film_id 和去重"""
    title = unicodedata.normalize("NFKC", str(title).strip())
    title = re.sub(r"\s+", " ", title)
    return title


def _make_film_id(title_cn: str) -> str:
    """由中文名生成唯一 ID"""
    return re.sub(r"[^\w\u4e00-\u9fff]", "_", _normalize_title(title_cn)).strip("_")


def _parse_datetime(value) -> Optional[datetime]:
    """统一处理 datetime 对象、字符串、None"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        value = value.strip()
        for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
    return None


def _parse_duration(value) -> Optional[timedelta]:
    """解析片长（分钟数）"""
    if value is None:
        return None
    try:
        minutes = int(float(str(value).strip()))
        return timedelta(minutes=minutes)
    except (ValueError, TypeError):
        return None


def _parse_price(value) -> int:
    if value is None:
        return 0
    try:
        return int(float(str(value).strip()))
    except (ValueError, TypeError):
        return 0


class Sheet1Parser(BaseParser):
    """解析 Excel Sheet1「北京展映」"""

    EXPECTED_HEADERS = {"单元", "影片中文名", "片长(分钟)", "放映时间", "影院"}

    def parse(self, filepath: str) -> tuple[list[Film], list[Screening]]:
        wb = openpyxl.load_workbook(filepath, data_only=True)
        ws = wb["北京展映"]

        # 动态定位列头行（不硬编码第3行）
        header_row_idx, col_map = self._find_header(ws)
        if header_row_idx is None:
            raise ValueError("找不到列头行，请检查 Excel 格式")

        films: dict[str, Film] = {}       # film_id -> Film
        screenings: list[Screening] = []
        screening_counter = 0

        for row in ws.iter_rows(min_row=header_row_idx + 1, values_only=True):
            # 跳过空行
            title_cn_raw = row[col_map["影片中文名"]]
            if not title_cn_raw:
                continue

            title_cn = _normalize_title(str(title_cn_raw))
            title_en = _normalize_title(str(row[col_map.get("影片英文名", -1)] or ""))
            year_raw = row[col_map.get("年份", -1)]
            year = int(year_raw) if year_raw and str(year_raw).isdigit() else None
            section = str(row[col_map.get("单元", -1)] or "").strip()
            duration = _parse_duration(row[col_map.get("片长(分钟)", -1)])
            price = _parse_price(row[col_map.get("票价(元)", -1)])
            start_time = _parse_datetime(row[col_map.get("放映时间", -1)])
            cinema = str(row[col_map.get("影院", -1)] or "").strip()
            hall = str(row[col_map.get("影厅", -1)] or "").strip()
            activity = str(row[col_map.get("活动信息", -1)] or "").strip() or None

            if not start_time or not duration or not cinema:
                continue  # 跳过数据不完整的行

            film_id = _make_film_id(title_cn)
            if film_id not in films:
                films[film_id] = Film(
                    film_id=film_id,
                    title_cn=title_cn,
                    title_en=title_en,
                    year=year,
                    duration=duration,
                    section=section,
                )

            end_time = start_time + duration
            screening_counter += 1
            screenings.append(Screening(
                screening_id=f"S{screening_counter:04d}",
                film=films[film_id],
                start_time=start_time,
                end_time=end_time,
                cinema=cinema,
                hall=hall,
                price=price,
                activity=activity,
                source_sheet="sheet1",
            ))

        return list(films.values()), screenings

    def _find_header(self, ws) -> tuple[Optional[int], dict[str, int]]:
        """扫描找到列头行，返回行号和列名->列索引映射"""
        for row_idx, row in enumerate(ws.iter_rows(max_row=10, values_only=True), start=1):
            row_vals = [str(c).strip() if c else "" for c in row]
            if "单元" in row_vals and "影片中文名" in row_vals:
                col_map = {v: i for i, v in enumerate(row_vals) if v}
                return row_idx, col_map
        return None, {}
