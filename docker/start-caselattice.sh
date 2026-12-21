#!/bin/sh
set -eu

export DISPLAY_RESOLUTION="${DISPLAY_RESOLUTION:-1440x900x24}"
mkdir -p /app/storage/evidence /app/storage/reports /app/storage/backups /app/storage/demo /app/logs

Xvfb "$DISPLAY" -screen 0 "$DISPLAY_RESOLUTION" -nolisten tcp -ac +extension GLX +render -noreset &
fluxbox >/tmp/caselattice-fluxbox.log 2>&1 &
# VNC has no password because its only published entry point is bound to host loopback.
# Keep the raw VNC port inside the container; only noVNC is published to localhost.
x11vnc -display "$DISPLAY" -rfbport 5900 -localhost -forever -shared -nopw -quiet &
WEB_PORT="${PORT:-6080}"
websockify --web=/usr/share/novnc "0.0.0.0:${WEB_PORT}" 127.0.0.1:5900 &

exec python /app/main.py
