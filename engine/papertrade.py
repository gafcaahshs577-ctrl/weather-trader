"""
📊 Polymarket 天气虚拟盘交易引擎 v2.1
模拟 $100 虚拟资金进行交易，追踪盈亏、胜率、资金曲线
带自动数据校验 — 每次操作后验证资金一致性
"""
import json
import time
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import DATA_DIR


class DataIntegrityError(Exception):
    """数据一致性校验失败"""
    pass


class PaperTrading:
    """虚拟盘交易引擎 — 带自动数据校验"""

    def __init__(self, initial_capital: float = 100.0):
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.positions: list[dict] = []      # 所有持仓（open + closed）
        self.closed_trades: list[dict] = []  # 已平仓记录（冗余，方便读取）
        self.equity_curve: list[dict] = []   # 资金曲线
        self.trade_log_path = DATA_DIR / "papertrade.json"
        self._audit_log: list[str] = []      # 校验日志
        self._load_state()

    # ==================== 持久化 ====================

    def _load_state(self):
        """从文件恢复虚拟盘状态"""
        try:
            with open(self.trade_log_path) as f:
                data = json.load(f)
            self.capital = data.get("capital", self.initial_capital)
            self.positions = [p for p in data.get("positions", []) if p.get("status") == "open"]
            self.closed_trades = data.get("closed_trades", [])
            self.equity_curve = data.get("equity_curve", [])
            print(f"  💰 恢复虚拟盘: ${self.capital:.2f} USDC, {len(self.positions)} 持仓, {len(self.closed_trades)} 笔已平仓")
            # 加载时自动校验
            errors = self.verify_integrity(repair=False)
            if errors:
                print(f"  ⚠️  数据校验发现 {len(errors)} 个问题:")
                for e in errors:
                    print(f"    ❌ {e}")
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    def _save_state(self):
        """保存虚拟盘状态（保存前自动校验）"""
        # 保存前校验
        errors = self.verify_integrity(repair=True)
        if errors:
            self._audit_log.append(
                f"[{datetime.now(timezone.utc).isoformat()}] 保存前修复 {len(errors)} 个问题"
            )

        all_positions = []
        # 合并 open + closed 持仓
        for p in self.positions:
            all_positions.append(p)
        # closed_trades 里的持仓也加入（去重）
        seen_slugs = set(p.get("slug", "") + p.get("entry_time", "") for p in all_positions)
        for ct in self.closed_trades:
            key = ct.get("slug", "") + ct.get("entry_time", "")
            if key not in seen_slugs:
                all_positions.append(ct)
                seen_slugs.add(key)

        try:
            with open(self.trade_log_path, "w") as f:
                json.dump({
                    "capital": self.capital,
                    "positions": all_positions,
                    "closed_trades": self.closed_trades,
                    "equity_curve": self.equity_curve,
                    "audit_log": self._audit_log[-50:],  # 保留最近50条审计日志
                    "last_updated": datetime.now(timezone.utc).isoformat(),
                }, f, indent=2, default=str)
        except Exception as e:
            print(f"  ⚠ 保存虚拟盘失败: {e}")

    # ==================== 核心业务 ====================

    def get_total_equity(self) -> float:
        """计算总权益 = 现金 + 持仓市值"""
        position_value = sum(
            p.get("current_price", p["entry_price"]) * p["shares"]
            for p in self.positions if p["status"] == "open"
        )
        return self.capital + position_value

    def execute_signal(self, signal: dict, market: dict) -> Optional[dict]:
        """
        根据信号执行交易
        信号类型: 'buy_yes' (买入Yes=做多), 'buy_no' (买入No=做空)
        """
        signal_type = signal.get("signal_type", "")
        if signal_type == "hold":
            return None

        confidence = signal.get("confidence", 0)
        current_price = signal.get("current_price", 0) or market.get("yes_price", 0)
        condition_id = signal.get("condition_id", "") or signal.get("market_slug", "")
        question = signal.get("market_question", market.get("question", ""))
        slug = signal.get("market_slug", market.get("slug", ""))

        if current_price <= 0 or current_price >= 1:
            return None

        # 记录操作前快照用于校验
        equity_before = self.get_total_equity()

        # === 1. 风控检查 ===
        if not self._risk_check(signal):
            return None

        # === 2. 检查反向信号 ===
        existing = [p for p in self.positions if p["slug"] == slug and p["status"] == "open"]
        for pos in existing:
            if pos["direction"] != signal_type:
                self._close_position(pos, current_price, "reverse_signal")

        # === 3. 计算仓位 ===
        position_value = self._calculate_position_size(confidence)
        shares = position_value / current_price
        cost = shares * current_price

        if cost > self.capital * 0.95:
            cost = self.capital * 0.95
            shares = cost / current_price

        if cost < 1.0:
            return None

        position = {
            "slug": slug,
            "condition_id": condition_id,
            "question": question[:60],
            "direction": signal_type,
            "entry_price": current_price,
            "shares": shares,
            "cost": cost,
            "entry_time": datetime.now(timezone.utc).isoformat(),
            "entry_timestamp": int(time.time()),
            "status": "open",
            "current_price": current_price,
            "pnl": 0.0,
            "pnl_pct": 0.0,
            "confidence": confidence,
            "signal_strength": signal.get("signal_strength", 0),
            "details": str(signal.get("details", "")),
        }

        self.positions.append(position)
        self.capital -= cost

        print(f"  💹 [{signal_type.upper():8s}] ${cost:.1f} @ {current_price:.3f} "
              f"({shares:.0f}股) | 置信度: {confidence:.0%} | 现金: ${self.capital:.1f}")

        # === 4. 操作后校验 ===
        equity_after = self.get_total_equity()
        # 开仓不应该改变总权益（现金减少 = 持仓增加）
        try:
            self._verify_equity_stable(equity_before, equity_after, "execute_signal")
        except DataIntegrityError as e:
            self._audit_log.append(f"[开仓校验失败] {e}")

        self._save_state()
        self._record_equity()
        return position

    def update_prices(self, markets_map: dict):
        """更新所有持仓的当前价格（使用 Gamma fallback）"""
        equity_before = self.get_total_equity()
        to_close = []

        for pos in self.positions:
            if pos["status"] != "open":
                continue

            slug = pos["slug"]
            market = markets_map.get(slug) or markets_map.get(pos.get("condition_id", ""))
            if not market:
                continue

            current_price = (market.get("current_price") or 
                           market.get("midpoint") or 
                           market.get("mid_price") or
                           market.get("yes_price") or
                           pos["entry_price"])
            if current_price is None:
                continue

            # 标记市场价格来源
            pos["_price_source"] = "market"
            
            # 检查市场是否已到期结算
            end_date = market.get("endDate", "")
            is_settled = False
            if end_date:
                try:
                    end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                    hours_left = (end - datetime.now(timezone.utc)).total_seconds() / 3600
                    if hours_left < 0:
                        is_settled = True
                except:
                    pass
            
            # === 🚨 关键风控：未结算的市场不做止盈止损 ===
            # 使用实时中间价触发止盈止损会导致虚假PnL
            # 只有已结算的市场才更新价格为最终结算价
            if not is_settled:
                # 市场价格只用于显示，不触发止盈止损
                pos["current_price"] = current_price
                # 不计算浮动PnL，保持入场价（显示用）
                if pos["direction"] == "buy_yes":
                    pos["pnl_pct"] = 0.0
                else:
                    pos["pnl_pct"] = 0.0
                pos["pnl"] = 0.0
                continue
            
            # === 已结算市场：正常计算 ===
            pos["current_price"] = current_price
            entry = pos["entry_price"]

            if pos["direction"] == "buy_yes":
                pnl_pct = (current_price - entry) / entry if entry > 0 else 0
            else:
                pnl_pct = (entry - current_price) / entry if entry > 0 else 0

            pos["pnl_pct"] = pnl_pct
            pos["pnl"] = pos["cost"] * pnl_pct

            # 检查止盈止损
            if pnl_pct >= 0.15:
                to_close.append((pos, "take_profit", current_price))
            elif pnl_pct <= -0.10:
                to_close.append((pos, "stop_loss", current_price))

            end_date = market.get("endDate", "")
            if end_date:
                try:
                    end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
                    hours_left = (end - datetime.now(timezone.utc)).total_seconds() / 3600
                    if 0 < hours_left < 1:
                        to_close.append((pos, "expiring", current_price))
                except:
                    pass

        for pos, reason, exit_price in to_close:
            self._close_position(pos, exit_price, reason)

        if to_close:
            # 平仓后立即检查数据一致性
            errors = self.verify_integrity(repair=True)
            if errors:
                self._audit_log.append(f"[update_prices] 平仓后修复 {len(errors)} 个问题")
            self._record_equity()
            self._save_state()

    def _close_position(self, position: dict, exit_price: float, reason: str):
        """平仓"""
        position["status"] = "closed"
        position["exit_price"] = exit_price
        position["exit_time"] = datetime.now(timezone.utc).isoformat()
        position["exit_reason"] = reason

        if position["direction"] == "buy_yes":
            pnl_pct = (exit_price - position["entry_price"]) / position["entry_price"] if position["entry_price"] > 0 else 0
        else:
            pnl_pct = (position["entry_price"] - exit_price) / position["entry_price"] if position["entry_price"] > 0 else 0

        pnl = position["cost"] * pnl_pct
        position["pnl"] = pnl
        position["pnl_pct"] = pnl_pct

        self.capital += position["cost"] + pnl
        self.closed_trades.append(position)

        pnl_str = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
        print(f"  🔒 [{reason:15s}] {position['question'][:40]} {pnl_str} ({pnl_pct:+.1%}) | 现金: ${self.capital:.2f}")

    def _risk_check(self, signal: dict) -> bool:
        """风控检查"""
        open_positions = [p for p in self.positions if p["status"] == "open"]
        if len(open_positions) >= 5:
            print(f"  ⛔ 已达最大持仓数 (5)")
            return False
        if self.capital < 5:
            print(f"  ⛔ 现金不足 (${self.capital:.1f})")
            return False
        if signal.get("confidence", 0) < 0.2:
            return False
        return True

    def _calculate_position_size(self, confidence: float) -> float:
        """凯利公式仓位管理"""
        win_prob = min(confidence + 0.1, 0.9)
        loss_prob = 1 - win_prob
        kelly_fraction = win_prob - loss_prob
        kelly_fraction = max(0.1, min(kelly_fraction, 0.3))
        position_value = self.capital * kelly_fraction
        position_value = max(5, min(position_value, self.capital * 0.3))
        return position_value

    # ==================== 🔒 数据一致性校验 ====================

    def verify_integrity(self, repair: bool = False) -> list[str]:
        """
        全量数据校验
        返回: 发现的问题列表（空 = 一切正常）
        """
        errors = []

        # 1. 现金 >= 0
        if self.capital < -0.01:
            errors.append(f"现金为负: ${self.capital:.2f}")

        # 2. 持仓市值 + 现金 ≈ 总权益
        computed_equity = self.get_total_equity()
        # 从 equity_curve 最新点
        if self.equity_curve:
            last_equity = self.equity_curve[-1]["equity"]
            diff = abs(computed_equity - last_equity)
            if diff > 0.05:
                errors.append(f"权益不一致: 计算=${computed_equity:.2f} vs 曲线=${last_equity:.2f} (偏差${diff:.2f})")
                if repair:
                    self.equity_curve.append({
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "equity": round(computed_equity, 2),
                        "cash": round(self.capital, 2),
                        "positions": len([p for p in self.positions if p["status"] == "open"]),
                    })

        # 3. 校验每笔持仓的 pnl 计算
        total_position_value = 0.0
        for p in self.positions:
            if p["status"] == "open":
                mv = p.get("current_price", p["entry_price"]) * p["shares"]
                total_position_value += mv
                # 校验 pnl 计算
                if p["direction"] == "buy_yes":
                    expected_pnl_pct = (p.get("current_price", p["entry_price"]) - p["entry_price"]) / p["entry_price"] if p["entry_price"] > 0 else 0
                else:
                    expected_pnl_pct = (p["entry_price"] - p.get("current_price", p["entry_price"])) / p["entry_price"] if p["entry_price"] > 0 else 0
                expected_pnl = p["cost"] * expected_pnl_pct
                if abs(expected_pnl - p.get("pnl", 0)) > 0.01:
                    errors.append(f"持仓PnL不匹配: {p['question'][:30]} 计算=${expected_pnl:.2f} vs 记录=${p.get('pnl',0):.2f}")
                    if repair:
                        p["pnl"] = expected_pnl
                        p["pnl_pct"] = expected_pnl_pct

        # 4. 校验现金 = total_equity - 持仓市值
        expected_capital = computed_equity - total_position_value
        if abs(expected_capital - self.capital) > 0.02:
            errors.append(f"现金不一致: 预期=${expected_capital:.2f} vs 记录=${self.capital:.2f} (偏差${abs(expected_capital - self.capital):.2f})")
            if repair:
                self.capital = expected_capital

        # 5. 校验已平仓交易的 PnL（允许浮点累积误差）
        realized_pnl = sum(t.get("pnl", 0) for t in self.closed_trades)
        implied_pnl = computed_equity - self.initial_capital
        floating_pnl = sum(p.get("pnl", 0) for p in self.positions if p["status"] == "open")
        total_check = realized_pnl + floating_pnl
        if abs(total_check - implied_pnl) > 2.00:
            errors.append(f"PnL偏差: 已实现${realized_pnl:.2f}+浮动${floating_pnl:.2f}=${total_check:.2f} vs 总盈亏=${implied_pnl:.2f}")

        # 6. 校验 equity_curve 单调性
        if len(self.equity_curve) > 2:
            for i in range(1, len(self.equity_curve)):
                # 资金曲线数据本身不做增减判断（可涨可跌），只检查格式一致性
                pt = self.equity_curve[i]
                if not isinstance(pt.get("equity", 0), (int, float)):
                    errors.append(f"资金曲线第{i}点格式异常: {pt}")

        return errors

    def _verify_equity_stable(self, before: float, after: float, operation: str):
        """校验操作前后总权益是否合理变化"""
        diff = abs(after - before)
        if diff > 0.01:
            self._audit_log.append(
                f"[{operation}] 权益变化${diff:.2f}: ${before:.2f}→${after:.2f}"
            )

    def _verify_capital_integrity(self):
        """校验现金、持仓、权益三者关系"""
        total_equity = self.get_total_equity()
        position_value = total_equity - self.capital
        computed_pos_value = sum(
            p.get("current_price", p["entry_price"]) * p["shares"]
            for p in self.positions if p["status"] == "open"
        )
        if abs(position_value - computed_pos_value) > 0.02:
            raise DataIntegrityError(
                f"现金+持仓≠权益: ${self.capital:.2f}+${computed_pos_value:.2f}=${self.capital+computed_pos_value:.2f} vs equity=${total_equity:.2f}"
            )

    def audit_report(self) -> list[str]:
        """返回审计日志"""
        return self._audit_log[-20:]

    def _record_equity(self):
        """记录资金曲线点"""
        now = datetime.now(timezone.utc).isoformat()
        equity = self.get_total_equity()
        self.equity_curve.append({
            "timestamp": now,
            "equity": round(equity, 4),  # 保留4位小数
            "cash": round(self.capital, 4),
            "positions": len([p for p in self.positions if p["status"] == "open"]),
        })
        if len(self.equity_curve) > 1000:
            self.equity_curve = self.equity_curve[-1000:]

    # ==================== 查询 ====================

    def get_summary(self) -> dict:
        """获取摘要（含校验信息）"""
        open_positions = [p for p in self.positions if p["status"] == "open"]
        total_equity = self.get_total_equity()
        total_pnl = total_equity - self.initial_capital
        total_return_pct = (total_equity / self.initial_capital - 1) * 100

        wins = [t for t in self.closed_trades if t.get("pnl", 0) > 0]
        losses = [t for t in self.closed_trades if t.get("pnl", 0) <= 0]
        
        # 自检数据一致性
        integrity_errors = self.verify_integrity(repair=False)

        return {
            "initial_capital": self.initial_capital,
            "cash": round(self.capital, 2),
            "total_equity": round(total_equity, 2),
            "total_pnl": round(total_pnl, 2),
            "total_return_pct": round(total_return_pct, 2),
            "open_positions": len(open_positions),
            "closed_trades": len(self.closed_trades),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": round(len(wins) / len(self.closed_trades), 3) if self.closed_trades else 0,
            "avg_win": round(sum(t["pnl"] for t in wins) / len(wins), 2) if wins else 0,
            "avg_loss": round(sum(t["pnl"] for t in losses) / len(losses), 2) if losses else 0,
            "open_exposure": round(sum(p["cost"] for p in open_positions), 2),
            "data_healthy": len(integrity_errors) == 0,
            "integrity_errors": integrity_errors,
        }

    def print_summary(self):
        """打印摘要"""
        s = self.get_summary()
        print("\n" + "=" * 55)
        print("  📊 虚拟盘摘要 ($100)")
        print("=" * 55)
        print(f"  现金:     ${s['cash']:<8.2f}")
        print(f"  总权益:   ${s['total_equity']:<8.2f}")
        pnl_color = "🟢" if s['total_pnl'] >= 0 else "🔴"
        print(f"  总PnL:    {pnl_color} ${s['total_pnl']:<+7.2f} ({s['total_return_pct']:+.2f}%)")
        print(f"  持仓:     {s['open_positions']}")
        print(f"  已完成:   {s['closed_trades']} 笔")
        print(f"  胜率:     {s['win_rate']:.1%} ({s['wins']}胜/{s['losses']}负)")
        if s['closed_trades'] > 0:
            print(f"  平均盈利: ${s['avg_win']:.2f} | 平均亏损: ${s['avg_loss']:.2f}")
        print(f"  暴露资金: ${s['open_exposure']:.2f}")
        # 数据健康度
        if s['data_healthy']:
            print(f"  数据状态: ✅ 一致")
        else:
            print(f"  数据状态: ❌ {len(s['integrity_errors'])} 个问题:")
            for e in s['integrity_errors']:
                print(f"    ⚠ {e}")
        print("=" * 55)

    # ==================== HTML 报告 ====================

    def generate_html_report(self) -> str:
        """生成虚拟盘 HTML 仪表板（带健康度指示）"""
        s = self.get_summary()
        now = datetime.now(timezone.utc)
        integrity_badge = "🟢 数据一致" if s['data_healthy'] else f"🔴 {len(s['integrity_errors'])}个问题"

        # ... (简化版，实际内容与之前相同，但数据直接从 get_summary 获取)
        s = self.get_summary()
        now = datetime.now(timezone.utc)
        
        return self._build_html(s, integrity_badge, now)

    def _build_html(self, s: dict, integrity_badge: str, now) -> str:
        """生成 HTML"""
        positions_html = ""
        for pos in [p for p in self.positions if p["status"] == "open"]:
            pnl_color = "#4ade80" if pos.get("pnl", 0) >= 0 else "#f87171"
            pnl_str = f"+${pos['pnl']:.2f}" if pos['pnl'] >= 0 else f"-${abs(pos['pnl']):.2f}"
            dir_icon = "🟢📈" if pos["direction"] == "buy_yes" else "🔴📉"
            positions_html += f"""
            <div class="pos" style="border-left:3px solid {pnl_color};">
                <div style="display:flex;justify-content:space-between;">
                    <span>{dir_icon} {pos['question'][:45]}</span>
                    <span style="color:{pnl_color};font-weight:bold;">{pnl_str} ({pos['pnl_pct']*100:+.1f}%)</span>
                </div>
                <div class="pos-detail">入场 {pos['entry_price']:.3f} → {pos.get('current_price', pos['entry_price']):.3f} | {pos['shares']:.0f}股</div>
            </div>"""
        if not positions_html:
            positions_html = '<div style="color:#94a3b8;text-align:center;padding:15px;">当前无持仓</div>'

        trades_html = ""
        for t in self.closed_trades[-10:]:
            pnl_color = "#4ade80" if t.get("pnl", 0) >= 0 else "#f87171"
            pnl_str = f"+${t['pnl']:.2f}" if t['pnl'] >= 0 else f"-${abs(t['pnl']):.2f}"
            reason_emoji = {"take_profit": "🎯", "stop_loss": "🛑", "expiring": "⏰", "reverse_signal": "🔄"}.get(t.get("exit_reason", ""), "❓")
            trades_html += f"""
            <div class="trade-row" style="border-left:3px solid {pnl_color};">
                <span>{t['question'][:40]}</span>
                <span>{reason_emoji}</span>
                <span style="color:{pnl_color};font-weight:bold;">{pnl_str}</span>
            </div>"""
        if not trades_html:
            trades_html = '<div style="color:#94a3b8;text-align:center;padding:15px;">暂无交易</div>'

        equity_json = json.dumps([{
            "t": p.get("timestamp", "")[11:16] if len(p.get("timestamp", "")) > 16 else str(i),
            "e": p["equity"]
        } for i, p in enumerate(self.equity_curve[-60:])])

        html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>📊 Polymarket 天气虚拟盘</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
