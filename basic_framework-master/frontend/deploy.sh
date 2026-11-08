#!/usr/bin/env bash
# Frontend-only deployment shared by cloud and remote servers.
set -Eeuo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
export FRONTEND_DIR="$SCRIPT_DIR"
exec bash "$SCRIPT_DIR/../deploy/xinlan_frontend_publish.sh"
