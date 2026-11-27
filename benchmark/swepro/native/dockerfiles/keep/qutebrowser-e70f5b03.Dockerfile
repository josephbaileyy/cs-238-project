# qutebrowser transplant. PyPI's PyQt Qt-bundle wheels are x86-only, so PyQt is built from its sdist at the
# SAME versions against the distro's Qt; everything else as in the generic Python transplant.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-e70f5b03187bdd40e8bf70f5f3ead840f52d1f42-v02ad04386d5238fe2d1a1be450df257370de4b6a AS official
RUN python3 - > /native-reinstall.txt <<'PY'
import importlib.metadata as m
seen=set()
for d in m.distributions():
    n=d.metadata['Name']; fs=[str(f) for f in (d.files or [])]
    if n and not n.lower().startswith('pyqt') and n.lower() not in seen and any(f.endswith('.so') or '.so.' in f for f in fs):
        seen.add(n.lower()); print(f"{n}=={d.version}")
PY
RUN mkdir -p /export/bin /export/root && for f in /usr/local/bin/*; do [ -f "$f" ] && head -c2 "$f" | grep -q '#!' && cp -a "$f" /export/bin/; done; cp -a /root/.gitconfig /export/root/ 2>/dev/null; true
FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && avail=""; miss=""; for p in adduser apt base-files base-passwd bash bsdutils build-essential coreutils dash debconf debianutils diffutils dpkg e2fsprogs findutils gcc-12-base git gpgv grep gzip hostname init-system-helpers libacl1 libapt-pkg6.0 libasound2 libatk-bridge2.0-0 libattr1 libaudit-common libaudit1 libblkid1 libbz2-1.0 libc-bin libc6 libcap-ng0 libcap2 libcom-err2 libcrypt1 libdb5.3 libdebconfclient0 libdrm2 libext2fs2 libffi8 libgbm1 libgcc-s1 libgcrypt20 libgl1-mesa-glx libglib2.0-0 libgmp10 libgnutls30 libgpg-error0 libgssapi-krb5-2 libhogweed6 libidn2-0 libk5crypto3 libkeyutils1 libkrb5-3 libkrb5support0 liblz4-1 liblzma5 libmount1 libncurses6 libncursesw6 libnettle8 libnsl2 libnss3 libp11-kit0 libpam-modules libpam-modules-bin libpam-runtime libpam0g libpcre2-8-0 libpcre3 libprocps8 libqt6dbus6 libqt6opengl6-dev libqt6sql6-sqlite libseccomp2 libselinux1 libsemanage-common libsemanage2 libsepol2 libsmartcols1 libss2 libssl3 libstdc++6 libsystemd0 libtasn1-6 libtinfo6 libtirpc-common libtirpc3 libudev1 libunistring2 libuuid1 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xfixes0 libxcb-xinerama0 libxcomposite1 libxdamage1 libxkbcommon-x11-0 libxrandr2 libxss1 libxxhash0 libzstd1 login logsave lsb-base mawk mount ncurses-base ncurses-bin passwd perl-base pkg-config procps python-is-python3 python3 python3-dev python3-pip python3-venv qt6-base-dev qt6-declarative-dev qt6-webengine-dev sed sensible-utils sysvinit-utils tar ubuntu-keyring usrmerge util-linux x11-utils xvfb zlib1g  qt6-base-dev qt6-base-dev-tools qt6-webengine-dev qt6-webengine-dev-tools qt6-declarative-dev libqt6opengl6-dev libqt6sql6-sqlite qmake6 libgl-dev python3-pip; do if apt-cache show "$p" >/dev/null 2>&1; then avail="$avail $p"; else miss="$miss $p"; fi; done; echo "apt-missing:$miss"; apt-get install -y $avail && rm -rf /var/lib/apt/lists/*
COPY --from=official /usr/local/lib/python3.10/dist-packages /usr/local/lib/python3.10/dist-packages
COPY --from=official /export/bin/ /usr/local/bin/
COPY --from=official /export/root/ /root/
COPY --from=official /native-reinstall.txt /native-reinstall.txt
RUN python3 -m pip uninstall -y PyQt6-Qt6 PyQt6-WebEngine-Qt6 || true; fails=""; for r in $(cat /native-reinstall.txt); do python3 -m pip install --no-cache-dir --no-deps --force-reinstall "$r" >/tmp/pipout 2>&1 || { fails="$fails $r"; tail -3 /tmp/pipout; }; done; echo "reinstall-failed:$fails"
RUN python3 -m pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation PyQt6-sip==13.5.1
RUN python3 -m pip install --no-cache-dir "sip==6.7.9" "PyQt-builder==1.15.0"
RUN python3 -m pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation --config-settings --confirm-license= --config-settings --qmake=/usr/bin/qmake6 --config-settings --disable=QtPdf --config-settings --disable=QtPdfWidgets PyQt6==6.5.0
RUN python3 -m pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation --config-settings --qmake=/usr/bin/qmake6 PyQt6-WebEngine==6.5.0
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
RUN python3 -c "import sys; sys.path.insert(0,'/app'); from PyQt6 import QtCore, QtWidgets, QtWebEngineWidgets; print('qt', QtCore.QT_VERSION_STR, 'pyqt', QtCore.PYQT_VERSION_STR)"
RUN cd /app && echo git-status: && git status --porcelain | head -5
ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT="60"
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
