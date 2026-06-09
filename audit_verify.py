#!/usr/bin/env python3
"""
🔐 虚拟盘交易真实性复核
逐笔验证：入场价、出场价、股数、PnL 计算是否精确无误
"""
import json
from pathlib import Path
import sys
BASE = Path(__file__).parent
sys.path.insert(0, str(BASE))

with open(BASE / "data_storage" / "papertrade.json") as f:
    data = json.load(f)

initial = 100.0
capital = data['capital']
closed = data['closed_trades']
open_pos = [p for p in data['positions'] if p['status'] == 'open']

print("=" * 70)
print("  🔐 虚拟盘交易真实性复核")
print("=" * 70)

# ===== 逐笔验证已平仓交易 =====
print(f"\n📜 已平仓交易 ({len(closed)} 笔)")
print("-" * 70)
total_cost = 0
total_return = 0

for i, t in enumerate(closed):
    entry = t['entry_price']
    exit_p = t['exit_price']
    cost = t['cost']
    shares = cost / entry
    direction = t['direction']
    reason = t['exit_reason']
    recorded_pnl = t['pnl']
    recorded_pnl_pct = t['pnl_pct']
    
    # 验证股数: cost / entry_price = shares
    computed_shares = cost / entry
    share_ok = abs(computed_shares - t['shares']) < 0.01
    
    # 验证 PnL
    if direction == 'buy_yes':
        expected_pnl = (exit_p - entry) / entry * cost
    else:
        expected_pnl = (entry - exit_p) / entry * cost
    expected_pnl_pct = expected_pnl / cost
    
    pnl_ok = abs(expected_pnl - recorded_pnl) < 0.01
    
    status = "✅" if (share_ok and pnl_ok) else "❌"
    total_cost += cost
    total_return += cost + expected_pnl
    
    direction_cn = "做多(Yes)" if direction == 'buy_yes' else "做空(No)"
    reason_emoji = {"take_profit": "🎯止盈", "stop_loss": "🛑止损", "expiring": "⏰到期"}.get(reason, reason)
    pnl_str = f"+${expected_pnl:.2f}" if expected_pnl >= 0 else f"-${abs(expected_pnl):.2f}"
    
    print(f"  {status} #{i+1}: {direction_cn}")
    print(f"      市场: {t['question'][:50]}")
    print(f"      入场: ${entry:.4f} → 出场: ${exit_p:.4f}")
    print(f"      股数: {t['shares']:.1f} {'✅' if share_ok else '❌'}")
    print(f"      成本: ${cost:.2f}")
    print(f"      盈亏: {pnl_str} ({recorded_pnl_pct*100:+.2f}%) {'✅' if pnl_ok else '❌'}")
    print(f"      原因: {reason_emoji}")
    print()

# ===== 逐笔验证持仓 =====
print(f"📋 当前持仓 ({len(open_pos)} 笔)")
print("-" * 70)
total_position_value = 0

for i, p in enumerate(open_pos):
    entry = p['entry_price']
    current = p.get('current_price', entry)
    cost = p['cost']
    shares = cost / entry
    direction = p['direction']
    
    computed_shares = cost / entry
    share_ok = abs(computed_shares - p['shares']) < 0.01
    
    if direction == 'buy_yes':
        expected_pnl = (current - entry) / entry * cost
    else:
        expected_pnl = (entry - current) / entry * cost
    
    recorded_pnl = p.get('pnl', 0)
    pnl_ok = abs(expected_pnl - recorded_pnl) < 0.01
    
    market_value = current * p['shares']
    total_position_value += market_value
    
    status = "✅" if (share_ok and pnl_ok) else "❌"
    direction_cn = "做多(Yes)" if direction == 'buy_yes' else "做空(No)"
    
    print(f"  {status} #{i+1}: {direction_cn}")
    print(f"      市场: {p['question'][:50]}")
    print(f"      入场: ${entry:.4f} → 现价: ${current:.4f}")
    print(f"      市值: ${market_value:.2f}")
    print(f"      PnL: ${expected_pnl:+.2f} {'✅' if pnl_ok else '❌'}")
    print()

# ===== 总体校验 =====
print("=" * 70)
print("  📊 总体校验")
print("=" * 70)

computed_equity = capital + total_position_value
total_pnl = computed_equity - initial
total_realized_pnl = sum(t['pnl'] for t in closed)
total_floating_pnl = sum(p.get('pnl', 0) for p in open_pos)

print(f"\n💰 现金:            ${capital:<8.4f}")
print(f"📦 持仓市值:        ${total_position_value:<8.4f}")
print(f"📈 总权益:          ${computed_equity:<8.4f}")

print(f"\n📊 盈亏明细:")
print(f"   已实现 PnL:      ${total_realized_pnl:<+8.2f}")
print(f"   浮动 PnL:        ${total_floating_pnl:<+8.2f}")
print(f"   总 PnL:          ${total_pnl:<+8.2f}")
print(f"   收益率:          {total_pnl/initial*100:+7.2f}%")

print(f"\n💰 现金流动验证:")
cash_flow = initial
print(f"   初始资金:        ${cash_flow:.2f}")
# 所有开仓成本
all_costs = sum(p['cost'] for p in data['positions'])
# 所有平仓返回
all_returns = sum(t['cost'] + t['pnl'] for t in closed)
cash_flow = initial - all_costs + all_returns
print(f"   - 总开仓成本:    ${all_costs:.2f}")
print(f"   + 平仓返回:      ${all_returns:.2f}")
print(f"   = 计算现金:      ${cash_flow:.2f}")
print(f"   记录现金:        ${capital:.2f}")
print(f"   偏差:            ${abs(cash_flow - capital):.4f} {'✅' if abs(cash_flow - capital) < 0.01 else '❌'}")

print(f"\n📈 权益曲线验证:")
print(f"   曲线第1点:       ${data['equity_curve'][0]['equity']:<8.2f}")
print(f"   曲线最后点:      ${data['equity_curve'][-1]['equity']:<8.2f}")
print(f"   计算值:          ${computed_equity:<8.2f}")
print(f"   偏差:            ${abs(computed_equity - data['equity_curve'][-1]['equity']):.4f}")

print(f"\n{'='*70}")
print(f"  🏆 最终成绩: ${initial:.0f} → ${computed_equity:.2f} ({total_pnl/initial*100:+.2f}%)")
print(f"  总交易: {len(closed)} 笔已平仓 + {len(open_pos)} 笔持仓")
wins = [t for t in closed if t['pnl'] > 0]
losses = [t for t in closed if t['pnl'] <= 0]
print(f"  胜率: {len(wins)}胜/{len(losses)}负 = {len(wins)/len(closed)*100:.0f}%")
print(f"{'='*70}")
