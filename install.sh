#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AkiQ1776
# Installs for the current user only. Does not read or change any account data.
#   ./install.sh                  tab bar
#   ./install.sh --with-updater   tab bar and the Arch updater
set -euo pipefail
case "${1:-}" in ""|--with-updater) ;; *) echo "Usage: ./install.sh [--with-updater]" >&2; exit 2;; esac
[ "$(id -u)" != 0 ] || { echo "Do not run this as root." >&2; exit 1; }
src=$(cd "$(dirname "$0")" && pwd)
lib="$HOME/.local/lib/proton-auth-tabs"
bin="$HOME/.local/bin"
apps="$HOME/.local/share/applications"
mkdir -p "$lib" "$bin" "$apps"

# Keep a copy of a different program that already has one of our names.
keep() {
  if [ -e "$1" ] || [ -L "$1" ]; then
    if ! grep -qs "Copyright (C) 2026 AkiQ1776" "$1"; then
      mv -b -- "$1" "$1.bak"; echo "Kept your earlier file as $1.bak"
    fi
  fi
}
keep "$bin/proton-auth-tabs"
install -m 755 "$src/proton-auth-tabs" "$lib/proton-auth-tabs"
install -m 644 "$src/pat_core.py" "$lib/pat_core.py"
ln -sfn "$lib/proton-auth-tabs" "$bin/proton-auth-tabs"
if [ "${1:-}" = --with-updater ]; then
  keep "$bin/proton-auth-update"
  install -m 755 "$src/proton-auth-update" "$bin/proton-auth-update"
fi
exec_path=$(printf '%s' "$bin/proton-auth-tabs" | sed 's/[\\"`$]/\\\\&/g; s/%/%%/g')
cat >"$apps/proton-auth-tabs.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Proton Authenticator Tabs
Comment=Use several accounts with Proton Authenticator
Exec="$exec_path"
Icon=proton-authenticator
Categories=Utility;
Terminal=false
EOF
echo "Installed. Open \"Proton Authenticator Tabs\" from your app menu."
"$bin/proton-auth-tabs" --check || echo "Fix the problem above before starting it."
