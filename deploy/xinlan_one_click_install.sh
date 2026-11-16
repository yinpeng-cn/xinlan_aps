#!/usr/bin/env bash
# ============================================================================
# 鑫兰辅助排程系统 · 全新服务器一键部署脚本
# 适用：Ubuntu 20.04 / 22.04 LTS（x86_64，root 执行）
# 用法：sudo bash xinlan_one_click_install.sh
#
# 支持环境变量预置（非交互运行，适合二次重装）：
#   GIT_REPO_URL           默认 https://gitee.com/ai_delivery/xinlan_auxiliary_scheduling.git
#   GIT_BRANCH             默认 lzx
#   GIT_TOKEN              有则走 oauth2 免密拉取（可选）
#   DB_PASSWORD            业务库账号 xinlan 口令（留空自动生成）
#   REDIS_PASSWORD         Redis 口令（留空自动生成）
#   注：已有 shared/env/.env.prod 时视为升级重跑，密钥与口令默认全部沿用；
#       只有显式传入 DB_PASSWORD/REDIS_PASSWORD 才会轮换（PG 会自动 ALTER ROLE）
#   PG_ADMIN_PASSWORD     postgres 超级用户口令（可选；不设则保持 peer 无口令）
#   NODERED_ADMIN_USER    Node-RED 编辑器登录账号（默认 admin）
#   NODERED_ADMIN_PASSWORD Node-RED 编辑器登录口令（不设则交互询问/随机生成；
#                          升级重跑已有登录时沿用旧口令，显式传入才重置）
#   NODERED_ADMIN_ENABLE  默认 1；设 0 不启用 Node-RED 编辑器登录
#   ORACLE_ERP_USER/ORACLE_ERP_PASSWORD   ERPUSER 只读账号
#   ORACLE_ERP_HOST/PORT/DB               ERPUSER 连接地址（默认沿用流程文件内置值）
#   ORACLE_SCM_USER/ORACLE_SCM_PASSWORD   COCO_SCM 只读账号
#   ORACLE_SCM_HOST/PORT/DB               COCO_SCM 连接地址（默认沿用流程文件内置值）
#   CLOUD_URL                             拆单/PLM 云端地址（默认沿用流程文件内置值）
#   INSTANTCLIENT_ZIP      Oracle Instant Client Basic 19.x zip 本地路径（可选，跳过则稍后手动装）
#   BUILD_FRONTEND=1/0     默认 1，在服务器上构建前端；0 表示已自行上传 dist
#   RUN_MANUAL_PARAMS=1/0 默认 1，首启后执行 039/040/041 参数类 manual SQL
#   OFC_SUBNET             运维网段（如 192.168.1.0/24），设置后放行 Node-RED 1880 端口
#   PIP_INDEX_URL          默认 https://pypi.tuna.tsinghua.edu.cn/simple
#   NPM_REGISTRY           默认 https://registry.npmmirror.com（内网可换私服）
# ============================================================================
set -uo pipefail

say()  { printf '\n=== %s ===\n' "$*"; }
warn() { printf '\n[WARN] %s\n' "$*"; }
fail() { printf '\n[FAIL] %s\n' "$*" >&2; exit 1; }
skip() { printf '[SKIP] %s\n' "$*"; }

gen_pw() { tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 20; echo; }

aptu() { timeout 600 apt-get update -y || { warn "apt update 失败，重试一次"; timeout 600 apt-get update -y; }; }
apti() { timeout 1800 apt-get install -y "$@" || { warn "包安装失败，清理缓存后重试一次"; apt-get clean; timeout 1800 apt-get install -y "$@"; }; }

# 上次失败运行可能残留 pgdg.list（由本脚本在步骤 2 重建）；已装 PG16 时保留，避免升级重跑后丢失 PGDG 源
if ! command -v psql >/dev/null || ! psql --version 2>/dev/null | grep -q "16"; then
  rm -f /etc/apt/sources.list.d/pgdg.list
fi

ask_pw() { # $1=提示 $2=变量名
  local v; read -r -s -p "$1（留空自动生成）: " v; echo >&2
  eval "$2=\$v"
}

# ---------------- 环境与基础检查 ----------------
[ "$(id -u)" -eq 0 ] || fail "请用 root 执行：sudo bash $0"
. /etc/os-release 2>/dev/null || true
case "${ID:-}" in ubuntu|debian) ;; *) warn "检测到 $ID，本脚本按 Ubuntu/Debian 编写";; esac
command -v apt-get >/dev/null || fail "缺少 apt-get"

GIT_REPO_URL="${GIT_REPO_URL:-https://gitee.com/ai_delivery/xinlan_auxiliary_scheduling.git}"
GIT_BRANCH="${GIT_BRANCH:-lzx}"
BUILD_FRONTEND="${BUILD_FRONTEND:-1}"
RUN_MANUAL_PARAMS="${RUN_MANUAL_PARAMS:-1}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
NPM_REGISTRY="${NPM_REGISTRY:-https://registry.npmmirror.com}"

# Oracle / 云端连接地址：留空则沿用流程文件内置值（覆盖仅在非空时生效）
ORACLE_ERP_HOST="${ORACLE_ERP_HOST:-}"
ORACLE_ERP_PORT="${ORACLE_ERP_PORT:-}"
ORACLE_ERP_DB="${ORACLE_ERP_DB:-}"
ORACLE_SCM_HOST="${ORACLE_SCM_HOST:-}"
ORACLE_SCM_PORT="${ORACLE_SCM_PORT:-}"
ORACLE_SCM_DB="${ORACLE_SCM_DB:-}"
CLOUD_URL="${CLOUD_URL:-}"

PG_ADMIN_PASSWORD="${PG_ADMIN_PASSWORD:-}"
NODERED_ADMIN_USER="${NODERED_ADMIN_USER:-admin}"
NODERED_ADMIN_PASSWORD="${NODERED_ADMIN_PASSWORD:-}"
NODERED_ADMIN_ENABLE="${NODERED_ADMIN_ENABLE:-1}"

BASE=/home/xinlan/xinlan
SRC=/home/xinlan/xinlan_src
ENV_FILE="$BASE/shared/env/.env.prod"

DB_PASSWORD="${DB_PASSWORD:-}"
REDIS_PASSWORD="${REDIS_PASSWORD:-}"
DB_PASSWORD_EXPLICIT=0
REDIS_PASSWORD_EXPLICIT=0
[ -n "$DB_PASSWORD" ] && DB_PASSWORD_EXPLICIT=1
[ -n "$REDIS_PASSWORD" ] && REDIS_PASSWORD_EXPLICIT=1

