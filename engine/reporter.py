"""
报告生成器 + 可视化 — HTML 报告 + 图表
"""
import json
import sqlite3
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    DATA_DIR, TRADE_LOG_FILE, SIGNALS_LOG_FILE, MARKET_CACHE_FILE, STRATEGY_PARAMS_FILE,
)


class ReportGenerator:
    """完整报告生成器"""

    def __init__(self):
        self.data_dir = DATA_DIR
        self.charts_dir = DATA_DIR / "charts"
        self.charts_dir.mkdir(parents=True, exist_ok=True)

    def generate_html_report(self) -> str:
        """生成 HTML 格式的完整报告"""
        now = datetime.now(timezone.utc)

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>🌤️ Polymarket 天气交易报告</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: #0f172a; color: #e2e8f0; padding: 20px; }}
  .container {{ max-width: 1000px; margin: 0 auto; }}
  h1 {{ font-size: 1.8em; margin-bottom: 5px; color: #38bdf8; }}
  h2 {{ font-size: 1.3em; margin: 25px 0 10px; color: #93c5fd; border-bottom: 1px solid #1e293b; padding-bottom: 5px; }}
  .subtitle {{ color: #94a3b8; margin-bottom: 20px; }}
  .card {{ background: #1e293b; border-radius: 10px; padding: 16px; margin-bottom: 12px; }}
  .flex {{ display: flex; gap: 12px; flex-wrap: wrap; }}
  .stat {{ flex: 1; min-width: 120px; background: #0f172a; border-radius: 8px; padding: 12px; text-align: center; }}
  .stat .num {{ font-size: 1.6em; font-weight: bold; color: #38bdf8; }}
  .stat .label {{ font-size: 0.8em; color: #94a3b8; margin-top: 4px; }}
  .positive {{ color: #4ade80 !important; }}
  .negative {{ color: #f87171 !important; }}
  .signal {{ display: flex; justify-content: space-between; align-items: center; 
             padding: 8px 12px; margin: 4px 0; border-radius: 6px; background: #0f172a; }}
  .signal.buy_yes {{ border-left: 3px solid #4ade80; }}
  .signal.buy_no {{ border-left: 3px solid #f87171; }}
  .signal.hold {{ border-left: 3px solid #94a3b8; }}
  .tag {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.75em; font-weight: bold; }}
  .tag.buy_yes {{ background: #166534; color: #4ade80; }}
  .tag.buy_no {{ background: #7f1d1d; color: #f87171; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ text-align: left; color: #94a3b8; font-size: 0.8em; padding: 8px; border-bottom: 1px solid #334155; }}
  td {{ padding: 8px; border-bottom: 1px solid #1e293b; font-size: 0.9em; }}
  .bar {{ height: 4px; border-radius: 2px; margin-top: 4px; }}
  .bar.green {{ background: #4ade80; }}
  .bar.red {{ background: #f87171; }}
  .progress {{ height: 6px; border-radius: 3px; background: #334155; margin: 4px 0; }}
  .progress-fill {{ height: 100%; border-radius: 3px; transition: width 0.3s; }}
  .footer {{ text-align: center; color: #475569; margin: 40px 0 20px; font-size: 0.8em; }}
  .update-btn {{ display: inline-block; margin: 15px 0; padding: 10px 24px; 
                background: #2563eb; color: white; border-radius: 8px; 
                text-decoration: none; font-weight: bold; cursor: pointer; }}
  .update-btn:hover {{ background: #1d4ed8; }}
  @media (max-width: 600px) {{ .flex {{ flex-direction: column; }} }}
</style>
</head>
<body>
<div class="container">
<h1>🌤️ Polymarket 天气预测交易报告</h1>
<p class="subtitle">生成时间: {now.strftime('%Y-%m-%d %H:%M UTC')}</p>
"""

        # === 统计概览 ===
        stats = self._gather_statistics()
        html += f"""
<div class="card">
<h2>📊 系统概览</h2>
<div class="flex">
  <div class="stat"><div class="num">{stats['markets_count']}</div><div class="label">天气市场</div></div>
  <div class="stat"><div class="num">{stats['signals_today']}</div><div class="label">今日信号</div></div>
  <div class="stat"><div class="num {'positive' if stats['total_pnl'] >= 0 else 'negative'}">${stats['total_pnl']:+,.0f}</div><div class="label">总PnL</div></div>
  <div class="stat"><div class="num">{stats['win_rate']:.0%}</div><div class="label">胜率</div></div>
  <div class="stat"><div class="num">{stats['open_positions']}</div><div class="label">持仓</div></div>
  <div class="stat"><div class="num">${stats['capital']:,.0f}</div><div class="label">资金</div></div>
</div>
</div>
"""

        # === 今日交易信号 ===
        html += '<div class="card"><h2>📡 最新交易信号</h2>'
        signals = self._get_recent_signals(limit=10)
        if signals:
            for s in signals:
                stype = s.get("signal_type", "hold")
                price_pct = s.get("current_price", 0) * 100
                conf = s.get("confidence", 0) * 100
                q = s.get("market_question", "")[:60]
                if stype == "buy_yes":
                    emoji, cls = "🟢", "buy_yes"
                elif stype == "buy_no":
                    emoji, cls = "🔴", "buy_no"
                else:
                    emoji, cls = "⚪", "hold"

                details = s.get("details", {})
                scores = []
                for k, v in details.items():
                    if isinstance(v, dict):
                        by = v.get("buy_yes", 0)
                        bn = v.get("buy_no", 0)
                        if by or bn:
                            scores.append(f"{k.split('_',1)[1] if '_' in k else k}:{'+' if by else '-'}")

                html += f"""
<div class="signal {cls}">
  <div>
    <span class="tag {cls}">{emoji} {stype.upper()}</span>
    <span style="margin-left:8px;">{q}</span>
  </div>
  <div style="text-align:right; white-space:nowrap;">
    <div style="font-weight:bold;">{price_pct:.1f}%</div>
    <div style="font-size:0.8em;color:#94a3b8;">置信度 {conf:.0f}%</div>
  </div>
</div>
"""
        else:
            html += '<p style="color:#94a3b8;">暂无交易信号</p>'
        html += '</div>'

        # === 活跃天气市场 ===
        html += '<div class="card"><h2>🌡️ 活跃天气市场</h2>'
        markets = self._get_active_markets()
        if markets:
            html += '<table><tr><th>市场</th><th>价格</th><th>成交量</th><th>信号</th></tr>'
            for m in markets:
                q = m.get("question", "")[:50]
                price = m.get("yes_price", m.get("current_price", 0)) * 100
                vol = m.get("volume", 0)
                sig = m.get("signal_type", "")
                sig_emoji = {"buy_yes": "🟢", "buy_no": "🔴", "strong_buy": "🔥", "hold": ""}.get(sig, "")
                html += f'<tr><td>{q}</td><td>{price:.1f}%</td><td>${vol:,.0f}</td><td>{sig_emoji}</td></tr>'
            html += '</table>'
        else:
            html += '<p style="color:#94a3b8;">暂无市场数据</p>'
        html += '</div>'

        # === 天气预报匹配 ===
        html += '<div class="card"><h2>📡 天气预报匹配</h2>'
        weather_matches = self._get_weather_matches()
        if weather_matches:
            for w in weather_matches:
                bar_color = "green" if w["deviation_pct"] >= 0 else "red"
                bar_width = min(abs(w["deviation_pct"]) * 100, 100)
                html += f"""
<div class="signal">
  <div>
    <strong>{w['city']}</strong>
    <div style="font-size:0.85em;color:#94a3b8;">市场 {w['market_price']:.1f}% → 预报 {w['weather_prob']:.1f}%</div>
  </div>
  <div style="text-align:right; min-width:120px;">
    <div style="font-weight:bold;{'color:#4ade80' if w['deviation_pct']>=0 else 'color:#f87171'}">{w['deviation_pct']:+.1f}%</div>
    <div class="progress"><div class="progress-fill" style="width:{bar_width}%;background:{'#4ade80' if w['deviation_pct']>=0 else '#f87171'};"></div></div>
  </div>
</div>
"""
        else:
            html += '<p style="color:#94a3b8;">暂无天气匹配数据</p>'
        html += '</div>'

        # === 策略性能 ===
        perf = self._get_strategy_performance()
        html += f"""
<div class="card">
<h2>🧬 策略性能</h2>
<div class="flex">
  <div class="stat"><div class="num">{perf['total_signals']}</div><div class="label">总信号</div></div>
  <div class="stat"><div class="num">{perf['buy_yes_signals']}</div><div class="label">买入Yes</div></div>
  <div class="stat"><div class="num">{perf['buy_no_signals']}</div><div class="label">买入No</div></div>
  <div class="stat"><div class="num">{perf['avg_confidence']:.0%}</div><div class="label">平均置信度</div></div>
</div>
</div>
"""

        html += f"""
<div class="footer">
  <p>📊 数据来源: Polymarket API + Open-Meteo</p>
  <p>⚡ 自动刷新: 每小时 | 策略优化: 每周</p>
  <p>Generated by Weather Trader v2.0</p>
</div>
</div>
</body>
</html>
"""
        return html

    def _gather_statistics(self) -> dict:
        stats = {
            "markets_count": 0,
            "signals_today": 0,
            "total_pnl": 0,
            "win_rate": 0,
            "open_positions": 0,
            "capital": 10000,
        }

        # 市场数
        try:
            with open(MARKET_CACHE_FILE) as f:
                cache = json.load(f)
            stats["markets_count"] = len(cache.get("markets", []))
        except:
            pass

        # 交易统计
        try:
            with open(TRADE_LOG_FILE) as f:
                data = json.load(f)
            stats["capital"] = data.get("capital", 10000)
            positions = [p for p in data.get("positions", []) if p.get("status") == "open"]
            stats["open_positions"] = len(positions)
            trades = data.get("trades", [])
            closed = [p for p in data.get("positions", []) if p.get("status") == "closed"]
            all_trades = trades + closed
            if all_trades:
                stats["total_pnl"] = sum(t.get("pnl", 0) for t in all_trades)
                wins = sum(1 for t in all_trades if t.get("pnl", 0) > 0)
                stats["win_rate"] = wins / len(all_trades)
        except:
            pass

        # 今日信号
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            with open(SIGNALS_LOG_FILE) as f:
                lines = f.readlines()
            for line in lines[-50:]:
                if today in line:
                    stats["signals_today"] += 1
        except:
            pass

        return stats

    def _get_recent_signals(self, limit: int = 10) -> list:
        signals = []
        try:
            with open(SIGNALS_LOG_FILE) as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            s = json.loads(line)
                            if s.get("signal_type") != "hold":
                                signals.append(s)
                        except:
                            pass
        except:
            pass
        return signals[-limit:]

    def _get_active_markets(self) -> list:
        try:
            with open(MARKET_CACHE_FILE) as f:
                cache = json.load(f)
            return cache.get("markets", [])[:20]
        except:
            return []

    def _get_weather_matches(self) -> list:
        matches = []
        try:
            signals = self._get_recent_signals(50)
            for s in signals:
                details = s.get("details", {})
                for k, v in details.items():
                    if isinstance(v, dict) and "city" in v and "fair_probability" in v:
                        matches.append({
                            "city": v["city"],
                            "market_price": s["current_price"] * 100,
                            "weather_prob": v["fair_probability"] * 100,
                            "deviation_pct": v.get("deviation", 0) * 100,
                        })
        except:
            pass
        return matches

    def _get_strategy_performance(self) -> dict:
        try:
            with open(SIGNALS_LOG_FILE) as f:
                all_signals = [json.loads(l) for l in f if l.strip()]
        except:
            return {"total_signals": 0, "buy_yes_signals": 0, "buy_no_signals": 0, "avg_confidence": 0}

        if not all_signals:
            return {"total_signals": 0, "buy_yes_signals": 0, "buy_no_signals": 0, "avg_confidence": 0}

        buy_yes = [s for s in all_signals if s.get("signal_type") == "buy_yes"]
        buy_no = [s for s in all_signals if s.get("signal_type") == "buy_no"]
        confs = [s.get("confidence", 0) for s in all_signals]

        return {
            "total_signals": len(all_signals),
            "buy_yes_signals": len(buy_yes),
            "buy_no_signals": len(buy_no),
            "avg_confidence": statistics.mean(confs) if confs else 0,
        }

    def generate_and_save(self) -> str:
        """生成并保存 HTML 报告"""
        html = self.generate_html_report()
        filepath = self.charts_dir / f"report_{datetime.now().strftime('%Y%m%d_%H%M')}.html"
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"  ✅ 报告已保存: {filepath}")
        return str(filepath)
