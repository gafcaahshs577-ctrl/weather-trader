#!/bin/bash
# 🌤️ Polymarket 天气交易盘 — 一键启动
# 用法: ./start.sh          # 启动仪表板
#        ./start.sh --real   # 真实盘模式（预留）

PORT=${2:-5050}
MODE="虚拟盘"

if [ "$1" = "--real" ]; then
    MODE="真实盘"
    EXTRA="--real"
fi

echo ""
echo "╔══════════════════════════════════════════════╗"
echo "║  🌤️  Polymarket 天气交易盘                    ║"
echo "║  ──────────────────────────────              ║"
echo "║  模式: $MODE"
echo "║  端口: $PORT"
echo "║                                              ║"
echo "║  访问: http://localhost:$PORT"
echo "║  API:  http://localhost:$PORT/api/status"
echo "║                                              ║"
echo "║  停止: Ctrl+C                                ║"
echo "╚══════════════════════════════════════════════╝"
echo ""

cd "$(dirname "$0")"
python dashboard.py --port $PORT $EXTRA
