#!/bin/zsh
set -u
cd ${SCRATCH:?set SCRATCH to the build scratch directory}/native/hy
for f in deps-teleport-go116 deps-teleport-go118 teleport-1316e672 teleport-f432a71a teleport-65438e6e teleport-7744f72c; do
  t0=$(date +%s)
  docker build --platform linux/arm64 -f $f.Dockerfile -t cs238n/$f . > ../logs/build-$f.log 2>&1
  echo "$f\t$?\t$(( $(date +%s) - t0 ))s"
done
echo TELEPORT-DONE
