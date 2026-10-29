#!/usr/bin/env bash
set -Eeuo pipefail
export REPO="${REPO:-/opt/xinlan/xinlan_auxiliary_scheduling}"
export RESTART_BACKEND="${RESTART_BACKEND:-1}"
exec bash "$REPO/basic_framework-master/deploy/xinlan_update.sh"
