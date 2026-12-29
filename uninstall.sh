#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AkiQ1776
# Removes the program only. Accounts, codes and tab names stay where they are.
set -euo pipefail
lib="$HOME/.local/lib/proton-auth-tabs"
bin="$HOME/.local/bin"

if [ "$(readlink "$bin/proton-auth-tabs" 2>/dev/null)" = "$lib/proton-auth-tabs" ]; then
  rm -f -- "$bin/proton-auth-tabs"
fi
if grep -qs "Copyright (C) 2026 AkiQ1776" "$bin/proton-auth-update"; then
  rm -f -- "$bin/proton-auth-update"
fi
rm -f -- "$lib/proton-auth-tabs" "$lib/pat_core.py" "$HOME/.local/share/applications/proton-auth-tabs.desktop"
rmdir -- "$lib" 2>/dev/null || true
echo "Program removed. Your accounts and codes were not touched."
