#!/usr/bin/env bash
# On the always-on machine: bash deploy/group.sh "FPL Agent"
# Finds the WhatsApp group by name, saves its id outside the repo and lets OpenClaw hear it.
# The gateway holds the WhatsApp connection, so it is stopped for about half a minute.
set -euo pipefail
NAME="${1:?usage: group.sh \"<group name>\"}"
cd "$(dirname "$0")/.."
systemctl --user stop openclaw-gateway.service
trap 'systemctl --user start openclaw-gateway.service' EXIT
found=$(openclaw directory groups list --channel whatsapp --query "$NAME" --json 2>/dev/null \
  | grep -oE '[0-9-]+@g\.us' | sort -u || true)
count=$(grep -c . <<<"$found" || true)
[ "$count" = 1 ] || { echo "Found $count groups called \"$NAME\". Nothing saved."; exit 1; }
umask 077; mkdir -p ~/.config
printf 'FPLAGENT_WA_TO=%s\n' "$found" > ~/.config/fplagent.env
systemctl --user start openclaw-gateway.service; trap - EXIT
sleep 8
openclaw config set "channels.whatsapp.groups[\"$found\"].requireMention" false
openclaw plugins install --link ./deploy/openclaw-plugin --force
openclaw plugins enable fpl-chat
openclaw config set 'plugins.entries["fpl-chat"].hooks.allowConversationAccess' true
systemctl --user restart openclaw-gateway.service fplagent-notify.service
echo "Saved. Test it with: .venv/bin/fplagent notify --say plan"
