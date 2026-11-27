import sys, re, json, subprocess
N = sys.argv[1]; H = N + '/hy'; O = 'ghcr.io/scaleapi/swe-bench_pro-v2:'
ids = sys.argv[2:]
SKIP_ENV = ('PATH=', 'LANG=', 'GPG_KEY=', 'PYTHON_VERSION=', 'PYTHON_SHA256=', 'PYTHON_PIP_VERSION=', 'PYTHON_SETUPTOOLS_VERSION=', 'PYTHON_GET_PIP')
SUBST = {'google-chrome-stable': 'chromium chromium-driver'}
for i in ids:
    insp = open(f'{N}/insp/{i}.txt').read()
    py = re.search(r'py: Python (\d+\.\d+\.\d+)', insp).group(1); xy = '.'.join(py.split('.')[:2])
    pretty = re.search(r'PRETTY_NAME="([^"]+)"', insp).group(1)
    code = 'bookworm' if '12' in pretty else 'bullseye' if '11' in pretty else None
    assert code, pretty
    env = json.loads(re.search(r'^ENV (.*)$', insp, re.M).group(1))
    env = [e for e in env if not e.startswith(SKIP_ENV)]
    manual = open(f'{N}/py/{i}.txt').read().splitlines()[0].split()
    manual = ' '.join(SUBST.get(p, p) for p in manual)
    repo = i.split('__')[1].split('-')[0] if 'openlibrary' not in i else 'openlibrary'
    h = re.search(r'-([0-9a-f]{8})', i.split('__', 1)[1]).group(1)
    name = f'{repo}-{h}'
    sec = 'sed -i "/security/d" /etc/apt/sources.list 2>/dev/null; ' if code == 'bullseye' else ''
    envl = ' '.join(json.dumps(e.split('=', 1)[0]) .strip('"') + '=' + json.dumps(e.split('=', 1)[1]) for e in env)
    df = f'''# Python transplant: pure-Python site-packages, scripts and /app copied from Scale's image; every distribution
# that ships compiled code is reinstalled natively at the same version.
FROM --platform=linux/amd64 {O}{i} AS official
RUN python3 - > /native-reinstall.txt <<'PY'
import importlib.metadata as m
seen=set()
for d in m.distributions():
    fs=[str(f) for f in (d.files or [])]
    n=d.metadata['Name']
    if n and n.lower() not in seen and any(f.endswith('.so') or '.so.' in f for f in fs):
        seen.add(n.lower()); print(f"{{n}}=={{d.version}}")
PY
RUN mkdir -p /export/bin /export/root && for f in /usr/local/bin/*; do [ -f "$f" ] && head -c2 "$f" | grep -q '#!' && cp -a "$f" /export/bin/; done; cp -a /root/.gitconfig /export/root/ 2>/dev/null; true
FROM python:{py}-slim-{code}
RUN {sec}apt-get update && avail=""; miss=""; for p in {manual}; do if apt-cache show "$p" >/dev/null 2>&1; then avail="$avail $p"; else miss="$miss $p"; fi; done; echo "apt-missing:$miss"; apt-get install -y $avail && rm -rf /var/lib/apt/lists/*
COPY --from=official /usr/local/lib/python{xy}/site-packages /usr/local/lib/python{xy}/site-packages
COPY --from=official /export/bin/ /usr/local/bin/
COPY --from=official /export/root/ /root/
COPY --from=official /native-reinstall.txt /native-reinstall.txt
RUN echo "native-reinstall:" && cat /native-reinstall.txt | tr '\\n' ' ' && echo && fails=""; for r in $(cat /native-reinstall.txt); do pip install --no-cache-dir --no-deps --force-reinstall "$r" >/tmp/pipout 2>&1 || {{ fails="$fails $r"; tail -3 /tmp/pipout; }}; done; echo "reinstall-failed:$fails"
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
COPY fix_node_platform.sh /usr/local/sbin/fix_node_platform.sh
RUN if [ -d /app/node_modules ] && command -v node >/dev/null; then sh /usr/local/sbin/fix_node_platform.sh; fi; python3 - <<'PY'
import os
bad=[]
for root in ['/usr/local/lib/python{xy}/site-packages','/app']:
    for dp,dn,fn in os.walk(root):
        if 'node_modules' in dp: continue
        for f in fn:
            if f.endswith('.so') or '.so.' in f:
                p=os.path.join(dp,f)
                try:
                    with open(p,'rb') as fh: b=fh.read(20)
                    if b[:4]==b'\\x7fELF' and b[18]==0x3e: bad.append(p)
                except Exception: pass
print('x86-so-left:', len(bad)); [print('  ',b) for b in bad[:20]]
PY
RUN cd /app && echo git-status: && git status --porcelain | head -5
ENV {envl}
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
'''
    open(f'{H}/{name}.Dockerfile', 'w').write(df)
    print(name, i)
