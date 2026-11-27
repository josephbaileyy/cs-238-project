#!/bin/zsh
set -u
N=${SCRATCH:?set SCRATCH to the build scratch directory}/native
cd $N/hy
for g in flipt-go1243 navidrome-go1243 teleport-go116 teleport-go118; do docker tag cs238n/deps-$g cs238n/old-deps-$g; done
for t in flipt-2ca5dfb3 flipt-c1728053 flipt-e2bd19da navidrome-69e0a266 navidrome-874b17b8 navidrome-bf2bcb12 teleport-1316e672 teleport-f432a71a teleport-65438e6e teleport-7744f72c; do docker tag cs238n/$t cs238n/old-$t; done
for f in $(python3 $N/rebase_go.py $N); do
  tag=cs238n/${f%.rebase}
  t0=$(date +%s); docker build --platform linux/arm64 -f $f.Dockerfile -t $tag . > ../logs/rb-$f.log 2>&1; rc=$?
  echo "$f\t$rc\t$(( $(date +%s)-t0 ))s"
  [ $rc -ne 0 ] && { echo "STOP on failure"; exit 1; }
done
docker images --format '{{.Repository}}' | grep '^cs238n/old-' | xargs docker rmi >/dev/null
echo REBASE-DONE
