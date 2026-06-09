# 🌤️ Polymarket 天气量化交易系统

自动监控 Polymarket 天气预测市场，执行量化交易策略，并进行自我迭代优化。

## 功能概览

1. **数据采集** — 定时抓取天气市场的价格、订单簿、历史数据
2. **量化策略** — 多种交易策略（均值回归、趋势跟踪、套利）
3. **自动交易信号** — 基于策略生成买入/卖出/持有信号
4. **回测引擎** — 在历史数据上验证策略表现
5. **自我迭代** — 记录交易日志，自动评估和优化策略参数
6. **定时执行** — 通过 cron 定期运行监控和交易

## 项目结构

```
weather_trader/
├── config.py              # 全局配置
├── data/
│   ├── collector.py       # Polymarket API 数据采集
│   └── models.py          # 数据模型
├── strategies/
│   ├── base.py            # 策略基类
│   ├── mean_reversion.py  # 均值回归策略
│   ├── trend_following.py # 趋势跟踪策略
│   └── arb.py             # 套利策略
├── engine/
│   ├── trader.py          # 交易引擎（信号生成）
│   ├── backtest.py        # 回测引擎
│   └── optimizer.py       # 自我迭代/参数优化
├── db/
│   ├── database.py        # SQLite 数据库管理
│   └── schema.sql         # 数据库模式
├── main.py                # 主入口
├── setup_cron.py          # 设置定时任务
└── requirements.txt       # 依赖
```

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 运行数据采集
python main.py collect

# 3. 运行回测
python main.py backtest --strategy mean_reversion

# 4. 运行交易引擎（只生成信号，不实际下单）
python main.py trade --dry-run

# 5. 设置定时任务（每小时自动运行）
python main.py cron --setup
```

## 注意事项

- 本系统 **只生成交易信号**，不直接连接 Polymarket 钱包
- 实际交易需要手动或通过 API Key 在 Polymarket 上执行
- 所有策略均为实验性质，**使用需自行承担风险**
