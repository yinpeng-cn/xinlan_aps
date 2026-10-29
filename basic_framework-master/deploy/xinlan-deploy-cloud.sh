#!/usr/bin/env bash
set -Eeuo pipefail
export REPO="${REPO:-/home/xinlan/xinlan_src}"
# Cloud backend runs from a separate release, not directly from this checkout.
# This command publishes frontend only; restarting would not update backend code.
export RESTART_BACKEND="${RESTART_BACKEND:-0}"
exec bash "$REPO/basic_framework-master/deploy/xinlan_update.sh"
