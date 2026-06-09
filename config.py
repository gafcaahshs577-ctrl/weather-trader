"""
Polymarket 天气量化交易 — 全局配置
"""
import os
from pathlib import Path

# 项目根目录
ROOT_DIR = Path(__file__).parent.resolve()

# 数据目录
DATA_DIR = ROOT_DIR / "data_storage"
DB_DIR = DATA_DIR / "db"
CHARTS_DIR = DATA_DIR / "charts"
LOGS_DIR = DATA_DIR / "logs"
STRATEGY_DIR = ROOT_DIR / "strategies"

# 创建目录
for d in [DATA_DIR, DB_DIR, CHARTS_DIR, LOGS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# 数据库
DB_PATH = DB_DIR / "weather_trader.db"

# Polymarket API 配置
POLYMARKET_GAMMA = "https://gamma-api.polymarket.com"
POLYMARKET_CLOB = "https://clob.polymarket.com"
POLYMARKET_DATA = "https://data-api.polymarket.com"
API_TIMEOUT = 20  # 秒
USER_AGENT = "weather-trader/1.0"

# 天气相关标签
WEATHER_TAGS = ["weather", "climate", "temperature", "hurricane", "storm", "precipitation"]

# 采集配置
COLLECT_INTERVAL_MINUTES = 60  # 默认采集间隔
PRICE_HISTORY_INTERVAL = "1d"  # 价格历史时间范围: 1d, 1w, 1m, 3m, 6m, 1y, all
PRICE_HISTORY_FIDELITY = 200   # 价格历史数据点数量

# 交易配置
DEFAULT_POSITION_SIZE = 100    # 默认每笔交易 USDC
MIN_PROFIT_THRESHOLD = 0.02    # 最小盈利阈值 2%
MAX_POSITIONS = 5              # 最大同时持仓
SLIPPAGE_TOLERANCE = 0.005     # 滑点容忍度 0.5%

# 更新间隔
UPDATE_INTERVAL_MINUTES = 15   # 监控模式更新间隔
WEATHER_FORECAST_HOURS = 48    # 天气预报时长

# 策略参数（用于旧版兼容）
STRATEGY = {
    "deviation_threshold": 0.10,
    "min_volume_usdc": 1000,
    "min_liquidity_usdc": 500,
    "max_spread": 0.05,
    "position_size_pct": 0.25,
    "take_profit": 0.15,
    "stop_loss": 0.10,
    "max_positions": 5,
    "trailing_stop_pct": 0.05,
}

# 旧版文件路径兼容
MARKET_CACHE_FILE = DATA_DIR / "market_cache.json"
PRICE_HISTORY_DB = DATA_DIR / "price_history.db"
TRADE_LOG_FILE = DATA_DIR / "trade_log.json"
SIGNALS_LOG_FILE = DATA_DIR / "signals_log.json"
BACKTEST_RESULTS_FILE = DATA_DIR / "backtest_results.json"
STRATEGY_PARAMS_FILE = DATA_DIR / "strategy_params.json"
CITIES = {}  # 旧版 CITIES 引用（实际在 weather.py 中）

# 策略配置
DEFAULT_STRATEGY = "mean_reversion"
LOOKBACK_PERIODS = {
    "mean_reversion": 20,   # 均值回归的滚动窗口
    "trend_following": 14,  # 趋势跟踪的 EMA 周期
    "arb": 5,               # 套利检测窗口
}

# 信号强度阈值
SIGNAL_THRESHOLDS = {
    "strong_buy": 0.15,    # 偏差 > 15% → 强烈买入
    "buy": 0.08,           # 偏差 > 8% → 买入
    "hold": 0.03,          # 偏差 < 3% → 持有
    "sell": -0.08,         # 偏差 < -8% → 卖出
    "strong_sell": -0.15,  # 偏差 < -15% → 强烈卖出
}

# 自我迭代配置
OPTIMIZATION_PERIOD_DAYS = 7       # 每7天优化一次
OPTIMIZATION_METRIC = "sharpe"     # 优化目标: sharpe, sortino, profit, win_rate
LEARNING_RATE = 0.1                # 参数更新幅度

# Hermes 集成
# 可以通过 Hermes cron 定时执行
# 配置示例见 setup_cron.py
