"""
自我迭代优化器 — 自动调整策略参数以提升绩效
"""
import numpy as np
from datetime import datetime
from typing import Optional
from config import OPTIMIZATION_PERIOD_DAYS, OPTIMIZATION_METRIC, LEARNING_RATE
from db.database import Database
from engine.backtest import BacktestEngine


class StrategyOptimizer:
    """
    策略参数优化器 — 自我迭代核心
    
    工作机制：
    1. 定期（默认7天）对策略参数进行小范围搜索
    2. 使用回测引擎评估不同参数组合的绩效
    3. 选择最优参数并持久化到数据库
    4. 下一次运行自动加载最新参数
    
    优化方法：
    - 网格搜索（小范围，低成本）
    - 优先优化 Sharpe 比率
    """
    
    def __init__(self, strategy):
        self.strategy = strategy
        self.db = Database()
    
    def optimize(self, slug: str, metric: str = None) -> dict:
        """
        运行参数优化
        
        Args:
            slug: 市场 slug 用于回测
            metric: 优化目标 ('sharpe', 'sortino', 'profit', 'win_rate')
            
        Returns:
            最优参数字典
        """
        metric = metric or OPTIMIZATION_METRIC
        print(f"\n{'='*50}")
        print(f"🧬 策略优化: {self.strategy.name}")
        print(f"🎯 优化目标: {metric}")
        print(f"{'='*50}")
        
        # 根据策略类型生成参数搜索空间
        param_grid = self._get_param_grid()
        print(f"\n🔍 搜索空间: {param_grid}")
        
        best_score = -float('inf')
        best_params = {}
        results = []
        
        # 网格搜索
        from itertools import product
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        
        total_combos = 1
        for v in param_values:
            total_combos *= len(v)
        print(f"📐 共 {total_combos} 种参数组合\n")
        
        for combo in product(*param_values):
            params = dict(zip(param_names, combo))
            
            # 更新策略参数
            for k, v in params.items():
                self.strategy.set_param(k, v)
            
            # 运行回测
            bt = BacktestEngine(self.strategy)
            result = bt.run(slug)
            
            if result is None:
                continue
            
            # 计算得分
            score = self._calculate_score(result, metric)
            results.append((params, result, score))
            
            print(f"  参数 {params} → {metric}={score:.4f}, "
                  f"PnL=${result['total_pnl']:.2f}, "
                  f"胜率={result['win_rate']:.1%}")
            
            if score > best_score:
                best_score = score
                best_params = params
        
        if best_params:
            print(f"\n✅ 最优参数: {best_params} (得分={best_score:.4f})")
            
            # 保存最优参数
            for k, v in best_params.items():
                self.db.save_strategy_param(self.strategy.name, k, v)
            
            # 用最优参数重新加载
            for k, v in best_params.items():
                self.strategy.set_param(k, v)
        
        return {"best_params": best_params, "best_score": best_score, "results": results}
    
    def _get_param_grid(self) -> dict:
        """根据策略类型生成参数搜索空间"""
        name = self.strategy.name
        
        if name == "mean_reversion":
            return {
                "window": [10, 15, 20, 30, 40],
                "std_multiplier": [1.0, 1.2, 1.5, 2.0, 2.5],
            }
        elif name == "trend_following":
            return {
                "fast_period": [5, 7, 10, 14],
                "slow_period": [15, 20, 25, 30, 40],
                "rsi_period": [10, 14, 20],
            }
        elif name == "arbitrage":
            return {
                "min_spread_profit": [0.01, 0.015, 0.02, 0.03],
                "lookback": [3, 5, 8, 10],
            }
        return {}
    
    def _calculate_score(self, result: dict, metric: str) -> float:
        """计算参数组合得分"""
        if metric == "sharpe":
            return result.get("sharpe_ratio", 0)
        elif metric == "sortino":
            return result.get("sortino_ratio", 0)
        elif metric == "profit":
            return result.get("total_pnl", 0)
        elif metric == "win_rate":
            return result.get("win_rate", 0)
        elif metric == "combined":
            # 综合评分
            sharpe = max(0, result.get("sharpe_ratio", 0))
            win_rate = result.get("win_rate", 0)
            profit = result.get("total_pnl", 0) / 1000  # 归一化
            dd_penalty = result.get("max_drawdown", 1)
            return sharpe * 0.4 + win_rate * 0.2 + profit * 0.2 - dd_penalty * 0.2
        return result.get("sharpe_ratio", 0)
    
    def analyze_trade_patterns(self) -> dict:
        """分析历史交易模式，提取优化建议"""
        from db.database import Database
        db = Database()
        
        trades = db.get_trade_logs(self.strategy.name, limit=500)
        
        if len(trades) < 10:
            return {"note": "交易数据不足，无法进行模式分析"}
        
        # 分析交易方向
        buy_trades = [t for t in trades if t["action"] == "BUY"]
        sell_trades = [t for t in trades if t["action"] == "SELL" and t.get("pnl") is not None]
        
        if not sell_trades:
            return {"note": "无可分析的已平仓交易"}
        
        # 盈利交易的特征
        profitable = [t for t in sell_trades if t.get("pnl", 0) > 0]
        losing = [t for t in sell_trades if t.get("pnl", 0) <= 0]
        
        # 持仓时间分析
        from datetime import datetime as dt
        durations = []
        for i in range(0, min(len(buy_trades), len(sell_trades))):
            try:
                b_ts = dt.fromisoformat(buy_trades[i]["timestamp"])
                s_ts = dt.fromisoformat(sell_trades[i]["timestamp"])
                duration_hours = (s_ts - b_ts).total_seconds() / 3600
                durations.append(duration_hours)
            except:
                pass
        
        avg_hold_time = np.mean(durations) if durations else 0
        
        # 盈利/亏损交易的平均持仓时间
        analysis = {
            "total_trades_analyzed": len(trades),
            "profitable_ratio": len(profitable) / len(sell_trades) if sell_trades else 0,
            "avg_hold_time_hours": avg_hold_time,
            "suggestion": ""
        }
        
        # 生成建议
        if avg_hold_time < 12:
            analysis["suggestion"] += "持仓时间较短，考虑增加参数阈值减少交易频率。"
        elif avg_hold_time > 168:  # 1周
            analysis["suggestion"] += "持仓时间较长，考虑优化出场策略。"
        
        if analysis["profitable_ratio"] < 0.4:
            analysis["suggestion"] += "胜率偏低，建议收紧入场信号阈值。"
        
        if not analysis["suggestion"]:
            analysis["suggestion"] = "当前交易模式健康，建议保持。"
        
        print(f"\n📈 交易模式分析")
        print(f"  分析交易数: {analysis['total_trades_analyzed']}")
        print(f"  盈利率: {analysis['profitable_ratio']:.1%}")
        print(f"  平均持仓: {analysis['avg_hold_time_hours']:.1f}小时")
        print(f"  建议: {analysis['suggestion']}")
        
        return analysis
