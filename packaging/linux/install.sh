#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
# Stable location for the executable and login entry. Close the app before upgrading.
base="$HOME/.local/opt/svinka-companion"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
if [[ -e "$base" ]]; then echo 'Already installed. Exit Svinka, run uninstall.sh (preserves settings), then install again.' >&2; exit 1; fi
mkdir -p "$(dirname "$base")" "$apps"
cp -r SvinkaCompanion "$base"
cp uninstall.sh "$base/uninstall.sh"
"$base/SvinkaCompanion" --write-launcher
printf 'Installed. Launch Svinka Companion from your app menu, or run:\n%s\n' "$base/SvinkaCompanion"
