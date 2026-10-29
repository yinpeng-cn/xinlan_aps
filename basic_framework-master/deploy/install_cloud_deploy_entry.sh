#!/usr/bin/env bash
# Run as scheduling, not root. Fetches the replacement before changing the entry.
set -Eeuo pipefail
BASE="${XINLAN_BASE:-$HOME/xinlan}"
SRC="${XINLAN_SRC:-$HOME/xinlan_src}"
test -f "$BASE/bin/deploy.sh"
git -C "$SRC" fetch --depth 1 origin lzx
STAGED=$(mktemp "$BASE/bin/.deploy-new.XXXXXXXX")
trap 'rm -f -- "$STAGED"' EXIT
git -C "$SRC" show FETCH_HEAD:basic_framework-master/deploy/xinlan-deploy-cloud.sh > "$STAGED"
bash -n "$STAGED"
cp -a "$BASE/bin/deploy.sh" "$BASE/bin/deploy.sh.bak_$(date +%Y%m%d_%H%M%S)"
chmod 0755 "$STAGED"
mv -f "$STAGED" "$BASE/bin/deploy.sh"
echo "云端部署入口已更新：$BASE/bin/deploy.sh"
echo "执行：$BASE/bin/deploy.sh"
