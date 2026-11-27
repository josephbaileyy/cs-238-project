import sys, re, json
N=sys.argv[1]; H=N+'/hy'; O='ghcr.io/scaleapi/swe-bench_pro-v2:'
T = {
 'instance_qutebrowser__qutebrowser-c09e1439f145c66ee3af574386e277dd2388d094-v2ef375ac784985212b1805e1d0431dc8f1b3c171':
   dict(base='python:3.9.23-slim-bookworm', site='/usr/local/lib/python3.9/site-packages', dst='/usr/local/lib/python3.9/site-packages',
        qt='qtbase5-dev qtwebengine5-dev qtdeclarative5-dev libqt5opengl5-dev libqt5sql5-sqlite qt5-qmake', qmake='/usr/lib/qt5/bin/qmake',
        pyqt='PyQt5-sip==12.8.1 PyQt5==5.15.4 PyQtWebEngine==5.15.4', iso='--no-build-isolation', pre='RUN pip install --no-cache-dir "sip==6.0.3" "PyQt-builder==1.9.1" "toml" "packaging"', drop='PyQt5-Qt5 PyQtWebEngine-Qt5', pip='pip'),
 'instance_qutebrowser__qutebrowser-3e21c8214a998cb1058defd15aabb24617a76402-v5fc38aaf22415ab0b70567368332beee7955b367':
   dict(base='ubuntu:20.04', site='/usr/local/lib/python3.8/dist-packages', dst='/usr/local/lib/python3.8/dist-packages',
        qt='qtbase5-dev qtwebengine5-dev qtdeclarative5-dev libqt5opengl5-dev libqt5sql5-sqlite qt5-qmake python3-pip libqt5xmlpatterns5-dev libqt5svg5-dev qttools5-dev', qmake='/usr/lib/qt5/bin/qmake',
        pyqt='PyQt5-sip==12.11.0 PyQt5==5.15.7 PyQtWebEngine==5.15.6', extra='--config-settings --no-designer-plugin= --config-settings --no-qml-plugin= --config-settings --verbose=', iso='--no-build-isolation', pre='RUN python3 -m pip install --no-cache-dir "sip==6.6.2" "PyQt-builder==1.13.0" && python3 -m pip install --no-cache-dir --no-deps "setuptools<70" "packaging" "tomli" "ply"', drop='PyQt5-Qt5 PyQtWebEngine-Qt5', pip='python3 -m pip'),
 'instance_qutebrowser__qutebrowser-e70f5b03187bdd40e8bf70f5f3ead840f52d1f42-v02ad04386d5238fe2d1a1be450df257370de4b6a':
   dict(base='ubuntu:22.04', site='/usr/local/lib/python3.10/dist-packages', dst='/usr/local/lib/python3.10/dist-packages',
        qt='qt6-base-dev qt6-base-dev-tools qt6-webengine-dev qt6-webengine-dev-tools qt6-declarative-dev libqt6opengl6-dev libqt6sql6-sqlite qmake6 libgl-dev python3-pip', qmake='/usr/bin/qmake6',
        pyqt='PyQt6-sip==13.5.1 PyQt6==6.5.0 PyQt6-WebEngine==6.5.0', extra='--config-settings --disable=QtPdf --config-settings --disable=QtPdfWidgets', iso='--no-build-isolation', pre='RUN python3 -m pip install --no-cache-dir "sip==6.7.9" "PyQt-builder==1.15.0"', drop='PyQt6-Qt6 PyQt6-WebEngine-Qt6', pip='python3 -m pip'),
}
for i,c in T.items():
    insp=open(f'{N}/insp/{i}.txt').read()
    env=[e for e in json.loads(re.search(r'^ENV (.*)$',insp,re.M).group(1)) if not e.startswith(('PATH=','LANG=','GPG_KEY=','PYTHON_VERSION=','PYTHON_SHA256='))]
    envl=' '.join(e.split('=',1)[0]+'='+json.dumps(e.split('=',1)[1]) for e in env)
    manual=open(f'{N}/py/{i}.txt').read().splitlines()[0]
    h=re.search(r'qutebrowser-([0-9a-f]{8})',i).group(1); name=f'qutebrowser-{h}'
    df=f'''# qutebrowser transplant. PyPI's PyQt Qt-bundle wheels are x86-only, so PyQt is built from its sdist at the
# SAME versions against the distro's Qt; everything else as in the generic Python transplant.
FROM --platform=linux/amd64 {O}{i} AS official
RUN python3 - > /native-reinstall.txt <<'PY'
import importlib.metadata as m
seen=set()
for d in m.distributions():
    n=d.metadata['Name']; fs=[str(f) for f in (d.files or [])]
    if n and not n.lower().startswith('pyqt') and n.lower() not in seen and any(f.endswith('.so') or '.so.' in f for f in fs):
        seen.add(n.lower()); print(f"{{n}}=={{d.version}}")
PY
RUN mkdir -p /export/bin /export/root && for f in /usr/local/bin/*; do [ -f "$f" ] && head -c2 "$f" | grep -q '#!' && cp -a "$f" /export/bin/; done; cp -a /root/.gitconfig /export/root/ 2>/dev/null; true
FROM {c['base']}
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && avail=""; miss=""; for p in {manual} {c['qt']}; do if apt-cache show "$p" >/dev/null 2>&1; then avail="$avail $p"; else miss="$miss $p"; fi; done; echo "apt-missing:$miss"; apt-get install -y $avail && rm -rf /var/lib/apt/lists/*
COPY --from=official {c['site']} {c['dst']}
COPY --from=official /export/bin/ /usr/local/bin/
COPY --from=official /export/root/ /root/
COPY --from=official /native-reinstall.txt /native-reinstall.txt
RUN {c['pip']} uninstall -y {c['drop']} || true; fails=""; for r in $(cat /native-reinstall.txt); do {c['pip']} install --no-cache-dir --no-deps --force-reinstall "$r" >/tmp/pipout 2>&1 || {{ fails="$fails $r"; tail -3 /tmp/pipout; }}; done; echo "reinstall-failed:$fails"
RUN {c['pip']} install --no-cache-dir --no-deps --force-reinstall --no-binary :all: --no-build-isolation {c['pyqt'].split()[0]}
{c.get('pre','')}
RUN {c['pip']} install --no-cache-dir --no-deps --force-reinstall --no-binary :all: {c.get('iso','')} --config-settings --confirm-license= --config-settings --qmake={c['qmake']} {c.get('extra','')} {c['pyqt'].split()[1]}
RUN {c['pip']} install --no-cache-dir --no-deps --force-reinstall --no-binary :all: {c.get('iso','')} --config-settings --qmake={c['qmake']} {c['pyqt'].split()[2]}
RUN rm -rf {c['dst']}/PyQt5/Qt5 {c['dst']}/PyQt6/Qt6
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
RUN python3 -c "import sys; sys.path.insert(0,'/app'); from {'PyQt6' if 'PyQt6' in c['pyqt'] else 'PyQt5'} import QtCore, QtWidgets, QtWebEngineWidgets; print('qt', QtCore.QT_VERSION_STR, 'pyqt', QtCore.PYQT_VERSION_STR)"
RUN cd /app && echo git-status: && git status --porcelain | head -5
ENV {envl}
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
'''
    open(f'{H}/{name}.Dockerfile','w').write(df); print(name)
