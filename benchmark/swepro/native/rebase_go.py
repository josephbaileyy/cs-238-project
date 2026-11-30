# Rebuild Go deps layers so the union module cache is ONE layer (sequential COPYs stored duplicates), and rebase thin task images on it.
import sys, re, subprocess
H = sys.argv[1] + '/hy'
groups = {
 'flipt-go1243': ['flipt-2ca5dfb3', 'flipt-c1728053', 'flipt-e2bd19da'],
 'navidrome-go1243': ['navidrome-69e0a266', 'navidrome-874b17b8', 'navidrome-bf2bcb12'],
 'teleport-go116': ['teleport-1316e672', 'teleport-f432a71a'],
 'teleport-go118': ['teleport-65438e6e', 'teleport-7744f72c'],
}
order = []
for g, tasks in groups.items():
    src = open(f'{H}/deps-{g}.Dockerfile').read().splitlines()
    keep = [l for l in src if not l.startswith('FROM --platform') and not l.startswith('COPY --from=')]
    keep.append(f'COPY --from=cs238n/old-deps-{g} /go/pkg/mod /go/pkg/mod')
    open(f'{H}/deps-{g}.Dockerfile', 'w').write('\n'.join(keep).replace('union of the tasks', 'union (single layer) of the tasks') + '\n')
    order.append(f'deps-{g}')
    for t in tasks:
        old = open(f'{H}/{t}.Dockerfile').read()
        tail = old[old.index('\nENV '):]
        extra = ''
        if g == 'teleport-go118':
            extra = 'RUN apk add --no-cache binutils-gold\nCOPY --from=old /usr/local/bin/aarch64-linux-gnu-gcc /usr/local/bin/aarch64-linux-gnu-g++ /usr/local/bin/\n'
        df = (f'# Rebased onto the single-layer deps image; contents copied from the validated earlier build of this task.\n'
              f'FROM cs238n/old-{t} AS old\nFROM cs238n/deps-{g}\n{extra}'
              f'COPY --from=old /preprocess.sh /build.sh /\nCOPY --from=old /app /app\nCOPY --from=old /root/.cache /root/.cache' + tail)
        open(f'{H}/{t}.rebase.Dockerfile', 'w').write(df)
        order.append(f'{t}.rebase')
print(' '.join(order))
