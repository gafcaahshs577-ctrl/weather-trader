"""
天气数据采集 — 从 Open-Meteo 获取天气预报
无需 API Key，免费使用
"""
import json
import time
import sqlite3
import urllib.request
import urllib.parse
import re
from datetime import datetime, timedelta
from typing import Optional
from pathlib import Path

# 关注的城市列表（城市名 → 经纬度 + 时区）
CITIES = {
    "new-york":         {"lat": 40.7128, "lon": -74.0060, "timezone": "America/New_York"},
    "london":           {"lat": 51.5074, "lon": -0.1278,  "timezone": "Europe/London"},
    "hong-kong":        {"lat": 22.3193, "lon": 114.1694, "timezone": "Asia/Hong_Kong"},
    "seoul":            {"lat": 37.5665, "lon": 126.9780, "timezone": "Asia/Seoul"},
    "shenzhen":         {"lat": 22.5431, "lon": 114.0579, "timezone": "Asia/Shanghai"},
    "paris":            {"lat": 48.8566, "lon": 2.3522,   "timezone": "Europe/Paris"},
    "tokyo":            {"lat": 35.6762, "lon": 139.6503, "timezone": "Asia/Tokyo"},
    "los-angeles":      {"lat": 34.0522, "lon": -118.2437,"timezone": "America/Los_Angeles"},
    "chicago":          {"lat": 41.8781, "lon": -87.6298, "timezone": "America/Chicago"},
    "central-park":     {"lat": 40.7829, "lon": -73.9654, "timezone": "America/New_York"},
    "beijing":          {"lat": 39.9042, "lon": 116.4074, "timezone": "Asia/Shanghai"},
    "mumbai":           {"lat": 19.0760, "lon": 72.8777,  "timezone": "Asia/Kolkata"},
    "sydney":           {"lat": -33.8688,"lon": 151.2093, "timezone": "Australia/Sydney"},
    "berlin":           {"lat": 52.5200, "lon": 13.4050,  "timezone": "Europe/Berlin"},
    "moscow":           {"lat": 55.7558, "lon": 37.6173,  "timezone": "Europe/Moscow"},
    "dubai":            {"lat": 25.2048, "lon": 55.2708,  "timezone": "Asia/Dubai"},
    "singapore":        {"lat": 1.3521,  "lon": 103.8198, "timezone": "Asia/Singapore"},
    "toronto":          {"lat": 43.6532, "lon": -79.3832, "timezone": "America/Toronto"},
    "san-francisco":    {"lat": 37.7749, "lon": -122.4194,"timezone": "America/Los_Angeles"},
    "miami":            {"lat": 25.7617, "lon": -80.1918, "timezone": "America/New_York"},
}


