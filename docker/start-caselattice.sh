#!/bin/sh
set -eu

export DISPLAY_RESOLUTION="${DISPLAY_RESOLUTION:-1440x900x24}"
mkdir -p /app/storage/evidence /app/storage/reports /app/storage/backups /app/storage/demo /app/logs
mkdir -p /tmp/.X11-unix
chmod 1777 /tmp/.X11-unix

Xvfb "$DISPLAY" -screen 0 "$DISPLAY_RESOLUTION" -nolisten tcp -ac +extension GLX +render -noreset &
DISPLAY_NUMBER="${DISPLAY#:}"
DISPLAY_NUMBER="${DISPLAY_NUMBER%%.*}"
DISPLAY_SOCKET="/tmp/.X11-unix/X${DISPLAY_NUMBER}"
for _attempt in $(seq 1 50); do
    [ -S "$DISPLAY_SOCKET" ] && break
    sleep 0.1
done
if [ ! -S "$DISPLAY_SOCKET" ]; then
    echo "Xvfb did not create display socket $DISPLAY_SOCKET" >&2
    exit 1
fi
fluxbox >/tmp/caselattice-fluxbox.log 2>&1 &
# VNC has no password because its only published entry point is bound to host loopback.
# Keep the raw VNC port inside the container; only noVNC is published to localhost.
VNC_READY=0
for _attempt in $(seq 1 60); do
    x11vnc -display "$DISPLAY" -rfbport 5900 -localhost -forever -shared -nopw -quiet >/tmp/caselattice-x11vnc.log 2>&1 &
    VNC_PID=$!
    if python - <<'PY'
import socket

try:
    with socket.create_connection(("127.0.0.1", 5900), timeout=0.5) as conn:
        conn.settimeout(0.5)
        if conn.recv(12).startswith(b"RFB "):
            print("VNC handshake ready", flush=True)
            raise SystemExit(0)
except OSError:
    pass
raise SystemExit(1)
PY
    then
        VNC_READY=1
        break
    fi
    kill "$VNC_PID" 2>/dev/null || true
    wait "$VNC_PID" 2>/dev/null || true
    sleep 0.5
done
if [ "$VNC_READY" -ne 1 ]; then
    cat /tmp/caselattice-x11vnc.log >&2
    echo "x11vnc could not attach to display $DISPLAY" >&2
    exit 1
fi
WEB_PORT="${PORT:-6080}"
websockify --web=/usr/share/novnc "0.0.0.0:${WEB_PORT}" 127.0.0.1:5900 &

exec python /app/main.py
