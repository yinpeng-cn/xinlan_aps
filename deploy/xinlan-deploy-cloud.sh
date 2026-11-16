#!/usr/bin/env bash
# scheduling 用户部署：完整前端构建 + 后端 app + release 切换，无需 sudo。
# 安装到 ~/xinlan/bin/deploy.sh；支持分支参数及 --rollback。
set -Eeuo pipefail
BASE="${XINLAN_BASE:-$HOME/xinlan}"
SRC="${XINLAN_SRC:-$HOME/xinlan_src}"
say() { printf '\n=== %s ===\n' "$*"; }
warn() { printf '\n[WARN] %s\n' "$*" >&2; }
fail() { warn "$*"; exit 1; }
[ -d "$BASE/releases" ] || fail "找不到 $BASE/releases"
[ -d "$SRC/.git" ] || fail "找不到仓库 $SRC"
exec 9>"$BASE/.deploy.lock"
flock -n 9 || fail "已有部署任务正在运行"
healthy() {
  local out
  out=$("$BASE/bin/status.sh" 9>&- 2>&1) || { printf '%s\n' "$out"; return 1; }
  printf '%s\n' "$out"
  printf '%s' "$out" | grep -q 'process: running' && printf '%s' "$out" | grep -q 'http: 200'
}
wait_healthy() {
  local attempt
  for attempt in 1 2 3 4 5 6; do
    if healthy; then return 0; fi
    sleep 5
  done
  return 1
}
CUR=$(readlink -f "$BASE/current")
[ -d "$CUR" ] || fail "current 无效：$CUR"
if [ "${1:-}" = --rollback ]; then
  PREV=$(cat "$BASE/shared/PREVIOUS_RELEASE" 2>/dev/null || true)
  if [ -z "$PREV" ]; then
    PREV=$(find "$BASE/releases" -mindepth 1 -maxdepth 1 -type d | sort | grep -v -x "$CUR" | tail -1 || true)
  fi
  [ -n "$PREV" ] && [ -d "$PREV" ] || fail "没有可回退的 release"
  say "回退：$CUR -> $PREV"
  ln -sfn "$PREV" "$BASE/current"
  "$BASE/bin/restart.sh" 9>&-
  wait_healthy || fail "回退后检查失败，请查 shared/logs"
  say "回退完成"
  exit 0
fi

BRANCH="${1:-lzx}"
command -v node >/dev/null || fail "缺少 Node.js，停止，current 未改动"
command -v pnpm >/dev/null || fail "缺少 pnpm，停止，current 未改动"
command -v python3 >/dev/null || fail "缺少 python3"
if ! git -C "$SRC" diff --quiet || ! git -C "$SRC" diff --cached --quiet; then
  fail "源码有未提交修改，请先保存；不会 reset --hard 覆盖"
fi
say "拉取 Gitee 分支：$BRANCH"
git -C "$SRC" fetch --depth 1 origin "$BRANCH"
# Match the original release workflow even when the remote branch was rewritten.
# checkout refuses to overwrite untracked files; existing commits are retained.
git -C "$SRC" checkout --detach FETCH_HEAD
REPO="$SRC"
# Older deployment branches still use the nested checkout layout.
if [ ! -f "$REPO/backend/main.py" ]; then
  REPO="$SRC/basic_framework-master"
fi
[ -f "$REPO/backend/main.py" ] || fail "目标分支找不到 backend/main.py"
SHA=$(git -C "$SRC" rev-parse --short HEAD)
MSG=$(git -C "$SRC" log --oneline -1)
say "目标版本：$MSG"

REQ_OLD="$CUR/backend/requirements.txt"
REQ_NEW="$REPO/backend/requirements.txt"
if [ -f "$REQ_OLD" ] && [ -f "$REQ_NEW" ]; then
  if ! diff -q <(tr -d '\r' < "$REQ_OLD") <(tr -d '\r' < "$REQ_NEW") >/dev/null; then
    fail "后端依赖有变化，请先检查并安装 $REQ_NEW，再重新部署；current 未改动"
  fi
fi

say "完整构建前端 Vue 与业务页面"
cd "$REPO/frontend"
if [ ! -f .env.production ]; then
  cat > .env.production <<'ENV'
