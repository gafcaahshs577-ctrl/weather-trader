"""
交易引擎 — 驱动策略、生成信号、管理仓位
"""
from datetime import datetime
from typing import Optional
from tabulate import tabulate

from config import DEFAULT_POSITION_SIZE, MAX_POSITIONS, SIGNAL_THRESHOLDS
from data.collector import PolymarketCollector
from data.models import TradeLog
from db.database import Database
from strategies.base import BaseStrategy
from strategies.mean_reversion import MeanReversionStrategy
from strategies.trend_following import TrendFollowingStrategy
from strategies.arb import ArbitrageStrategy


class TradingEngine:
    """交易引擎 — 核心调度器"""
    
    def __init__(self, strategy: Optional[BaseStrategy] = None):
        self.db = Database()
        self.collector = PolymarketCollector(self.db)
        if strategy is None:
            self.strategy = MeanReversionStrategy()
        elif isinstance(strategy, str):
            self.strategy = self.get_strategy(strategy)
        else:
            self.strategy = strategy
        self.signals: list = []
    
    @staticmethod
    def get_strategy(name: str) -> BaseStrategy:
        """根据名称获取策略实例"""
        strategies = {
            "mean_reversion": MeanReversionStrategy(),
            "trend_following": TrendFollowingStrategy(),
            "arbitrage": ArbitrageStrategy(),
        }
        if name in strategies:
            return strategies[name]
        print(f"⚠ 未知策略 '{name}'，使用均值回归")
        return MeanReversionStrategy()
    
    def run_collection(self, query: str = "weather") -> list[dict]:
        """运行数据采集"""
        return self.collector.collect_and_save(query)
    
    def run_analysis(self, markets: Optional[list[dict]] = None):
        """
        对市场数据运行策略分析，生成交易信号
        
        Args:
            markets: 市场数据列表，None 则从数据库加载
        """
        if markets is None:
            markets = self.collector.collect_live_prices()
        
        self.signals = []
        print(f"\n📊 运行策略: {self.strategy.name}\n")
        
        rows = []
        for m in markets:
            slug = m.get("slug", "")
            question = m.get("question", "")[:50]
            yes_price = m.get("yes_price", 0)
            
            # 获取历史数据
            history = self.db.get_price_history(slug, limit=200)
            
            # 构建订单簿信息
            orderbook_info = {}
            if m.get("bid_price"):
                orderbook_info = {
                    "bid": m.get("bid_price"),
                    "ask": m.get("ask_price"),
                    "mid": m.get("mid_price"),
                    "imbalance": m.get("imbalance"),
                }
            
            # 生成信号
            signal = self.strategy.generate_signal(m, history, orderbook_info)
            
            if signal:
                self.signals.append(signal)
                self.db.save_signal({
                    "timestamp": signal.timestamp,
                    "market_slug": signal.market_slug,
                    "market_question": signal.market_question,
                    "current_price": signal.current_price,
                    "fair_value": signal.fair_value,
                    "deviation_pct": signal.deviation_pct,
                    "signal_type": signal.signal_type,
                    "confidence": signal.confidence,
                    "strategy": signal.strategy,
                    "details": signal.details,
                })
                
                emoji = {"strong_buy": "🟢🔥", "buy": "🟢", "hold": "⚪", "sell": "🔴", "strong_sell": "🔴🔥"}
                action_emoji = emoji.get(signal.signal_type, "⚪")
                
                rows.append([
                    action_emoji,
                    signal.signal_type.upper(),
                    question,
                    f"{yes_price*100:.1f}%",
                    f"{signal.fair_value*100:.1f}%",
                    f"{signal.deviation_pct*100:+.1f}%",
                    f"{signal.confidence:.0%}",
                    signal.strategy,
                ])
        
        if rows:
            print(tabulate(
                rows,
                headers=["", "信号", "市场", "当前价", "公允价值", "偏离", "置信度", "策略"],
                tablefmt="grid",
                maxcolwidths=[6, 12, 40, 8, 10, 8, 8, 14],
            ))
        else:
            print("  暂无交易信号")
        
        print(f"\n📈 共生成 {len(self.signals)} 个信号")
        return self.signals
    
    def run_backtest(self, slug: str, initial_capital: float = 10000.0) -> Optional[dict]:
        """
        对特定市场运行回测
        
        Args:
            slug: 市场slug
            initial_capital: 初始资金
        """
        from engine.backtest import BacktestEngine
        bt = BacktestEngine(self.strategy, initial_capital)
        result = bt.run(slug)
        return result
    
    def run_optimization(self, slug: str) -> dict:
        """运行策略参数优化"""
        from engine.optimizer import StrategyOptimizer
        opt = StrategyOptimizer(self.strategy)
        result = opt.optimize(slug)
        return result
    
    def report(self):
        """生成完整报告"""
        print(f"\n{'='*60}")
        print(f"📋 Polymarket 天气量化交易报告")
        print(f"📅 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*60}")
        
        # 1. 跟踪的市场
        markets = self.db.get_tracked_markets()
        print(f"\n📦 跟踪 {len(markets)} 个天气市场")
        for m in markets[:5]:
            price_data = self.db.get_price_history(m["market_slug"], limit=1)
            last_price = price_data[-1]["price"] if price_data else 0
            print(f"  • {m['question'][:50]}")
            print(f"    最新价格: {last_price*100:.1f}% | slug: {m['market_slug']}")
        
        # 2. 策略绩效
        print(f"\n📊 策略绩效")
        for s_name in ["mean_reversion", "trend_following", "arbitrage"]:
            metrics = self.db.get_latest_metrics(s_name)
            if metrics:
                from data.models import StrategyMetrics
                sm = StrategyMetrics(
                    strategy_name=metrics["strategy_name"],
                    total_trades=metrics["total_trades"],
                    win_trades=metrics["win_trades"],
                    loss_trades=metrics["loss_trades"],
                    win_rate=metrics["win_rate"],
                    total_pnl=metrics["total_pnl"],
                    sharpe_ratio=metrics["sharpe_ratio"],
                    sortino_ratio=metrics["sortino_ratio"],
                    max_drawdown=metrics["max_drawdown"],
                    profit_factor=metrics["profit_factor"],
                    total_returns_pct=metrics["total_returns_pct"],
                )
                print(f"\n{sm.summary()}")
        
        # 3. 最新信号
        signals = self.db.get_signals(limit=10)
        if signals:
            print(f"\n📶 最新信号")
            for s in signals[:5]:
                emoji = {"strong_buy": "🔥🟢", "buy": "🟢", "hold": "⚪", "sell": "🔴", "strong_sell": "🔴🔥"}
                print(f"  {emoji.get(s['signal_type'], '⚪')} [{s['signal_type'].upper()}] "
                      f"{s['market_question'][:40]}: "
                      f"{s['current_price']*100:.1f}% (公允价值 {s['fair_value']*100:.1f}%)")
        
        return {
            "tracked_markets": len(markets),
            "signals_count": len(signals),
            "strategy": self.strategy.name,
        }
