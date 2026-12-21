#!/bin/sh
set -eu

export DISPLAY_RESOLUTION="${DISPLAY_RESOLUTION:-1440x900x24}"
mkdir -p /app/storage/evidence /app/storage/reports /app/storage/backups /app/storage/demo /app/logs
mkdir -p /tmp/.X11-unix 2>/dev/null || true
chmod 1777 /tmp/.X11-unix 2>/dev/null || true

Xvfb "$DISPLAY" -screen 0 "$DISPLAY_RESOLUTION" -nolisten tcp -ac +extension GLX +render -noreset &
XVFB_PID=$!
DISPLAY_NUMBER="${DISPLAY#:}"
DISPLAY_NUMBER="${DISPLAY_NUMBER%%.*}"
DISPLAY_SOCKET="/tmp/.X11-unix/X${DISPLAY_NUMBER}"
for _attempt in $(seq 1 150); do
    if ! kill -0 "$XVFB_PID" 2>/dev/null; then
        echo "Xvfb exited unexpectedly before creating $DISPLAY_SOCKET" >&2
        exit 1
    fi
    [ -S "$DISPLAY_SOCKET" ] && break
    sleep 0.1
done
if [ ! -S "$DISPLAY_SOCKET" ]; then
    echo "Xvfb did not create display socket $DISPLAY_SOCKET" >&2
    exit 1
fi

fluxbox >/tmp/caselattice-fluxbox.log 2>&1 &

# VNC has no password because it binds strictly to container loopback.
# Only noVNC (websockify) is exposed on the web port.
check_vnc_handshake() {
    python - <<'PY'
import socket

try:
    with socket.create_connection(("127.0.0.1", 5900), timeout=1.0) as conn:
        conn.settimeout(1.0)
        if conn.recv(12).startswith(b"RFB "):
            print("VNC handshake ready", flush=True)
            raise SystemExit(0)
except OSError:
    pass
raise SystemExit(1)
PY
}

VNC_READY=0
for _restart in $(seq 1 5); do
    x11vnc -display "$DISPLAY" -rfbport 5900 -localhost -forever -shared -nopw -quiet >/tmp/caselattice-x11vnc.log 2>&1 &
    VNC_PID=$!
    for _wait in $(seq 1 60); do
        if check_vnc_handshake; then
            VNC_READY=1
            break 2
        fi
        if ! kill -0 "$VNC_PID" 2>/dev/null; then
            echo "x11vnc exited during attempt ${_restart}:" >&2
            cat /tmp/caselattice-x11vnc.log >&2 || true
            break
        fi
        sleep 0.25
    done
    kill "$VNC_PID" 2>/dev/null || true
    wait "$VNC_PID" 2>/dev/null || true
    sleep 0.5
done
if [ "$VNC_READY" -ne 1 ]; then
    cat /tmp/caselattice-x11vnc.log >&2 || true
    echo "x11vnc could not attach to display $DISPLAY" >&2
    exit 1
fi

WEB_PORT="${PORT:-6080}"
websockify --web=/usr/share/novnc "0.0.0.0:${WEB_PORT}" 127.0.0.1:5900 &

exec python /app/main.py
