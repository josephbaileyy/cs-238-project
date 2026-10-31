"""Preserve v1; correct one infrastructure-induced feedback trajectory with one new call."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
from fixtures import tasks
from harness import ROOT,Worker,evaluate,step,digest

run=ROOT/'runs/pilot-v1'
task=next(t for t in tasks() if t.name=='config')
results=json.loads((run/'results.json').read_text())
target=next(t for t in results if t['task']=='config')
old=target['arms']['restart']
first=copy.deepcopy(old['steps'][0])
assert any(r['name']=='code_validation' and 'dunder' in r['error'] for r in first['visible']['results'])
first['visible']=evaluate(task,first['files'])
first['hidden']=evaluate(task,first['files'],True)
assert not any(r['name']=='code_validation' for r in first['visible']['results'])
history=[{'action':first['action'],'harness_error':first['harness_error'],
          'visible_results':first['visible'],'artifact_hash':first['hash']}]
ledger=json.loads((run/'ledger.json').read_text())
worker=Worker(ROOT/'corrections');worker.calls=ledger['task_calls'];worker.tokens=ledger['input_plus_output_tokens']
files,history,second=step(worker,task,first['files'],history,1,'config-restart-step-2')
for name in ['summary.json','results.csv','outcome_table.md']:
    if (ROOT/name).exists() and not (ROOT/('uncorrected_'+name)).exists():
        shutil.copyfile(ROOT/name,ROOT/('uncorrected_'+name))
target['arms']['restart']['steps']=[first,second]
target['arms']['restart']['accepted']=second['visible']['passed'] and second['hidden']['passed']
(ROOT/'results_corrected.json').write_text(json.dumps(results,indent=2))
record={'reason':'Allow standard object.__setattr__ for frozen dataclass initialization; original worker was not told this idiom was forbidden.',
 'original_branch_accepted':json.loads((run/'config.json').read_text())['arms']['restart']['accepted'],'corrected_branch_accepted':target['arms']['restart']['accepted'],
 'original_first_response_reused':True,'new_worker_calls':1,'global_completed_calls':worker.calls,
 'original_phase_tokens':ledger['input_plus_output_tokens'],'total_task_tokens_including_correction':worker.tokens,
 'corrected_continuation_usage':second['metadata']['usage'],
 'corrected_guard_sha256':hashlib.sha256((ROOT/'harness.py').read_bytes()).hexdigest(),
 'original_run_preserved':True,'timing_comparisons':'Do not infer latency differences from one draw per arm.'}
(ROOT/'correction.json').write_text(json.dumps(record,indent=2));print(json.dumps(record,indent=2))
