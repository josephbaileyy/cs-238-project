import sys, os, re
H = sys.argv[1]; O = 'ghcr.io/scaleapi/swe-bench_pro-v2:'
TAIL = '''ENV PYTEST_ADDOPTS="--tb=short -v --continue-on-collection-errors --reruns=3" UV_HTTP_TIMEOUT=60 GOTOOLCHAIN=local
WORKDIR /app
ENTRYPOINT []
CMD ["tail", "-f", "/dev/null"]
'''
APT_BOOKWORM = 'RUN apt-get update && apt-get install -y {pk} && rm -rf /var/lib/apt/lists/*'
groups = {
 'flipt-go1243': dict(base='golang:1.24.3-bookworm',
   setup=[APT_BOOKWORM.format(pk='git bash build-essential python3 python3-pip python3-setuptools python-is-python3 perl')],
   warm='cd /app && GOPROXY=off go build ./... || echo WARM-FAILED',
   ids=['instance_flipt-io__flipt-2ca5dfb3513e4e786d2b037075617cccc286d5c3','instance_flipt-io__flipt-c1728053367c753688f114ec26e703c8fdeda125','instance_flipt-io__flipt-e2bd19dafa7166c96b082fb2a59eb54b4be0d778'], repo='flipt'),
 'navidrome-go1243': dict(base='golang:1.24.3-bookworm',
   setup=[APT_BOOKWORM.format(pk='curl git pkg-config build-essential cmake g++ zlib1g-dev libutfcpp-dev python3 python3-pip python3-setuptools python-is-python3'),
          'RUN curl -L https://github.com/taglib/taglib/archive/refs/tags/v2.0.2.tar.gz -o /tmp/taglib.tar.gz && tar -xzf /tmp/taglib.tar.gz -C /tmp && cd /tmp/taglib-2.0.2 && cmake . && make -j$(nproc) && make install && ldconfig && rm -rf /tmp/taglib*',
          'RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && apt-get install -y nodejs && rm -rf /var/lib/apt/lists/*'],
   warm='cd /app && GOPROXY=off go build -tags netgo -o navidrome . || echo WARM-FAILED',
   ids=['instance_navidrome__navidrome-69e0a266f48bae24a11312e9efbe495a337e4c84','instance_navidrome__navidrome-874b17b8f614056df0ef021b5d4f977341084185','instance_navidrome__navidrome-bf2bcb12799b21069f137749e0c331f761d1f693'], repo='navidrome'),
 'vuls-go12212': dict(base='golang:1.22.12-alpine3.21',
   setup=['# binutils-gold: Go on linux/arm64 links with -fuse-ld=gold (not needed on amd64)',
          'RUN apk update && apk add --no-cache git bash build-base python3 py3-pip py3-setuptools openssh-client binutils-gold'],
   warm='GOPROXY=off sh /build.sh',
   ids=['instance_future-architect__vuls-e1fab805afcfc92a2a615371d0ec1e667503c254-v264a82e2f4818e30f5a25e4da53b27ba119f62b5'], repo='vuls'),
}
out = []
for g, c in groups.items():
    lines = ['# Shared layer: native toolchain matching Scale + union of the tasks\' Go module caches.']
    for k, i in enumerate(c['ids']): lines.append(f'FROM --platform=linux/amd64 {O}{i} AS s{k}')
    lines.append(f'FROM {c["base"]}')
    lines += c['setup']
    for k, _ in enumerate(c['ids']): lines.append(f'COPY --from=s{k} /go/pkg/mod /go/pkg/mod')
    open(f'{H}/deps-{g}.Dockerfile','w').write('\n'.join(lines)+'\n'); out.append(f'deps-{g}')
    for i in c['ids']:
        h = re.search(r'-([0-9a-f]{8})[0-9a-f]*', i.split('__',1)[1]).group(1)
        name = f'{c["repo"]}-{h}'
        df = f'''FROM --platform=linux/amd64 {O}{i} AS official
FROM cs238n/deps-{g}
COPY --from=official /preprocess.sh /build.sh /
COPY --from=official /app /app
# Warm the native Go build cache (Scale's image carries an amd64 one) and rebuild any prebuilt binary.
RUN {c["warm"]}; cd /app && echo "git-status:" && git status --porcelain | head -5
{TAIL}'''
        open(f'{H}/{name}.Dockerfile','w').write(df); out.append(name)
print(' '.join(out))
