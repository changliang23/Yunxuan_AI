#!/bin/bash
# 在 macOS App Sandbox 里启动 uvicorn
#
# 用法:
#   ./scripts/run_sandboxed.sh              # 前台启动
#   PORT=8000 ./scripts/run_sandboxed.sh    # 自定义端口
#
# 验证沙箱生效:
#   另开终端运行:
#     sandbox-exec -F scripts/sandbox.sb cat ~/.ssh/id_rsa
#   应该报 "Operation not permitted"

set -e
cd "$(dirname "$0")/.."

PORT="${PORT:-8000}"
SANDBOX="scripts/sandbox.sb"

if [ ! -f "$SANDBOX" ]; then
  echo "❌ 找不到沙箱配置: $SANDBOX"
  exit 1
fi

# 确保端口空闲
if lsof -i :$PORT -sTCP:LISTEN >/dev/null 2>&1; then
  echo "⚠️  端口 $PORT 被占用，先 kill:"
  lsof -ti :$PORT -sTCP:LISTEN | xargs kill -9 2>/dev/null || true
  sleep 1
fi

echo "🔒 启动沙箱化 uvicorn (port=$PORT)"
echo "   profile: $SANDBOX"
echo "   敏感目录 (~/.ssh, ~/.aws, Keychain, 浏览器) 已被拒绝读取"
echo ""

exec sandbox-exec -f "$SANDBOX" \
  .venv/bin/uvicorn app.main:app \
  --host 0.0.0.0 --port "$PORT"
