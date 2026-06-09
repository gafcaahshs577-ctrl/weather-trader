"""
均值回归策略 (Mean Reversion)
基于假设：天气市场的价格会围绕历史均值波动，偏离后大概率回归
"""
import numpy as np
from typing import Optional
from datetime import datetime

from strategies.base import BaseStrategy
from data.models import Signal
from config import SIGNAL_THRESHOLDS


class MeanReversionStrategy(BaseStrategy):
    """
    均值回归策略
    
    核心逻辑：
    1. 计算过去 N 个周期的滚动均值和标准差
    2. 当价格偏离均值超过 K 个标准差时，认为存在回归机会
    3. 价格远低于均值 → 买入信号（市场过于悲观）
    4. 价格远高于均值 → 卖出信号（市场过于乐观）
    
    天气市场特别适合该策略，因为：
    - 天气预报本身有波动，但趋势不会长期偏离
    - 短期极端天气事件会导致价格剧烈波动后回归
    """
    
    def __init__(self, window: int = 20, std_multiplier: float = 1.5):
        super().__init__(name="mean_reversion")
        self.window = window
        self.std_multiplier = std_multiplier
        self.load_params()
    
    def load_params(self):
        """从数据库加载策略参数（如果可用）"""
        try:
            from db.database import Database
            db = Database()
            params = db.get_strategy_params(self.name)
            if params:
                self.window = int(params.get("window", self.window))
                self.std_multiplier = params.get("std_multiplier", self.std_multiplier)
                print(f"  📥 加载均值回归参数: window={self.window}, std_mult={self.std_multiplier:.2f}")
        except Exception:
            pass  # 使用默认参数
    
    def save_params(self):
        """保存策略参数到数据库"""
        try:
            from db.database import Database
            db = Database()
            db.save_strategy_param(self.name, "window", float(self.window))
            db.save_strategy_param(self.name, "std_multiplier", self.std_multiplier)
        except Exception:
            pass
    
    def generate_signal(self, market: dict, history: list[dict], 
                        orderbook: Optional[dict] = None) -> Optional[Signal]:
        current_price = market.get("yes_price", 0)
        
        if not history or len(history) < self.window:
            return None  # 数据不足，无法生成信号
        
        # 提取价格序列
        prices = np.array([float(h["p"]) for h in history[-self.window:]])
        
        # 计算滚动统计量
        mean_price = np.mean(prices)
        std_price = np.std(prices)
        
        if std_price < 0.001:
            return None  # 价格没有波动
        
        # Z-score: 当前价格偏离均值的标准差倍数
        z_score = (current_price - mean_price) / std_price
        
        # 信号置信度: z-score 越大（偏离越多）置信度越高
        abs_z = abs(z_score)
        confidence = min(abs_z / (self.std_multiplier * 2), 0.95)
        
        # 方向判断
        # z_score 为负 → 价格低于均值 → 买入机会
        # z_score 为正 → 价格高于均值 → 卖出机会
        if z_score < -self.std_multiplier:
            signal_type = "strong_buy" if z_score < -self.std_multiplier * 2 else "buy"
        elif z_score > self.std_multiplier:
            signal_type = "strong_sell" if z_score > self.std_multiplier * 2 else "sell"
        else:
            return None  # 在合理范围内，无信号
        
        # 使用滚动均值为公允价值
        fair_value = mean_price
        
        details = (
            f"均值={mean_price:.3f}, 标准差={std_price:.3f}, "
            f"Z-score={z_score:.2f}, 窗口={self.window}"
        )
        
        return self._make_signal(
            market=market,
            fair_value=fair_value,
            signal_type=signal_type,
            confidence=confidence,
            details=details,
        )
