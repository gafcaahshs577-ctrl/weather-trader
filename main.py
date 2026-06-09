#!/usr/bin/env python3
"""
🌤️  Polymarket 天气预测量化交易系统 v2.0
主入口 - 一键运行全流程

用法:
    python main.py                          # 完整模式
    python main.py --collect                # 只采集数据
    python main.py --analyze                # 分析信号
    python main.py --monitor                # 持续监控模式
    python main.py --report                 # 生成报告
    python main.py --cron                   # 显示定时任务配置
"""
import json
import sys
import time
import argparse
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).parent
sys.path.insert(0, str(BASE))

from config import (
    UPDATE_INTERVAL_MINUTES, STRATEGY_PARAMS_FILE,
    MARKET_CACHE_FILE, LOGS_DIR, DATA_DIR,
)
from data.collector import PolymarketCollector
from data.weather import WeatherForecastCollector, MarketWeatherMatcher
from engine.analyzer import EnhancedWeatherAnalyzer
from engine.trader import TradingEngine
from engine.reporter import ReportGenerator


def run_collection(collector=None, weather=None):
    """完整数据采集"""
    print("\n" + "=" * 50)
    print("[1/4] 📡 数据采集")
    print("=" * 50)

    if collector is None:
        collector = PolymarketCollector()
    if weather is None:
        weather = WeatherForecastCollector()

    print("\n🔍 搜索 Polymarket 天气市场...")
    markets = collector.collect_and_save(save_history=True)

    print("\n🌤️  获取天气预报 (Open-Meteo)...")
    weather.get_all_forecasts()

    print("\n🔗 匹配市场与天气预报...")
    matched = 0
    for m in markets[:50]:
        q = m.get("question", "")
        city = MarketWeatherMatcher.extract_city(q)
        if city:
            matched += 1
    print(f"  ✅ 匹配 {matched} 个市场到城市天气预报")

    return markets


def run_analysis(markets: list, strategy_name: str = "mean_reversion"):
    """信号分析"""
    print("\n" + "=" * 50)
    print("[2/4] 🧠 信号分析")
    print("=" * 50)

    engine = TradingEngine(strategy=strategy_name)
    signals = engine.run_analysis(markets)

    # 输出详细信号
    buy_yes = [s for s in signals if s.signal_type in ("buy", "strong_buy")]
    buy_no = [s for s in signals if s.signal_type in ("sell", "strong_sell")]
    
    if buy_yes:
        print(f"\n🟢 买入 Yes 信号 ({len(buy_yes)}):")
        for s in buy_yes[:5]:
            print(f"   {s.market_question[:50]} | ${s.current_price*100:.1f}% → ${s.fair_value*100:.1f}% | 置信度: {s.confidence:.0%}")
    if buy_no:
        print(f"\n🔴 买入 No 信号 ({len(buy_no)}):")
        for s in buy_no[:5]:
            print(f"   {s.market_question[:50]} | ${s.current_price*100:.1f}% → ${s.fair_value*100:.1f}% | 置信度: {s.confidence:.0%}")
    
    # 也运行增强分析器输出天气偏差信号
    print("\n🌡️  天气预报偏差分析...")
    analyzer = EnhancedWeatherAnalyzer()
    for m in markets[:30]:
        signal = analyzer.analyze_market(m)
        if signal and signal.get("signal_type") != "hold":
            stype = signal["signal_type"]
            q = m.get("question", "")[:50]
            conf = signal["confidence"]
            icon = "🟢" if stype == "buy_yes" else "🔴"
            print(f"  {icon} [{stype.upper():7s}] {q} (置信度: {conf:.0%})")

    return signals


def run_report():
    """生成报告"""
    print("\n" + "=" * 50)
    print("[3/4] 📊 报告生成")
    print("=" * 50)

    reporter = ReportGenerator()
    path = reporter.generate_and_save()
    print(f"  报告: {path}")
    return path


def show_help():
    print("=" * 60)
    print("🌤️  Polymarket 天气预测量化交易系统 v2.0")
    print("=" * 60)
    print("")
    print("用法:")
    print("  python main.py --collect         采集天气市场 + 天气预报")
    print("  python main.py --analyze         分析信号 + 偏差检测")
    print("  python main.py --report          生成 HTML 报告")
    print("  python main.py --monitor         持续监控模式")
    print("  python main.py --full            全流程运行")
    print("  python main.py --cron            显示定时任务配置")
    print("")
    print("示例:")
    print("  python main.py --full             # 完整运行")
    print("  python main.py --monitor          # 持续监控")
    print("")


