#!/usr/bin/env bash
set -euo pipefail
# Exit the running app before uninstalling. Settings and credentials are retained.
rm -f -- "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/svinka-companion.desktop"
rm -f -- "${XDG_DATA_HOME:-$HOME/.local/share}/applications/svinka-companion.desktop"
rm -rf -- "$HOME/.local/opt/svinka-companion"
echo 'Application removed. Local configuration and vault credential retained. Use Forget connection before uninstalling to remove the current credential/cache.'
