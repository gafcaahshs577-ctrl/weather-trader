"""
数据模型 — Polymarket 天气市场数据对象
"""
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional
import json


@dataclass
class WeatherMarket:
    """天气预测市场"""
    market_id: str
    question: str
    slug: str
    condition_id: str
    yes_token_id: str
    no_token_id: str
    yes_price: float
    no_price: float
    volume: float
    liquidity: float
    open_interest: float
    event_title: str
    event_slug: str
    event_id: str
    end_date: Optional[str] = None
    active: bool = True
    closed: bool = False
    last_updated: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    
    @property
    def probability(self) -> float:
        """当前 Yes 概率（价格）"""
        return self.yes_price
    
    @property
    def spread(self) -> float:
        """Yes/No 价差 = 1 - (yes + no)，接近0表示效率高"""
        return abs(1.0 - (self.yes_price + self.no_price))
    
    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PricePoint:
    """价格历史数据点"""
    timestamp: int  # unix timestamp
    price: float    # 0.0 - 1.0
    datetime_str: str = ""
    
    def __post_init__(self):
        if not self.datetime_str:
            self.datetime_str = datetime.fromtimestamp(self.timestamp).strftime("%Y-%m-%d %H:%M")


@dataclass
class OrderBookLevel:
    """订单簿一级"""
    price: float
    size: float


@dataclass
class OrderBook:
    """订单簿快照"""
    token_id: str
    bids: list[OrderBookLevel]
    asks: list[OrderBookLevel]
    last_trade_price: Optional[float] = None
    spread: Optional[float] = None
    mid_price: Optional[float] = None
    
    @property
    def best_bid(self) -> Optional[float]:
        return self.bids[0].price if self.bids else None
    
    @property
    def best_ask(self) -> Optional[float]:
        return self.asks[0].price if self.asks else None
    
    @property
    def market_imbalance(self) -> Optional[float]:
        """订单簿不平衡度 — 正值表示买压，负值表示卖压"""
        if not self.bids or not self.asks:
            return None
        total_bid_size = sum(b.size for b in self.bids[:5])
        total_ask_size = sum(a.size for a in self.asks[:5])
        if total_bid_size + total_ask_size == 0:
            return 0.0
        return (total_bid_size - total_ask_size) / (total_bid_size + total_ask_size)


@dataclass
class Trade:
    """成交记录"""
    side: str  # BUY / SELL
    price: float
    size: float
    outcome: str  # Yes / No
    timestamp: int
    transaction_hash: str = ""


@dataclass
class Signal:
    """交易信号"""
    timestamp: str
    market_slug: str
    market_question: str
    current_price: float
    fair_value: float
    deviation_pct: float
    signal_type: str  # strong_buy, buy, hold, sell, strong_sell
    confidence: float  # 0.0 - 1.0
    strategy: str
    details: str = ""
    
    @property
    def action(self) -> str:
        if self.signal_type in ("strong_buy", "buy"):
            return "BUY"
        elif self.signal_type in ("strong_sell", "sell"):
            return "SELL"
        return "HOLD"


@dataclass
class TradeLog:
    """交易日志（用于回测和绩效分析）"""
    timestamp: str
    market_slug: str
    market_question: str
    action: str  # BUY / SELL / HOLD
    entry_price: float
    exit_price: Optional[float] = None
    position_size: float = 0.0
    pnl: Optional[float] = None
    pnl_pct: Optional[float] = None
    strategy: str = ""
    signal_type: str = ""
    exit_reason: str = ""
    notes: str = ""


@dataclass
class StrategyMetrics:
    """策略绩效指标"""
    strategy_name: str
    total_trades: int = 0
    win_trades: int = 0
    loss_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    max_drawdown: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    profit_factor: float = 0.0
    total_returns_pct: float = 0.0
    trades_per_day: float = 0.0
    last_updated: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    
    def to_dict(self) -> dict:
        return asdict(self)
    
    def summary(self) -> str:
        return (
            f"📊 {self.strategy_name}\n"
            f"   • 总交易: {self.total_trades} | 胜率: {self.win_rate:.1%}\n"
            f"   • 总盈亏: ${self.total_pnl:.2f} | 收益率: {self.total_returns_pct:.2%}\n"
            f"   • Sharp比率: {self.sharpe_ratio:.2f} | Sortino: {self.sortino_ratio:.2f}\n"
            f"   • 最大回撤: {self.max_drawdown:.1%} | 盈亏比: {self.profit_factor:.2f}\n"
            f"   • 日均交易: {self.trades_per_day:.1f}"
        )
