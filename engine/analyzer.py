"""
增强型分析器 — 结合技术分析 + 天气预报偏差 + 订单簿深度
生成多维度的交易信号
"""
import json
import time
import sqlite3
import statistics
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    STRATEGY, PRICE_HISTORY_DB, SIGNALS_LOG_FILE, STRATEGY_PARAMS_FILE,
    CITIES, MARKET_CACHE_FILE, DATA_DIR,
)


class EnhancedWeatherAnalyzer:
    """增强型天气市场价格分析器"""

    def __init__(self, collector=None):
        self.collector = collector
        self.strategy = dict(STRATEGY)
        self._load_strategy_params()
        self.weather_db = str(DATA_DIR / "weather_forecast.db")

    def _load_strategy_params(self):
        try:
            with open(STRATEGY_PARAMS_FILE) as f:
                loaded = json.load(f)
                self.strategy.update(loaded)
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    def save_strategy_params(self):
        with open(STRATEGY_PARAMS_FILE, "w") as f:
            json.dump(self.strategy, f, indent=2)

    def analyze_market(self, market: dict) -> Optional[dict]:
        """
        全面分析单个市场，返回交易信号
        信号类型: 'buy_yes', 'buy_no', 'hold', 'exit'
        """
        try:
            current_price = market.get("current_price") or market.get("midpoint") or market.get("yes_price", 0)
            if current_price is None or current_price == 0:
                current_price = market.get("no_price", 0)
                if current_price == 0:
                    return None

            question = market.get("question", "")
            condition_id = market.get("conditionId", "") or market.get("condition_id", "")
            slug = market.get("slug", "")

            # 多维信号分析
            signals = []
            
            # 1. 价格动量分析
            momentum = self._analyze_momentum(market, condition_id, slug)
            if momentum:
                signals.append(momentum)

            # 2. 天气预报偏差分析（核心特色）
            weather = self._analyze_weather_deviation(market, question)
            if weather:
                signals.append(weather)

            # 3. 订单簿深度分析
            depth = self._analyze_orderbook_depth(market)
            if depth:
                signals.append(depth)

            # 4. 市场结构分析
            structure = self._analyze_market_structure(market)
            if structure:
                signals.append(structure)

            # 5. 多时间框架趋势分析
            trend = self._analyze_multi_timeframe(market, slug)
            if trend:
                signals.append(trend)

            if not signals:
                return None

            # 加权综合评分
            total_weight = 0
            buy_yes_score = 0.0
            buy_no_score = 0.0
            confidence_sum = 0.0

            for s in signals:
                w = s.get("weight", 1.0)
                total_weight += w
                buy_yes_score += s.get("buy_yes", 0) * w
                buy_no_score += s.get("buy_no", 0) * w
                confidence_sum += s.get("confidence", 0) * w

            avg_confidence = confidence_sum / total_weight if total_weight > 0 else 0

            # 分类信号
            signal_type = "hold"
            if buy_yes_score > buy_no_score and buy_yes_score >= 2:
                signal_type = "buy_yes"
            elif buy_no_score > buy_yes_score and buy_no_score >= 2:
                signal_type = "buy_no"

            # 信号强度
            signal_strength = abs(buy_yes_score - buy_no_score)

            result = {
                "timestamp": int(time.time()),
                "datetime": datetime.now(timezone.utc).isoformat(),
                "condition_id": condition_id,
                "market_slug": slug,
                "market_question": question,
                "current_price": current_price,
                "signal_type": signal_type,
                "signal_strength": signal_strength,
                "confidence": round(avg_confidence, 3),
                "buy_yes_score": buy_yes_score,
                "buy_no_score": buy_no_score,
                "details": {
                    f"s{i+1}_{s.get('name','unknown')}": {k: v for k, v in s.items() if k not in ('name', 'weight')}
                    for i, s in enumerate(signals)
                },
                "sub_signals": len(signals),
                "strategy_params": dict(self.strategy),
            }

            self._log_signal(result)
            return result

        except Exception as e:
            print(f"  [错误] 分析市场失败: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _analyze_momentum(self, market: dict, condition_id: str, slug: str) -> Optional[dict]:
        """价格动量+RSI分析"""
        history = market.get("price_history", [])
        if not history and slug:
            # 尝试从数据库加载
            try:
                conn = sqlite3.connect(str(PRICE_HISTORY_DB) if 'PRICE_HISTORY_DB' in dir() else str(DATA_DIR / "price_history.db"))
                cursor = conn.execute(
                    "SELECT timestamp, price FROM price_history WHERE condition_id = ? ORDER BY timestamp",
                    (condition_id,)
                )
                history = [{"t": r[0], "p": r[1]} for r in cursor.fetchall()]
                conn.close()
            except:
                pass

        result = {"name": "momentum", "buy_yes": 0, "buy_no": 0, "confidence": 0, "weight": 1.0}
        current_price = market.get("current_price") or market.get("yes_price", 0)
        if not current_price:
            return None

        if len(history) < 5:
            return result if result["confidence"] > 0 else None

        prices = [float(pt["p"]) for pt in history[-30:] if isinstance(pt, dict)]
        if len(prices) < 5:
            return None

        current = prices[-1]

        # 短期均线
        if len(prices) >= 5:
            sma_5 = statistics.mean(prices[-5:])
            sma_20 = statistics.mean(prices[-20:]) if len(prices) >= 20 else statistics.mean(prices)

            # SMA 交叉
            if sma_5 > sma_20 * 1.02 and current >= sma_5:
                result["buy_yes"] += 1
                result["confidence"] += 0.25
                result["weight"] += 0.2
            elif sma_5 < sma_20 * 0.98 and current <= sma_5:
                result["buy_no"] += 1
                result["confidence"] += 0.25
                result["weight"] += 0.2

        # RSI 计算
        if len(prices) >= 14:
            gains, losses = [], []
            for i in range(1, len(prices)):
                diff = prices[i] - prices[i-1]
                gains.append(diff if diff > 0 else 0)
                losses.append(-diff if diff < 0 else 0)
            avg_gain = statistics.mean(gains[-14:])
            avg_loss = statistics.mean(losses[-14:])
            if avg_loss > 0:
                rs = avg_gain / avg_loss
                rsi = 100 - (100 / (1 + rs))
                if rsi < 30:  # 超卖 → 买 Yes
                    result["buy_yes"] += 1.5
                    result["confidence"] += 0.3
                elif rsi > 70:  # 超买 → 买 No
                    result["buy_no"] += 1.5
                    result["confidence"] += 0.3

        # 波动率
        if len(prices) >= 10:
            recent = prices[-10:]
            volatility = statistics.stdev(recent) / statistics.mean(recent) if statistics.mean(recent) > 0 else 0
            if volatility > 0.15:
                result["confidence"] += 0.1

        # 极端价格反转信号
        if current < 0.05:  # 价格接近0，大概率会反弹
            result["buy_yes"] += 1
            result["confidence"] += 0.15
        elif current > 0.95:  # 价格接近1，大概率会回落
            result["buy_no"] += 1
            result["confidence"] += 0.15

        if result["confidence"] == 0:
            return None
        return result

    def _analyze_weather_deviation(self, market: dict, question: str) -> Optional[dict]:
        """天气预报偏差分析 - 核心策略"""
        result = {"name": "weather", "buy_yes": 0, "buy_no": 0, "confidence": 0, "weight": 1.5}
        current_price = market.get("current_price") or market.get("yes_price", 0)

        # 提取城市
        from data.weather import MarketWeatherMatcher
        city_key = MarketWeatherMatcher.extract_city(question)
        if not city_key:
            return None

        # 计算天气预报隐含概率
        fair_prob = MarketWeatherMatcher.calculate_weather_deviation(
            question, city_key, self.weather_db
        )
        if fair_prob is None:
            return None

        # 偏差分析
        deviation = fair_prob - current_price
        
        # 偏差阈值
        threshold = self.strategy.get("deviation_threshold", 0.10)
        
        if deviation > threshold:
            # 市场低估了实际概率 → 买 Yes
            result["buy_yes"] += 2
            result["confidence"] = min(abs(deviation) * 1.5, 0.9)
            result["weight"] = 2.0
        elif deviation < -threshold:
            # 市场高估了实际概率 → 买 No
            result["buy_no"] += 2
            result["confidence"] = min(abs(deviation) * 1.5, 0.9)
            result["weight"] = 2.0
        else:
            # 偏差较小，但天气预报仍有参考价值
            result["confidence"] = abs(deviation) * 0.5
            result["weight"] = 0.5

        result["fair_probability"] = round(fair_prob, 3)
        result["deviation"] = round(deviation, 3)
        result["city"] = city_key

        return result

    def _analyze_orderbook_depth(self, market: dict) -> Optional[dict]:
        """订单簿深度分析"""
        result = {"name": "orderbook", "buy_yes": 0, "buy_no": 0, "confidence": 0, "weight": 0.8}
        book = market.get("orderbook")
        if not book:
            return None

        bids = book.get("bids", [])
        asks = book.get("asks", [])
        if not bids or not asks:
            return None

        try:
            bid_depth = sum(float(b.get("size", b.get("price", 0))) for b in bids[:10])
            ask_depth = sum(float(a.get("size", a.get("price", 0))) for a in asks[:10])

            if bid_depth > ask_depth * 1.5:
                result["buy_yes"] += 1
                result["confidence"] = 0.15
            elif ask_depth > bid_depth * 1.5:
                result["buy_no"] += 1
                result["confidence"] = 0.15

            # 大单检测
            if bids and float(bids[0].get("size", 0)) > 10000:
                result["buy_yes"] += 0.5
                result["confidence"] += 0.1
            if asks and float(asks[0].get("size", 0)) > 10000:
                result["buy_no"] += 0.5
                result["confidence"] += 0.1
        except:
            pass

        if result["confidence"] == 0:
            return None
        return result

    def _analyze_market_structure(self, market: dict) -> Optional[dict]:
        """市场结构分析"""
        result = {"name": "structure", "buy_yes": 0, "buy_no": 0, "confidence": 0, "weight": 0.5}
        spread = market.get("spread", 1)
        volume = float(market.get("volume", 0) or 0)
        event_volume = float(market.get("_event_volume", 0) or 0)

        if spread > self.strategy.get("max_spread", 0.05):
            return None  # 价差太大，不交易

        total_vol = max(volume, event_volume)
        if total_vol < self.strategy.get("min_volume_usdc", 1000):
            return None

        if total_vol > 50000:
            result["confidence"] = 0.15

        # 到期时间分析
        end_date = market.get("endDate", "")
        if end_date:
            try:
                end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                now = datetime.now(timezone.utc)
                hours_left = (end - now).total_seconds() / 3600
                if 1 < hours_left < 48:
                    result["confidence"] += 0.15
                    result["weight"] = 1.2  # 临近到期权重增加
            except:
                pass

        if result["confidence"] == 0:
            return None
        return result

    def _analyze_multi_timeframe(self, market: dict, slug: str) -> Optional[dict]:
        """多时间框架趋势分析"""
        result = {"name": "multi_tf", "buy_yes": 0, "buy_no": 0, "confidence": 0, "weight": 0.7}
        current_price = market.get("current_price") or market.get("yes_price", 0)
        if not current_price or current_price == 0:
            return None

        history = market.get("price_history", [])
        if not history or len(history) < 10:
            return None

        prices = [float(pt["p"]) for pt in history]

        # 短、中、长三个时间框架
        if len(prices) >= 5:
            short_trend = prices[-1] - prices[-5]
            short_pct = short_trend / prices[-5] if prices[-5] > 0 else 0
        else:
            short_pct = 0

        if len(prices) >= 15:
            mid_trend = prices[-1] - prices[-15]
            mid_pct = mid_trend / prices[-15] if prices[-15] > 0 else 0
        else:
            mid_pct = 0

        if len(prices) >= 30:
            long_trend = prices[-1] - prices[-30]
            long_pct = long_trend / prices[-30] if prices[-30] > 0 else 0
        else:
            long_pct = 0

        # 趋势一致性评分
        trends = [short_pct, mid_pct, long_pct]
        positive = sum(1 for t in trends if t > 0)
        negative = sum(1 for t in trends if t < 0)

        if positive >= 2:  # 多数时间框架看涨
            result["buy_yes"] += 1
            result["confidence"] = abs(short_pct) * 0.5 + 0.1
        elif negative >= 2:  # 多数时间框架看跌
            result["buy_no"] += 1
            result["confidence"] = abs(short_pct) * 0.5 + 0.1

        # 趋势强度
        avg_trend = abs(statistics.mean(trends)) if trends else 0
        if avg_trend > 0.05:
            result["weight"] += 0.3

        if result["confidence"] == 0:
            return None
        return result

    def _log_signal(self, signal: dict):
        try:
            with open(SIGNALS_LOG_FILE, "a") as f:
                f.write(json.dumps(signal) + "\n")
        except Exception:
            pass

    def load_signal_history(self, limit: int = 100) -> list:
        signals = []
        try:
            with open(SIGNALS_LOG_FILE) as f:
                for line in f:
                    line = line.strip()
                    if line:
                        signals.append(json.loads(line))
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        return signals[-limit:]

    def get_strategy_performance(self) -> dict:
        signals = self.load_signal_history(500)
        if not signals:
            return {"total_signals": 0}

        buy_yes = [s for s in signals if s.get("signal_type") == "buy_yes"]
        buy_no = [s for s in signals if s.get("signal_type") == "buy_no"]
        confs = [s.get("confidence", 0) for s in signals]

        return {
            "total_signals": len(signals),
            "buy_yes_signals": len(buy_yes),
            "buy_no_signals": len(buy_no),
            "avg_confidence": statistics.mean(confs) if confs else 0,
            "high_confidence": len([c for c in confs if c > 0.5]),
        }
