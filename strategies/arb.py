"""
套利策略 (Arbitrage)
检测市场间的不一致性，寻找无风险/低风险套利机会
"""
import numpy as np
from typing import Optional
from datetime import datetime

from strategies.base import BaseStrategy
from data.models import Signal


class ArbitrageStrategy(BaseStrategy):
    """
    套利策略
    
    核心逻辑：
    1. Yes/No 价格偏离 — Yes + No 应 ≈ 1.0，偏离即存套利空间
    2. 跨市场套利 — 相同事件的关联市场之间存在价格差异
    3. 订单簿套利 — 买卖价差过大时可以在中间挂单
    
    天气市场套利机会：
    - 同一事件的不同问法（如"温度 > 30°C" vs "温度 > 35°C"）
    - Yes 和 No 合约的价差偏离
    - 市场情绪导致的短期定价错误
    """
    
    def __init__(self, min_spread_profit: float = 0.015, lookback: int = 5):
        super().__init__(name="arbitrage")
        self.min_spread_profit = min_spread_profit
        self.lookback = lookback
        self.load_params()
    
    def load_params(self):
        try:
            from db.database import Database
            db = Database()
            params = db.get_strategy_params(self.name)
            if params:
                self.min_spread_profit = params.get("min_spread_profit", self.min_spread_profit)
                self.lookback = int(params.get("lookback", self.lookback))
        except Exception:
            pass
    
    def save_params(self):
        try:
            from db.database import Database
            db = Database()
            db.save_strategy_param(self.name, "min_spread_profit", self.min_spread_profit)
            db.save_strategy_param(self.name, "lookback", float(self.lookback))
        except Exception:
            pass
    
    def generate_signal(self, market: dict, history: list[dict],
                        orderbook: Optional[dict] = None) -> Optional[Signal]:
        yes_price = market.get("yes_price", 0)
        no_price = market.get("no_price", 0)
        
        # === 类型1: Yes/No 价差套利 ===
        total = yes_price + no_price
        deviation = total - 1.0
        
        if abs(deviation) > self.min_spread_profit:
            if deviation > 0:
                # 两者之和 > 1 → 同时卖出一对可获利
                # 这里只生成信号提示
                details = (
                    f"Yes+No 价差={deviation:.4f} (>{self.min_spread_profit}), "
                    f"可以同时卖出 Yes和No 锁定价差"
                )
                return self._make_signal(
                    market=market,
                    fair_value=1.0 - no_price,  # 从 No 推导的 No-implied Yes 价格
                    signal_type="sell",
                    confidence=min(abs(deviation) * 5, 0.9),
                    details=details,
                )
            else:
                # 两者之和 < 1 → 同时买入一对可获利
                details = (
                    f"Yes+No 价差={deviation:.4f} (<-{self.min_spread_profit}), "
                    f"可以同时买入 Yes和No 锁定利润"
                )
                return self._make_signal(
                    market=market,
                    fair_value=1.0 - no_price,
                    signal_type="buy",
                    confidence=min(abs(deviation) * 5, 0.9),
                    details=details,
                )
        
        # === 类型2: 订单簿不平衡套利 ===
        if orderbook and "imbalance" in orderbook:
            imbalance = orderbook["imbalance"]
            bid = market.get("bid_price")
            ask = market.get("ask_price")
            mid = market.get("mid_price")
            
            if bid and ask and mid:
                spread_pct = (ask - bid) / mid
                # 如果买单深度远大于卖单，但价格却没上涨，可能存在套利机会
                if imbalance > 0.5 and spread_pct < 0.01:
                    # 买压大、价差小 → 可能即将上涨
                    return self._make_signal(
                        market=market,
                        fair_value=ask * 1.005,  # 预期小幅上涨
                        signal_type="buy",
                        confidence=0.4,
                        details=f"订单簿不平衡={imbalance:.2f}, 买压大",
                    )
                elif imbalance < -0.5 and spread_pct < 0.01:
                    # 卖压大、价差小 → 可能即将下跌
                    return self._make_signal(
                        market=market,
                        fair_value=bid * 0.995,
                        signal_type="sell",
                        confidence=0.4,
                        details=f"订单簿不平衡={imbalance:.2f}, 卖压大",
                    )
        
        # === 类型3: 短期价格异常 ===
        if history and len(history) >= self.lookback:
            recent_prices = [float(h["p"]) for h in history[-self.lookback:]]
            price_range = max(recent_prices) - min(recent_prices)
            last_change = recent_prices[-1] - recent_prices[-2] if len(recent_prices) >= 2 else 0
            
            # 近期波动极小 → 价格可能被压制，关注突破
            if price_range < 0.01 and orderbook and "imbalance" in orderbook and abs(orderbook["imbalance"]) > 0.3:
                direction = "上涨" if orderbook["imbalance"] > 0 else "下跌"
                signal_type = "buy" if orderbook["imbalance"] > 0 else "sell"
                return self._make_signal(
                    market=market,
                    fair_value=recent_prices[-1] * (1.01 if orderbook["imbalance"] > 0 else 0.99),
                    signal_type=signal_type,
                    confidence=0.35,
                    details=f"窄幅波动({price_range:.3f}), 订单簿偏{direction}",
                )
        
        return None