CRYPTO_KEY=""; SECRET_KEY=""
if [ -f "$ENV_FILE" ]; then
  # 升级重跑：密钥与口令沿用既有配置，避免轮换后与运行中的 PG/Redis 口令不一致
  UPGRADE=1
  CRYPTO_KEY=$(sed -n 's/^CRYPTO_KEY *= *"\(.*\)"$/\1/p' "$ENV_FILE" | head -1)
  SECRET_KEY=$(sed -n 's/^SECRET_KEY *= *"\(.*\)"$/\1/p' "$ENV_FILE" | head -1)
  if [ "$REDIS_PASSWORD_EXPLICIT" = "0" ]; then
    REDIS_PASSWORD=$(sed -n 's/^requirepass[[:space:]]\+\(.*\)$/\1/p' /etc/redis/redis.conf 2>/dev/null | head -1)
  fi
else
  UPGRADE=0
  if [ "$DB_PASSWORD_EXPLICIT" = "0" ]; then
    ask_pw "数据库账号 xinlan 的口令" DB_PASSWORD
    [ -n "$DB_PASSWORD" ] || DB_PASSWORD="$(gen_pw)"
  fi
  if [ "$REDIS_PASSWORD_EXPLICIT" = "0" ]; then
    ask_pw "Redis 口令" REDIS_PASSWORD
    [ -n "$REDIS_PASSWORD" ] || REDIS_PASSWORD="$(gen_pw)"
  fi
fi
if [ -z "$REDIS_PASSWORD" ]; then
  # 升级时 redis.conf 里没有 requirepass（被手工改过），只能重新生成并让 Redis 重启生效
  ask_pw "Redis 口令" REDIS_PASSWORD
  [ -n "$REDIS_PASSWORD" ] || REDIS_PASSWORD="$(gen_pw)"
  REDIS_PASSWORD_EXPLICIT=1
fi

# Node-RED 编辑器登录（adminAuth）：已启用且本次未显式口令时沿用旧哈希（哈希不可逆，无法输出明文）
NR_AUTH_EXISTING=0
if [ -f /home/nodered/.node-red/settings.js ] \
   && grep -qE '^[[:space:]]*adminAuth[[:space:]]*:' /home/nodered/.node-red/settings.js 2>/dev/null; then
  NR_AUTH_EXISTING=1
fi
if [ "$NODERED_ADMIN_ENABLE" = "1" ] && [ -z "$NODERED_ADMIN_PASSWORD" ] && [ "$NR_AUTH_EXISTING" = "0" ]; then
  ask_pw "Node-RED 编辑器登录口令（账号 $NODERED_ADMIN_USER）" NODERED_ADMIN_PASSWORD
  [ -n "$NODERED_ADMIN_PASSWORD" ] || NODERED_ADMIN_PASSWORD="$(gen_pw)"
fi

# ---------------- 1. 基础软件包与时区 ----------------
say "1/12 基础软件包与时区"
export DEBIAN_FRONTEND=noninteractive
aptu || fail "apt update 失败"
apti curl ca-certificates gnupg lsb-release unzip rsync git \
  build-essential software-properties-common ufw tzdata || fail "基础软件包安装失败"
timedatectl set-timezone Asia/Shanghai
timedatectl | grep -i "Time zone"

# ---------------- 2. PostgreSQL 16（PGDG） ----------------
say "2/12 安装 PostgreSQL 16"
if command -v psql >/dev/null && psql --version | grep -q "16"; then
  skip "PostgreSQL 16 已安装"
else
  _key_ok=0
  for _u in \
      https://www.postgresql.org/media/keys/ACCC4CF8.asc \
      https://mirrors.aliyun.com/postgresql/repos/apt/ACCC4CF8.asc \
      https://mirrors.aliyun.com/postgresql/repos/apt/ACCC4CF8.asc \
      https://mirrors.aliyun.com/postgresql/repos/apt/ACCC4CF8.asc \
      https://mirrors.aliyun.com/postgresql/repos/apt/ACCC4CF8.asc; do
    if curl -fsSL --max-time 60 "$_u" | gpg --batch --yes --dearmor -o /usr/share/keyrings/postgresql.gpg; then
      _key_ok=1; break
    fi
    warn "PGDG 密钥下载失败，10 秒后重试"; sleep 10
  done
  [ "$_key_ok" -eq 1 ] || fail "下载 PGDG 密钥失败"
  echo "deb [signed-by=/usr/share/keyrings/postgresql.gpg] http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" \
    > /etc/apt/sources.list.d/pgdg.list
  aptu || {
    warn "官方 PGDG 源更新失败，改用阿里云镜像源"
    echo "deb [signed-by=/usr/share/keyrings/postgresql.gpg] https://mirrors.aliyun.com/postgresql/repos/apt $(lsb_release -cs)-pgdg main" \
      > /etc/apt/sources.list.d/pgdg.list
    aptu || { warn "重试阿里云 PGDG 源"; aptu || fail "PGDG 源更新失败"; }
  }
  apti postgresql-16 postgresql-client-16 || {
    warn "官方 PGDG 源安装失败，改用阿里云镜像源重试"
    echo "deb [signed-by=/usr/share/keyrings/postgresql.gpg] https://mirrors.aliyun.com/postgresql/repos/apt $(lsb_release -cs)-pgdg main" \
      > /etc/apt/sources.list.d/pgdg.list
    aptu || fail "PGDG 源更新失败"
    apt-get clean
    apti postgresql-16 postgresql-client-16 || fail "PostgreSQL 16 安装失败"
  }
fi
systemctl enable --now postgresql || systemctl start postgresql || true

# ---------------- 3. Redis ----------------
say "3/12 安装 Redis 并加固"
apti redis-server || fail "Redis 安装失败"
_redis_pw_old=$(sed -n 's/^requirepass[[:space:]]\+\(.*\)$/\1/p' /etc/redis/redis.conf 2>/dev/null | head -1)
sed -i 's/^bind .*/bind 127.0.0.1/' /etc/redis/redis.conf
grep -qE '^bind ' /etc/redis/redis.conf || echo 'bind 127.0.0.1' >> /etc/redis/redis.conf
if grep -qE "^#? ?requirepass " /etc/redis/redis.conf; then
  sed -i -E "s|^#? ?requirepass .*|requirepass $REDIS_PASSWORD|" /etc/redis/redis.conf
else
  echo "requirepass $REDIS_PASSWORD" >> /etc/redis/redis.conf
