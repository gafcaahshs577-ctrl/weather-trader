"""
趋势跟踪策略 (Trend Following)
基于假设：天气市场的价格趋势会持续一段时间
"""
import numpy as np
from typing import Optional
from datetime import datetime

from strategies.base import BaseStrategy
from data.models import Signal


class TrendFollowingStrategy(BaseStrategy):
    """
    趋势跟踪策略
    
    核心逻辑：
    1. 使用 EMA（指数移动平均）的快慢交叉判断趋势
    2. 快线上穿慢线 → 上涨趋势 → 买入
    3. 快线下穿慢线 → 下跌趋势 → 卖出
    4. 结合 RSI 避免在超买/超卖区追涨杀跌
    
    天气市场的适用性：
    - 某些天气事件（如飓风）影响持续数天
    - 市场情绪会跟随天气预报更新而持续变化
    """
    
    def __init__(self, fast_period: int = 7, slow_period: int = 25, rsi_period: int = 14):
        super().__init__(name="trend_following")
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.rsi_period = rsi_period
        self.load_params()
    
    def load_params(self):
        try:
            from db.database import Database
            db = Database()
            params = db.get_strategy_params(self.name)
            if params:
                self.fast_period = int(params.get("fast_period", self.fast_period))
                self.slow_period = int(params.get("slow_period", self.slow_period))
                self.rsi_period = int(params.get("rsi_period", self.rsi_period))
        except Exception:
            pass
    
    def save_params(self):
        try:
            from db.database import Database
            db = Database()
            db.save_strategy_param(self.name, "fast_period", float(self.fast_period))
            db.save_strategy_param(self.name, "slow_period", float(self.slow_period))
            db.save_strategy_param(self.name, "rsi_period", float(self.rsi_period))
        except Exception:
            pass
    
    @staticmethod
    def _ema(prices: np.ndarray, period: int) -> np.ndarray:
        """指数移动平均"""
        alpha = 2.0 / (period + 1)
        ema = np.zeros_like(prices)
        ema[0] = prices[0]
        for i in range(1, len(prices)):
            ema[i] = alpha * prices[i] + (1 - alpha) * ema[i - 1]
        return ema
    
    @staticmethod
    def _rsi(prices: np.ndarray, period: int = 14) -> float:
        """计算 RSI"""
        deltas = np.diff(prices)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        avg_gain = np.mean(gains[-period:]) if len(gains) >= period else np.mean(gains)
        avg_loss = np.mean(losses[-period:]) if len(losses) >= period else np.mean(losses)
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))
    
    @staticmethod
    def _atr(prices: np.ndarray, period: int = 14) -> float:
        """平均真实波幅（简化版）"""
        if len(prices) < 2:
            return 0.0
        ranges = np.abs(np.diff(prices))
        return float(np.mean(ranges[-min(period, len(ranges)):])) if len(ranges) > 0 else 0.0
    
    def generate_signal(self, market: dict, history: list[dict],
                        orderbook: Optional[dict] = None) -> Optional[Signal]:
        current_price = market.get("yes_price", 0)
        
        if not history or len(history) < self.slow_period + 5:
            return None  # 数据不足
        
        prices = np.array([float(h["p"]) for h in history])
        
        # 计算 EMA
        fast_ema = self._ema(prices, self.fast_period)[-1]
        slow_ema = self._ema(prices, self.slow_period)[-1]
        prev_fast_ema = self._ema(prices[:-1], self.fast_period)[-1] if len(prices) > self.fast_period + 1 else fast_ema
        prev_slow_ema = self._ema(prices[:-1], self.slow_period)[-1] if len(prices) > self.slow_period + 1 else slow_ema
        
        # 计算 RSI
        rsi = self._rsi(prices, self.rsi_period)
        
        # 计算 ATR（趋势强度）
        atr = self._atr(prices, 14)
        trend_strength = abs(fast_ema - slow_ema) / (atr + 0.001)
        
        # 趋势交叉检测
        fast_above_slow = fast_ema > slow_ema
        prev_fast_above_slow = prev_fast_ema > prev_slow_ema
        
        # 信号逻辑
        if fast_above_slow and not prev_fast_above_slow and rsi < 70:
            # 金叉 + 非超买 → 买入
            signal_type = "strong_buy" if trend_strength > 2 else "buy"
            fair_value = fast_ema  # 趋势跟踪者认为快线是公允价值
        elif not fast_above_slow and prev_fast_above_slow and rsi > 30:
            # 死叉 + 非超卖 → 卖出
            signal_type = "strong_sell" if trend_strength > 2 else "sell"
            fair_value = slow_ema
        elif fast_above_slow and current_price > fast_ema * 1.02 and rsi > 70:
            # 上涨趋势中超买 → 谨慎卖出/止盈
            signal_type = "sell"
            fair_value = fast_ema
        elif not fast_above_slow and current_price < fast_ema * 0.98 and rsi < 30:
            # 下跌趋势中超卖 → 考虑买入
            signal_type = "buy"
            fair_value = fast_ema
        else:
            return None  # 无明确信号
        
        confidence = min(trend_strength * 0.3, 0.9)
        
        details = (
            f"快EMA={fast_ema:.3f}, 慢EMA={slow_ema:.3f}, "
            f"RSI={rsi:.1f}, ATR={atr:.4f}, 趋势强度={trend_strength:.2f}"
        )
        
        return self._make_signal(
            market=market,
            fair_value=fair_value,
            signal_type=signal_type,
            confidence=confidence,
            details=details,
        )
