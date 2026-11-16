#!/usr/bin/env bash
set -Eeuo pipefail
export REPO="${REPO:-/opt/xinlan/xinlan_auxiliary_scheduling}"
export RESTART_BACKEND="${RESTART_BACKEND:-1}"
export GIT_MERGE_MODE="${GIT_MERGE_MODE:-merge}"
UPDATE="$REPO/deploy/xinlan_update.sh"
if [ ! -f "$UPDATE" ]; then
  UPDATE="$REPO/basic_framework-master/deploy/xinlan_update.sh"
fi
exec bash "$UPDATE"
