"""
策略基类 — 所有量化策略的抽象接口
"""
from abc import ABC, abstractmethod
from typing import Optional
from datetime import datetime

from data.models import Signal


class BaseStrategy(ABC):
    """所有交易策略的基类"""
    
    def __init__(self, name: str = ""):
        self.name = name or self.__class__.__name__
        self.params = {}
        self.load_params()
    
    @abstractmethod
    def generate_signal(self, market: dict, history: list[dict], orderbook: Optional[dict] = None) -> Optional[Signal]:
        """
        从市场数据生成交易信号
        
        Args:
            market: 市场信息字典 (yes_price, question, slug, ...)
            history: 价格历史列表 [{"t": timestamp, "p": price}, ...]
            orderbook: 订单簿数据（可选）
            
        Returns:
            Signal 对象或 None（无信号时）
        """
        pass
    
    def load_params(self):
        """加载策略参数（由子类实现）"""
        pass
    
    def save_params(self):
        """保存策略参数（由子类实现）"""
        pass
    
    def get_param(self, name: str, default: float = 0.0) -> float:
        """获取策略参数"""
        return self.params.get(name, default)
    
    def set_param(self, name: str, value: float):
        """设置策略参数"""
        self.params[name] = value
    
    def _make_signal(self, market: dict, fair_value: float, signal_type: str, 
                     confidence: float, details: str = "") -> Signal:
        """创建交易信号"""
        current_price = market.get("yes_price", 0)
        deviation = (current_price - fair_value) / fair_value if fair_value > 0 else 0
        
        return Signal(
            timestamp=datetime.utcnow().isoformat(),
            market_slug=market.get("slug", ""),
            market_question=market.get("question", ""),
            current_price=current_price,
            fair_value=fair_value,
            deviation_pct=deviation,
            signal_type=signal_type,
            confidence=min(confidence, 1.0),
            strategy=self.name,
            details=details,
        )
    
    def _classify_deviation(self, deviation_pct: float, thresholds: dict = None) -> str:
        """
        根据偏差值分类信号类型
        
        Args:
            deviation_pct: 偏差百分比（正=价格高于公允价值→卖出，负=价格低于公允价值→买入）
            thresholds: 自定义阈值，默认为 config 中的 SIGNAL_THRESHOLDS
        """
        from config import SIGNAL_THRESHOLDS as default_th
        t = thresholds or default_th
        
        if deviation_pct > t["strong_buy"]:
            return "strong_sell"  # 价格远高于公允价值 → 强烈卖出
        elif deviation_pct > t["buy"]:
            return "sell"          # 价格高于公允价值 → 卖出
        elif deviation_pct < t["strong_sell"]:
            return "strong_buy"    # 价格远低于公允价值 → 强烈买入
        elif deviation_pct < t["sell"]:
            return "buy"           # 价格低于公允价值 → 买入
        else:
            return "hold"
