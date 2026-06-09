"""
🌤️ 天气交易盘 — 极简 Web 仪表板
一屏看完：权益、持仓、交易记录
"""
import json, sys, argparse
from pathlib import Path
from datetime import datetime, timezone
from flask import Flask

BASE = Path(__file__).parent
sys.path.insert(0, str(BASE))
from config import DATA_DIR
from engine.papertrade import PaperTrading

app = Flask(__name__)

def load():
    p = PaperTrading(100.0)
    s = p.get_summary()
    
    open_pos = [{
        "q": x["question"][:48], "d": "🟢多" if x["direction"]=="buy_yes" else "🔴空",
        "e": f"${x['entry_price']:.4f}", "c": f"${x.get('current_price',x['entry_price']):.4f}",
        "p": f"{x.get('pnl_pct',0)*100:+.1f}%", "cl": "g" if x.get('pnl',0)>=0 else "r",
        "cost": f"${x['cost']:.1f}"
    } for x in p.positions if x["status"]=="open"]
    
    trades = [{
        "q": x["question"][:42], "d": "多" if x["direction"]=="buy_yes" else "空",
        "p": f"${x['pnl']:+.2f}", "cl": "g" if x.get("pnl",0)>=0 else "r",
        "r": {"take_profit":"🎯","stop_loss":"🛑","expiring":"⏰"}.get(x.get("exit_reason",""),"❓")
    } for x in p.closed_trades[-15:]]
    
    ec = p.equity_curve
    eq_min = min(x["equity"] for x in ec) if ec else 0
    eq_max = max(x["equity"] for x in ec) if ec else 100
    rng = max(eq_max - eq_min, 1)
    bars = "".join(f'<i style="h:{((x["equity"]-eq_min)/rng*100):.0f}"></i>' for x in ec[-40:])
    
    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>天气交易盘</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font:13px/1.5 -apple-system,system-ui,sans-serif;background:#0b1121;color:#e2e8f0;padding:12px;max-width:780px;margin:0 auto}}
.hdr{{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}}
.hdr h1{{font-size:16px;color:#38bdf8;display:flex;align-items:center;gap:6px}}
.hdr .ts{{color:#475569;font-size:11px}}
.stats{{display:grid;grid-template-columns:repeat(6,1fr);gap:4px;margin-bottom:8px}}
.st{{background:#1a2332;border-radius:8px;padding:6px;text-align:center}}
.st .v{{font-size:15px;font-weight:700;color:#38bdf8;font-family:'SF Mono',monospace}}
.st .l{{font-size:9px;color:#64748b;text-transform:uppercase;letter-spacing:.3px}}
.g{{color:#4ade80}} .r{{color:#f87171}}
.sec{{background:#1a2332;border-radius:8px;padding:8px;margin-bottom:6px}}
.sec h2{{font-size:12px;color:#93c5fd;margin-bottom:6px;display:flex;align-items:center;gap:4px}}
.tbl{{width:100%;border-collapse:collapse;font-size:11px}}
.tbl th{{text-align:left;color:#64748b;font-weight:500;padding:3px 4px;border-bottom:1px solid #1e293b;font-size:9px;text-transform:uppercase}}
.tbl td{{padding:3px 4px;border-bottom:1px solid #0f172a;font-family:'SF Mono',monospace;font-size:11px}}
.w{font-family:inherit}
.chart{{display:flex;align-items:flex-end;gap:2px;height:40px;margin:4px 0}}
.chart i{{flex:1;background:linear-gradient(to top,#2563eb,#38bdf8);border-radius:1px;min-height:2px}}
.ftr{{text-align:center;color:#334155;font-size:10px;margin:12px 0 4px}}
.tag{{display:inline-block;padding:1px 5px;border-radius:3px;font-size:9px;font-weight:600}}
.tag.g{{background:#064e3b;color:#4ade80}} .tag.r{{background:#7f1d1d;color:#f87171}}
@media(max-width:500px){{.stats{{grid-template-columns:repeat(3,1fr)}}}}
</style></head><body>
<div class="hdr"><h1>🌤️ 天气交易盘</h1><span class="ts">{datetime.now(timezone.utc).strftime('%m/%d %H:%M')} UTC</span></div>

<div class="stats">
  <div class="st"><div class="v {'g' if s['total_pnl']>=0 else 'r'}">${s['total_equity']:.1f}</div><div class="l">权益</div></div>
  <div class="st"><div class="v {'g' if s['total_pnl']>=0 else 'r'}">{s['total_return_pct']:+.1f}%</div><div class="l">收益率</div></div>
  <div class="st"><div class="v">${s['cash']:.1f}</div><div class="l">现金</div></div>
  <div class="st"><div class="v">{s['open_positions']}/5</div><div class="l">持仓</div></div>
  <div class="st"><div class="v">{s['closed_trades']}</div><div class="l">已平仓</div></div>
  <div class="st"><div class="v">{s['win_rate']:.0% if s['closed_trades']>0 else '—'}</div><div class="l">胜率</div></div>
</div>

<div class="sec"><h2>📈 资金曲线</h2><div class="chart">{bars}</div></div>

<div class="sec"><h2>📋 持仓 ({s['open_positions']})</h2>{"".join(f'<div style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid #0f172a;font-size:11px"><span>{x["d"]} {x["q"]}</span><span><span class="{x["cl"]}">{x["p"]}</span> <span style="color:#64748b;font-size:10px">{x["cost"]}</span></span></div>' for x in open_pos) if open_pos else '<div style="color:#475569;font-size:11px">无持仓</div>'}</div>

<div class="sec"><h2>📜 交易记录</h2>{"".join(f'<div style="display:flex;justify-content:space-between;padding:2px 0;font-size:11px;border-bottom:1px solid #0f172a"><span>{x["r"]} {x["d"]} {x["q"][:38]}</span><span class="{x["cl"]}">{x["p"]}</span></div>' for x in trades) if trades else '<div style="color:#475569;font-size:11px">暂无记录</div>'}</div>

<div class="ftr">$100启动 · {'🟢数据一致' if s['data_healthy'] else '🔴异常'}</div>
</body></html>"""
    return html

@app.route("/")
def index():
    return load()

@app.route("/api")
def api():
    return jsonify(PaperTrading(100.0).get_summary())

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=5050)
    p.add_argument("--host", default="0.0.0.0")
    args = p.parse_args()
    print(f"🌤️  天气交易盘 → http://localhost:{args.port}")
    app.run(host=args.host, port=args.port)

if __name__ == "__main__":
    main()
