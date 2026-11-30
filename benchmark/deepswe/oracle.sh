#!/bin/bash
# Free oracle check for one DeepSWE task: reference fix and empty patch, graded by the
# task's own test.sh in a pristine container (DeepSWE's separate-verifier design).
set -u
T=$1; SRC=$2; OUT=$3
TD=$SRC/tasks/$T
IMG=$(sed -nE 's/^docker_image = "(.*)"/\1/p' $TD/task.toml)
COLLECT=$(python3 -c "import tomllib;print(tomllib.load(open('$TD/task.toml','rb'))['verifier']['collect'][0]['command'])")
run() { docker run -d --platform linux/amd64 --network none --name $1 --cpus 6 --memory 8g $IMG sleep infinity >/dev/null; }
for mode in gold nop; do
  A=dswe-$T-$mode-a; V=dswe-$T-$mode-v; docker rm -f $A $V >/dev/null 2>&1
  t0=$(date +%s); rm -f $OUT/$T-$mode.patch; touch $OUT/$T-$mode.patch
  if [ $mode = gold ]; then
    run $A; docker cp $TD/solution/. $A:/solution
    docker exec $A bash /solution/solve.sh >/dev/null 2>&1
    docker exec $A bash -lc "$COLLECT" >/dev/null 2>&1
    docker cp $A:/logs/artifacts/model.patch $OUT/$T-$mode.patch; docker rm -f $A >/dev/null
  fi
  run $V; docker cp $TD/tests/. $V:/tests; docker exec $V mkdir -p /logs/artifacts /logs/verifier
  docker cp $OUT/$T-$mode.patch $V:/logs/artifacts/model.patch
  docker exec $V bash -lc "bash /tests/test.sh" > $OUT/$T-$mode.log 2>&1
  r=$(docker exec $V bash -lc "cat /logs/verifier/reward.json 2>/dev/null || cat /logs/verifier/reward.txt")
  echo "$T $mode $(( $(date +%s)-t0 ))s patch=$(wc -l < $OUT/$T-$mode.patch)lines $r"
  docker rm -f $V >/dev/null
done
