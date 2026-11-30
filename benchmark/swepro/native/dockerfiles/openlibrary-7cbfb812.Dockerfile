# Python transplant: pure-Python site-packages, scripts and /app copied from Scale's image; every distribution
# that ships compiled code is reinstalled natively at the same version.
FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_internetarchive__openlibrary-7cbfb812ef0e1f9716e2d6e85d538a96fcb79d13-vfa6ff903cb27f336e17654595dd900fa943dcd91 AS official
RUN python3 - > /native-reinstall.txt <<'PY'
import importlib.metadata as m
seen=set()
for d in m.distributions():
    fs=[str(f) for f in (d.files or [])]
    n=d.metadata['Name']
    if n and n.lower() not in seen and any(f.endswith('.so') or '.so.' in f for f in fs):
        seen.add(n.lower()); print(f"{n}=={d.version}")
PY
RUN mkdir -p /export/bin /export/root && for f in /usr/local/bin/*; do [ -f "$f" ] && head -c2 "$f" | grep -q '#!' && cp -a "$f" /export/bin/; done; cp -a /root/.gitconfig /export/root/ 2>/dev/null; true
FROM python:3.9.23-slim-bookworm
RUN apt-get update && avail=""; miss=""; for p in apt-transport-https build-essential ca-certificates curl git gnupg libbz2-1.0 libc6 libcom-err2 libcrypt1 libdb5.3 libffi-dev libffi8 libgdbm6 libgssapi-krb5-2 libk5crypto3 libkeyutils1 libkrb5-3 libkrb5support0 liblzma5 libncursesw6 libnsl2 libpq-dev libreadline8 libsqlite3-0 libssl3 libtinfo6 libtirpc3 libuuid1 libxml2-dev libxslt1-dev netbase nodejs parallel postgresql-client python3-dev python3-setuptools tzdata unzip zip zlib1g; do if apt-cache show "$p" >/dev/null 2>&1; then avail="$avail $p"; else miss="$miss $p"; fi; done; echo "apt-missing:$miss"; apt-get install -y $avail && rm -rf /var/lib/apt/lists/*
COPY --from=official /usr/local/lib/python3.9/site-packages /usr/local/lib/python3.9/site-packages
COPY --from=official /export/bin/ /usr/local/bin/
COPY --from=official /export/root/ /root/
COPY --from=official /native-reinstall.txt /native-reinstall.txt
RUN echo "native-reinstall:" && cat /native-reinstall.txt | tr '\n' ' ' && echo && fails=""; for r in $(cat /native-reinstall.txt); do pip install --no-cache-dir --no-deps --force-reinstall "$r" >/tmp/pipout 2>&1 || { fails="$fails $r"; tail -3 /tmp/pipout; }; done; echo "reinstall-failed:$fails"
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
COPY fix_node_platform.sh /usr/local/sbin/fix_node_platform.sh
RUN if [ -d /app/node_modules ] && command -v node >/dev/null; then sh /usr/local/sbin/fix_node_platform.sh; fi; python3 - <<'PY'
import os
bad=[]
for root in ['/usr/local/lib/python3.9/site-packages','/app']:
    for dp,dn,fn in os.walk(root):
        if 'node_modules' in dp: continue
        for f in fn:
            if f.endswith('.so') or '.so.' in f:
                p=os.path.join(dp,f)
                try:
                    with open(p,'rb') as fh: b=fh.read(20)
                    if b[:4]==b'\x7fELF' and b[18]==0x3e: bad.append(p)
                except Exception: pass
print('x86-so-left:', len(bad)); [print('  ',b) for b in bad[:20]]
PY
RUN cd /app && echo git-status: && git status --porcelain | head -5
ENV LC_ALL="POSIX" PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT="60"
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
