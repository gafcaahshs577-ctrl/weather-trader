"""
数据库管理 — SQLite 存储市场数据、交易日志、策略绩效
"""
import sqlite3
import json
from datetime import datetime
from pathlib import Path
from typing import Optional
from config import DB_PATH


class Database:
    """SQLite 持久化存储"""
    
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_tables()
    
    def _init_tables(self):
        """初始化数据库表结构"""
        self.conn.executescript("""
        -- 天气市场快照表
        CREATE TABLE IF NOT EXISTS market_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            market_id TEXT NOT NULL,
            question TEXT NOT NULL,
            slug TEXT,
            condition_id TEXT,
            yes_price REAL NOT NULL,
            no_price REAL NOT NULL,
            volume REAL DEFAULT 0,
            liquidity REAL DEFAULT 0,
            open_interest REAL DEFAULT 0,
            event_title TEXT,
            event_slug TEXT,
            active INTEGER DEFAULT 1,
            closed INTEGER DEFAULT 0,
            UNIQUE(timestamp, market_id)
        );
        
        -- 价格历史缓存（从 CLOB API 获取）
        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            market_slug TEXT NOT NULL,
            timestamp INTEGER NOT NULL,
            price REAL NOT NULL,
            collected_at TEXT NOT NULL,
            UNIQUE(market_slug, timestamp)
        );
        
        -- 交易信号表
        CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            market_slug TEXT NOT NULL,
            market_question TEXT,
            current_price REAL NOT NULL,
            fair_value REAL NOT NULL,
            deviation_pct REAL NOT NULL,
            signal_type TEXT NOT NULL,
            confidence REAL NOT NULL,
            strategy TEXT NOT NULL,
            details TEXT
        );
        
        -- 交易日志表
        CREATE TABLE IF NOT EXISTS trade_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            market_slug TEXT NOT NULL,
            market_question TEXT,
            action TEXT NOT NULL,
            entry_price REAL NOT NULL,
            exit_price REAL,
            position_size REAL DEFAULT 0,
            pnl REAL,
            pnl_pct REAL,
            strategy TEXT,
            signal_type TEXT,
            exit_reason TEXT,
            notes TEXT
        );
        
        -- 策略绩效表
        CREATE TABLE IF NOT EXISTS strategy_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            strategy_name TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            total_trades INTEGER DEFAULT 0,
            win_trades INTEGER DEFAULT 0,
            loss_trades INTEGER DEFAULT 0,
            win_rate REAL DEFAULT 0,
            total_pnl REAL DEFAULT 0,
            avg_win REAL DEFAULT 0,
            avg_loss REAL DEFAULT 0,
            max_drawdown REAL DEFAULT 0,
            sharpe_ratio REAL DEFAULT 0,
            sortino_ratio REAL DEFAULT 0,
            profit_factor REAL DEFAULT 0,
            total_returns_pct REAL DEFAULT 0,
            trades_per_day REAL DEFAULT 0
        );
        
        -- 策略参数表（自我迭代用）
        CREATE TABLE IF NOT EXISTS strategy_params (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            strategy_name TEXT NOT NULL,
            param_name TEXT NOT NULL,
            param_value REAL NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(strategy_name, param_name)
        );
        
        -- 市场基础信息表
        CREATE TABLE IF NOT EXISTS market_info (
            market_slug TEXT PRIMARY KEY,
            question TEXT NOT NULL,
            condition_id TEXT,
            yes_token_id TEXT,
            no_token_id TEXT,
            event_title TEXT,
            event_slug TEXT,
            event_id TEXT,
            end_date TEXT,
            first_seen TEXT NOT NULL,
            active INTEGER DEFAULT 1
        );
        
        CREATE INDEX IF NOT EXISTS idx_market_snapshots_ts ON market_snapshots(timestamp);
        CREATE INDEX IF NOT EXISTS idx_market_snapshots_slug ON market_snapshots(slug);
        CREATE INDEX IF NOT EXISTS idx_price_history_slug ON price_history(market_slug);
        CREATE INDEX IF NOT EXISTS idx_signals_ts ON signals(timestamp);
        CREATE INDEX IF NOT EXISTS idx_trade_logs_ts ON trade_logs(timestamp);
        CREATE INDEX IF NOT EXISTS idx_trade_logs_strategy ON trade_logs(strategy);
        """)
        self.conn.commit()
    
    def save_market_snapshot(self, market: dict) -> int:
        """保存市场快照"""
        cur = self.conn.execute("""
            INSERT OR IGNORE INTO market_snapshots 
            (timestamp, market_id, question, slug, condition_id, yes_price, no_price,
             volume, liquidity, open_interest, event_title, event_slug, active, closed)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            datetime.utcnow().isoformat(),
            market.get("market_id", ""),
            market.get("question", ""),
            market.get("slug", ""),
            market.get("condition_id", ""),
            market.get("yes_price", 0),
            market.get("no_price", 0),
            market.get("volume", 0),
            market.get("liquidity", 0),
            market.get("open_interest", 0),
            market.get("event_title", ""),
            market.get("event_slug", ""),
            1 if market.get("active", True) else 0,
            1 if market.get("closed", False) else 0,
        ))
        self.conn.commit()
        return cur.lastrowid or 0
    
    def save_price_history(self, slug: str, history: list[dict]):
        """批量保存价格历史"""
        now = datetime.utcnow().isoformat()
        rows = [(slug, p["t"], p["p"], now) for p in history]
        self.conn.executemany("""
            INSERT OR IGNORE INTO price_history (market_slug, timestamp, price, collected_at)
            VALUES (?, ?, ?, ?)
        """, rows)
        self.conn.commit()
    
    def save_signal(self, signal: dict):
        """保存交易信号"""
        self.conn.execute("""
            INSERT INTO signals (timestamp, market_slug, market_question, current_price,
                                 fair_value, deviation_pct, signal_type, confidence, strategy, details)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            signal["timestamp"],
            signal["market_slug"],
            signal["market_question"],
            signal["current_price"],
            signal["fair_value"],
            signal["deviation_pct"],
            signal["signal_type"],
            signal["confidence"],
            signal["strategy"],
            signal.get("details", ""),
        ))
        self.conn.commit()
    
    def save_trade_log(self, trade: dict):
        """保存交易日志"""
        self.conn.execute("""
            INSERT INTO trade_logs (timestamp, market_slug, market_question, action,
                                    entry_price, exit_price, position_size, pnl, pnl_pct,
                                    strategy, signal_type, exit_reason, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            trade.get("timestamp"),
            trade.get("market_slug"),
            trade.get("market_question"),
            trade.get("action"),
            trade.get("entry_price", 0),
            trade.get("exit_price"),
            trade.get("position_size", 0),
            trade.get("pnl"),
            trade.get("pnl_pct"),
            trade.get("strategy", ""),
            trade.get("signal_type", ""),
            trade.get("exit_reason", ""),
            trade.get("notes", ""),
        ))
        self.conn.commit()
    
    def save_strategy_metrics(self, metrics: dict):
        """保存策略绩效"""
        self.conn.execute("""
            INSERT INTO strategy_metrics 
            (strategy_name, timestamp, total_trades, win_trades, loss_trades, win_rate,
             total_pnl, avg_win, avg_loss, max_drawdown, sharpe_ratio, sortino_ratio,
             profit_factor, total_returns_pct, trades_per_day)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            metrics["strategy_name"],
            datetime.utcnow().isoformat(),
            metrics.get("total_trades", 0),
            metrics.get("win_trades", 0),
            metrics.get("loss_trades", 0),
            metrics.get("win_rate", 0),
            metrics.get("total_pnl", 0),
            metrics.get("avg_win", 0),
            metrics.get("avg_loss", 0),
            metrics.get("max_drawdown", 0),
            metrics.get("sharpe_ratio", 0),
            metrics.get("sortino_ratio", 0),
            metrics.get("profit_factor", 0),
            metrics.get("total_returns_pct", 0),
            metrics.get("trades_per_day", 0),
        ))
        self.conn.commit()
    
    def save_strategy_param(self, strategy_name: str, param_name: str, param_value: float):
        """保存策略参数（用于自我迭代）"""
        self.conn.execute("""
            INSERT OR REPLACE INTO strategy_params (strategy_name, param_name, param_value, updated_at)
            VALUES (?, ?, ?, ?)
        """, (strategy_name, param_name, param_value, datetime.utcnow().isoformat()))
        self.conn.commit()
    
    def get_strategy_params(self, strategy_name: str) -> dict:
        """获取策略参数"""
        rows = self.conn.execute(
            "SELECT param_name, param_value FROM strategy_params WHERE strategy_name = ?",
            (strategy_name,)
        ).fetchall()
        return {r["param_name"]: r["param_value"] for r in rows}
    
    def get_market_snapshots(self, slug: str, limit: int = 100) -> list[dict]:
        """获取市场快照历史"""
        rows = self.conn.execute("""
            SELECT * FROM market_snapshots 
            WHERE slug = ? 
            ORDER BY timestamp DESC 
            LIMIT ?
        """, (slug, limit)).fetchall()
        return [dict(r) for r in rows]
    
    def get_price_history(self, slug: str, limit: int = 500) -> list[dict]:
        """获取价格历史"""
        rows = self.conn.execute("""
            SELECT * FROM price_history 
            WHERE market_slug = ? 
            ORDER BY timestamp ASC 
            LIMIT ?
        """, (slug, limit)).fetchall()
        return [dict(r) for r in rows]
    
    def get_signals(self, strategy: Optional[str] = None, limit: int = 50) -> list[dict]:
        """获取交易信号"""
        if strategy:
            rows = self.conn.execute("""
                SELECT * FROM signals WHERE strategy = ? ORDER BY timestamp DESC LIMIT ?
            """, (strategy, limit)).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM signals ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
    
    def get_trade_logs(self, strategy: Optional[str] = None, limit: int = 100) -> list[dict]:
        """获取交易日志"""
        if strategy:
            rows = self.conn.execute("""
                SELECT * FROM trade_logs WHERE strategy = ? ORDER BY timestamp DESC LIMIT ?
            """, (strategy, limit)).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM trade_logs ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
    
    def get_latest_metrics(self, strategy_name: str) -> Optional[dict]:
        """获取最新策略绩效"""
        row = self.conn.execute("""
            SELECT * FROM strategy_metrics 
            WHERE strategy_name = ? 
            ORDER BY timestamp DESC LIMIT 1
        """, (strategy_name,)).fetchone()
        return dict(row) if row else None
    
    def get_tracked_markets(self) -> list[dict]:
        """获取所有跟踪中的市场"""
        rows = self.conn.execute(
            "SELECT * FROM market_info WHERE active = 1 ORDER BY first_seen DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    
    def upsert_market_info(self, market: dict):
        """更新市场基本信息"""
        self.conn.execute("""
            INSERT OR REPLACE INTO market_info 
            (market_slug, question, condition_id, yes_token_id, no_token_id,
             event_title, event_slug, event_id, end_date, active, first_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(
                (SELECT first_seen FROM market_info WHERE market_slug = ?),
                ?
            ))
        """, (
            market["slug"],
            market["question"],
            market.get("condition_id", ""),
            market.get("yes_token_id", ""),
            market.get("no_token_id", ""),
            market.get("event_title", ""),
            market.get("event_slug", ""),
            market.get("event_id", ""),
            market.get("end_date"),
            1,
            market["slug"],
            datetime.utcnow().isoformat(),
        ))
        self.conn.commit()
    
    def close(self):
        self.conn.close()
    
    def __enter__(self):
        return self
    
    def __exit__(self, *args):
        self.close()
