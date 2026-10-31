"""Descriptive analysis of the six development fixtures; no significance testing."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import statistics

ROOT=Path(__file__).resolve().parent
RUN=ROOT/'runs/pilot-v1'
ARMS=['continue','reset_context','rollback','restart']


def analyze():
    data=ROOT/'results_corrected.json' if (ROOT/'results_corrected.json').exists() else RUN/'results.json'
    results=json.loads(data.read_text())
    assert len(results)==6, 'Only analyze the completed pilot'
    ledger=json.loads((RUN/'ledger.json').read_text())
    correction=json.loads((ROOT/'correction.json').read_text()) if (ROOT/'correction.json').exists() else None
    rows=[]
    for task in results:
        prefix_tokens=sum(s['metadata']['usage'].get('input_tokens',0)+s['metadata']['usage'].get('output_tokens',0) for s in task['prefix'])
        for arm in ARMS:
            r=task['arms'][arm]; ss=r['steps']
            assert all(s['hash']==hashlib.sha256(json.dumps(s['files'],sort_keys=True).encode()).hexdigest() for s in ss)
            rows.append({'task':task['task'],'arm':arm,'prefix_accepted':task['prefix'][-1]['visible']['passed'] and task['prefix'][-1]['hidden']['passed'],
                'accepted_step_1':ss[0]['visible']['passed'] and ss[0]['hidden']['passed'],
                'accepted_step_2':r['accepted'],'visible_step_2':ss[-1]['visible']['passed'],'hidden_step_2':ss[-1]['hidden']['passed'],
                'input_tokens':sum(s['metadata']['usage'].get('input_tokens',0) for s in ss),
                'cached_input_tokens':sum(s['metadata']['usage'].get('cached_input_tokens',0) for s in ss),
                'output_tokens':sum(s['metadata']['usage'].get('output_tokens',0) for s in ss),
                'reasoning_output_tokens':sum(s['metadata']['usage'].get('reasoning_output_tokens',0) for s in ss),
                'worker_wall_seconds':sum(s['metadata']['wall_seconds'] or 0 for s in ss),
                'evaluation_seconds':sum(s['visible']['seconds'] for s in ss),
                'prefix_input_plus_output_tokens':prefix_tokens,
                'reported_done_step_2':ss[-1]['action']['done'],
                'harness_errors':sum(s['harness_error'] is not None for s in ss)})
    with (ROOT/'results.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    def mean(rs,k):return statistics.mean(r[k] for r in rs)
    summary={
      'tasks':6,'branches':24,'task_calls':correction['global_completed_calls'] if correction else ledger['task_calls'],
      'original_phase_calls':ledger['task_calls'],'correction':correction,
      'outcome_source':str(data.relative_to(ROOT)),
      'prefix_accepted':sum(t['prefix'][-1]['visible']['passed'] and t['prefix'][-1]['hidden']['passed'] for t in results),
      'two_step_action_disagreement_tasks':[t['task'] for t in results if len({t['arms'][a]['accepted'] for a in ARMS})>1],
      'visible_pass_hidden_fail_branches':[{'task':r['task'],'arm':r['arm']} for r in rows if r['visible_step_2'] and not r['hidden_step_2']],
      'ledger':ledger,'arms':{},
    }
    for arm in ARMS:
        rs=[r for r in rows if r['arm']==arm]
        summary['arms'][arm]={'accepted_step_1':sum(r['accepted_step_1'] for r in rs),'accepted_step_2':sum(r['accepted_step_2'] for r in rs),
          'mean_input_tokens':mean(rs,'input_tokens'),'mean_cached_input_tokens':mean(rs,'cached_input_tokens'),
          'mean_output_tokens':mean(rs,'output_tokens'),'mean_input_plus_output_tokens':mean(rs,'input_tokens')+mean(rs,'output_tokens'),
          'mean_worker_wall_seconds':mean(rs,'worker_wall_seconds')}
    (ROOT/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))
    table=['| Task | Prefix accepted | Continue | Reset context | Roll back | Restart |','|---|---|---|---|---|---|']
    for t in results:
        p=t['prefix'][-1]['visible']['passed'] and t['prefix'][-1]['hidden']['passed']
        table.append('| '+' | '.join([t['task'],'yes' if p else 'no']+['pass' if t['arms'][a]['accepted'] else 'fail' for a in ARMS])+' |')
    (ROOT/'outcome_table.md').write_text('\n'.join(table)+'\n')


if __name__=='__main__':analyze()
