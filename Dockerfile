FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    QT_X11_NO_MITSHM=1 \
    DISPLAY=:0 \
    QT_QPA_PLATFORM=xcb

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tigervnc-standalone-server \
        fluxbox \
        novnc \
        websockify \
        fonts-dejavu-core \
        libdbus-1-3 \
        libegl1 \
        libgl1 \
        libx11-xcb1 \
        libxcb-cursor0 \
        libxcb-icccm4 \
        libxcb-image0 \
        libxcb-keysyms1 \
        libxcb-randr0 \
        libxcb-render-util0 \
        libxcb-shape0 \
        libxcb-sync1 \
        libxcb-xfixes0 \
        libxcb-xkb1 \
        libxkbcommon-x11-0 \
    && rm -rf /var/lib/apt/lists/*

RUN mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin caselattice
WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt
COPY --chown=caselattice:caselattice . /app
COPY --chmod=755 docker/start-caselattice.sh /usr/local/bin/start-caselattice
COPY docker/index.html /usr/share/novnc/index.html
RUN mkdir -p /app/storage /app/logs \
    /tmp/.X11-unix \
    && chown -R caselattice:caselattice /app/storage /app/logs
RUN chown caselattice:caselattice /tmp/.X11-unix

USER caselattice
EXPOSE 6080
ENTRYPOINT ["/usr/local/bin/start-caselattice"]
