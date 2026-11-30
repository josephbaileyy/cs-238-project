#!/bin/zsh
set -u
H=${SCRATCH:?set SCRATCH to the build scratch directory}/native/hy
cd $H
for s in vuls-1832b4ee navidrome-31799662 nodebb-8168c6c4 qutebrowser-35168ade; do
  off=$(grep -m1 '^FROM --platform=linux/amd64' $s.Dockerfile | awk '{print $3}')
  t0=$(date +%s)
  docker build --platform linux/arm64 -f $s.Dockerfile -t cs238n/$s . > ../logs/build3-$s.log 2>&1
  rc=$?
  echo "$s\t$rc\t$(( $(date +%s) - t0 ))s\t$(docker image inspect cs238n/$s --format '{{.Architecture}}' 2>/dev/null)" | tee -a ../logs/build2_times.tsv
  if [ $rc -eq 0 ]; then docker rmi $off >/dev/null; fi
  docker builder prune -f >/dev/null
  docker run --rm --platform linux/arm64 alpine:3 df -h / 2>/dev/null | tail -1
done
echo BUILD3-DONE