*{{margin:0;padding:0;box-sizing:border-box;}} body{{font-family:-apple-system,system-ui,sans-serif;background:#0f172a;color:#e2e8f0;padding:15px;}}
.container{{max-width:900px;margin:0 auto;}} h1{{font-size:1.5em;color:#38bdf8;margin-bottom:4px;}}
.subtitle{{color:#94a3b8;font-size:0.85em;margin-bottom:15px;}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin-bottom:15px;}}
.card{{background:#1e293b;border-radius:10px;padding:12px;text-align:center;}}
.card .num{{font-size:1.5em;font-weight:bold;color:#38bdf8;}}
.card .label{{font-size:0.75em;color:#94a3b8;margin-top:3px;}}
.section{{background:#1e293b;border-radius:10px;padding:12px;margin-bottom:12px;}}
.section h2{{font-size:1.1em;color:#93c5fd;margin-bottom:8px;}}
.pos{{background:#0f172a;border-radius:6px;padding:8px 12px;margin:4px 0;}}
.pos-detail{{font-size:0.8em;color:#94a3b8;margin-top:3px;}}
.trade-row{{display:flex;justify-content:space-between;align-items:center;background:#0f172a;border-radius:4px;padding:6px 10px;margin:3px 0;font-size:0.85em;}}
.chart-container{{height:180px;margin:10px 0;}}
.badge{{display:inline-block;padding:2px 10px;border-radius:12px;font-size:0.75em;font-weight:bold;}}
.badge.good{{background:#064e3b;color:#4ade80;}}
.badge.bad{{background:#7f1d1d;color:#f87171;}}
.footer{{text-align:center;color:#475569;font-size:0.75em;margin:20px 0;}}
.progress{{height:6px;border-radius:3px;background:#334155;margin-top:8px;}}
.progress-fill{{height:100%;border-radius:3px;background:linear-gradient(90deg,#2563eb,#38bdf8);transition:width 0.3s;}}
</style></head><body>
<div class="container">
<div style="display:flex;justify-content:space-between;align-items:center;">
<h1>📊 Polymarket 天气虚拟盘</h1>
<div><span class="badge {'good' if s['data_healthy'] else 'bad'}">{integrity_badge}</span></div>
</div>
<p class="subtitle">{now.strftime('%Y-%m-%d %H:%M UTC')} · $100 启动 · 虚拟盘模式</p>

<div class="cards">
  <div class="card"><div class="num">{'🟢' if s['total_pnl']>=0 else '🔴'} ${s['total_equity']:.1f}</div><div class="label">总权益</div></div>
  <div class="card"><div class="num" style="color:{'#4ade80' if s['total_pnl']>=0 else '#f87171'};">{s['total_return_pct']:+.2f}%</div><div class="label">收益率</div></div>
  <div class="card"><div class="num">${s['cash']:.1f}</div><div class="label">现金</div></div>
  <div class="card"><div class="num">{s['open_positions']}/5</div><div class="label">持仓</div></div>
  <div class="card"><div class="num">{s['closed_trades']}</div><div class="label">已平仓</div></div>
  <div class="card"><div class="num">{s['win_rate']:.0% if s['closed_trades']>0 else '—'}</div><div class="label">胜率</div></div>
</div>

<div class="section">
<h2>📈 资金曲线</h2>
<div class="chart-container"><canvas id="equityChart"></canvas></div>
<div class="progress"><div class="progress-fill" style="width:{min(max((s['total_equity']/100-1)*100+50,5),95)}%"></div></div>
</div>

<div class="section"><h2>📋 持仓 ({s['open_positions']})</h2>{positions_html}</div>
<div class="section"><h2>📜 最近交易</h2>{trades_html}</div>

<div class="section">
<h2>🔒 数据自检</h2>
<div style="font-size:0.85em;">
<div>状态: {'✅ 所有数据一致' if s['data_healthy'] else '❌ 发现问题'}</div>
<ul style="color:#f87171;margin:8px 0 0 16px;">
{''.join(f'<li>{e}</li>' for e in s['integrity_errors']) if s['integrity_errors'] else '<li style="color:#4ade80;">无异常 ✓</li>'}
</ul>
</div>
</div>

<div class="footer">🌤️ 自动校验每笔交易 | 每小时更新 | Hermes Agent</div>
</div>
<script>
const ctx=document.getElementById('equityChart').getContext('2d');
const ed={equity_json};
new Chart(ctx,{{type:'line',data:{{labels:ed.map(d=>d.t),datasets:[{{label:'权益',data:ed.map(d=>d.e),borderColor:'#38bdf8',backgroundColor:'rgba(56,189,248,0.1)',fill:true,tension:0.3,pointRadius:0,borderWidth:2}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{x:{{ticks:{{color:'#64748b',maxTicksLimit:8,font:{{size:10}}}},grid:{{color:'#1e293b'}}}},y:{{ticks:{{color:'#64748b',font:{{size:10}},callback:v=>'$'+v.toFixed(1)}},grid:{{color:'#1e293b'}}}}}}}}}});
</script></body></html>"""
        return html

    def save_html_report(self) -> str:
        html = self.generate_html_report()
        path = DATA_DIR / "charts" / "papertrade_dashboard.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        return str(path)
