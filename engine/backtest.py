"""
回测引擎 — 在历史数据上检验策略表现
"""
import numpy as np
from datetime import datetime, timedelta
from typing import Optional

from db.database import Database
from data.models import TradeLog, StrategyMetrics, Signal
from strategies.base import BaseStrategy


class BacktestEngine:
    """
    回测引擎
    
    在历史数据上模拟交易，计算策略绩效指标：
    - 总收益率、年化收益率
    - Sharpe / Sortino 比率
    - 最大回撤
    - 胜率、盈亏比
    - 交易频率
    """
    
    def __init__(self, strategy: BaseStrategy, initial_capital: float = 10000.0):
        self.strategy = strategy
        self.initial_capital = initial_capital
        self.db = Database()
    
    def run(self, slug: str) -> Optional[dict]:
        """
        对单个市场运行回测
        
        Args:
            slug: 市场 slug
            
        Returns:
            策略绩效指标字典
        """
        print(f"\n{'='*50}")
        print(f"🔄 回测: {self.strategy.name}")
        print(f"📊 市场: {slug}")
        print(f"{'='*50}")
        
        # 获取价格历史
        history = self.db.get_price_history(slug, limit=1000)
        if len(history) < 30:
            print(f"❌ 数据不足（仅 {len(history)} 个点，需要至少 30 个）")
            return None
        
        prices = np.array([float(h.get("price", h.get("p", 0))) for h in history])
        timestamps = [h.get("t", h.get("timestamp", 0)) for h in history]
        
        # 获取市场信息
        snapshots = self.db.get_market_snapshots(slug, limit=1)
        question = snapshots[0]["question"] if snapshots else slug
        
        # ===== 模拟交易 =====
        capital = self.initial_capital
        position = 0.0  # 当前持仓量（股）
        position_price = 0.0  # 持仓均价
        
        trades = []
        equity_curve = [capital]
        
        in_position = False
        
        for i in range(30, len(history)):
            current_price = prices[i]
            
            # 构建当前市场的快照（模拟）
            mock_market = {
                "slug": slug,
                "question": question,
                "yes_price": current_price,
                "no_price": 1.0 - current_price,
                "volume": 0,
                "liquidity": 0,
            }
            
            # 用历史数据给策略看（前 i 个点）
            mock_history = [{"t": timestamps[j], "p": prices[j]} for j in range(i + 1)]
            
            # 生成信号
            signal = self.strategy.generate_signal(mock_market, mock_history)
            
            if signal is None:
                equity_curve.append(capital + position * current_price)
                continue
            
            action = signal.action
            
            # ===== 执行交易 =====
            if action == "BUY" and not in_position:
                # 买入
                position_size = capital * 0.95  # 用 95% 资金买入
                shares = position_size / current_price
                cost = shares * current_price
                position += shares
                capital -= cost
                in_position = True
                position_price = current_price
                
                trades.append({
                    "timestamp": datetime.fromtimestamp(timestamps[i]).isoformat(),
                    "action": "BUY",
                    "price": current_price,
                    "size": shares,
                    "capital": capital,
                    "signal_type": signal.signal_type,
                })
                print(f"  🟢 买入 @ {current_price:.4f}  (信号: {signal.signal_type})")
                
            elif action == "SELL" and in_position:
                # 卖出
                proceeds = position * current_price
                pnl = proceeds - (position * position_price)
                pnl_pct = (current_price - position_price) / position_price
                
                capital += proceeds
                position = 0
                in_position = False
                
                trades.append({
                    "timestamp": datetime.fromtimestamp(timestamps[i]).isoformat(),
                    "action": "SELL",
                    "price": current_price,
                    "size": 0,
                    "capital": capital,
                    "pnl": pnl,
                    "pnl_pct": pnl_pct,
                    "signal_type": signal.signal_type,
                })
                print(f"  🔴 卖出 @ {current_price:.4f}  PnL: ${pnl:.2f} ({pnl_pct*100:+.2f}%)")
            
            equity_curve.append(capital + position * current_price)
        
        # 强制平仓
        if in_position and len(history) > 0:
            final_price = prices[-1]
            proceeds = position * final_price
            pnl = proceeds - (position * position_price)
            pnl_pct = (final_price - position_price) / position_price
            capital += proceeds
            position = 0
            
            trades.append({
                "timestamp": datetime.fromtimestamp(timestamps[-1]).isoformat(),
                "action": "SELL",
                "price": final_price,
                "size": 0,
                "capital": capital,
                "pnl": pnl,
                "pnl_pct": pnl_pct,
                "signal_type": "force_close",
                "notes": "强制平仓（回测结束）",
            })
            print(f"  🔴 强制卖出 @ {final_price:.4f}  PnL: ${pnl:.2f} ({pnl_pct*100:+.2f}%)")
        
        # ===== 计算绩效指标 =====
        final_equity = capital
        total_return = final_equity - self.initial_capital
        total_return_pct = (final_equity / self.initial_capital) - 1
        
        # 交易分析
        win_trades = sum(1 for t in trades if t["action"] == "SELL" and t.get("pnl", 0) > 0)
        loss_trades = sum(1 for t in trades if t["action"] == "SELL" and t.get("pnl", 0) <= 0)
        total_trades = win_trades + loss_trades
        
        wins = [t["pnl"] for t in trades if t["action"] == "SELL" and t.get("pnl", 0) > 0]
        losses = [t["pnl"] for t in trades if t["action"] == "SELL" and t.get("pnl", 0) <= 0]
        
        avg_win = np.mean(wins) if wins else 0
        avg_loss = abs(np.mean(losses)) if losses else 0
        win_rate = win_trades / total_trades if total_trades > 0 else 0
        profit_factor = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else float('inf') if wins else 0
        
        # 最大回撤
        equity_arr = np.array(equity_curve)
        running_max = np.maximum.accumulate(equity_arr)
        drawdown = (equity_arr - running_max) / running_max
        max_drawdown = abs(float(np.min(drawdown))) if len(drawdown) > 0 else 0
        
        # Sharpe / Sortino
        if len(equity_arr) > 1:
            returns = np.diff(equity_arr) / equity_arr[:-1]
            rf_rate = 0.0  # 假设无风险利率 0
            excess_returns = returns - rf_rate / len(returns)
            sharpe = (np.mean(excess_returns) / (np.std(returns) + 1e-10)) * np.sqrt(365)  # 年化
            downside = np.std(returns[returns < 0]) if any(returns < 0) else 1e-10
            sortino = (np.mean(excess_returns) / downside) * np.sqrt(365)
        else:
            sharpe, sortino = 0, 0
        
        # 时间跨度
        if len(history) >= 2:
            days_span = (timestamps[-1] - timestamps[0]) / (24 * 3600)
            trades_per_day = total_trades / days_span if days_span > 0 else 0
        else:
            days_span = 0
            trades_per_day = 0
        
        metrics = StrategyMetrics(
            strategy_name=self.strategy.name,
            total_trades=total_trades,
            win_trades=win_trades,
            loss_trades=loss_trades,
            win_rate=win_rate,
            total_pnl=total_return,
            avg_win=avg_win,
            avg_loss=avg_loss,
            max_drawdown=max_drawdown,
            sharpe_ratio=sharpe,
            sortino_ratio=sortino,
            profit_factor=profit_factor,
            total_returns_pct=total_return_pct,
            trades_per_day=trades_per_day,
        )
        
        # 保存到数据库
        self.db.save_strategy_metrics(metrics.to_dict())
        
        # 保存交易日志
        for t in trades:
            self.db.save_trade_log({
                "timestamp": t["timestamp"],
                "market_slug": slug,
                "market_question": question,
                "action": t["action"],
                "entry_price": t.get("price", 0),
                "exit_price": t.get("price") if t["action"] == "SELL" else None,
                "position_size": t.get("size", 0),
                "pnl": t.get("pnl"),
                "pnl_pct": t.get("pnl_pct"),
                "strategy": self.strategy.name,
                "signal_type": t.get("signal_type", ""),
                "exit_reason": t.get("notes", ""),
            })
        
        print(f"\n{'='*50}")
        print(f"📊 回测结果")
        print(f"{'='*50}")
        print(metrics.summary())
        
        return metrics.to_dict()
