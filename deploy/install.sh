#!/bin/bash
# ============================================
# FastapiAdmin Ubuntu 一键部署脚本
# 支持 Ubuntu 20.04 / 22.04 / 24.04
# 自动安装 Docker + Compose，构建并启动全部服务
# ============================================

set -e

# ---- 镜像源开关（默认关闭）----
MIRROR_CN=false

# ---- 颜色定义 ----
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# ---- 工具函数 ----
log_info()  { echo -e "${GREEN}[INFO]${NC}  $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }
log_step()  { echo -e "\n${BLUE}========== $1 ==========${NC}"; }

# ---- 前置检查 ----
check_root() {
    if [ "$EUID" -ne 0 ]; then
        log_error "请使用 sudo 或 root 用户运行此脚本"
        echo "  用法: sudo bash $0"
        exit 1
    fi
}

check_os() {
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        OS=$ID
        VER=$VERSION_ID
        log_info "操作系统: $PRETTY_NAME"
    else
        log_error "无法检测操作系统版本"
        exit 1
    fi

    if [[ "$OS" != "ubuntu" && "$OS" != "debian" ]]; then
        log_warn "此脚本针对 Ubuntu/Debian 优化，其他发行版可能需要手动调整"
    fi
}

# ---- 安装基础依赖 ----
install_basic_deps() {
    # 确保 ss 命令可用（端口检测需要）
    if ! command -v ss &> /dev/null; then
        apt-get install -y -qq iproute2 2>/dev/null || true
    fi
}

# ---- 配置国内镜像源（--mirror-cn）----
configure_mirrors() {
    log_step "配置国内镜像源加速"

    # 1. pip 镜像（后端 Dockerfile 构建时使用）
    export PIP_INDEX_URL="https://mirrors.aliyun.com/pypi/simple/"
    export PIP_TRUSTED_HOST="mirrors.aliyun.com"
    log_info "pip 镜像源: mirrors.aliyun.com"

    # 2. Docker 镜像加速 registry-mirrors
    mkdir -p /etc/docker
    if [ -f /etc/docker/daemon.json ]; then
        # 备份原有配置
        cp /etc/docker/daemon.json /etc/docker/daemon.json.bak 2>/dev/null || true
    fi

    # 写入 registry-mirrors（合并已有配置）
    cat > /etc/docker/daemon.json <<EOF
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://dockerhub.timeweb.cloud"
  ]
}
EOF

    log_info "Docker 镜像加速已配置"
}

# ---- 安装 Docker ----
install_docker() {
    if command -v docker &> /dev/null; then
        DOCKER_VER=$(docker --version | grep -oP '\d+\.\d+\.\d+')
        log_info "Docker 已安装: v${DOCKER_VER}"
        return 0
    fi

    log_step "安装 Docker Engine"

    # 卸载旧版本（如有）
    apt-get remove -y docker docker-engine docker.io containerd runc 2>/dev/null || true

    # 安装依赖
    apt-get update -qq
    apt-get install -y -qq \
        ca-certificates \
        curl \
        gnupg \
        lsb-release

    # 添加 Docker 官方 GPG 密钥
    install -m 0755 -d /etc/apt/keyrings

    if [ "$MIRROR_CN" = true ]; then
        DOCKER_MIRROR_URL="https://mirrors.aliyun.com/docker-ce"
        log_info "使用阿里云 Docker CE 镜像源"
    else
        DOCKER_MIRROR_URL="https://download.docker.com"
    fi

    curl -fsSL "${DOCKER_MIRROR_URL}/linux/${OS}/gpg" | \
        gpg --dearmor -o /etc/apt/keyrings/docker.gpg
    chmod a+r /etc/apt/keyrings/docker.gpg

    # 添加 Docker 仓库
    echo \
      "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
      ${DOCKER_MIRROR_URL}/linux/${OS} \
      $(lsb_release -cs) stable" | \
      tee /etc/apt/sources.list.d/docker.list > /dev/null

    # 安装 Docker
    apt-get update -qq
    apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin

    # 如果是国内镜像，配置 Docker 镜像加速
    if [ "$MIRROR_CN" = true ]; then
        configure_mirrors
        log_info "Docker 镜像加速已应用到 daemon.json"
    fi

    # 启动并设置开机自启
    systemctl enable docker
    systemctl start docker

    log_info "Docker 安装完成: $(docker --version)"
}

