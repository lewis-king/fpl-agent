#!/usr/bin/env bash
# On the always-on machine: pull the latest code for both projects and restart.
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
git -C "$HOME/Workspace/fpl-mcp-server" pull --ff-only
bash deploy/install.sh
