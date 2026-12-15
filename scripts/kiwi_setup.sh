#!/usr/bin/env bash
# ============================================================
#  Kiwi TCMS M2/Mac 一键安装脚本
# ============================================================
#
# 用法:
#   ./scripts/kiwi_setup.sh
#
# 功能:
#   1. 克隆 Kiwi TCMS v12.4 源码
#   2. 创建 Python 3.11 虚拟环境
#   3. 安装所有依赖
#   4. 启动服务并初始化基础数据
#
# 默认账号: admin / admin
# 访问地址: http://localhost:8080
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
KIWI_SRC="$PROJECT_ROOT/.kiwi-src"
KIWI_VENV="$PROJECT_ROOT/.venv-kiwi"
KIWI_REQUIREMENTS="$PROJECT_ROOT/docker/kiwi/requirements.txt"
KIWI_VERSION="12.4"

# ---- 颜色 ----
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }

# ---- 检查 Python 3.11 ----
find_python311() {
    # 尝试常见路径
    for cmd in python3.11 python311 /opt/homebrew/bin/python3.11 /usr/local/bin/python3.11; do
        if command -v "$cmd" >/dev/null 2>&1; then
            echo "$cmd"
            return 0
        fi
    done

    # 检查 python3 是否是 3.11
    if command -v python3 >/dev/null 2>&1; then
        local ver
        ver=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "")
        if [ "$ver" = "3.11" ]; then
            echo "python3"
            return 0
        fi
    fi

    return 1
}

PYTHON_BIN=$(find_python311 || true)

if [ -z "$PYTHON_BIN" ]; then
    error "未找到 Python 3.11"
    echo ""
    echo "请先安装 Python 3.11："
    echo "  macOS (Homebrew): brew install python@3.11"
    echo "  或从 https://www.python.org/downloads/release/python-3110/ 下载"
    echo ""
    echo "注意：Python 3.12+ 不兼容 django-modern-rpc 0.12.1"
    exit 1
fi

info "使用 Python: $PYTHON_BIN ($($PYTHON_BIN --version 2>&1))"

# ---- 克隆源码 ----
if [ -d "$KIWI_SRC" ] && [ -f "$KIWI_SRC/manage.py" ]; then
    info "Kiwi TCMS 源码已存在，跳过克隆"
else
    info "克隆 Kiwi TCMS v$KIWI_VERSION 源码..."
    git clone --depth 1 --branch "v$KIWI_VERSION" \
        https://github.com/kiwitcms/Kiwi.git "$KIWI_SRC"
fi

# ---- 创建 venv ----
if [ -d "$KIWI_VENV" ] && [ -f "$KIWI_VENV/bin/python" ]; then
    info "虚拟环境已存在，跳过创建"
else
    info "创建 Python 虚拟环境..."
    "$PYTHON_BIN" -m venv "$KIWI_VENV"
fi

# ---- 安装依赖 ----
info "安装 Kiwi TCMS 依赖..."
"$KIWI_VENV/bin/pip" install --upgrade pip
"$KIWI_VENV/bin/pip" install -r "$KIWI_REQUIREMENTS"

# ---- 检查 sitecustomize（Python 3.11 兼容） ----
SITE_PACKAGES=$("$KIWI_VENV/bin/python" -c "import site; print(site.getsitepackages()[0])")
SITECUSTOMIZE="$SITE_PACKAGES/sitecustomize.py"

if ! "$KIWI_VENV/bin/python" -c "from inspect import getargspec" 2>/dev/null; then
    warn "Python 3.11 没有 getargspec，创建兼容补丁..."
    cat > "$SITECUSTOMIZE" << 'EOF'
# Python 3.11+ 兼容补丁：django-modern-rpc 0.12.1 使用了已移除的 getargspec
import inspect

if not hasattr(inspect, 'getargspec'):
    def getargspec(func):
        import warnings
        warnings.warn(
            "inspect.getargspec() is deprecated, use inspect.signature()",
            DeprecationWarning,
            stacklevel=2,
        )
        sig = inspect.signature(func)
        args = []
        varargs = None
        varkw = None
        defaults = ()
        for name, param in sig.parameters.items():
            if param.kind == param.VAR_POSITIONAL:
                varargs = name
            elif param.kind == param.VAR_KEYWORD:
                varkw = name
            elif param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY):
                args.append(name)
                if param.default is not param.empty:
                    defaults += (param.default,)
        from collections import namedtuple
        ArgSpec = namedtuple('ArgSpec', ['args', 'varargs', 'keywords', 'defaults'])
        return ArgSpec(args, varargs, varkw, defaults if defaults else None)

    inspect.getargspec = getargspec
EOF
    info "兼容补丁已创建: $SITECUSTOMIZE"
fi

# ---- 安装成功 ----
echo ""
echo -e "${GREEN}============================================${NC}"
echo -e "${GREEN}  Kiwi TCMS v$KIWI_VERSION 安装完成！${NC}"
echo -e "${GREEN}============================================${NC}"
echo ""
echo "启动服务："
echo "  ./scripts/kiwi_start.sh          # 前台启动"
echo "  ./scripts/kiwi_start.sh --bg     # 后台启动"
echo ""
echo "访问地址: http://localhost:8080"
echo "默认账号: admin / admin"
echo ""
echo "初始化数据（首次启动后运行）："
echo "  python scripts/kiwi_init.py"
echo ""
