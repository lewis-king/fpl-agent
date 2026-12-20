#!/usr/bin/env bash
# bash deploy/setenv.sh KEY VALUE   saves one setting in ~/.config/fplagent.env, outside the repo.
set -euo pipefail
key="${1:?usage: setenv.sh KEY VALUE}" value="${2:?usage: setenv.sh KEY VALUE}"
umask 077; mkdir -p ~/.config; touch ~/.config/fplagent.env
grep -v "^$key=" ~/.config/fplagent.env > ~/.config/fplagent.env.tmp || true
printf '%s=%s\n' "$key" "$value" >> ~/.config/fplagent.env.tmp
mv ~/.config/fplagent.env.tmp ~/.config/fplagent.env
