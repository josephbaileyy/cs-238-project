# qutebrowser transplant. PyPI's PyQt Qt-bundle wheels are x86-only, so PyQt is built from its sdist at the
# SAME versions against the distro's Qt; everything else as in the generic Python transplant.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-c09e1439f145c66ee3af574386e277dd2388d094-v2ef375ac784985212b1805e1d0431dc8f1b3c171 AS official
RUN python3 - > /native-reinstall.txt <<'PY'
import importlib.metadata as m
seen=set()
for d in m.distributions():
    n=d.metadata['Name']; fs=[str(f) for f in (d.files or [])]
    if n and not n.lower().startswith('pyqt') and n.lower() not in seen and any(f.endswith('.so') or '.so.' in f for f in fs):
        seen.add(n.lower()); print(f"{n}=={d.version}")
PY
RUN mkdir -p /export/bin /export/root && for f in /usr/local/bin/*; do [ -f "$f" ] && head -c2 "$f" | grep -q '#!' && cp -a "$f" /export/bin/; done; cp -a /root/.gitconfig /export/root/ 2>/dev/null; true
FROM python:3.9.23-slim-bookworm
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && avail=""; miss=""; for p in bash build-essential ca-certificates dbus-x11 fonts-liberation2 git libasound2 libatk-bridge2.0-0 libbz2-1.0 libc6 libcom-err2 libcrypt1 libdb5.3 libdbus-1-3 libdrm2 libegl1 libegl1-mesa libffi8 libfontconfig1 libgdbm6 libgl1 libgl1-mesa-glx libglib2.0-0 libgssapi-krb5-2 libgtk-3-0 libk5crypto3 libkeyutils1 libkrb5-3 libkrb5support0 liblzma5 libncursesw6 libnsl2 libnspr4 libnss3 libreadline8 libsqlite3-0 libssl3 libtinfo6 libtirpc3 libuuid1 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb1 libxcomposite1 libxcursor1 libxdamage1 libxext6 libxfixes3 libxi6 libxkbcommon-x11-0 libxkbcommon0 libxrandr2 libxrender1 libxslt1.1 libxss1 libxtst6 netbase python-is-python3 python3 python3-dev tzdata xvfb zlib1g  qtbase5-dev qtwebengine5-dev qtdeclarative5-dev libqt5opengl5-dev libqt5sql5-sqlite qt5-qmake; do if apt-cache show "$p" >/dev/null 2>&1; then avail="$avail $p"; else miss="$miss $p"; fi; done; echo "apt-missing:$miss"; apt-get install -y $avail && rm -rf /var/lib/apt/lists/*
COPY --from=official /usr/local/lib/python3.9/site-packages /usr/local/lib/python3.9/site-packages
COPY --from=official /export/bin/ /usr/local/bin/
COPY --from=official /export/root/ /root/
COPY --from=official /native-reinstall.txt /native-reinstall.txt
RUN pip uninstall -y PyQt5-Qt5 PyQtWebEngine-Qt5 || true; fails=""; for r in $(cat /native-reinstall.txt); do pip install --no-cache-dir --no-deps --force-reinstall "$r" >/tmp/pipout 2>&1 || { fails="$fails $r"; tail -3 /tmp/pipout; }; done; echo "reinstall-failed:$fails"
RUN pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation PyQt5-sip==12.8.1
RUN pip install --no-cache-dir "sip==6.0.3" "PyQt-builder==1.9.1" "toml" "packaging"
RUN pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation --config-settings --confirm-license= --config-settings --qmake=/usr/lib/qt5/bin/qmake  PyQt5==5.15.4
RUN pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation --config-settings --qmake=/usr/lib/qt5/bin/qmake PyQtWebEngine==5.15.4
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
RUN python3 -c "import sys; sys.path.insert(0,'/app'); from PyQt5 import QtCore, QtWidgets, QtWebEngineWidgets; print('qt', QtCore.QT_VERSION_STR, 'pyqt', QtCore.PYQT_VERSION_STR)"
RUN cd /app && echo git-status: && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT="60"
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
