#!/usr/bin/env python3
"""
📊 Polymarket 天气虚拟盘 — 每小时自动运行
$100 模拟资金进行真实信号交易

用法:
    python papertrade.py              # 采集+分析+交易+报告（完整一轮）
    python papertrade.py --dashboard  # 只生成仪表板
    python papertrade.py --summary    # 只打印摘要
"""
import sys
import json
from pathlib import Path
from datetime import datetime, timezone

BASE = Path(__file__).parent
sys.path.insert(0, str(BASE))

from config import MARKET_CACHE_FILE, DATA_DIR
from data.collector import PolymarketCollector
from data.weather import WeatherForecastCollector, MarketWeatherMatcher
from engine.analyzer import EnhancedWeatherAnalyzer
from engine.papertrade import PaperTrading


def run_papertrade_cycle():
    """完整虚拟盘交易周期"""
    print("=" * 60)
    print(f"📊 Polymarket 天气虚拟盘交易 | {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 60)

    # === 1. 采集数据 ===
    print("\n📡 [1/4] 采集数据 + 天气预报...")
    collector = PolymarketCollector()
    weather = WeatherForecastCollector()
    markets = collector.collect_and_save(save_history=True)
    weather.get_all_forecasts()
    print(f"  ✅ 采集完成: {len(markets)} 个市场")

    # === 2. 分析信号 ===
    print("\n🧠 [2/4] 信号分析...")
    analyzer = EnhancedWeatherAnalyzer(collector)
    signals = []
    markets_map = {}
    
    for m in markets:
        cid = m.get("conditionId", "") or m.get("condition_id", "")
        slug = m.get("slug", "")
        key = cid or slug
        if key:
            markets_map[key] = m
        
        signal = analyzer.analyze_market(m)
        if signal and signal.get("signal_type") != "hold":
            signals.append(signal)
    
    print(f"  ✅ 生成 {len(signals)} 个非中性信号")

    # === 3. 虚拟盘交易 ===
    print("\n💹 [3/4] 虚拟盘交易 ($100 模拟)...")
    paper = PaperTrading(initial_capital=100.0)
    
    # 先更新价格（可能触发止盈止损平仓）
    paper.update_prices(markets_map)
    
    # 重要：重新加载状态（平仓后的现金已更新到文件）
    # 确保 execute_signal 使用最新的现金
    paper._load_state()
    
    # 执行信号
    trade_count = 0
    for signal in signals:
        confidence = signal.get("confidence", 0)
        if confidence < 0.2:
            continue
        
        cid = signal.get("condition_id", "")
        slug = signal.get("market_slug", "")
        market = markets_map.get(cid) or markets_map.get(slug, {})
        
        trade = paper.execute_signal(signal, market)
        if trade:
            trade_count += 1
    
    if trade_count == 0:
        print("  ℹ️  无新交易 (信号条件不满足或已达持仓上限)")

    print(f"\n📊 虚拟盘状态:")
    paper.print_summary()
    
    # 保存状态
    paper._save_state()

    # === 4. 生成仪表板 ===
    print("\n📈 [4/4] 生成 HTML 仪表板...")
    dashboard_path = paper.save_html_report()
    print(f"  ✅ 仪表板: {dashboard_path}")
    
    # 保存当前信号列表到 signal_log
    try:
        with open(DATA_DIR / "signal_log.json", "w") as f:
            json.dump([{
                "timestamp": s.get("datetime", ""),
                "signal_type": s.get("signal_type", ""),
                "confidence": s.get("confidence", 0),
                "market_question": s.get("market_question", "")[:60],
                "current_price": s.get("current_price", 0),
                "details_summary": str({k: v.get("confidence", 0) if isinstance(v, dict) else v 
                                        for k, v in s.get("details", {}).items()})
            } for s in signals[-20:]], f, indent=2, default=str)
    except:
        pass

    # 输出最终摘要到 stdout（用于 cron 推送）
    s = paper.get_summary()
    print(f"\n{'='*60}")
    print(f"📊 最终状态: 权益=${s['total_equity']:.2f} | PnL=${s['total_pnl']:+.2f} | "
          f"收益率={s['total_return_pct']:+.2f}% | 胜率={s['win_rate']:.1%} | "
          f"交易={s['closed_trades']}笔")
    print(f"{'='*60}")
    
    return signals, paper


def generate_dashboard():
    """只生成仪表板"""
    paper = PaperTrading(initial_capital=100.0)
    path = paper.save_html_report()
    print(f"✅ 仪表板已更新: {path}")
    return path


def print_summary():
    """只打印摘要"""
    paper = PaperTrading(initial_capital=100.0)
    paper.print_summary()
    return paper


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Polymarket 天气虚拟盘")
    parser.add_argument("--dashboard", action="store_true", help="只生成仪表板")
    parser.add_argument("--summary", action="store_true", help="只打印摘要")
    
    args = parser.parse_args()
    
    if args.dashboard:
        generate_dashboard()
    elif args.summary:
        print_summary()
    else:
        run_papertrade_cycle()
