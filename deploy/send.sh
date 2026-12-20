#!/usr/bin/env bash
# On the workstation: bash deploy/send.sh <ssh-host>
# Copies what git does not hold to the always-on machine, over ssh:
#   - the model files and data the forecasts are made from (about 6 GB the first time)
#   - the saved FPL login, which stays readable by its owner only on both machines
# Nothing is printed from the login file and it never touches git.
set -euo pipefail
HOST="${1:?usage: send.sh <ssh-host>}"
cd "$(dirname "$0")/.."
LOGIN="../fpl-mcp-server/.local/fpl-credentials.json"
ssh -o BatchMode=yes "$HOST" 'mkdir -p Workspace/fpl-agent/data Workspace/fpl-mcp-server/.local && chmod 700 Workspace/fpl-mcp-server/.local'
# Tell the other machine which home folder the data was built under (see deploy/run.sh).
ssh "$HOST" "cd Workspace/fpl-agent && bash deploy/setenv.sh FPLAGENT_HOME_ALIAS '$HOME'"
# This machine's notifier state and video work stay here.
rsync -a --info=progress2 --exclude 'web/state/notifier*' --exclude research --exclude llm \
  data/ "$HOST:Workspace/fpl-agent/data/"
if [ -f "$LOGIN" ]; then
  rsync -a --chmod=F600 "$LOGIN" "$HOST:Workspace/fpl-mcp-server/.local/fpl-credentials.json"
  ssh "$HOST" 'stat -c "FPL login saved, permissions %a" Workspace/fpl-mcp-server/.local/fpl-credentials.json'
else
  echo "No saved FPL login on this machine, so none was sent."
fi
