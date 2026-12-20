#!/usr/bin/env bash
# On the always-on machine, from the fpl-agent folder: bash deploy/install.sh
# Builds both Python environments and starts the three services. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."
MCP="$HOME/Workspace/fpl-mcp-server"
[ -d "$MCP" ] || { echo "Clone fpl-mcp-server next to this folder first."; exit 1; }
[ -f "$MCP/.local/fpl-credentials.json" ] || echo "note: no FPL login yet. Run deploy/send.sh on the workstation."
[ -d data/model ] || echo "note: no model data yet. Run deploy/send.sh on the workstation."

uv sync --python 3.12 --no-dev
(cd "$MCP" && uv sync --python 3.12)
command -v chromium >/dev/null || (cd "$MCP" && uv run playwright install chromium)

mkdir -p ~/.config/systemd/user
cp deploy/fplagent-mcp.service deploy/fplagent-web.service deploy/fplagent-notify.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable fplagent-mcp.service fplagent-web.service fplagent-notify.service
systemctl --user restart fplagent-mcp.service fplagent-web.service fplagent-notify.service
loginctl show-user "$USER" -p Linger | grep -q yes || echo "note: run 'loginctl enable-linger' so this survives a reboot."
sleep 5
systemctl --user --no-pager --lines=0 status fplagent-mcp.service fplagent-web.service fplagent-notify.service | grep -E "●|Active:"
[ -f ~/.config/fplagent.env ] || echo "note: no WhatsApp group saved yet. Run: bash deploy/group.sh"
