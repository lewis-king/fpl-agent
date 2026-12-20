#!/usr/bin/env bash
# On the always-on machine: pull the latest code for both projects and restart.
set -euo pipefail
cd "$(dirname "$0")/.."
# A refresh rewrites a few tracked reports. Keep this machine's copies unless the
# new code changed the same file, in which case the new code wins and the next
# refresh writes them again.
stashed=$(git stash list | wc -l)
git stash push --quiet --include-untracked -- reports data/model 2>/dev/null || true
git -c pull.rebase=false pull --ff-only
if [ "$(git stash list | wc -l)" -gt "$stashed" ]; then
  git stash pop --quiet || { git checkout --quiet -- reports data/model; git stash drop --quiet; }
fi
git -C "$HOME/Workspace/fpl-mcp-server" -c pull.rebase=false pull --ff-only
bash deploy/install.sh