fi
systemctl enable redis-server
if [ "$_redis_pw_old" != "$REDIS_PASSWORD" ]; then
  systemctl restart redis-server   # 口令变更必须重启才生效；未变更则不重启，避免清掉缓存与登录锁定计数
else
  systemctl start redis-server
fi
redis-cli -a "$REDIS_PASSWORD" ping 2>/dev/null | grep -q PONG || fail "Redis 口令验证失败"

# ---------------- 4. Nginx ----------------
say "4/12 安装 Nginx"
apti nginx || fail "Nginx 安装失败"
systemctl enable nginx

# ---------------- 5. 应用账号与目录 ----------------
say "5/12 创建应用账号与目录结构"
id xinlan >/dev/null 2>&1 || useradd -m -s /bin/bash xinlan
chmod 711 /home/xinlan   # 允许 nginx(www-data) 穿透访问前端静态文件，禁止列目录
mkdir -p "$BASE"/{releases,shared/logs,shared/env,shared/backups}
mkdir -p "$SRC"
chown -R xinlan:xinlan /home/xinlan

# ---------------- 6. 拉取代码 ----------------
say "6/12 拉取 Gitee 代码（分支 $GIT_BRANCH）"
CLONE_URL="$GIT_REPO_URL"
if [ -n "${GIT_TOKEN:-}" ]; then
  CLONE_URL="https://oauth2:${GIT_TOKEN}@gitee.com/${GIT_REPO_URL#https://gitee.com/}"
fi
if [ -d "$SRC/.git" ]; then
  sudo -u xinlan git -C "$SRC" fetch --depth 1 origin "$GIT_BRANCH" || fail "git fetch 失败"
  sudo -u xinlan git -C "$SRC" reset --hard FETCH_HEAD
else
  sudo -u xinlan git clone --depth 1 --branch "$GIT_BRANCH" "$CLONE_URL" "$SRC" || fail "git clone 失败（私有仓库需提供 GIT_TOKEN；检查仓库地址/分支）"
fi
SHA=$(sudo -u xinlan git -C "$SRC" rev-parse --short HEAD)
REPO="$SRC"
if [ ! -d "$REPO/backend" ]; then
  REPO="$SRC/basic_framework-master"
fi
[ -d "$REPO/backend" ] || fail "仓库里找不到 backend 目录：$REPO"
[ -f "$SRC/node_red_aps_safe_migration/flows_latest_fixed.json" ] || \
  fail "仓库里找不到 Node-RED 流程文件 node_red_aps_safe_migration/flows_latest_fixed.json"
say "代码版本: $SHA"

# ---------------- 7. Python 虚拟环境与依赖 ----------------
say "7/12 创建虚拟环境并安装后端依赖"
python3 -m venv "$BASE/venv" 2>/dev/null || { apti python3-venv; python3 -m venv "$BASE/venv"; }
"$BASE/venv/bin/pip" install --upgrade pip -i "$PIP_INDEX_URL" || warn "pip 升级失败，继续"
"$BASE/venv/bin/pip" install -r "$REPO/backend/requirements.txt" -i "$PIP_INDEX_URL" \
  || fail "后端依赖安装失败"
"$BASE/venv/bin/pip" install ortools==9.15.6755 -i "$PIP_INDEX_URL" \
  || fail "ortools 安装失败（CP-SAT 排产求解器，requirements 未包含，必须单独安装）"
"$BASE/venv/bin/python" -c "from ortools.sat.python import cp_model; print('CP-SAT OK')" \
  || fail "ortools 导入校验失败"

# ---------------- 8. 生成密钥、加密口令、写入 .env.prod ----------------
say "8/12 生成密钥与生产配置 .env.prod"
enc() { # $1=明文 → ENC(...)
  "$BASE/venv/bin/python" - "$1" "$CRYPTO_KEY" <<'PYEOF'
import sys
sys.path.insert(0, '.')
from app.utils.crypto_util import CryptoUtil
print(CryptoUtil.encrypt_with_prefix(sys.argv[1], hardcoded_key=sys.argv[2]))
PYEOF
}
dec() { # $1=ENC(...) → 明文
  "$BASE/venv/bin/python" - "$1" "$CRYPTO_KEY" <<'PYEOF'
import sys
sys.path.insert(0, '.')
from app.utils.crypto_util import CryptoUtil
value = CryptoUtil.decrypt_if_encrypted(sys.argv[1], hardcoded_key=sys.argv[2])
print(value if value is not None else '')
PYEOF
}
if [ "$UPGRADE" = "1" ]; then
  # 升级重跑：从既有 .env.prod 取回明文口令（供第 9 步校验与汇总输出使用），密钥不轮换
  if [ -z "$DB_PASSWORD" ]; then
    _enc=$(sed -n 's/^DATABASE_PASSWORD *= *"\(.*\)"$/\1/p' "$ENV_FILE" | head -1)
    [ -n "$_enc" ] && DB_PASSWORD=$(cd "$REPO/backend" && dec "$_enc" 2>/dev/null)
    [ -n "$DB_PASSWORD" ] || fail "无法从既有 .env.prod 解密数据库口令；请显式传 DB_PASSWORD 重新执行"
  fi
  if [ -z "$REDIS_PASSWORD" ]; then
    _enc=$(sed -n 's/^REDIS_PASSWORD *= *"\(.*\)"$/\1/p' "$ENV_FILE" | head -1)
    [ -n "$_enc" ] && REDIS_PASSWORD=$(cd "$REPO/backend" && dec "$_enc" 2>/dev/null)
    [ -n "$REDIS_PASSWORD" ] || fail "无法从既有 .env.prod 解密 Redis 口令；请显式传 REDIS_PASSWORD 重新执行"
  fi
