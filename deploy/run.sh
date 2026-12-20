#!/usr/bin/env bash
# bash deploy/run.sh <command...>   runs a command from the project folder.
#
# The data records the absolute path it was built at in a thousand files, with
# hashes over those files. On a machine whose home folder has another name the
# paths point nowhere. Rewriting them would break the hashes, so instead this
# shows the project at the original path for this one command, using bubblewrap
# (no root needed). FPLAGENT_HOME_ALIAS in ~/.config/fplagent.env is the home
# folder the data was built under; deploy/send.sh sets it. Unset, or equal to
# this machine's home, the command runs as normal.
set -euo pipefail
[ -f "$HOME/.config/fplagent.env" ] && . "$HOME/.config/fplagent.env"
here=$(cd "$(dirname "$0")/.." && pwd -P)
as="${FPLAGENT_HOME_ALIAS:-$HOME}"
if [ "$as" = "$HOME" ] || [ "${here#"$as"/}" != "$here" ]; then
  cd "$here"
  exec "$@"
fi
parent=$(dirname "$as")
keep=()
[ "$(dirname "$HOME")" = "$parent" ] && keep=(--bind "$HOME" "$HOME")
exec bwrap --dev-bind / / --tmpfs "$parent" "${keep[@]}" --bind "$HOME" "$as" \
  --chdir "$as/${here#"$HOME"/}" "$@"
