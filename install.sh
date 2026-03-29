#!/usr/bin/env bash
# install.sh — my_openclaw 一键安装脚本
#
# 用法：bash install.sh
# 适用：macOS / Linux（需要 Python 3.11+）

set -e  # 任意命令失败时立即退出

# ── 颜色输出辅助函数 ──────────────────────────────────────
RED='\033[0;31m'      # 红色（错误）
GREEN='\033[0;32m'    # 绿色（成功）
YELLOW='\033[1;33m'   # 黄色（警告）
NC='\033[0m'          # 重置颜色（No Color）

# info：打印绿色成功信息
info()    { echo -e "${GREEN}[INFO]${NC} $1"; }
# warning：打印黄色警告信息
warning() { echo -e "${YELLOW}[WARN]${NC} $1"; }
# error：打印红色错误信息并退出
error()   { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

# ── 打印欢迎信息 ─────────────────────────────────────────
echo ""  # 空行，美化输出
echo "  my_openclaw 安装程序"
echo "  ─────────────────────────────────"
echo ""  # 空行，美化输出

# ── 1. 检测 Python 版本（最低要求 3.11）────────────────────
info "检测 Python 版本..."

# 优先使用 python3，其次尝试 python
PYTHON_CMD=""  # 用于存储找到的 Python 命令
for cmd in python3 python; do
    if command -v $cmd &>/dev/null; then
        # 提取主版本号和次版本号（如 3.11）
        VERSION=$($cmd -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
        MAJOR=$(echo $VERSION | cut -d. -f1)   # 提取主版本号
        MINOR=$(echo $VERSION | cut -d. -f2)   # 提取次版本号
        if [ "$MAJOR" -ge 3 ] && [ "$MINOR" -ge 11 ]; then
            PYTHON_CMD=$cmd                     # 版本满足要求，保存命令
            info "Python $VERSION 满足要求 ✅"
            break  # 找到合适的版本，退出循环
        else
            warning "Python $VERSION 版本过低（需要 3.11+），尝试其他命令..."
        fi
    fi
done

# 未找到合适的 Python 时报错退出
if [ -z "$PYTHON_CMD" ]; then
    error "未找到 Python 3.11+，请先安装：https://python.org/downloads/"
fi

# ── 2. 检测并创建虚拟环境（可选，如果还没有）──────────────
if [ ! -d "venv" ]; then
    info "创建虚拟环境 venv/..."
    $PYTHON_CMD -m venv venv  # 使用找到的 Python 创建虚拟环境
fi

# 激活虚拟环境
# shellcheck disable=SC1091
source venv/bin/activate  # 激活虚拟环境（macOS/Linux）
info "虚拟环境已激活"

# ── 3. 升级 pip ───────────────────────────────────────────
info "升级 pip..."
pip install --upgrade pip --quiet  # 静默升级 pip

# ── 4. 安装项目依赖 ───────────────────────────────────────
info "安装 Python 依赖（core）..."
# 使用 pyproject.toml 的标准安装方式（-e 可编辑安装，方便开发）
pip install -e . --quiet

# ── 5. 检查 config.json 是否存在，不存在时复制模板 ─────────
if [ ! -f "config.json" ]; then
    if [ -f "config.example.json" ]; then
        info "复制配置模板 config.example.json → config.json"
        cp config.example.json config.json
        warning "请编辑 config.json，填写 api_key 等必要配置"
    else
        warning "config.json 不存在，首次运行时会报错，请手动创建"
    fi
fi

# ── 6. 创建必要数据目录 ───────────────────────────────────
for dir in sessions memory skills; do
    if [ ! -d "$dir" ]; then
        mkdir -p "$dir"  # 创建目录（-p 确保父目录也存在）
        info "创建目录 $dir/"
    fi
done

# ── 7. 验证 CLI 可用 ───────────────────────────────────────
info "验证安装..."
if python cli.py --version &>/dev/null; then
    VERSION_OUTPUT=$(python cli.py --version)  # 获取版本输出
    info "CLI 可用：$VERSION_OUTPUT"
else
    warning "CLI 验证失败，请检查安装日志"
fi

# ── 8. 打印安装完成信息 ───────────────────────────────────
echo ""  # 空行，美化输出
echo "  ─────────────────────────────────"
echo -e "  ${GREEN}✅ my_openclaw 安装完成！${NC}"
echo ""  # 空行，美化输出
echo "  快速开始："
echo "    source venv/bin/activate"
echo "    python cli.py doctor        # 健康检查"
echo "    python cli.py gateway start # 启动 Agent"
echo ""  # 空行，美化输出
echo "  编辑配置：vi config.json"
echo "  Web UI：  python cli.py dashboard"
echo "  ─────────────────────────────────"
echo ""  # 空行，美化输出