fi
if [ "$UPGRADE" = "0" ] || [ "$DB_PASSWORD_EXPLICIT" = "1" ] || [ "$REDIS_PASSWORD_EXPLICIT" = "1" ]; then
  [ -n "$CRYPTO_KEY" ] || CRYPTO_KEY=$("$BASE/venv/bin/python" -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
  [ -n "$SECRET_KEY" ] || SECRET_KEY=$("$BASE/venv/bin/python" -c "import secrets; print(secrets.token_urlsafe(48))")
ENC_DB=$(cd "$REPO/backend" && enc "$DB_PASSWORD")
ENC_REDIS=$(cd "$REPO/backend" && enc "$REDIS_PASSWORD")
[ -n "$ENC_DB" ] && [ -n "$ENC_REDIS" ] || fail "口令加密失败"

cat > "$BASE/shared/env/.env.prod" <<EOF
# 鑫兰辅助排程系统 · 生产配置（由一键部署脚本生成）
ENVIRONMENT = "prod"
CRYPTO_KEY = "$CRYPTO_KEY"

SERVER_HOST = "0.0.0.0"
SERVER_PORT = 8001

DEBUG = False
TITLE = "鑫兰辅助排程系统"
VERSION = "3.3.21"
DOCS_URL = "/docs"
REDOC_URL = "/redoc"
ROOT_PATH = "/api/v1"

SECRET_KEY = "$SECRET_KEY"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 7200
REFRESH_TOKEN_EXPIRE_MINUTES = 7200
OAUTH_ACCESS_TOKEN_EXPIRE_MINUTES = 7200
OAUTH_REFRESH_TOKEN_EXPIRE_DAYS = 30
OAUTH_AUTH_CODE_EXPIRE_MINUTES = 10
OAUTH_PKCE_REQUIRED = true

DATABASE_TYPE = "postgres"
DATABASE_HOST = "127.0.0.1"
DATABASE_PORT = 5432
DATABASE_USER = "xinlan"
DATABASE_PASSWORD = "$ENC_DB"
DATABASE_NAME = "xinlan_auxiliary_schedule"
SQL_SCRIPT_ENABLE = true
POOL_SIZE = 20
MAX_OVERFLOW = 30
POOL_TIMEOUT = 10
POOL_RECYCLE = 1800
POOL_PRE_PING = true

REDIS_ENABLE = true
REDIS_HOST = "127.0.0.1"
REDIS_PORT = 6379
REDIS_USER = ""
REDIS_PASSWORD = "$ENC_REDIS"
REDIS_DB_NAME = 4

LOGGER_LEVEL = "INFO"
CORS_ORIGIN_ENABLE = true
ALLOW_ORIGINS = ["*"]
MARKETING_MOCK = true
EOF
else
  skip "沿用已有 .env.prod（CRYPTO_KEY/SECRET_KEY 与 PG/Redis 口令均不轮换）"
fi
chown xinlan:xinlan "$BASE/shared/env/.env.prod"
chmod 600 "$BASE/shared/env/.env.prod"

# ---------------- 9. 建库、stg schema 与 ETL 锁表 ----------------
say "9/12 初始化业务库与 ETL 锁表"
if sudo -u postgres psql -tAc "select 1 from pg_roles where rolname='xinlan'" | grep -q 1; then
  skip "角色 xinlan 已存在"
  # 无 .env.prod（重建库/重装）或显式指定口令时，以本次口令为准同步到 PG
  if [ "$UPGRADE" = "0" ] || [ "$DB_PASSWORD_EXPLICIT" = "1" ]; then
    sudo -u postgres psql -v ON_ERROR_STOP=1 \
      -c "ALTER ROLE xinlan PASSWORD '$DB_PASSWORD';" || fail "修改角色口令失败"
  fi
else
  sudo -u postgres psql -v ON_ERROR_STOP=1 \
    -c "CREATE ROLE xinlan LOGIN PASSWORD '$DB_PASSWORD';" || fail "创建角色失败"
fi
NEW_DB=0
if sudo -u postgres psql -tAc "select 1 from pg_database where datname='xinlan_auxiliary_schedule'" | grep -q 1; then
  skip "数据库已存在"
else
  sudo -u postgres createdb -O xinlan xinlan_auxiliary_schedule || fail "创建数据库失败"
  NEW_DB=1
fi
if [ -n "$PG_ADMIN_PASSWORD" ]; then
  # postgres 超级用户口令（客户端经 127.0.0.1/SSH 隧道登录用）；本地 socket 仍是 peer 认证
  sudo -u postgres psql -v ON_ERROR_STOP=1 \
    -c "ALTER ROLE postgres PASSWORD '$PG_ADMIN_PASSWORD';" || fail "设置 postgres 超级用户口令失败"
  say "已设置 postgres 超级用户口令"
else
  skip "未设置 PG_ADMIN_PASSWORD，本次不修改 postgres 口令（未设置过则保持 peer 无口令）"
fi
PG_ADMIN_HAS_PW=$(sudo -u postgres psql -tAc \
  "select case when rolpassword is null then '0' else '1' end from pg_authid where rolname='postgres'" 2>/dev/null | tr -d '[:space:]')
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule <<'SQL'
create schema if not exists stg;
grant usage, create on schema stg to xinlan;
create table if not exists stg.etl_run_lock (
    lock_name text primary key,
    owner text not null,
    acquired_at timestamptz not null default clock_timestamp()
);
grant select, insert, update, delete on table stg.etl_run_lock to xinlan;
create table if not exists stg.etl_pubmap_product (
    stg_product_id bigint primary key,
    public_product_id bigint not null,
    mapped_at timestamptz not null default clock_timestamp()
);
grant select, insert, update, delete on table stg.etl_pubmap_product to xinlan;
SQL
PGPASSWORD="$DB_PASSWORD" psql -h 127.0.0.1 -U xinlan -d xinlan_auxiliary_schedule \
  -tAc "select current_user" | grep -q xinlan || fail "业务库口令连接验证失败"

# ---------------- 10. 前端构建 ----------------
say "10/12 前端构建"
if [ "$BUILD_FRONTEND" = "1" ]; then
  if ! command -v node >/dev/null || [ "$(node -v | cut -d. -f1 | tr -d v)" -lt 18 ]; then
    _ns_ok=0
    for _i in 1 2 3 4 5; do
      if curl -fsSL --max-time 120 https://deb.nodesource.com/setup_20.x | bash -; then
        _ns_ok=1; break
      fi
      warn "NodeSource 安装脚本失败，10 秒后重试"; sleep 10
    done
    [ "$_ns_ok" -eq 1 ] || fail "NodeSource 安装脚本失败"
    apti nodejs || fail "Node.js 安装失败"
  fi
  node -v
  command -v pnpm >/dev/null 2>&1 || {
    corepack enable 2>/dev/null || npm install -g corepack
    corepack prepare pnpm@10.28.2 --activate 2>/dev/null || npm install -g pnpm@10.28.2
  }
  cd "$REPO/frontend" || fail "frontend 目录不存在"
  if [ ! -f .env.production ]; then
    cp .env.production.example .env.production
    sed -i -E 's|^VITE_API_BASE_URL=.*|VITE_API_BASE_URL=|' .env.production
    sed -i -E 's|^VITE_TIMEOUT=.*|VITE_TIMEOUT=30000|' .env.production
    sed -i -E 's|^VITE_APP_WS_ENDPOINT=.*|VITE_APP_WS_ENDPOINT=|' .env.production
  fi
  export NPM_CONFIG_REGISTRY="$NPM_REGISTRY"
  export COREPACK_NPM_REGISTRY="$NPM_REGISTRY"
  export NPM_CONFIG_FETCH_RETRIES=8
  export NPM_CONFIG_FETCH_RETRY_MINTIMEOUT=5000
  export NPM_CONFIG_FETCH_RETRY_MAXTIMEOUT=20000
  export NPM_CONFIG_NETWORK_CONCURRENCY=3
  if [ -f pnpm-lock.yaml ]; then
    HUSKY=0 pnpm install --frozen-lockfile || {
      warn "锁文件与 package.json 不一致，改用非冻结安装（建议本地 pnpm install 后把新 pnpm-lock.yaml 一并提交）"
      HUSKY=0 pnpm install --no-frozen-lockfile || fail "pnpm install 失败（内网请配置 NPM_REGISTRY 私服）"
    }
  else
    warn "仓库未包含 pnpm-lock.yaml，改用非冻结安装（建议将锁文件纳入仓库保证版本一致）"
    pnpm install --no-frozen-lockfile || fail "pnpm install 失败（内网请配置 NPM_REGISTRY 私服）"
  fi
  pnpm build || fail "前端构建失败"
  [ -f dist/index.html ] || fail "构建产物缺失 dist/index.html"
  [ -d dist/js ] && [ -d dist/css ] || fail "构建产物缺失 dist/js 或 dist/css"
  [ -f dist/xinlan-v3.3.21/index.html ] || fail "业务页产物缺失 dist/xinlan-v3.3.21/index.html"
else
  [ -f "$REPO/frontend/dist/index.html" ] || \
    fail "BUILD_FRONTEND=0 但未找到已上传的 dist（请先上传构建产物到 $REPO/frontend/dist）"
fi

# ---------------- 11. 组装 release、systemd、Nginx ----------------
say "11/12 组装 release 与 systemd 服务"
NEWREL="$BASE/releases/$(date +%Y%m%d_%H%M%S)_${SHA}"
mkdir -p "$NEWREL"
rsync -a --exclude 'logs' --exclude '__pycache__' --exclude 'backups' "$REPO/backend/." "$NEWREL/backend/"
rsync -a "$REPO/frontend/dist/." "$NEWREL/frontend_dist/"
ln -sfn "$BASE/shared/env/.env.prod" "$NEWREL/backend/env/.env.prod"
mkdir -p "$NEWREL/backend/logs"
rmdir "$NEWREL/backend/backups" 2>/dev/null || true
ln -sfn "$BASE/shared/backups" "$NEWREL/backend/backups"  # 备份跨 release 留存
{
  echo "DEPLOYED_AT=$(date '+%Y-%m-%d %H:%M:%S')"
  echo "COMMIT=$(git -C "$SRC" log --oneline -1)"
  echo "INSTALLED_BY=xinlan_one_click_install.sh"
} > "$NEWREL/DEPLOY_INFO"
ln -sfn "$NEWREL" "$BASE/current"
chown -R xinlan:xinlan "$BASE"

cat > /etc/systemd/system/xinlan-backend.service <<EOF
[Unit]
Description=Xinlan APS Backend
After=network.target postgresql.service redis-server.service
Wants=postgresql.service redis-server.service

[Service]
Type=simple
User=xinlan
WorkingDirectory=$BASE/current/backend
Environment="ENVIRONMENT=prod"
Environment="TZ=Asia/Shanghai"
ExecStart=$BASE/venv/bin/python main.py run --env=prod
Restart=always
RestartSec=5
LimitNOFILE=65535
StandardOutput=append:$BASE/shared/logs/web.out
StandardError=append:$BASE/shared/logs/error.log

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/nginx/sites-available/xinlan <<'EOF'
server {
    listen 80;
    server_name _;

    root /var/www/xinlan;
    index index.html;
    client_max_body_size 200m;

    gzip on;
    gzip_min_length 1k;
    gzip_comp_level 4;
    gzip_types text/plain text/css application/json application/javascript
               application/xml application/xml+rss text/javascript image/svg+xml;

    # 后端接口：尾斜杠必须保留——后端路由本身没有 /api/v1 前缀
    # （实际路由为 /common、/system、/xinlan、/admin），proxy_pass 尾斜杠负责剥离
    location /api/v1/ {
        proxy_pass http://127.0.0.1:8001/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # 正式排产为长请求，超时必须放大，否则会返回 502
        proxy_connect_timeout 60s;
        proxy_send_timeout 1800s;
        proxy_read_timeout 1800s;
    }

    # 后端静态资源（Swagger 资源、上传下载）
    location /static/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        expires 7d;
    }

    # 入口页不缓存，避免升级后仍加载旧资源
    location = /index.html {
        add_header Cache-Control "no-cache, no-store, must-revalidate";
    }
    location = /xinlan-v3.3.21/index.html {
        add_header Cache-Control "no-cache";
    }

    # 排产业务页（静态子目录，不做 SPA 回落）
    location /xinlan-v3.3.21/ {
        try_files $uri $uri/ =404;
    }

    # 静态资源缓存（文件名带哈希）
    location ~* \.(js|css|png|jpg|jpeg|gif|ico|svg|woff2?)$ {
        expires 7d;
        add_header Cache-Control "public";
    }

    # 管理端 SPA
    location / {
        try_files $uri $uri/ /index.html;
    }
}
EOF
rm -f /etc/nginx/sites-enabled/default
ln -sfn /etc/nginx/sites-available/xinlan /etc/nginx/sites-enabled/xinlan
mkdir -p /var/www
ln -sfn "$BASE/current/frontend_dist" /var/www/xinlan
nginx -t || fail "Nginx 配置校验失败"
systemctl enable --now nginx || fail "Nginx 启动失败"

