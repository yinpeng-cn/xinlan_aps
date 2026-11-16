#!/usr/bin/env bash
set -Eeuo pipefail
# Wrappers supply environment-specific defaults; local config can override them.
if [ -f /etc/xinlan-deploy.conf ]; then
  . /etc/xinlan-deploy.conf
fi
: "${REPO:?必须指定 REPO}"
BRANCH="${BRANCH:-lzx}"
WEB="${WEB:-/var/www/xinlan}"
RESTART_BACKEND="${RESTART_BACKEND:-0}"
GIT_MERGE_MODE="${GIT_MERGE_MODE:-ff-only}"
case "$GIT_MERGE_MODE" in
  ff-only|merge) ;;
  *) echo "不支持的 GIT_MERGE_MODE：$GIT_MERGE_MODE" >&2; exit 1 ;;
esac
[ "$(id -u)" -eq 0 ] || { echo "请使用 sudo bash 运行" >&2; exit 1; }
cd "$REPO"
GIT_OWNER="${XINLAN_GIT_USER:-$(stat -c '%U' "$REPO/.git")}"
id "$GIT_OWNER" >/dev/null
command -v runuser >/dev/null || { echo "缺少 runuser，无法以仓库所有者执行 Git" >&2; exit 1; }
git_run() {
  runuser -u "$GIT_OWNER" -- git "$@"
}
exec 8>/var/lock/xinlan-update.lock
flock -n 8 || { echo "已有更新任务正在运行" >&2; exit 1; }
# Preserve local modifications rather than resetting the checkout.
if ! git_run diff --quiet || ! git_run diff --cached --quiet; then
  echo "仓库有未提交修改，停止更新；请先保存修改。未执行 reset。" >&2
  git_run status --short
  exit 1
fi
git_run fetch origin "$BRANCH"
git_run checkout "$BRANCH"
if [ "$GIT_MERGE_MODE" = merge ]; then
  if ! git_run -c core.pager=cat merge --no-ff --no-edit "origin/$BRANCH"; then
    echo "合并未完成，停止构建发布；请先检查 git status 并处理冲突。" >&2
    git_run -c core.pager=cat status --short
    exit 1
  fi
else
  git_run merge --ff-only "origin/$BRANCH"
fi
APP_DIR="$REPO"
if [ ! -f "$APP_DIR/deploy/xinlan_frontend_publish.sh" ]; then
  APP_DIR="$REPO/basic_framework-master"
fi
FRONTEND_DIR="$APP_DIR/frontend" WEB="$WEB" \
  bash "$APP_DIR/deploy/xinlan_frontend_publish.sh"
if [ "$RESTART_BACKEND" = 1 ]; then
  systemctl restart xinlan-backend.service
  systemctl is-active --quiet xinlan-backend.service
fi
git_run log -1 --oneline
