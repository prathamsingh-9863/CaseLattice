#!/bin/sh
set -eu

export DISPLAY_RESOLUTION="${DISPLAY_RESOLUTION:-1280x720x24}"
WEB_PORT="${PORT:-6080}"

echo "CaseLattice container starting (DISPLAY=$DISPLAY, PORT=$WEB_PORT, RESOLUTION=$DISPLAY_RESOLUTION)"
mkdir -p /app/storage/evidence /app/storage/reports /app/storage/backups /app/storage/demo /app/logs
mkdir -p /tmp/.X11-unix 2>/dev/null || true
chmod 1777 /tmp/.X11-unix 2>/dev/null || true

Xvfb "$DISPLAY" -screen 0 "$DISPLAY_RESOLUTION" -nolisten tcp -ac +render -noreset &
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

# VNC has no password because it listens strictly on a private Unix socket.
# Disabling TCP (-rfbport 0 -no6) also prevents platform port scanners from
# hitting x11vnc and stalling the single-threaded VNC server.
VNC_SOCKET="/tmp/caselattice-vnc.sock"
rm -f "$VNC_SOCKET"
(
    while true; do
        rm -f "$VNC_SOCKET"
        x11vnc -display "$DISPLAY" -unixsock "$VNC_SOCKET" -rfbport 0 -no6 -forever -shared -nopw -noshm -nowf -noscr -noxrecord -nap -wait 40 -defer 25 -ncache 0 || true
        echo "x11vnc exited unexpectedly; restarting in 1s..." >&2
        sleep 1
    done
) &

# Start websockify right away so Render detects the single bound web port immediately.
websockify --web=/usr/share/novnc "0.0.0.0:${WEB_PORT}" --unix-target="$VNC_SOCKET" &

# Single lightweight background probe over the Unix socket.
python - <<'PY' &
import socket
import time

sock_path = "/tmp/caselattice-vnc.sock"
for attempt in range(60):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(1.0)
            conn.connect(sock_path)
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