# ---------------- 12. Node-RED 数据同步 ----------------
say "12/12 安装 Node-RED 与数据同步流程"
id nodered >/dev/null 2>&1 || useradd -r -m -d /home/nodered -s /bin/bash nodered
command -v node-red >/dev/null 2>&1 || npm install -g --unsafe-perm node-red || fail "node-red 安装失败"
sudo -u nodered mkdir -p /home/nodered/.node-red
cd /home/nodered/.node-red
NR_NPM_ENV=()
if [ -n "${NPM_REGISTRY:-}" ]; then NR_NPM_ENV=(env "NPM_CONFIG_REGISTRY=$NPM_REGISTRY"); fi
sudo -u nodered "${NR_NPM_ENV[@]}" npm install \
  node-red-contrib-postgresql@0.16.2 node-red-contrib-oracledb-mod@0.8.0 \
  || warn "Node-RED 数据库节点安装失败（内网请配置 NPM_REGISTRY 私服后重装）"

# flows.json：仓库里是纯数组，Node-RED 需要 {flows:[...]} 包裹
# Oracle 连接地址与云端地址仅在环境变量非空时覆盖，留空沿用流程文件内置值
# 升级重跑未显式提供 CLOUD_URL 时，沿用上一次装好的地址，避免流程里的云端 URL 回退到内置值
_CLOUD_PREV=$(sed -n 's/^CLOUD_URL=//p' /home/nodered/.node-red/aps_env 2>/dev/null | head -1)
CLOUD_URL_EFF="${CLOUD_URL:-$_CLOUD_PREV}"
sudo -u nodered env \
  "ORACLE_ERP_HOST=${ORACLE_ERP_HOST}" "ORACLE_ERP_PORT=${ORACLE_ERP_PORT}" "ORACLE_ERP_DB=${ORACLE_ERP_DB}" \
  "ORACLE_SCM_HOST=${ORACLE_SCM_HOST}" "ORACLE_SCM_PORT=${ORACLE_SCM_PORT}" "ORACLE_SCM_DB=${ORACLE_SCM_DB}" \
  "CLOUD_URL=${CLOUD_URL_EFF}" \
  python3 - "$SRC/node_red_aps_safe_migration/flows_latest_fixed.json" <<'PYEOF'
