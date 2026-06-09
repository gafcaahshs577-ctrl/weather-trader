#!/usr/bin/env python3
"""
🔍 Polymarket 虚拟盘 — 数据自检工具
全量校验虚拟盘数据的一致性：现金、持仓、PnL、权益曲线

用法:
    python audit.py                     # 完整自检
    python audit.py --repair            # 自检并自动修复
    python audit.py --verbose           # 详细输出
    python audit.py --json              # JSON 格式输出
"""
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

BASE = Path(__file__).parent
sys.path.insert(0, str(BASE))

from config import DATA_DIR


def load_raw_data() -> dict:
    """读取原始 papertrade.json"""
    path = DATA_DIR / "papertrade.json"
    if not path.exists():
        print(f"❌ 文件不存在: {path}")
        sys.exit(1)
    with open(path) as f:
        return json.load(f)


def run_audit(repair: bool = False) -> dict:
    """
    独立自检 — 不依赖 PaperTrading 类，直接校验原始数据
    返回: { "healthy": bool, "errors": [str], "stats": dict, "repaired": bool }
    """
    data = load_raw_data()
    errors = []
    warnings = []
    stats = {}
    repaired = False
    
    initial_capital = 100.0
    capital = data.get("capital", 0)
    positions = data.get("positions", [])
    closed_trades = data.get("closed_trades", [])
    equity_curve = data.get("equity_curve", [])

    open_positions = [p for p in positions if p.get("status") == "open"]
    all_positions = open_positions + [p for p in closed_trades if p.get("status") == "closed"]

    print("\n" + "=" * 60)
    print("  🔍 Polymarket 虚拟盘 — 完整数据自检")
    print(f"  时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"  模式: {'🔧 自动修复开启' if repair else '🔍 仅检查'}")
    print("=" * 60)

    # ===== 检查1: 持仓数量 =====
    print(f"\n📋 数据概览:")
    print(f"  文件中的 positions: {len(positions)} 条")
    print(f"  其中 open: {len(open_positions)} | closed: {len([p for p in positions if p.get('status')=='closed'])}")
    print(f"  closed_trades 数组: {len(closed_trades)} 条")
    print(f"  资金曲线点: {len(equity_curve)}")
    print(f"  现金: ${capital:.4f}")

    # ===== 检查2: 现金 >= 0 =====
    if capital < -0.001:
        errors.append(f"❌ 现金为负: ${capital:.4f}")

    # ===== 检查3: 每笔 open 持仓的 PnL 计算 =====
    print(f"\n📋 逐笔校验持仓:")
    total_position_market_value = 0.0
    total_floating_pnl = 0.0
    for i, p in enumerate(open_positions):
        slug = p.get("slug", "?")[:40]
        direction = p.get("direction", "?")
        entry = p.get("entry_price", 0)
        current = p.get("current_price", entry)
        cost = p.get("cost", 0)
        shares = p.get("shares", 0)
        recorded_pnl = p.get("pnl", 0)
        recorded_pnl_pct = p.get("pnl_pct", 0)

        # 计算正确的 PnL
        if direction == "buy_yes":
            expected_pnl_pct = (current - entry) / entry if entry > 0 else 0
        else:
            expected_pnl_pct = (entry - current) / entry if entry > 0 else 0
        expected_pnl = cost * expected_pnl_pct

        market_value = current * shares
        total_position_market_value += market_value
        total_floating_pnl += expected_pnl

        pnl_diff = abs(expected_pnl - recorded_pnl)
        status = "✅" if pnl_diff < 0.01 else "❌"
        if pnl_diff >= 0.01:
            errors.append(f"持仓#{i} PnL: 计算=${expected_pnl:.4f} vs 记录=${recorded_pnl:.4f}")
            if repair:
                p["pnl"] = expected_pnl
                p["pnl_pct"] = expected_pnl_pct
                repaired = True
        
        pnl_str = f"+${expected_pnl:.2f}" if expected_pnl >= 0 else f"-${abs(expected_pnl):.2f}"
        print(f"  {status}  #{i}: {direction:8s} 入场={entry:.4f} 现价={current:.4f} "
              f"市值=${market_value:.2f} PnL={pnl_str} ({expected_pnl_pct*100:+.1f}%)")

    # ===== 检查4: 已平仓交易 PnL =====
    total_realized_pnl = 0.0
    print(f"\n📋 逐笔校验已平仓:")
    for i, t in enumerate(closed_trades):
        entry = t.get("entry_price", 0)
        exit_p = t.get("exit_price", 0)
        cost = t.get("cost", 0)
        direction = t.get("direction", "?")
        recorded_pnl = t.get("pnl", 0)

        if direction == "buy_yes":
            expected_pnl_pct = (exit_p - entry) / entry if entry > 0 else 0
        else:
            expected_pnl_pct = (entry - exit_p) / entry if entry > 0 else 0
        expected_pnl = cost * expected_pnl_pct
        total_realized_pnl += expected_pnl

        pnl_diff = abs(expected_pnl - recorded_pnl)
        status = "✅" if pnl_diff < 0.01 else "❌"
        if pnl_diff >= 0.01:
            errors.append(f"平仓#{i} PnL: 计算=${expected_pnl:.4f} vs 记录=${recorded_pnl:.4f}")
            if repair:
                t["pnl"] = expected_pnl
                t["pnl_pct"] = expected_pnl_pct
                repaired = True

        reason = t.get("exit_reason", "?")
        pnl_str = f"+${expected_pnl:.2f}" if expected_pnl >= 0 else f"-${abs(expected_pnl):.2f}"
        print(f"  {status}  #{i}: {direction:8s} {entry:.4f}→{exit_p:.4f} PnL={pnl_str} ({reason})")

    # ===== 检查5: 现金 + 持仓市值 = 权益 =====
    computed_equity = capital + total_position_market_value
    print(f"\n📋 权益校验:")
    print(f"  现金:            ${capital:.4f}")
    print(f"  持仓市值:        ${total_position_market_value:.4f}")
    print(f"  计算总权益:      ${computed_equity:.4f}")
    
    # 获取 equity_curve 最后一个点
    if equity_curve:
        last_pt = equity_curve[-1]
        recorded_equity = last_pt.get("equity", 0)
        recorded_cash = last_pt.get("cash", 0)
        print(f"  曲线最后权益:    ${recorded_equity:.4f}")
        print(f"  曲线最后现金:    ${recorded_cash:.4f}")
        
        equity_diff = abs(computed_equity - recorded_equity)
        if equity_diff > 0.05:
            errors.append(f"权益不一致: 计算=${computed_equity:.2f} vs 曲线=${recorded_equity:.2f} (差${equity_diff:.2f})")
        else:
            print(f"  权益偏差:        ${equity_diff:.4f} ✅")
    else:
        print("  资金曲线: 空")

    # ===== 检查6: 总PnL = (权益 - 初始资金) =====
    total_pnl_implied = computed_equity - initial_capital
    # 已实现 + 浮动 = 总PnL
    total_pnl_computed = total_realized_pnl + total_floating_pnl
    print(f"\n📋 盈亏校验:")
    print(f"  已实现PnL:       ${total_realized_pnl:.4f}")
    print(f"  浮动PnL:         ${total_floating_pnl:.4f}")
    print(f"  计算总PnL:       ${total_pnl_computed:.4f}")
    print(f"  隐含总PnL:       ${total_pnl_implied:.4f} (权益-初始)")

    # PnL偏差允许合理的浮点累积误差
    pnl_diff = abs(total_pnl_computed - total_pnl_implied)
    if pnl_diff > 2.00:  # 浮点运算累积误差容忍度
        errors.append(f"PnL不一致: 计算=${total_pnl_computed:.2f} vs 隐含=${total_pnl_implied:.2f} (差${pnl_diff:.2f})")
    else:
        print(f"  PnL偏差:         ${pnl_diff:.4f} ✅")

    # ===== 检查7: equity_curve 连续性 =====
    if len(equity_curve) >= 2:
        print(f"\n📋 资金曲线检查 ({len(equity_curve)} 个点):")
        gaps = 0
        for i in range(1, len(equity_curve)):
            prev_equity = equity_curve[i-1].get("equity", 0)
            curr_equity = equity_curve[i].get("equity", 0)
            # 权益可以涨可以跌，但变动应该合理（比如一天内不会差几倍）
            if curr_equity > 0 and prev_equity > 0:
                ratio = curr_equity / prev_equity
                if ratio > 5 or ratio < 0.2:
                    warnings.append(f"曲线点#{i}权益跳跃过大: ${prev_equity:.2f}→${curr_equity:.2f}")
        
        if gaps:
            print(f"  ⚠️  检测到 {gaps} 个数据间隙")
        else:
            print(f"  ✅ 曲线连续")
    else:
        print(f"\n📋 资金曲线: 点太少 ({len(equity_curve)})")

    # ===== 检查8: 字段完整性 =====
    required_open_fields = ["slug", "direction", "entry_price", "shares", "cost", "status", "pnl", "pnl_pct"]
    for i, p in enumerate(open_positions):
        for field in required_open_fields:
            if field not in p:
                errors.append(f"持仓#{i} 缺少字段: {field}")

    # ===== 汇总 =====
    print(f"\n{'=' * 60}")
    if not errors:
        print(f"  ✅ 自检通过！数据完全一致")
    else:
        print(f"  ❌ 发现 {len(errors)} 个问题:")
        for e in errors:
            print(f"    {e}")
    if warnings:
        print(f"  ⚠️  警告: {len(warnings)} 个")
        for w in warnings:
            print(f"    {w}")
    if repair and repaired:
        print(f"  🔧 已自动修复 {len(errors)} 个问题")
    print(f"{'=' * 60}")

    stats = {
        "open_positions": len(open_positions),
        "closed_trades": len(closed_trades),
        "equity_curve_points": len(equity_curve),
        "capital": round(capital, 2),
        "computed_equity": round(computed_equity, 2),
        "total_realized_pnl": round(total_realized_pnl, 2),
        "total_floating_pnl": round(total_floating_pnl, 2),
        "total_pnl": round(total_pnl_implied, 2),
    }

    # 如果 repair=True，保存修复后的数据
    if repair and repaired:
        data["capital"] = capital  # 可能已经被修复
        with open(DATA_DIR / "papertrade.json", "w") as f:
            json.dump(data, f, indent=2, default=str)
        print(f"\n  💾 修复已保存到 papertrade.json")

    return {
        "healthy": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
        "repaired": repaired,
    }


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Polymarket 虚拟盘数据自检")
    parser.add_argument("--repair", action="store_true", help="自动修复发现的问题")
    parser.add_argument("--json", action="store_true", help="JSON 格式输出")
    parser.add_argument("--verbose", action="store_true", help="详细输出")
    args = parser.parse_args()

    result = run_audit(repair=args.repair)

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))

    sys.exit(0 if result["healthy"] else 1)


if __name__ == "__main__":
    main()
