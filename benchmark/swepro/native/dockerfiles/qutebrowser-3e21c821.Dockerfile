# qutebrowser transplant. PyPI's PyQt Qt-bundle wheels are x86-only, so PyQt is built from its sdist at the
# SAME versions against the distro's Qt; everything else as in the generic Python transplant.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-3e21c8214a998cb1058defd15aabb24617a76402-v5fc38aaf22415ab0b70567368332beee7955b367 AS official
RUN python3 - > /native-reinstall.txt <<'PY'
import importlib.metadata as m
seen=set()
for d in m.distributions():
    n=d.metadata['Name']; fs=[str(f) for f in (d.files or [])]
    if n and not n.lower().startswith('pyqt') and n.lower() not in seen and any(f.endswith('.so') or '.so.' in f for f in fs):
        seen.add(n.lower()); print(f"{n}=={d.version}")
PY
RUN mkdir -p /export/bin /export/root && for f in /usr/local/bin/*; do [ -f "$f" ] && head -c2 "$f" | grep -q '#!' && cp -a "$f" /export/bin/; done; cp -a /root/.gitconfig /export/root/ 2>/dev/null; true
FROM ubuntu:20.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && avail=""; miss=""; for p in adduser apt base-files base-passwd bash bsdutils bzip2 coreutils dash dbus-x11 debconf debianutils diffutils dpkg e2fsprogs fdisk findutils gcc gcc-10-base git gpgv grep gzip hostname init-system-helpers libacl1 libapt-pkg6.0 libattr1 libaudit-common libaudit1 libblkid1 libbz2-1.0 libc-bin libc6 libcap-ng0 libcom-err2 libcrypt1 libdb5.3 libdebconfclient0 libegl1-mesa libext2fs2 libfdisk1 libffi7 libgcc-s1 libgcrypt20 libgmp10 libgnutls30 libgpg-error0 libhogweed5 libidn2-0 liblz4-1 liblzma5 libmount1 libncurses6 libncursesw6 libnettle7 libp11-kit0 libpam-modules libpam-modules-bin libpam-runtime libpam0g libpcre2-8-0 libpcre3 libprocps8 libseccomp2 libselinux1 libsemanage-common libsemanage1 libsepol1 libsmartcols1 libss2 libstdc++6 libsystemd0 libtasn1-6 libtinfo6 libudev1 libunistring2 libuuid1 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-xinerama0 libxkbcommon-x11-0 libyaml-dev libzstd1 login logsave lsb-base mawk mount ncurses-base ncurses-bin passwd perl-base procps python-is-python3 python3 python3-dev python3-pip python3-venv qt5-default qtbase5-dev qtdeclarative5-dev qtwebengine5-dev sed sensible-utils sysvinit-utils tar ttf-bitstream-vera ubuntu-keyring util-linux x11-utils xauth xvfb zlib1g  qtbase5-dev qtwebengine5-dev qtdeclarative5-dev libqt5opengl5-dev libqt5sql5-sqlite qt5-qmake python3-pip libqt5xmlpatterns5-dev libqt5svg5-dev qttools5-dev; do if apt-cache show "$p" >/dev/null 2>&1; then avail="$avail $p"; else miss="$miss $p"; fi; done; echo "apt-missing:$miss"; apt-get install -y $avail && rm -rf /var/lib/apt/lists/*
COPY --from=official /usr/local/lib/python3.8/dist-packages /usr/local/lib/python3.8/dist-packages
COPY --from=official /export/bin/ /usr/local/bin/
COPY --from=official /export/root/ /root/
COPY --from=official /native-reinstall.txt /native-reinstall.txt
RUN python3 -m pip uninstall -y PyQt5-Qt5 PyQtWebEngine-Qt5 || true; fails=""; for r in $(cat /native-reinstall.txt); do python3 -m pip install --no-cache-dir --no-deps --force-reinstall "$r" >/tmp/pipout 2>&1 || { fails="$fails $r"; tail -3 /tmp/pipout; }; done; echo "reinstall-failed:$fails"
RUN python3 -m pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation PyQt5-sip==12.11.0
RUN python3 -m pip install --no-cache-dir "sip==6.6.2" "PyQt-builder==1.13.0" && python3 -m pip install --no-cache-dir --no-deps "setuptools<70" "packaging" "tomli" "ply"
RUN python3 -m pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation --config-settings --confirm-license= --config-settings --qmake=/usr/lib/qt5/bin/qmake --config-settings --no-designer-plugin= --config-settings --no-qml-plugin= --config-settings --verbose= PyQt5==5.15.7
RUN python3 -m pip install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation --config-settings --qmake=/usr/lib/qt5/bin/qmake PyQtWebEngine==5.15.6
RUN rm -rf /usr/local/lib/python3.8/dist-packages/PyQt5/Qt5 /usr/local/lib/python3.8/dist-packages/PyQt6/Qt6
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
RUN python3 -c "import sys; sys.path.insert(0,'/app'); from PyQt5 import QtCore, QtWidgets, QtWebEngineWidgets; print('qt', QtCore.QT_VERSION_STR, 'pyqt', QtCore.PYQT_VERSION_STR)"
RUN cd /app && echo git-status: && git status --porcelain | head -5
ENV DEBIAN_FRONTEND="noninteractive" DISPLAY=":99" QT_QPA_PLATFORM="offscreen" PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT="60"
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