import json, sys, os
flows = json.load(open(sys.argv[1], encoding="utf-8"))


def override(node, host_env, port_env, db_env):
    host = os.environ.get(host_env, "")
    if host:
        node["host"] = host
        node["hostFieldType"] = "str"
    port = os.environ.get(port_env, "")
    if port:
        node["port"] = int(port)
        node["portFieldType"] = "num"
    db = os.environ.get(db_env, "")
    if db:
        node["db"] = db
    return node


for n in flows:
    if n.get("type") == "oracle-server":
        if n.get("id") == "386580efc0d6d433":
            override(n, "ORACLE_ERP_HOST", "ORACLE_ERP_PORT", "ORACLE_ERP_DB")
        elif n.get("id") == "8f351786e76e75d8":
            override(n, "ORACLE_SCM_HOST", "ORACLE_SCM_PORT", "ORACLE_SCM_DB")

cloud = os.environ.get("CLOUD_URL", "")
if cloud:
    raw = json.dumps(flows, ensure_ascii=False)
    raw = raw.replace("47.99.190.112:8089", cloud)
    flows = json.loads(raw)

out = {"flows": flows, "rev": "oneclick-install"}
open(os.path.expanduser("~/.node-red/flows.json"), "w", encoding="utf-8").write(
    json.dumps(out, ensure_ascii=False, indent=2))
print("flows.json written:", len(flows), "nodes")
PYEOF

# 凭据文件：两个 Oracle 配置节点 + 两个 PG 配置节点
sudo -u nodered env \
  "APS_DB_USER=xinlan" "APS_DB_PASSWORD=$DB_PASSWORD" \
  "ORACLE_ERP_USER=${ORACLE_ERP_USER:-}" "ORACLE_ERP_PASSWORD=${ORACLE_ERP_PASSWORD:-}" \
  "ORACLE_SCM_USER=${ORACLE_SCM_USER:-}" "ORACLE_SCM_PASSWORD=${ORACLE_SCM_PASSWORD:-}" \
  python3 - "$(hostname)" <<'PYEOF'
import json, os, sys
host = sys.argv[1]
path = os.path.expanduser(f"~/.node-red/flows_{host}_cred.json")
try:
    old = json.load(open(path, encoding="utf-8"))
except Exception:
    old = {}


def pick(env_key, node_id, field):
    """显式提供则用环境变量，否则沿用已装凭据（升级重跑不会把 Oracle 账号清空）"""
    value = os.environ.get(env_key, "")
    if value:
        return value
    return (old.get(node_id) or {}).get(field, "")


cred = {
    "386580efc0d6d433": {"user": pick("ORACLE_ERP_USER", "386580efc0d6d433", "user"),
                         "password": pick("ORACLE_ERP_PASSWORD", "386580efc0d6d433", "password")},
    "8f351786e76e75d8": {"user": pick("ORACLE_SCM_USER", "8f351786e76e75d8", "user"),
                         "password": pick("ORACLE_SCM_PASSWORD", "8f351786e76e75d8", "password")},
    "6a024842dab15cc3": {"user": os.environ.get("APS_DB_USER", "xinlan"), "password": os.environ.get("APS_DB_PASSWORD", "")},
    "6e4582801841e8d3": {"user": os.environ.get("APS_DB_USER", "xinlan"), "password": os.environ.get("APS_DB_PASSWORD", "")},
}
open(path, "w", encoding="utf-8").write(
    json.dumps(cred, ensure_ascii=False, indent=2))
print("cred file written:", path)
PYEOF

# 流程内 function 节点读取的环境变量（不设会回落到开发机默认值 192.168.16.188）
cat > /home/nodered/.node-red/aps_env <<EOF
APS_DB_HOST=127.0.0.1
APS_DB_PORT=5432
APS_DB_NAME=xinlan_auxiliary_schedule
APS_DB_USER=xinlan
APS_DB_PASSWORD=$DB_PASSWORD
EOF
if [ -n "$CLOUD_URL_EFF" ]; then echo "CLOUD_URL=$CLOUD_URL_EFF" >> /home/nodered/.node-red/aps_env; fi
chown nodered:nodered /home/nodered/.node-red/aps_env
chmod 600 /home/nodered/.node-red/aps_env

