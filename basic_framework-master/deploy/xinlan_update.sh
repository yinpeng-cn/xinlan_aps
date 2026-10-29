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
[ "$(id -u)" -eq 0 ] || { echo "请使用 sudo bash 运行" >&2; exit 1; }
cd "$REPO"
exec 8>/var/lock/xinlan-update.lock
flock -n 8 || { echo "已有更新任务正在运行" >&2; exit 1; }
# Preserve local modifications rather than resetting the checkout.
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "仓库有未提交修改，停止更新；请先保存修改。未执行 reset。" >&2
  git status --short
  exit 1
fi
git fetch origin "$BRANCH"
git checkout "$BRANCH"
git merge --ff-only "origin/$BRANCH"
FRONTEND_DIR="$REPO/basic_framework-master/frontend" WEB="$WEB" \
  bash "$REPO/basic_framework-master/deploy/xinlan_frontend_publish.sh"
if [ "$RESTART_BACKEND" = 1 ]; then
  systemctl restart xinlan-backend.service
  systemctl is-active --quiet xinlan-backend.service
fi
git log -1 --oneline