def run_monitor():
    """持续监控模式"""
    print("=" * 60)
    print("🌤️  Polymarket 天气交易 — 监控模式")
    print(f"   启动时间: {datetime.now(timezone.utc).isoformat()}")
    print(f"   更新间隔: {UPDATE_INTERVAL_MINUTES} 分钟")
    print("=" * 60)

    collector = PolymarketCollector()
    weather = WeatherForecastCollector()
    cycle = 0

    while True:
        cycle += 1
        print(f"\n{'='*60}")
        print(f"📡 第 {cycle} 轮 | {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
        print(f"{'='*60}")

        try:
            markets = run_collection(collector, weather)
            run_analysis(markets)
            run_report()
            print(f"\n✅ 本轮完成 | {len(markets)} 市场")

        except KeyboardInterrupt:
            print("\n\n🛑 监控已停止")
            break
        except Exception as e:
            print(f"\n[错误] {e}")
            import traceback
            traceback.print_exc()

        print(f"\n⏳ {UPDATE_INTERVAL_MINUTES} 分钟后下一轮...")
        try:
            time.sleep(UPDATE_INTERVAL_MINUTES * 60)
        except KeyboardInterrupt:
            print("\n🛑 监控已停止")
            break


def show_cron_guide():
    guide = """
┌─────────────────────────────────────────────────────────────┐
│  🔄 Hermes Cron 定时任务设置                               │
│  在 Hermes 中运行以下命令即可                              │
└─────────────────────────────────────────────────────────────┘

# 1️⃣ 每小时采集 + 分析信号 (推荐)
cron create \\
  --schedule "0 * * * *" \\
  --name "weather-collect-analyze" \\
  --prompt "请运行 python main.py --collect && python main.py --analyze，然后用中文总结当前天气市场状况，包括：找到多少个天气市场、天气预报偏差信号数量、市场情绪概况" \\
  --workdir "C:\\\\Users\\\\mario\\\\WorkBuddy\\\\2026-06-08-13-36-49\\\\weather_trader"

# 2️⃣ 每天早8点：生成报告并推送给用户
cron create \\
  --schedule "0 8 * * *" \\
  --name "weather-report" \\
  --prompt "请运行 python main.py --report 生成 HTML 报告，然后读取并总结报告内容。用中文输出今天的关键发现：交易信号、天气预报偏差、市场概况" \\
  --workdir "C:\\\\Users\\\\mario\\\\WorkBuddy\\\\2026-06-08-13-36-49\\\\weather_trader"

# 3️⃣ 每周日策略优化（需要历史数据积累）
cron create \\
  --schedule "0 0 * * 0" \\
  --name "weather-optimize" \\
  --prompt "运行策略参数优化：从数据库加载历史价格数据，进行网格搜索优化 deviation_threshold、take_profit、stop_loss 等参数，输出最优参数组合" \\
  --workdir "C:\\\\Users\\\\mario\\\\WorkBuddy\\\\2026-06-08-13-36-49\\\\weather_trader"
"""
    print(guide)


def main():
    parser = argparse.ArgumentParser(description="🌤 Polymarket 天气预测量化交易")
    parser.add_argument("--collect", action="store_true", help="采集数据")
    parser.add_argument("--analyze", action="store_true", help="分析信号")
    parser.add_argument("--report", action="store_true", help="生成报告")
    parser.add_argument("--monitor", action="store_true", help="持续监控")
    parser.add_argument("--cron", action="store_true", help="定时任务配置")
    parser.add_argument("--full", action="store_true", help="全流程")
    parser.add_argument("--strategy", default="mean_reversion", help="策略名")

    args = parser.parse_args()

    if not any(vars(args).values()):
        show_help()
        return

    if args.cron:
        show_cron_guide()
        return

    if args.monitor:
        run_monitor()
        return

    # 采集
    if args.collect or args.full:
        run_collection()

    # 分析（必须先采集）
    if args.analyze or args.full:
        markets = run_collection()
        run_analysis(markets, args.strategy)

    # 报告
    if args.report or args.full:
        # 在 report 前先采集最新数据，让报告有数据
        if not args.full:
            run_collection()
        run_report()

    print(f"\n✅ 完成! | {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")


if __name__ == "__main__":
    main()
