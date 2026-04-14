"""高德地图 API 通勤查询（含本地缓存）

策略：使用工作日晚高峰时间（周五 18:30）查询，保证通勤时间估算最保守。
高德 transit API 支持 departure_time 参数（Unix 时间戳）来模拟特定时刻出行。
"""
from __future__ import annotations
import json
import os
import time as time_module
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import requests
from .base import BaseCommuteProvider

GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"
TRANSIT_URL = "https://restapi.amap.com/v3/direction/transit/integrated"
DRIVING_URL = "https://restapi.amap.com/v3/direction/driving"
BICYCLING_URL = "https://restapi.amap.com/v4/direction/bicycling"
WALKING_URL = "https://restapi.amap.com/v3/direction/walking"

CACHE_FILE = Path(__file__).parent.parent.parent.parent.parent / ".amap_cache.json"

# 工作日晚高峰参考时间：取最近一个周五 18:30（北京时间）的 Unix 时间戳
# 2026-04-10 周五 18:30 CST = UTC+8
PEAK_HOUR_TIMESTAMP = int(datetime(2026, 4, 10, 18, 30, 0,
                                    tzinfo=timezone.utc).timestamp()) - 8 * 3600


class AmapCommuteProvider(BaseCommuteProvider):
    """通过高德地图 API 查询真实通勤时间（公共交通，晚高峰场景）"""

    def __init__(self, api_key: Optional[str] = None, city: str = "北京"):
        self.api_key = api_key or os.environ.get("AMAP_API_KEY", "")
        self.city = city
        self._cache = self._load_cache()

    # ------------------------------------------------------------------ #
    # Public                                                               #
    # ------------------------------------------------------------------ #

    def get_commute_minutes(self, from_cinema: str, to_cinema: str, transport_mode: str = "transit") -> Optional[int]:
        if from_cinema == to_cinema:
            return 0
        cache_key = f"{from_cinema}||{to_cinema}||{transport_mode}"
        if cache_key in self._cache.get("commute", {}):
            return self._cache["commute"][cache_key]
        # 兼容旧缓存（无 mode 后缀）
        if transport_mode == "transit":
            old_key = f"{from_cinema}||{to_cinema}"
            if old_key in self._cache.get("commute", {}):
                return self._cache["commute"][old_key]

        from_coord = self._geocode(from_cinema)
        to_coord = self._geocode(to_cinema)
        if not from_coord or not to_coord:
            return None

        dispatch = {
            "transit": self._transit_time_peak,
            "driving": self._driving_time,
            "bicycling": self._bicycling_time,
            "walking": self._walking_time,
        }
        query_fn = dispatch.get(transport_mode, self._transit_time_peak)
        minutes = query_fn(from_coord, to_coord)
        if minutes is not None:
            self._cache.setdefault("commute", {})[cache_key] = minutes
            self._save_cache()
        return minutes

    # ------------------------------------------------------------------ #
    # Internal                                                             #
    # ------------------------------------------------------------------ #

    def _geocode(self, name: str) -> Optional[str]:
        """返回 'lng,lat' 字符串"""
        if name in self._cache.get("geocode", {}):
            return self._cache["geocode"][name]

        try:
            resp = requests.get(GEOCODE_URL, params={
                "key": self.api_key,
                "address": name,
                "city": self.city,
            }, timeout=10)
            data = resp.json()
            if data.get("status") == "1" and data.get("geocodes"):
                loc = data["geocodes"][0]["location"]
                self._cache.setdefault("geocode", {})[name] = loc
                self._save_cache()
                time_module.sleep(0.2)
                return loc
        except Exception as e:
            print(f"⚠️  地理编码失败 [{name}]: {e}")
        return None

    def _transit_time_peak(self, origin: str, destination: str) -> Optional[int]:
        """
        查询工作日晚高峰（周五18:30）公共交通时间。
        使用 departure_time 参数让高德在高峰时段规划路线，结果更保守。
        取"最快捷"策略（strategy=0）的结果。
        """
        try:
            resp = requests.get(TRANSIT_URL, params={
                "key": self.api_key,
                "origin": origin,
                "destination": destination,
                "city": "010",            # 北京区号
                "cityd": "010",
                "strategy": 0,            # 最快捷
                "departure_time": PEAK_HOUR_TIMESTAMP,
            }, timeout=10)
            data = resp.json()
            if data.get("status") == "1":
                routes = data.get("route", {}).get("transits", [])
                if routes:
                    duration_sec = int(routes[0].get("duration", 0))
                    time_module.sleep(0.2)
                    return max(1, round(duration_sec / 60))
        except Exception as e:
            print(f"⚠️  公交路径规划失败 [{origin} → {destination}]: {e}")
        return None

    def _driving_time(self, origin: str, destination: str) -> Optional[int]:
        """查询驾车时间（周五晚高峰）"""
        try:
            resp = requests.get(DRIVING_URL, params={
                "key": self.api_key,
                "origin": origin,
                "destination": destination,
                "strategy": 2,            # 距离最短（避免绕路）
                "departure_time": PEAK_HOUR_TIMESTAMP,
            }, timeout=10)
            data = resp.json()
            if data.get("status") == "1":
                paths = data.get("route", {}).get("paths", [])
                if paths:
                    duration_sec = int(paths[0].get("duration", 0))
                    time_module.sleep(0.2)
                    return max(1, round(duration_sec / 60))
        except Exception as e:
            print(f"⚠️  驾车路径规划失败 [{origin} → {destination}]: {e}")
        return None

    def _bicycling_time(self, origin: str, destination: str) -> Optional[int]:
        """查询骑行时间"""
        try:
            resp = requests.get(BICYCLING_URL, params={
                "key": self.api_key,
                "origin": origin,
                "destination": destination,
            }, timeout=10)
            data = resp.json()
            if str(data.get("errcode", 0)) == "0":
                paths = data.get("data", {}).get("paths", [])
                if paths:
                    duration_sec = int(paths[0].get("duration", 0))
                    time_module.sleep(0.2)
                    return max(1, round(duration_sec / 60))
        except Exception as e:
            print(f"⚠️  骑行路径规划失败 [{origin} → {destination}]: {e}")
        return None

    def _walking_time(self, origin: str, destination: str) -> Optional[int]:
        """查询步行时间"""
        try:
            resp = requests.get(WALKING_URL, params={
                "key": self.api_key,
                "origin": origin,
                "destination": destination,
            }, timeout=10)
            data = resp.json()
            if data.get("status") == "1":
                paths = data.get("route", {}).get("paths", [])
                if paths:
                    duration_sec = int(paths[0].get("duration", 0))
                    time_module.sleep(0.2)
                    return max(1, round(duration_sec / 60))
        except Exception as e:
            print(f"⚠️  步行路径规划失败 [{origin} → {destination}]: {e}")
        return None

    def _load_cache(self) -> dict:
        if CACHE_FILE.exists():
            try:
                return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _save_cache(self):
        CACHE_FILE.write_text(
            json.dumps(self._cache, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
