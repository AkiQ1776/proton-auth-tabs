#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 AkiQ1776
# Runs the GUI test on a private screen with a throwaway home. Nothing from your
# session (display, message bus, home folders) is passed on.
#   PAT_SHOTS=/some/folder tests/virtual-display.sh   also saves screenshots
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
pids=()
cleanup() {
  for ((i=${#pids[@]}-1; i>=0; i--)); do kill "${pids[i]}" 2>/dev/null || true; wait "${pids[i]}" 2>/dev/null || true; done
  rm -rf -- "$tmp"
}
trap cleanup EXIT
mkdir -m 700 "$tmp/home" "$tmp/run"
clean=(env -i PATH=/usr/bin:/bin HOME="$tmp/home" XDG_RUNTIME_DIR="$tmp/run" LANG=C.UTF-8 NO_AT_BRIDGE=1)

n=90; while [ -e "/tmp/.X11-unix/X$n" ] || [ -e "/tmp/.X$n-lock" ]; do n=$((n+1)); done
if command -v Xvfb >/dev/null; then
  "${clean[@]}" Xvfb ":$n" -screen 0 1280x800x24 -nolisten tcp >"$tmp/x.log" 2>&1 &
else
  "${clean[@]}" Xvnc ":$n" -geometry 1280x800 -depth 24 -nolisten tcp -rfbport=-1 \
    -rfbunixpath "$tmp/run/vnc" -SecurityTypes None >"$tmp/x.log" 2>&1 &
fi
pids+=($!)
for _ in $(seq 50); do [ -e "/tmp/.X11-unix/X$n" ] && break; sleep 0.1; done
clean+=(DISPLAY=":$n" DBUS_SESSION_BUS_ADDRESS="unix:path=$tmp/run/bus")
"${clean[@]}" dbus-daemon --session --nofork --address="unix:path=$tmp/run/bus" >"$tmp/bus.log" 2>&1 &
pids+=($!)
sleep 0.5
"${clean[@]}" xfwm4 --compositor=off >"$tmp/wm.log" 2>&1 &
pids+=($!)
sleep 1.5
"${clean[@]}" PAT_VIRTUAL=1 PAT_SHOTS="${PAT_SHOTS:-}" timeout 200 /usr/bin/python3 -B "$here/gui_run.py"