# ---- 检查 Docker 是否正常运行 ----
check_docker_daemon() {
    log_step "检查 Docker 守护进程"

    local RETRIES=10
    until docker info &>/dev/null; do
        RETRIES=$((RETRIES - 1))
        if [ $RETRIES -le 0 ]; then
            log_error "Docker 守护进程未能正常启动，请手动检查: systemctl status docker"
            exit 1
        fi
        log_warn "Docker 守护进程尚未就绪，等待中..."
        sleep 2
    done
    log_info "Docker 守护进程运行正常"
}

# ---- 检查 Docker Compose ----
check_compose() {
    # 优先使用 docker compose 插件（V2）
    if docker compose version &> /dev/null; then
        COMPOSE_CMD="docker compose"
        COMPOSE_VER=$(docker compose version --short 2>/dev/null || docker compose version)
        log_info "Docker Compose: ${COMPOSE_VER} (插件模式)"
        return 0
    fi

    # 兼容独立安装的 docker-compose（V1）
    if command -v docker-compose &> /dev/null; then
        COMPOSE_CMD="docker-compose"
        COMPOSE_VER=$(docker-compose --version)
        log_info "Docker Compose: ${COMPOSE_VER} (独立安装)"
        return 0
    fi

    # 安装 docker-compose-plugin
    log_step "安装 Docker Compose 插件"
    apt-get install -y -qq docker-compose-plugin

    COMPOSE_CMD="docker compose"
    log_info "Docker Compose 安装完成"
}

# ---- 定位项目目录 ----
find_project_dir() {
    # 脚本所在目录的上级目录即为项目根目录
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

    # 验证：检查 docker-compose.yml 是否存在
    if [ ! -f "$PROJECT_DIR/docker-compose.yml" ]; then
        log_error "未找到 docker-compose.yml，请确认项目目录正确"
        log_error "当前目录: $PROJECT_DIR"
        exit 1
    fi

    log_info "项目目录: $PROJECT_DIR"
}

# ---- 检查 .env 配置 ----
check_env() {
    ENV_FILE="$PROJECT_DIR/.env"

    if [ ! -f "$ENV_FILE" ]; then
        log_info ".env 文件不存在，正在从默认配置创建..."
        if command -v openssl &> /dev/null; then
            DEFAULT_POSTGRES_PASSWORD=$(openssl rand -hex 24)
            DEFAULT_REDIS_PASSWORD=$(openssl rand -hex 24)
        else
            DEFAULT_POSTGRES_PASSWORD=$(tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 48)
            DEFAULT_REDIS_PASSWORD=$(tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 48)
        fi
        cat > "$ENV_FILE" << 'ENVEOF'
# ============================================
# FastapiAdmin Docker Compose 环境变量
# ============================================
POSTGRES_USER=fastapiadmin
POSTGRES_PASSWORD=__GENERATED__
POSTGRES_DB=fastapiadmin
POSTGRES_PORT=5432
REDIS_PASSWORD=__GENERATED__
REDIS_PORT=6379
BACKEND_PORT=8001
FRONTEND_PORT=8080
NODERED_PORT=1880
NGINX_PORT=80
ENVEOF
        sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$DEFAULT_POSTGRES_PASSWORD/" "$ENV_FILE"
        sed -i "s/^REDIS_PASSWORD=.*/REDIS_PASSWORD=$DEFAULT_REDIS_PASSWORD/" "$ENV_FILE"
        log_info ".env 已创建，并已生成随机数据库密码"
    fi

    log_info "检测到 .env 配置文件"
}

# ---- 检查端口占用（仅检查 Nginx 网关端口，其余仅内部访问）----
check_ports() {
    log_step "检查端口占用"

    # 从 .env 读取端口（用 grep 代替 source，避免污染环境变量）
    _get_env() {
        grep -oP "^$1=\"?([^\"]*)\"?" "$PROJECT_DIR/.env" 2>/dev/null | sed "s/^$1=\"?//;s/\"//g"
    }

    NGINX_PORT=$(_get_env NGINX_PORT) ; : "${NGINX_PORT:=80}"
    REDIS_PASSWORD=$(_get_env REDIS_PASSWORD)
    POSTGRES_USER=$(_get_env POSTGRES_USER) ; : "${POSTGRES_USER:=fastapiadmin}"

    # 只检查 Nginx 入口端口（其余服务已不再暴露到宿主机）
    PORTS=(
        "${NGINX_PORT}:Nginx入口(唯一外部端口)"
    )

    HAS_CONFLICT=false
    for item in "${PORTS[@]}"; do
        PORT="${item%%:*}"
        NAME="${item##*:}"
        if ss -tlnp | grep -q ":${PORT} " 2>/dev/null; then
            log_warn "端口 ${PORT}(${NAME}) 已被占用"
            HAS_CONFLICT=true
        fi
    done

    if [ "$HAS_CONFLICT" = true ]; then
        log_warn "请修改 .env 中的 NGINX_PORT 或停止冲突服务"
        read -p "是否继续部署? [y/N]: " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            log_info "部署已取消"
            exit 0
        fi
    else
        log_info "端口检查通过，无冲突"
    fi
}

