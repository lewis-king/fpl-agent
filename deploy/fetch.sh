#!/usr/bin/env bash
# On the workstation: bash deploy/fetch.sh <ssh-host>
# Brings the always-on machine's decisions and data back, for reviews and research here.
# Stop any fplagent-web running here first: two machines must not write the same files.
set -euo pipefail
HOST="${1:?usage: fetch.sh <ssh-host>}"
cd "$(dirname "$0")/.."
rsync -a --info=progress2 --exclude 'web/state/notifier*' "$HOST:Workspace/fpl-agent/data/" data/