# 编辑器登录（adminAuth）：账号写进 settings.js，口令只存 bcrypt 哈希
if [ "$NODERED_ADMIN_ENABLE" = "1" ] && [ -n "$NODERED_ADMIN_PASSWORD" ]; then
  _nr_root=$(npm root -g)
  if [ ! -f /home/nodered/.node-red/settings.js ] && [ -f "$_nr_root/node-red/settings.js" ]; then
    sudo -u nodered cp "$_nr_root/node-red/settings.js" /home/nodered/.node-red/settings.js
  fi
  _nr_hash=$(node -e 'const b=require(process.argv[1]);process.stdout.write(b.hashSync(process.argv[2],8))' \
              "$_nr_root/node-red/node_modules/bcryptjs" "$NODERED_ADMIN_PASSWORD" 2>/dev/null)
  if ! printf '%s' "$_nr_hash" | grep -qE '^\$2[aby]\$'; then
    _nr_hash=$(printf '%s\n%s\n' "$NODERED_ADMIN_PASSWORD" "$NODERED_ADMIN_PASSWORD" \
                | node-red admin hash-pw 2>/dev/null | grep -oE '\$2[aby]\$[0-9]{2}\$[^[:space:]]+' | tail -1)
  fi
  printf '%s' "$_nr_hash" | grep -qE '^\$2[aby]\$' || fail "生成 Node-RED 口令哈希失败"
  sudo -u nodered env "NR_ADMIN_USER=$NODERED_ADMIN_USER" "NR_ADMIN_HASH=$_nr_hash" \
    python3 - <<'PYEOF'
import os, re
path = os.path.expanduser("~/.node-red/settings.js")
user = os.environ["NR_ADMIN_USER"]
pw_hash = os.environ["NR_ADMIN_HASH"]
block = (
    "    adminAuth: {\n"
    "        type: \"credentials\",\n"
    "        users: [{\n"
    f"            username: {user!r},\n"
    f"            password: {pw_hash!r},\n"
    "            permissions: \"*\"\n"
    "        }]\n"
    "    },\n"
)
try:
    text = open(path, encoding="utf-8").read()
except FileNotFoundError:
    text = "module.exports = {\n}\n"

# 替换已有的未注释 adminAuth 块（// 开头的注释行不受影响）
m = re.search(r"^[ \t]*adminAuth[ \t]*:", text, re.M)
if m:
    brace = text.find("{", m.end(), m.end() + 200)
    if brace < 0:
        raise SystemExit("settings.js 的 adminAuth 不是对象字面量，请手工合并后重跑")
    depth = 0
    end = -1
    for i in range(brace, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        raise SystemExit("settings.js 的 adminAuth 块不完整，请手工修复")
    while end < len(text) and text[end] in " \t\r\n,":
        end += 1
    text = text[:m.start()] + text[end:]

m = re.search(r"module\.exports\s*=\s*\{", text)
if not m:
    raise SystemExit("settings.js 缺少 module.exports = { ... } 结构，请手工配置 adminAuth")
text = text[:m.end()] + "\n" + block + text[m.end():]
open(path, "w", encoding="utf-8").write(text)
print("adminAuth written:", user)
PYEOF
  say "Node-RED 编辑器登录已启用（账号 $NODERED_ADMIN_USER）"
else
  if [ "$NODERED_ADMIN_ENABLE" = "1" ]; then
    skip "沿用 Node-RED 既有登录口令（未提供 NODERED_ADMIN_PASSWORD，不轮换）"
  else
    if [ "$NR_AUTH_EXISTING" = "1" ]; then
      warn "NODERED_ADMIN_ENABLE=0，但 settings.js 已有 adminAuth，本次不修改；要关闭请手工注释该块后重启 nodered"
    else
      skip "NODERED_ADMIN_ENABLE=0，不启用 Node-RED 编辑器登录"
    fi
  fi
fi

cat > /etc/systemd/system/nodered.service <<'EOF'
[Unit]
Description=Node-RED
After=network.target postgresql.service
Wants=postgresql.service

[Service]
Type=simple
User=nodered
Group=nodered
WorkingDirectory=/home/nodered
Environment="TZ=Asia/Shanghai"
Environment="LANG=zh_CN.UTF-8"
Environment="NLS_LANG=AMERICAN_AMERICA.AL32UTF8"
Environment="LD_LIBRARY_PATH=/opt/oracle/instantclient_19_23"
EnvironmentFile=/home/nodered/.node-red/aps_env
ExecStart=/usr/bin/node-red --max-old-space-size=2048
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# Oracle Instant Client（可选）
if [ -n "${INSTANTCLIENT_ZIP:-}" ] && [ -f "$INSTANTCLIENT_ZIP" ]; then
  mkdir -p /opt/oracle
  unzip -o "$INSTANTCLIENT_ZIP" -d /opt/oracle >/dev/null || fail "解压 Instant Client 失败"
  IC_DIR=$(ls -1d /opt/oracle/instantclient_* 2>/dev/null | head -1)
  [ -n "$IC_DIR" ] || fail "未找到 instantclient 目录"
  ln -sfn "$IC_DIR" /opt/oracle/instantclient_19_23
  echo /opt/oracle/instantclient_19_23 > /etc/ld.so.conf.d/oracle-instantclient.conf
  ldconfig
else
  warn "未提供 Instant Client（INSTANTCLIENT_ZIP）。Oracle 抽取会报 DPI-1047，请稍后按部署文档 5.4 安装"
fi

# ---------------- 防火墙 ----------------
ufw allow 22/tcp || true
ufw allow 80/tcp || true
ufw allow 443/tcp || true
if [ -n "${OFC_SUBNET:-}" ]; then ufw allow from "$OFC_SUBNET" to any port 1880 proto tcp || true; fi
ufw --force enable

# ---------------- 启动与健康检查 ----------------
say "启动服务"
systemctl daemon-reload
systemctl enable xinlan-backend
systemctl restart xinlan-backend || fail "后端启动失败"
systemctl enable nodered
systemctl restart nodered || fail "Node-RED 启动失败"
systemctl reload nginx

wait_http() { # $1=URL $2=超时秒
  local i=0
  until curl -fsS -o /dev/null "$1"; do
    i=$((i+2)); [ "$i" -ge "$2" ] && return 1; sleep 2
  done
  return 0
}
wait_http http://127.0.0.1:8001/common/health 120 || fail "后端健康检查超时，查 $BASE/shared/logs/error.log"
sleep 3
curl -fsS http://127.0.0.1:8001/common/health | grep -q Healthy || fail "健康检查内容异常"

# 索引类 manual SQL（幂等，只建表/列/索引）：全新库补齐排产与首屏查询索引
# 默认只在本次新建库时执行（升级重跑不重复扫大表）；需要强制执行时设 RUN_INDEX_SQL=1
if [ "${RUN_INDEX_SQL:-$NEW_DB}" = "1" ]; then
for f in 038_xinlan_shift_calendar_persistence.sql \
         046_xinlan_perf_indexes.sql \
         048_xinlan_multi_round_chain_audit.sql \
         048_production_batch_yarn_binding.sql \
         049_xinlan_beam_candidate_indexes.sql \
         050_xinlan_schedule_generation_indexes.sql \
         051_xinlan_fresh_install_indexes.sql; do
  if ! sudo -u postgres psql -X -q -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule \
      -f "$BASE/current/backend/sql/manual/$f" >"/tmp/xinlan_idx_$f.log" 2>&1; then
    warn "$f 执行告警，详见 /tmp/xinlan_idx_$f.log（索引未建全只影响查询性能）"
  fi
done
fi

# 业务角色与权限种子（052）：六个业务角色 + 8 个排产/平台权限码的授权矩阵
# 仅全新库执行；已有库重跑会覆盖这 8 个权限码的自定义授权，如需补执行请按部署文档 5.8 手工执行
if [ "$NEW_DB" = "1" ]; then
  if ! sudo -u postgres psql -X -q -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule \
      -f "$BASE/current/backend/sql/manual/052_xinlan_high_fidelity_role_permissions.sql" \
      >/tmp/xinlan_role_seed.log 2>&1; then
    warn "052 角色权限种子执行失败，详见 /tmp/xinlan_role_seed.log（可稍后手工执行）"
  fi
fi

# 首启后执行参数类 manual SQL（039/040/041：设置页参数 + 备份策略 + 权限码）
if [ "$RUN_MANUAL_PARAMS" = "1" ]; then
  for f in 039_xinlan_settings_rbac_params_notice_read.sql \
           040_xinlan_backup_permissions_params.sql \
           041_xinlan_backup_policy_params.sql; do
    sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d xinlan_auxiliary_schedule \
      -f "$BASE/current/backend/sql/manual/$f" || warn "$f 执行失败（不影响主服务，可稍后人工执行）"
  done
  systemctl restart xinlan-backend
  wait_http http://127.0.0.1:8001/common/health 60 || fail "重启后健康检查失败"
fi

say "最终校验"
curl -fsS http://127.0.0.1:8001/common/health
echo
NGINX_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/api/v1/common/health)
echo "nginx /api/v1/common/health -> $NGINX_CODE"
[ "$NGINX_CODE" = "200" ] || fail "Nginx 代理链路异常（返回 $NGINX_CODE）"
curl -s -o /dev/null -w "nginx /api/v1/docs          -> %{http_code}\n" http://127.0.0.1/api/v1/docs
curl -s -o /dev/null -w "nginx / (管理端首页)        -> %{http_code}\n" http://127.0.0.1/
curl -s -o /dev/null -w "业务页 xinlan-v3.3.21       -> %{http_code}\n" http://127.0.0.1/xinlan-v3.3.21/index.html
# 登录页本身是 200，受保护的是 /settings、/flows 等接口（adminAuth 未启用时 /settings 返回 200 JSON）
NR_AUTH_NOW=0
if [ -f /home/nodered/.node-red/settings.js ] \
   && grep -qE '^[[:space:]]*adminAuth[[:space:]]*:' /home/nodered/.node-red/settings.js 2>/dev/null; then
  NR_AUTH_NOW=1