# ---- 构建并启动 ----
# ---- 生成随机密钥（替换占位符）----
generate_secrets() {
    local PROD_ENV="$PROJECT_DIR/backend/env/.env.prod.docker"
    if [ ! -f "$PROD_ENV" ]; then
        log_warn ".env.prod.docker 不存在，跳过密钥自动生成"
        return
    fi

    # 生成随机 hex 字符串（用于 SECRET_KEY）
    local NEW_SECRET
    if command -v openssl &> /dev/null; then
        NEW_SECRET=$(openssl rand -hex 32)
    else
        NEW_SECRET=$(tr -dc 'a-f0-9' < /dev/urandom 2>/dev/null | head -c 64 || echo "must-change-in-production")
    fi

    # 生成随机 base64 字符串（用于 CRYPTO_KEY）
    local NEW_CRYPTO
    if command -v openssl &> /dev/null; then
        NEW_CRYPTO=$(openssl rand -base64 32 | tr -d '\n=' | head -c 44)
    else
        NEW_CRYPTO=$(tr -dc 'A-Za-z0-9+/' < /dev/urandom 2>/dev/null | head -c 44 || echo "must-change-in-production")
    fi

    # 替换 SECRET_KEY 占位符
    if grep -q "change-me-to-a-random-string" "$PROD_ENV" 2>/dev/null; then
        sed -i "s/^SECRET_KEY = \".*\"/SECRET_KEY = \"$NEW_SECRET\"/" "$PROD_ENV"
        log_info "已自动生成 SECRET_KEY"
    fi

    # 替换 CRYPTO_KEY（如果还是开发环境那个）
    if grep -q "nxzVl4-wqmVUDVjGW8Y3wiD9PJwYySgF9QjTYGQzC8w=" "$PROD_ENV" 2>/dev/null; then
        sed -i "s/^CRYPTO_KEY = \".*\"/CRYPTO_KEY = \"$NEW_CRYPTO\"/" "$PROD_ENV"
        log_info "已自动生成生产环境 CRYPTO_KEY"
    fi
}


build_and_start() {
    log_step "构建并启动所有服务"

    # Nuitka 编译后端为可执行文件，首次构建约需 10~30 分钟
    log_warn "后端 Nuitka 编译中..."
    log_warn "首次构建约需 10~30 分钟，请耐心等待，后续重建会显著加快"

    cd "$PROJECT_DIR"

    # 停止已有容器（如有）
    $COMPOSE_CMD down 2>/dev/null || true

    # 构建镜像并启动
    # PIP_INDEX_URL 由 configure_mirrors() 设置（如果启用了 --mirror-cn）
    # docker-compose.yml 的 build.args 会自动传入该环境变量
    $COMPOSE_CMD up -d --build

    log_info "所有容器已启动"
}

# ---- 等待服务就绪 ----
wait_services() {
    log_step "等待服务就绪"

    # 等待 PostgreSQL
    log_info "等待 PostgreSQL 就绪..."
    RETRIES=30
    until $COMPOSE_CMD exec -T postgres pg_isready -U "${POSTGRES_USER:-fastapiadmin}" &>/dev/null; do
        RETRIES=$((RETRIES - 1))
        if [ $RETRIES -le 0 ]; then
            log_error "PostgreSQL 启动超时，请检查日志: $COMPOSE_CMD logs postgres"
            exit 1
        fi
        sleep 2
    done
    log_info "PostgreSQL 已就绪"

    # 等待 Redis
    log_info "等待 Redis 就绪..."
    RETRIES=15
    until $COMPOSE_CMD exec -T redis redis-cli -a "${REDIS_PASSWORD:-}" ping 2>/dev/null | grep -q PONG; do
        RETRIES=$((RETRIES - 1))
        if [ $RETRIES -le 0 ]; then
            log_error "Redis 启动超时，请检查日志: $COMPOSE_CMD logs redis"
            exit 1
        fi
        sleep 2
    done
    log_info "Redis 已就绪"

    # 等待后端（通过容器内 localhost 检查，Nuitka 编译版自带 curl）
    log_info "等待后端服务就绪..."
    RETRIES=30
    until $COMPOSE_CMD exec -T backend curl -sf http://localhost:8001/api/v1/openapi.json > /dev/null 2>&1; do
        RETRIES=$((RETRIES - 1))
        if [ $RETRIES -le 0 ]; then
            log_warn "后端服务启动较慢（Nuitka 首次启动），请稍后手动检查: $COMPOSE_CMD logs backend"
            break
        fi
        sleep 3
    done
    log_info "后端服务已就绪"

    # 等待前端（通过 Nginx 网关统一入口检查）
    log_info "等待前端服务就绪..."
    RETRIES=15
    until curl -sf "http://localhost:${NGINX_PORT:-80}/" > /dev/null 2>&1; do
        RETRIES=$((RETRIES - 1))
        if [ $RETRIES -le 0 ]; then
            log_warn "前端服务启动较慢，请稍后手动检查: $COMPOSE_CMD logs frontend"
            break
        fi
        sleep 2
    done
    log_info "前端服务已就绪"
}