class WeatherForecastCollector:
    """天气预报采集器 — 使用 Open-Meteo 免费 API"""

    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            from config import DATA_DIR
            db_path = str(DATA_DIR / "weather_forecast.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """初始化天气预报数据库"""
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS weather_forecasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                forecast_date TEXT NOT NULL,
                temp_high REAL,
                temp_low REAL,
                precipitation_sum REAL,
                precipitation_prob_max REAL,
                humidity_mean REAL,
                wind_speed_max REAL,
                source TEXT DEFAULT 'open-meteo',
                collected_at INTEGER NOT NULL,
                UNIQUE(city, forecast_date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS weather_hourly (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city TEXT NOT NULL,
                time TEXT NOT NULL,
                temperature REAL,
                precipitation_prob REAL,
                precipitation REAL,
                humidity REAL,
                wind_speed REAL,
                collected_at INTEGER NOT NULL,
                UNIQUE(city, time)
            )
        """)
        conn.commit()
        conn.close()

    def _request(self, url: str) -> Optional[dict]:
        """发送 HTTP GET 请求"""
        req = urllib.request.Request(url, headers={"User-Agent": "weather-trader/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode())
        except Exception as e:
            print(f"  ⚠ Open-Meteo 请求失败: {e}")
            return None

    def fetch_forecast(self, city_key: str, city_info: dict) -> Optional[dict]:
        """获取单个城市的天气预报"""
        lat, lon = city_info["lat"], city_info["lon"]
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}"
            f"&hourly=temperature_2m,precipitation_probability,precipitation,relative_humidity_2m,wind_speed_10m"
            f"&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,"
            f"precipitation_probability_max,wind_speed_10m_max"
            f"&timezone={city_info['timezone']}"
            f"&forecast_days=3"
        )
        data = self._request(url)
        if not data:
            return None

        now_ts = int(time.time())
        conn = sqlite3.connect(self.db_path)

        # 保存每日预报
        daily = data.get("daily", {})
        if daily:
            dates = daily.get("time", [])
            for i in range(len(dates)):
                conn.execute(
                    """INSERT OR REPLACE INTO weather_forecasts
                       (city, forecast_date, temp_high, temp_low, precipitation_sum,
                        precipitation_prob_max, wind_speed_max, collected_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (city_key, dates[i],
                     daily.get("temperature_2m_max", [None])[i] if i < len(daily.get("temperature_2m_max", [])) else None,
                     daily.get("temperature_2m_min", [None])[i] if i < len(daily.get("temperature_2m_min", [])) else None,
                     daily.get("precipitation_sum", [None])[i] if i < len(daily.get("precipitation_sum", [])) else None,
                     daily.get("precipitation_probability_max", [None])[i] if i < len(daily.get("precipitation_probability_max", [])) else None,
                     daily.get("wind_speed_10m_max", [None])[i] if i < len(daily.get("wind_speed_10m_max", [])) else None,
                     now_ts)
                )

        # 保存逐小时预报
        hourly = data.get("hourly", {})
        if hourly:
            times = hourly.get("time", [])
            for i in range(len(times)):
                conn.execute(
                    """INSERT OR REPLACE INTO weather_hourly
                       (city, time, temperature, precipitation_prob, precipitation,
                        humidity, wind_speed, collected_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (city_key, times[i],
                     hourly.get("temperature_2m", [None])[i] if i < len(hourly.get("temperature_2m", [])) else None,
                     hourly.get("precipitation_probability", [None])[i] if i < len(hourly.get("precipitation_probability", [])) else None,
                     hourly.get("precipitation", [None])[i] if i < len(hourly.get("precipitation", [])) else None,
                     hourly.get("relative_humidity_2m", [None])[i] if i < len(hourly.get("relative_humidity_2m", [])) else None,
                     hourly.get("wind_speed_10m", [None])[i] if i < len(hourly.get("wind_speed_10m", [])) else None,
                     now_ts)
                )
        conn.commit()
        conn.close()
        return data

    def get_all_forecasts(self) -> dict:
        """获取所有城市的天气预报"""
        results = {}
        for city_key, info in CITIES.items():
            print(f"  🌤️  获取 {city_key} 天气预报...")
            data = self.fetch_forecast(city_key, info)
            if data:
                results[city_key] = data
            time.sleep(0.2)  # 礼貌限速
        print(f"  ✅ 已更新 {len(results)}/{len(CITIES)} 个城市的天气预报")
        return results

    def get_latest_forecast(self, city_key: str) -> Optional[dict]:
        """获取某个城市的最新预报摘要"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM weather_forecasts WHERE city = ? ORDER BY forecast_date LIMIT 3",
            (city_key,)
        ).fetchall()
        conn.close()
        if not rows:
            return None
        return {
            "city": city_key,
            "forecasts": [dict(r) for r in rows],
        }


class MarketWeatherMatcher:
    """将 Polymarket 市场问题与天气预报匹配"""

    # 城市名称映射（市场中的城市名 → 我们的城市key）
    CITY_ALIASES = {
        "new york": "new-york", "new york city": "new-york", "nyc": "new-york",
        "manhattan": "new-york", "brooklyn": "new-york",
        "london": "london", "hong kong": "hong-kong",
        "seoul": "seoul", "shenzhen": "shenzhen",
        "paris": "paris", "tokyo": "tokyo",
        "los angeles": "los-angeles", "la": "los-angeles",
        "chicago": "chicago",
        "central park": "central-park", "central park, ny": "central-park",
        "beijing": "beijing", "peking": "beijing",
        "mumbai": "mumbai", "bombay": "mumbai",
        "sydney": "sydney",
        "berlin": "berlin", "moscow": "moscow",
        "dubai": "dubai", "singapore": "singapore",
        "toronto": "toronto",
        "san francisco": "san-francisco", "sf": "san-francisco",
        "miami": "miami", "florida": "miami",
    }

    @staticmethod
    def extract_city(question: str) -> Optional[str]:
        """从市场问题中提取城市名"""
        q = question.lower()
        for alias, city_key in MarketWeatherMatcher.CITY_ALIASES.items():
            if alias in q:
                return city_key
        return None

    @staticmethod
    def extract_temperature_threshold(question: str) -> Optional[dict]:
        """
        从市场问题中提取温度阈值信息
        返回: {"value": 30, "unit": "c", "direction": "above|below|exact|range", "range_min": 28, "range_max": 32} 或 None
        """
        q = question.lower()
        result = {}

        # 匹配 "be X°C" 或 "be X°F" 或 "reach X°C"
        m = re.search(r'(?:be|reach|hit|exceed|above|below|at least|at most)\s*(\d+)\s*[°]?\s*([cf])', q)
        if m:
            result["value"] = float(m.group(1))
            result["unit"] = m.group(2).lower()

        # 匹配范围 "between X-Y°F"
        m = re.search(r'between\s*(\d+)\s*[-–]\s*(\d+)\s*[°]?\s*([cf])', q)
        if m:
            result["range_min"] = float(m.group(1))
            result["range_max"] = float(m.group(2))
            result["unit"] = m.group(3).lower()
            result["direction"] = "range"
            return result

        # 匹配 "X°C or higher/above" / "X°C or lower/below"
        m = re.search(r'(\d+)\s*[°]?\s*([cf])\s*(?:or\s+)?(higher|above|warmer|hotter)', q)
        if m:
            result["value"] = float(m.group(1))
            result["unit"] = m.group(2).lower()
            result["direction"] = "above"
            return result

        m = re.search(r'(\d+)\s*[°]?\s*([cf])\s*(?:or\s+)?(lower|colder|cooler|below)', q)
        if m:
            result["value"] = float(m.group(1))
            result["unit"] = m.group(2).lower()
            result["direction"] = "below"
            return result

        # 匹配 "be X°C" 但没方向（精确温度市场）
        if "value" in result:
            if "above" in q or "higher" in q:
                result["direction"] = "above"
            elif "below" in q or "lower" in q:
                result["direction"] = "below"
            else:
                result["direction"] = "exact"
            return result

        return None

    @staticmethod
    def extract_precipitation(question: str) -> Optional[dict]:
        """提取降水相关信息"""
        q = question.lower()
        result = {}

        if "rain" in q or "precipitation" in q:
            result["type"] = "rain"
        elif "snow" in q:
            result["type"] = "snow"

        if result:
            # 提取百分比阈值
            m = re.search(r'(\d+)\s*%', q)
            if m:
                result["threshold_pct"] = float(m.group(1))

            # 提取 mm 阈值
            m = re.search(r'(\d+\.?\d*)\s*mm', q)
            if m:
                result["threshold_mm"] = float(m.group(1))

            result["direction"] = "above" if any(w in q for w in ["above", "higher", "exceed", "at least"]) else "exact"

        return result if result else None

    @staticmethod
    def calculate_weather_deviation(market_question: str, city_key: str, db_path: str) -> Optional[float]:
        """
        计算天气预报与市场价格的偏差
        返回: 天气预报支持的"概率"值 (0-1)，或 None
        """
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row

        # 获取未来3天的预报
        rows = conn.execute(
            """SELECT * FROM weather_forecasts 
               WHERE city = ? ORDER BY forecast_date LIMIT 3""",
            (city_key,)
        ).fetchall()
        conn.close()

        if not rows:
            return None

        forecasts = [dict(r) for r in rows]
        max_temp = max(f["temp_high"] for f in forecasts if f["temp_high"] is not None)
        min_temp = min(f["temp_low"] for f in forecasts if f["temp_low"] is not None)
        max_precip_prob = max(f["precipitation_prob_max"] for f in forecasts if f["precipitation_prob_max"] is not None)

        # 提取温度阈值
        temp_info = MarketWeatherMatcher.extract_temperature_threshold(market_question)
        if temp_info and temp_info.get("value") is not None:
            threshold = temp_info["value"]
            # 如果是华氏度，转为摄氏度
            if temp_info.get("unit") == "f":
                threshold = (threshold - 32) * 5 / 9
                max_temp_c = max_temp
            else:
                max_temp_c = max_temp

            direction = temp_info.get("direction", "above")

            # 根据方向计算天气预报隐含概率
            if direction == "above":
                # 温度高于阈值的概率
                diff = max_temp_c - threshold
                if diff >= 3:
                    return 0.85  # 很可能
                elif diff >= 1:
                    return 0.65
                elif diff >= -1:
                    return 0.50
                elif diff >= -3:
                    return 0.30
                else:
                    return 0.10  # 不太可能
            elif direction == "below":
                diff = threshold - max_temp_c
                if diff >= 3:
                    return 0.85
                elif diff >= 1:
                    return 0.65
                elif diff >= -1:
                    return 0.50
                elif diff >= -3:
                    return 0.30
                else:
                    return 0.10
            elif direction == "range":
                if temp_info.get("range_min") and temp_info.get("range_max"):
                    lo, hi = temp_info["range_min"], temp_info["range_max"]
                    if temp_info.get("unit") == "f":
                        lo, hi = (lo-32)*5/9, (hi-32)*5/9
                    if lo <= max_temp_c <= hi:
                        return 0.70
                    elif abs(max_temp_c - lo) < 2 or abs(max_temp_c - hi) < 2:
                        return 0.50
                    else:
                        return 0.20
            elif direction == "exact":
                diff = abs(max_temp_c - threshold)
                if diff <= 1:
                    return 0.35
                elif diff <= 3:
                    return 0.20
                else:
                    return 0.05

        # 降水概率
        precip_info = MarketWeatherMatcher.extract_precipitation(market_question)
        if precip_info:
            if "rain" in precip_info.get("type", ""):
                return max_precip_prob / 100.0
            elif "snow" in precip_info.get("type", ""):
                # 降水概率作为雪的近似
                return max_precip_prob / 100.0 * 0.7

        return None
