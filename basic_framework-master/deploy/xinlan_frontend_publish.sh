#!/usr/bin/env bash
# Both server types publish the complete Vite output through this entry point.
set -Eeuo pipefail

fail() { echo "[FAIL] $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || fail "请使用 sudo bash 运行"
: "${FRONTEND_DIR:?必须指定 FRONTEND_DIR}"
WEB="${WEB:-/var/www/xinlan}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/xinlan-frontend}"
command -v pnpm >/dev/null || fail "缺少 pnpm，请安装与项目锁文件匹配的版本"
command -v flock >/dev/null || fail "缺少 flock"
exec 9>/var/lock/xinlan-frontend-publish.lock
flock -n 9 || fail "另一项前端发布正在执行"
cd "$FRONTEND_DIR"
test -f package.json && test -f pnpm-lock.yaml || fail "前端路径或锁文件缺失"
test -d "$WEB" || fail "网站目录不存在：$WEB"
WEB_TARGET=$(readlink -f "$WEB")
[ "$WEB_TARGET" != / ] || fail "网站目录不能为根目录"
nginx -t

# Existing server-specific configuration always takes precedence.
if [ ! -f .env.production ]; then
  (umask 022; cat > .env.production <<'ENV'
VITE_APP_ENV=production
VITE_APP_TITLE=鑫兰辅助排程
VITE_API_BASE_URL=
VITE_APP_BASE_API=/api/v1
VITE_APP_PORT=5180
VITE_TIMEOUT=30000
VITE_APP_WS_ENDPOINT=
ENV
  )
  echo "已创建同域 /api/v1 生产配置；Nginx 必须已配置对应代理"
fi
echo "[1/4] 安装锁定依赖并构建完整前端"
node --version
pnpm --version
CI=true HUSKY=0 pnpm install --frozen-lockfile
# A fresh output directory prevents an old dist from being published on failure.
BUILD_DIR=$(mktemp -d "$PWD/.xinlan-build.XXXXXXXX")
trap 'rm -rf -- "$BUILD_DIR"' EXIT
pnpm exec vite build --mode production --outDir "$BUILD_DIR"
test -s "$BUILD_DIR/index.html" || fail "缺少根入口"
test -d "$BUILD_DIR/js" && test -d "$BUILD_DIR/css" || fail "缺少 js/css 构建产物"
test -s "$BUILD_DIR/xinlan-v3.3.21/index.html" || fail "缺少业务页面"
# Verify all local root HTML dependencies before touching the live website.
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
        if parsed.scheme or parsed.netloc or not parsed.path:
            return
        path = root / unquote(parsed.path).lstrip('/')
        if not path.is_file():
            raise SystemExit(f'构建入口引用文件不存在：{url}')
Check().feed((root / 'index.html').read_text(encoding='utf-8'))
PY

echo "[2/4] 备份完整网站"
STAMP=$(date +%Y%m%d_%H%M%S)
mkdir -p "$BACKUP_ROOT"
BACKUP=$(mktemp -d "$BACKUP_ROOT/${STAMP}.XXXXXXXX")
cp -a "$WEB_TARGET/." "$BACKUP/"
echo "备份目录：$BACKUP"

echo "[3/4] 发布全部资源，最后更新根入口"
# Keep old hashed resources available for browser tabs opened before deployment.
rollback() {
  trap - ERR
  echo "发布失败，正在恢复备份：$BACKUP" >&2
  cp -a "$BACKUP/." "$WEB_TARGET/" || echo "恢复失败，请从备份人工恢复" >&2
  exit 1
}
trap rollback ERR
find "$BUILD_DIR" -mindepth 1 -maxdepth 1 ! -name index.html \
  -exec cp -a -t "$WEB_TARGET/" -- {} +
cp "$BUILD_DIR/index.html" "$WEB_TARGET/.index.html.new"
chmod 0644 "$WEB_TARGET/.index.html.new"
mv -f "$WEB_TARGET/.index.html.new" "$WEB_TARGET/index.html"
nginx -t
systemctl reload nginx
cmp "$BUILD_DIR/index.html" "$WEB_TARGET/index.html"
trap - ERR
echo "[4/4] 发布完成"
md5sum "$BUILD_DIR/index.html" "$WEB_TARGET/index.html"
echo "网站实际目录：$WEB_TARGET"