fi
NR_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:1880/settings)
echo "node-red 1880 登录保护      -> $NR_CODE"
if [ "$NR_AUTH_NOW" = "1" ]; then
  [ "$NR_CODE" = "401" ] || warn "Node-RED 登录未生效（/settings 返回 $NR_CODE，预期 401）"
else
  [ "$NR_CODE" = "200" ] || warn "Node-RED 未就绪（/settings 返回 $NR_CODE）"
fi
sudo -u postgres psql -tAc "select count(*) from stg.etl_run_lock" -d xinlan_auxiliary_schedule

# ---------------- 汇总 ----------------
if [ -n "$PG_ADMIN_PASSWORD" ]; then
  PG_ADMIN_LINE="PG 超级用户 : postgres / $PG_ADMIN_PASSWORD（本地 socket 仍为 peer 免密）"
elif [ "$PG_ADMIN_HAS_PW" = "1" ]; then
  PG_ADMIN_LINE="PG 超级用户 : postgres 口令已设置（本次未轮换；轮换请传 PG_ADMIN_PASSWORD）"
else
  PG_ADMIN_LINE="PG 超级用户 : postgres 无口令（peer 认证，仅本机 sudo -u postgres psql）"
fi
if [ "$NR_AUTH_NOW" = "1" ]; then
  if [ -n "$NODERED_ADMIN_PASSWORD" ]; then
    NR_LOGIN_LINE="Node-RED 登录: $NODERED_ADMIN_USER / $NODERED_ADMIN_PASSWORD"
  else
    NR_LOGIN_LINE="Node-RED 登录: 账号 $NODERED_ADMIN_USER / 口令沿用原设置（本次未轮换；重置请显式传 NODERED_ADMIN_PASSWORD）"
  fi
else
  NR_LOGIN_LINE="Node-RED 登录: 未启用（NODERED_ADMIN_ENABLE=0）"
fi
say "部署完成"
cat <<SUMMARY
================ 部署信息汇总 ================
代码版本   : $SHA
release    : $NEWREL
管理端     : http://<服务器IP>/
管理账号   : admin / 123456        （首次登录后请立即修改口令！）
数据库     : 127.0.0.1:5432/xinlan_auxiliary_schedule  账号 xinlan / $DB_PASSWORD
$PG_ADMIN_LINE
Redis      : 127.0.0.1:6379 db4  口令 $REDIS_PASSWORD（Redis 无用户名，只校验口令）
Node-RED   : http://<服务器IP>:1880（本机 1880，外网仅按需放行）
$NR_LOGIN_LINE
关键配置   : $BASE/shared/env/.env.prod（600 权限，勿提交 git）
日志       : $BASE/shared/logs/web.out / error.log

还需人工确认的事项：
1. 管理端登录后修改 admin 口令；按岗位建账号分配角色。
2. Node-RED 界面核对两个 Oracle 配置节点（ERPUSER/SCM）与 PG 节点口令，
   已自动写入凭据文件；如未提供 Oracle 账号，需在界面补填后 Deploy。
3. 未提供 Instant Client 时：按部署文档 5.4 安装并重启 nodered，
   否则 Oracle 抽取报 DPI-1047。
4. 拆单云端对接（<云端服务地址>，默认沿用流程文件内置值）为可选能力，未启用时保持对应流程停用。
5. 升级：重新执行本脚本（自动生成新 release）；回滚：按部署文档第六章操作。
============================================
SUMMARY
