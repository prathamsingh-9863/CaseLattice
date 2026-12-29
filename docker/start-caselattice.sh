#!/bin/sh
set -eu

export DISPLAY_RESOLUTION="${DISPLAY_RESOLUTION:-1280x720x24}"
WEB_PORT="${PORT:-6080}"

echo "CaseLattice container starting (DISPLAY=$DISPLAY, PORT=$WEB_PORT, RESOLUTION=$DISPLAY_RESOLUTION)"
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
echo "Xvfb socket ready: $DISPLAY_SOCKET"

fluxbox >/tmp/caselattice-fluxbox.log 2>&1 &

# VNC has no password because it binds strictly to container loopback.
# Only noVNC (websockify) is exposed on the web port.
# Auto-restart x11vnc if it ever exits unexpectedly so 127.0.0.1:5900 stays alive.
(
    while true; do
        x11vnc -display "$DISPLAY" -rfbport 5900 -localhost -no6 -forever -shared -nopw -noshm -noxdamage -ncache 0 -wait 40 -defer 25 || true
        echo "x11vnc exited unexpectedly; restarting in 1s..." >&2
        sleep 1
    done
) &

# Start websockify right away so Render detects the bound web port immediately.
websockify --web=/usr/share/novnc "0.0.0.0:${WEB_PORT}" 127.0.0.1:5900 &

# Single lightweight background probe against loopback VNC (never blocks startup).
python - <<'PY' &
import socket
import time

for attempt in range(60):
    try:
        with socket.create_connection(("127.0.0.1", 5900), timeout=1.0) as conn:
            conn.settimeout(1.0)
            banner = conn.recv(12)
            if banner.startswith(b"RFB "):
                print(f"VNC handshake ready: {banner.decode('ascii', 'replace').strip()}", flush=True)
                raise SystemExit(0)
    except OSError:
        pass
    time.sleep(0.5)
print("WARNING: VNC handshake did not respond within 30s", flush=True)
PY

exec python /app/main.py