# ---- 输出摘要 ----
print_summary() {
    # 获取服务器 IP（使用更可靠的方式）
    SERVER_IP=$(ip route get 1 2>/dev/null | awk '{print $NF; exit}' || hostname -I 2>/dev/null | awk '{print $1}' || echo "your-server-ip")

    echo ""
    echo -e "${GREEN}╔══════════════════════════════════════════════════╗${NC}"
    echo -e "${GREEN}║       FastapiAdmin 部署完成！                   ║${NC}"
    echo -e "${GREEN}╠══════════════════════════════════════════════════╣${NC}"
    echo -e "${GREEN}║                                                  ║${NC}"
    echo -e "${GREEN}║${NC}  ${YELLOW}统一入口（所有服务通过此地址访问）:${NC}"
    echo -e "${GREEN}║${NC}    ${BLUE}http://${SERVER_IP}:${NGINX_PORT:-80}${NC}       ← 管理系统"
    echo -e "${GREEN}║${NC}    ${BLUE}http://${SERVER_IP}:${NGINX_PORT:-80}/api/v1/docs${NC}  ← API 文档"
    echo -e "${GREEN}║                                                  ║${NC}"
    echo -e "${GREEN}╠══════════════════════════════════════════════════╣${NC}"
    echo -e "${GREEN}║${NC}  ${YELLOW}常用命令:${NC}"
    echo -e "${GREEN}║${NC}    查看状态:  ${COMPOSE_CMD} ps"
    echo -e "${GREEN}║${NC}    查看日志:  ${COMPOSE_CMD} logs -f"
    echo -e "${GREEN}║${NC}    重启服务:  ${COMPOSE_CMD} restart"
    echo -e "${GREEN}║${NC}    停止服务:  ${COMPOSE_CMD} down"
    echo -e "${GREEN}║${NC}    重建服务:  ${COMPOSE_CMD} up -d --build"
    echo -e "${GREEN}║                                                  ║${NC}"
    echo -e "${GREEN}╚══════════════════════════════════════════════════╝${NC}"
    echo ""
}

# ---- 主流程 ----
main() {
    # 解析命令行参数
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --mirror-cn) MIRROR_CN=true; shift ;;
            -h|--help)
                echo "用法: sudo bash $0 [--mirror-cn]"
                echo "  --mirror-cn    使用国内镜像源加速（中国服务器部署时推荐）"
                exit 0
                ;;
            *) shift ;;
        esac
    done

    echo ""
    echo -e "${BLUE}╔══════════════════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║     FastapiAdmin Ubuntu 一键部署工具             ║${NC}"
    echo -e "${BLUE}║     支持 Ubuntu 20.04 / 22.04 / 24.04           ║${NC}"
    echo -e "${BLUE}╚══════════════════════════════════════════════════╝${NC}"

    check_root
    check_os

    log_step "安装系统依赖"
    install_basic_deps

    # 如果启用了国内镜像，先配置镜像源（apt 源由 install_docker 处理）
    if [ "$MIRROR_CN" = true ]; then
        log_info "已启用国内镜像源模式（--mirror-cn）"
    fi

    log_step "安装/检查 Docker"
    install_docker
    check_docker_daemon
    check_compose

    find_project_dir
    check_env
    check_ports

    generate_secrets
    build_and_start
    wait_services
    print_summary
}

main "$@"