VITE_APP_ENV=production
VITE_APP_TITLE=鑫兰辅助排程
VITE_API_BASE_URL=
VITE_APP_BASE_API=/api/v1
VITE_APP_PORT=5180
VITE_TIMEOUT=30000
VITE_APP_WS_ENDPOINT=
ENV
fi
node --version
pnpm --version
# Noninteractive reinstall of build dependencies only; the running release is separate.
CI=true HUSKY=0 pnpm install --frozen-lockfile
BUILD_DIR=$(mktemp -d "$PWD/.xinlan-build.XXXXXXXX")
trap 'rm -rf -- "$BUILD_DIR"' EXIT
pnpm exec vite build --mode production --outDir "$BUILD_DIR"
test -s "$BUILD_DIR/index.html"
test -d "$BUILD_DIR/js"
test -d "$BUILD_DIR/css"
test -s "$BUILD_DIR/xinlan-v3.3.21/index.html"
python3 - "$BUILD_DIR" <<'PY'
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote
import sys
root = Path(sys.argv[1])
class Check(HTMLParser):
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        url = attrs.get('src') if tag == 'script' else attrs.get('href') if tag == 'link' else None
        if not url:
            return
        parsed = urlsplit(url)
        if not parsed.scheme and not parsed.netloc and parsed.path:
            if not (root / unquote(parsed.path).lstrip('/')).is_file():
                raise SystemExit(f'入口引用文件缺失：{url}')
Check().feed((root / 'index.html').read_text(encoding='utf-8'))
PY

NEWREL=$(mktemp -d "$BASE/releases/$(date +%Y%m%d_%H%M%S)_${SHA}.XXXXXXXX")
say "新建 release：$NEWREL"
cp -a "$CUR/." "$NEWREL/"
cp -a "$REPO/backend/app/." "$NEWREL/backend/app/"
# backend/app 不是完整的后端运行时：启动时自动补表/补列的幂等 SQL 位于
# backend/sql/postgres，main.py 与 alembic.ini 也可能随版本变化。此前只复制
# backend/app，导致代码已更新但 current 继续带着旧的数据库初始化脚本。
if [ -d "$REPO/backend/sql" ]; then
  mkdir -p "$NEWREL/backend/sql"
  cp -a "$REPO/backend/sql/." "$NEWREL/backend/sql/"
  say "自动 SQL 已同步；重启后由后端执行幂等脚本"
fi
for backend_file in main.py alembic.ini; do
  if [ -f "$REPO/backend/$backend_file" ]; then
    cp -a "$REPO/backend/$backend_file" "$NEWREL/backend/$backend_file"
  fi
done
# Reject linked output directories: never write through into the live release.
[ ! -L "$NEWREL/frontend_dist" ] || fail "frontend_dist 是软链，停止以免修改当前网站"
mkdir -p "$NEWREL/frontend_dist"
cp -a "$BUILD_DIR/." "$NEWREL/frontend_dist/"
cmp "$BUILD_DIR/index.html" "$NEWREL/frontend_dist/index.html"
md5sum "$BUILD_DIR/index.html" "$NEWREL/frontend_dist/index.html"

SETTING="$NEWREL/backend/app/config/setting.py"
N=$(grep -c 'quote_plus(self.REDIS_PASSWORD)' "$SETTING" || true)
if [ "$N" -ne 2 ]; then
  sed -i 's/{self\.REDIS_PASSWORD}@/{quote_plus(self.REDIS_PASSWORD)}@/g' "$SETTING"
  N=$(grep -c 'quote_plus(self.REDIS_PASSWORD)' "$SETTING" || true)
fi
[ "$N" -eq 2 ] || fail "quote_plus 校验失败，current 未改动"
MAN_NEW="$REPO/backend/sql/manual"
MAN_OLD="$CUR/backend/sql/manual"
if [ -d "$MAN_NEW" ]; then
  if [ -d "$MAN_OLD" ]; then
    diff -rq "$MAN_OLD" "$MAN_NEW" || true
  fi
  say "manual SQL 已随 backend/sql 同步，未自动执行"
fi
{
  echo "DEPLOYED_AT=$(date '+%Y-%m-%d %H:%M:%S')"
  echo "COMMIT=$MSG"
  echo "FRONTEND_BUILD=complete"
} > "$NEWREL/DEPLOY_INFO"

rollback_failed_deploy() {
  trap - ERR
  warn "切换或健康检查失败，自动恢复：$CUR"
  ln -sfn "$CUR" "$BASE/current" || fail "恢复 current 失败"
  "$BASE/bin/restart.sh" 9>&- || fail "恢复后重启失败"
  wait_healthy || fail "恢复后仍不健康，请查 $BASE/shared/logs"
  fail "已恢复原版本；失败 release 保留：$NEWREL"
}
trap rollback_failed_deploy ERR
say "切换 current -> $NEWREL"
ln -sfn "$NEWREL" "$BASE/current"
# A daemon launched by restart.sh must not inherit the deployment lock.
# Otherwise it holds FD 9 after this script exits and blocks every later deploy.
"$BASE/bin/restart.sh" 9>&-
wait_healthy
trap - ERR
mkdir -p "$BASE/shared"
printf '%s\n' "$CUR" > "$BASE/shared/PREVIOUS_RELEASE"
printf '%s\n' "$MSG" > "$BASE/shared/LAST_DEPLOY.txt"
say "部署成功（完整前端构建）：$MSG"
say "回滚：$BASE/bin/deploy.sh --rollback"
