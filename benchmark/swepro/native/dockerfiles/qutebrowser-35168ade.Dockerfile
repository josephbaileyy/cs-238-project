FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-35168ade46184d7e5b91dfa04ca42fe2abd82717-v363c8a7e5ccdf6968fc7ab84a2053ac78036691d AS official
FROM debian:bookworm
# Debian bookworm ships the same PyQt5 (5.15.9) and PyQtWebEngine (5.15.6) as Scale's image, built for arm64
# (against Qt 5.15.8 instead of the PyPI wheels' Qt 5.15.2, which have no Linux arm64 builds).
RUN apt-get update && apt-get install -y git build-essential xvfb fonts-liberation2 dbus-x11 python3 python3-dev python3-pip python3-venv python-is-python3 \
    python3-pyqt5 python3-pyqt5.qtwebengine python3-pyqt5.sip python3-pyqt5.qtquick python3-pyqt5.qtsql python3-pyqt5.qtopengl python3-pyqt5.qtsvg libgl1 libegl1 libxkbcommon0 libdbus-1-3 libnss3 libasound2 libxslt1.1 libxkbcommon-x11-0 && rm -rf /var/lib/apt/lists/*
COPY qute-req.txt /tmp/req.txt
RUN pip install --break-system-packages --ignore-installed --no-deps -r /tmp/req.txt && rm /tmp/req.txt
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
RUN cd /app && pip install --break-system-packages --no-deps --no-build-isolation -e . && python -c "import PyQt5.QtCore as c, PyQt5.QtWebEngineWidgets, PyQt5.QtQml, PyQt5.QtSql; print('qt', c.QT_VERSION_STR, 'pyqt', c.PYQT_VERSION_STR)"
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
