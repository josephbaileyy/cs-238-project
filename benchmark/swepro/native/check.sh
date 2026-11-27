#!/bin/zsh
# usage: check.sh <jobsuffix> <id1> <id2> ...  -> oracle + nop on those tasks; prints a summary line each
set -u
S=${SCRATCH:?set SCRATCH to the build scratch directory}; P=$S/pro-pilot
suf=$1; shift
rm -rf $P/chk_$suf; mkdir -p $P/chk_$suf
for id in "$@"; do ln -s $P/tasks_hard30/$id $P/chk_$suf/$id; done
cd $P
for a in oracle nop; do rm -rf jobs/${a}_$suf; .venv/bin/harbor run -p chk_$suf -e docker -a $a -n 3 -o $P/jobs --job-name ${a}_$suf -y >/dev/null 2>&1; done
for a in oracle nop; do for d in jobs/${a}_$suf/instance_*(N); do python3 - "$d" "$a" <<'PY'
import json,sys,re
from datetime import datetime as D
d,a=sys.argv[1],sys.argv[2]
try: r=json.load(open(d+'/result.json'))
except Exception: print(a, d, 'NO-RESULT'); sys.exit()
v=r.get('verifier') or {}
m=(D.fromisoformat(v['finished_at'].replace('Z','+00:00'))-D.fromisoformat(v['started_at'].replace('Z','+00:00'))).total_seconds()/60 if v.get('finished_at') else -1
ex=r.get('exception_info'); ex=ex.get('exception_type') if ex else ''
try: t=open(d+'/verifier/test-stdout.txt').read()
except Exception: t=''
req=re.search(r'Required tests: (\d+)',t); ok=re.search(r'Required tests that passed: (\d+)',t)
print(f"{a}\t{r['task_name'].split('/')[-1]}\t{(r.get('verifier_result') or {}).get('rewards',{}).get('reward')}\t{ok.group(1) if ok else '?'}/{req.group(1) if req else '?'}\t{m:.1f}m\t{ex}")
PY
done; done
