#!/usr/bin/env bash
# ============================================================
#  Kiwi TCMS M2/Mac 本地启动脚本
# ============================================================
#
# 用法:
#   ./scripts/kiwi_start.sh          # 启动（前台）
#   ./scripts/kiwi_start.sh --bg     # 后台启动
#   ./scripts/kiwi_start.sh --init   # 首次启动 + 初始化数据
#   ./scripts/kiwi_start.sh --stop   # 停止后台进程
#
# 说明:
#   Apple Silicon (M1/M2/M3) 的 Docker 无法运行 Kiwi TCMS
#   （官方镜像需要 x86-64-v3 指令集，Rosetta 2 不支持）。
#   本脚本使用 Python venv + Django dev server + SQLite 原生运行。
#
# 默认账号: admin / admin
# 访问地址: http://localhost:8080
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
KIWI_SRC="$PROJECT_ROOT/.kiwi-src"
KIWI_VENV="$PROJECT_ROOT/.venv-kiwi"
KIWI_SETTINGS="$PROJECT_ROOT/docker/kiwi/dev_settings.py"
PID_FILE="$PROJECT_ROOT/.kiwi-server.pid"
LOG_FILE="$PROJECT_ROOT/.kiwi-server.log"
PORT="${KIWI_PORT:-8080}"

# ---- 颜色 ----
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }

# ---- 停止 ----
stop_server() {
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if kill -0 "$PID" 2>/dev/null; then
            info "停止 Kiwi TCMS 服务 (PID=$PID)..."
            kill "$PID"
            sleep 1
            rm -f "$PID_FILE"
            info "已停止"
        else
            warn "PID 文件存在但进程不存在，清理 PID 文件"
            rm -f "$PID_FILE"
        fi
    else
        info "Kiwi TCMS 未在运行"
    fi
    exit 0
}

if [ "$1" = "--stop" ]; then
    stop_server
fi

# ---- 检查依赖 ----
check_dependencies() {
    # 检查源码
    if [ ! -d "$KIWI_SRC" ] || [ ! -f "$KIWI_SRC/manage.py" ]; then
        error "未找到 Kiwi TCMS 源码: $KIWI_SRC"
        echo ""
        echo "请先克隆源码："
        echo "  git clone --depth 1 --branch v12.4 \\"
        echo "      https://github.com/kiwitcms/Kiwi.git $KIWI_SRC"
        exit 1
    fi

    # 检查 venv
    if [ ! -d "$KIWI_VENV" ] || [ ! -f "$KIWI_VENV/bin/python" ]; then
        error "未找到 Kiwi venv: $KIWI_VENV"
        echo ""
        echo "请先创建虚拟环境并安装依赖："
        echo "  python3.11 -m venv $KIWI_VENV"
        echo "  $KIWI_VENV/bin/pip install -r $PROJECT_ROOT/docker/kiwi/requirements.txt"
        exit 1
    fi
}

check_dependencies

# ---- 启动 ----
start_server() {
    local bg="$1"

    info "启动 Kiwi TCMS v12.4 (Django dev server)..."
    info "地址: http://localhost:$PORT"
    info "账号: admin / admin"
    info "数据库: SQLite (devel 模式)"

    if [ "$bg" = "true" ]; then
        cd "$KIWI_SRC"
        DJANGO_SETTINGS_MODULE="dev_settings" \
        PYTHONPATH="$KIWI_SETTINGS:$(dirname "$KIWI_SETTINGS"):$KIWI_SRC" \
        "$KIWI_VENV/bin/python" manage.py runserver 0.0.0.0:$PORT \
            > "$LOG_FILE" 2>&1 &
        local pid=$!
        echo "$pid" > "$PID_FILE"
        sleep 2
        if kill -0 "$pid" 2>/dev/null; then
            info "Kiwi TCMS 已在后台启动 (PID=$pid)"
            info "日志文件: $LOG_FILE"
        else
            error "启动失败，请查看日志: $LOG_FILE"
            cat "$LOG_FILE"
            rm -f "$PID_FILE"
            exit 1
        fi
    else
        cd "$KIWI_SRC"
        DJANGO_SETTINGS_MODULE="dev_settings" \
        PYTHONPATH="$KIWI_SETTINGS:$(dirname "$KIWI_SETTINGS"):$KIWI_SRC" \
        "$KIWI_VENV/bin/python" manage.py runserver 0.0.0.0:$PORT
    fi
}

# ---- 初始化 ----
init_data() {
    info "初始化 Kiwi TCMS 数据..."
    cd "$PROJECT_ROOT"
    "$KIWI_VENV/bin/python" "$PROJECT_ROOT/scripts/kiwi_init.py"
}

# ---- 主流程 ----
BG=false
INIT=false

for arg in "$@"; do
    case "$arg" in
        --bg)   BG=true ;;
        --init) INIT=true ;;
    esac
done

if [ "$INIT" = true ]; then
    start_server "true"
    info "等待服务就绪..."
    sleep 3
    init_data
    if [ "$BG" = false ]; then
        info "停止后台服务..."
        stop_server
    fi
    info "初始化完成！"
else
    start_server "$BG"
fi
