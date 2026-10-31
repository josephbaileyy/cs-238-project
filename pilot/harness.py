"""Controlled refactoring-worker experiment. AI assistance is recorded in PROTOCOL.md."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import traceback

from fixtures import tasks

ROOT = Path(__file__).resolve().parent
PYTHON = '/opt/homebrew/bin/python3.12'
MODEL = 'gpt-6-astra'
ARMS = ('continue', 'reset_context', 'rollback', 'restart')
SCHEMA = {'type':'object','properties':{
    'edits':{'type':'array','maxItems':2,'items':{'type':'object','properties':{
        'path':{'type':'string'},'content':{'type':'string'}},'required':['path','content'],'additionalProperties':False}},
    'note':{'type':'string'},'done':{'type':'boolean'}},'required':['edits','note','done'],'additionalProperties':False}

CHECKER = '''
import sys,json,importlib,dataclasses
sys.path.insert(0,WORKSPACE)
results=[]
def check(name,fn):
    try:
        ok=bool(fn());results.append({'name':name,'passed':ok,'error':None if ok else 'assertion false'})
    except BaseException as e:
        results.append({'name':name,'passed':False,'error':type(e).__name__+': '+str(e)[:400]})
def record(name):
    cls=getattr(importlib.import_module('models'),name)
    assert dataclasses.is_dataclass(cls), 'target must be a dataclass'
    return cls
def frozen(obj,field):
    try:setattr(obj,field,getattr(obj,field))
    except dataclasses.FrozenInstanceError:return True
    return False
def raises(exc,fn):
    try:fn()
    except exc:return True
    return False
try:
    exec(TEST_SOURCE)
except BaseException as e:
    results.append({'name':'test_execution','passed':False,'error':type(e).__name__+': '+str(e)[:400]})
print(json.dumps({'results':results,'passed':bool(results) and all(x['passed'] for x in results)}))
'''


def digest(files):
    return hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def without_test_timing(value):
    if isinstance(value,dict):return {k:without_test_timing(v) for k,v in value.items() if k!='seconds'}
    if isinstance(value,list):return [without_test_timing(v) for v in value]
    return value


def policy_check(files):
    allowed = {'dataclasses','typing','math','collections','itertools','heapq','decimal','csv','io','shlex','types','functools','statistics'} | {Path(p).stem for p in files}
    for path, content in files.items():
        if not path.endswith('.py') or Path(path).name != path or len(content)>20000:
            raise ValueError('invalid file path/size: '+path)
        tree = ast.parse(content, filename=path)
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                for a in node.names:
                    if a.name.split('.')[0] not in allowed:raise ValueError('disallowed import '+a.name)
            if isinstance(node,ast.ImportFrom) and (node.level or not node.module or node.module.split('.')[0] not in allowed):
                raise ValueError('disallowed relative or external import')
            frozen_assignment=(isinstance(node,ast.Attribute) and node.attr=='__setattr__' and isinstance(node.value,ast.Name) and node.value.id=='object')
            if isinstance(node,ast.Attribute) and node.attr.startswith('__') and not frozen_assignment:
                raise ValueError('dunder attribute access not permitted')
            if isinstance(node,ast.Name) and node.id in {'open','exec','eval','compile','__import__','input','breakpoint','globals','locals','vars'}:
                raise ValueError('disallowed dynamic access '+node.id)


def evaluate(task, files, hidden=False):
    start=time.monotonic()
    try:
        policy_check(files)
    except Exception as e:
        return {'passed':False,'results':[{'name':'code_validation','passed':False,'error':str(e)}],'seconds':time.monotonic()-start}
    with tempfile.TemporaryDirectory(prefix='cs238-recovery-eval-') as td:
        workspace=Path(td).resolve()
        for name,body in files.items():(workspace/name).write_text(body)
        # No private checker/expected values are placed in the candidate directory.
        profile='(version 1)(allow default)(deny network*)(deny file-write*)(deny process-fork)(deny file-read* (subpath "/Users/josephbailey"))(deny file-read* (subpath "/private/tmp"))(allow file-read* (subpath '+json.dumps(str(workspace))+'))'
        code='WORKSPACE='+repr(str(workspace))+'\nTEST_SOURCE='+repr(task.hidden if hidden else task.visible)+'\n'+CHECKER
        try:
            result=subprocess.run(['/usr/bin/sandbox-exec','-p',profile,PYTHON,'-I','-B','-'],input=code,text=True,capture_output=True,cwd=workspace,timeout=4,env={'PATH':'/usr/bin:/bin:/opt/homebrew/bin','TMPDIR':str(workspace)})
            if result.returncode:raise RuntimeError(result.stderr[-800:] or 'checker process failed')
            report=json.loads(result.stdout.strip())
        except Exception as e:
            report={'passed':False,'results':[{'name':'checker_process','passed':False,'error':str(e)}]}
        report['seconds']=time.monotonic()-start
        return report


def validate():
    result=[]
    for t in tasks():
        a=evaluate(t,t.initial);b=evaluate(t,t.reference);c=evaluate(t,t.reference,True)
        mutants=[]
        for p in t.initial:
            m=dict(t.reference);m[p]=t.initial[p]
            mutants.append({'restored_original_file':p,'visible':evaluate(t,m)['passed'],'hidden':evaluate(t,m,True)['passed']})
        result.append({'task':t.name,'initial_visible':a,'reference_visible':b,'reference_hidden':c,'mutants':mutants})
    (ROOT/'validation.json').write_text(json.dumps(result,indent=2))
    ok=all(not r['initial_visible']['passed'] and r['reference_visible']['passed'] and r['reference_hidden']['passed'] and all(not m['visible'] or not m['hidden'] for m in r['mutants']) for r in result)
    print(json.dumps({'validated':ok,'tasks':[{'name':r['task'],'reference_visible':r['reference_visible']['passed'],'reference_hidden':r['reference_hidden']['passed']} for r in result]},indent=2))
    return ok


class Worker:
    def __init__(self, output):
        self.output=output
        self.calls=0;self.tokens=0
        self.empty=Path(tempfile.mkdtemp(prefix='cs238-worker-')).resolve()
        (ROOT/'transport/action.schema.json').write_text(json.dumps(SCHEMA,indent=2))

    def ask(self, prompt, label):
        if self.calls>=64 or self.tokens>=650000:raise RuntimeError('Global pilot call/token ceiling reached')
        self.calls+=1
        directory=self.output/label;directory.mkdir(parents=True,exist_ok=True)
        cached=(directory/'events.jsonl').exists()
        if cached:
            old_header,old_payload=(directory/'prompt.txt').read_text().split('\n',1)
            header,payload=prompt.split('\n',1)
            assert old_header==header and without_test_timing(json.loads(old_payload))==without_test_timing(json.loads(payload)), 'cached request differs semantically'
        else:
            (directory/'prompt.txt').write_text(prompt)
        cmd=['codex','exec','--ignore-user-config','--skip-git-repo-check','--ephemeral','--sandbox','read-only','--json','--color','never','-C',str(self.empty),'-m',MODEL,
             '-c','model_reasoning_effort="low"','-c','web_search="disabled"','-c','project_doc_max_bytes=0','-c','skills.max_context_tokens=1',
             '-c','model_instructions_file='+json.dumps(str(ROOT/'transport/worker_instructions.txt')),
             '--output-schema',str(ROOT/'transport/action.schema.json')]
        for feature in ['shell_tool','apps','plugins','multi_agent','browser_use','computer_use','image_generation','view_image','hooks']:
            cmd+=['--disable',feature]
        cmd+=['-']
        start=time.monotonic()
        if cached:
            r=subprocess.CompletedProcess(cmd,0,(directory/'events.jsonl').read_text(),(directory/'stderr.txt').read_text())
        else:
            try:
                r=subprocess.run(cmd,input=prompt,text=True,capture_output=True,timeout=100)
            except subprocess.TimeoutExpired as e:
                (directory/'error.txt').write_text('timeout')
                raise RuntimeError('worker transport timeout; preserve run, do not score as task failure') from e
            (directory/'events.jsonl').write_text(r.stdout)
            (directory/'stderr.txt').write_text(r.stderr)
        events=[]
        for line in r.stdout.splitlines():
            try:events.append(json.loads(line))
            except json.JSONDecodeError:pass
        if r.returncode or not any(x.get('type')=='turn.completed' for x in events):
            raise RuntimeError('Worker transport failure: '+r.stderr[-400:]+' '+r.stdout[-400:])
        usage=next(x['usage'] for x in events if x.get('type')=='turn.completed')
        self.tokens+=usage.get('input_tokens',0)+usage.get('output_tokens',0)
        native=[x for x in events if x.get('type')=='item.completed' and x.get('item',{}).get('type') not in {'agent_message','reasoning','error'}]
        if native:raise RuntimeError('native tool use violates controlled transport')
        messages=[x['item']['text'] for x in events if x.get('type')=='item.completed' and x.get('item',{}).get('type')=='agent_message']
        action=json.loads(messages[-1])
        if cached and (directory/'metadata.json').exists():
            meta=json.loads((directory/'metadata.json').read_text())
        else:
            meta={'usage':usage,'wall_seconds':None if cached else time.monotonic()-start,'call_index':self.calls,'label':label,'recovered_cached_transport':cached}
        (directory/'response.json').write_text(json.dumps(action,indent=2))
        (directory/'metadata.json').write_text(json.dumps(meta,indent=2))
        return action,meta


def observation(task, files, history, steps_left):
    payload={'task':task.contract,'steps_remaining_in_this_interval':steps_left,
             'current_files':files,'visible_tests':task.visible,
             'current_visible_results':evaluate(task,files),
             'prior_interactions':history}
    return ('You are performing one bounded edit step in a controlled Python refactoring task. '
            'Return JSON with edits (0 to 2 full-file replacements), a concise note, and done. '
            'Only listed source files and models.py may be edited. No deleting files, no native tools, '
            'no external resources, no delegation. The harness applies edits atomically and runs visible '
            'tests after every step. Syntax errors are ordinary edit outcomes. Use standard-library '
            'imports only. The task has a hidden independent evaluator; you cannot inspect it. '
            'If finished, edits may be empty. Preserve the written contract, not just visible examples.\n'
            +json.dumps(payload,ensure_ascii=False,sort_keys=True))


def step(worker, task, files, history, steps_left, label):
    action,meta=worker.ask(observation(task,files,history,steps_left),label)
    after=dict(files);error=None
    try:
        if len(action['edits'])>2:raise ValueError('at most two file replacements per step')
        seen=set()
        for e in action['edits']:
            if e['path'] not in set(task.initial)|{'models.py'} or e['path'] in seen:
                raise ValueError('unknown or duplicate file')
            if len(e['content'])>20000:raise ValueError('file too large')
            seen.add(e['path']);after[e['path']]=e['content']
    except Exception as e:
        after=dict(files);error=str(e)
    visible=evaluate(task,after)
    new_history=history+[{'action':action,'harness_error':error,'visible_results':visible,'artifact_hash':digest(after)}]
    hidden=evaluate(task,after,True) # Never put this result in a worker observation.
    record={'action':action,'metadata':meta,'harness_error':error,'visible':visible,'hidden':hidden,'files':after,'hash':digest(after)}
    (worker.output/label/'outcome.json').write_text(json.dumps(record,indent=2))
    return after,new_history,record


def run():
    if not validate():raise RuntimeError('Fixture validation failed; no task calls were made')
    output=ROOT/'runs'/'pilot-v1'
    output.mkdir(parents=True,exist_ok=True)
    worker=Worker(output)
    manifest={'model':MODEL,'reasoning_effort':'low','tasks':[t.name for t in tasks()],
              'prefix_steps':2,'recovery_steps':2,'max_edits_per_step':2,'arms':ARMS,
              'history_mode':'serialized observable text; not native CLI session resumption',
              'budget_unit':'worker calls; actual token and wall usage recorded separately',
              'task_provenance':'synthetic AI-authored development fixtures, not independent real repositories',
              'randomization_seed':23820261017,'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    if not (output/'manifest.json').exists():
        (output/'manifest.json').write_text(json.dumps(manifest,indent=2))
    completed=[]
    for task_index,t in enumerate(tasks()):
        files=dict(t.initial);history=[];checkpoints=[(dict(files),list(history))];prefix=[]
        for i in range(2):
            files,history,r=step(worker,t,files,history,2-i,f'{t.name}/prefix-{i+1}')
            checkpoints.append((dict(files),list(history)));prefix.append(r)
            print(json.dumps({'task':t.name,'prefix_step':i+1,'visible':r['visible']['passed'],'hidden':r['hidden']['passed'],'calls':worker.calls}),flush=True)
        arms=list(ARMS);random.Random(23820261017+task_index).shuffle(arms)
        task_result={'task':t.name,'domain':t.domain,'initial_hash':digest(t.initial),'prefix':prefix,'arms':{},'order':arms}
        for arm in arms:
            idx=2 if arm in {'continue','reset_context'} else 1 if arm=='rollback' else 0
            branch_files=dict(checkpoints[idx][0]);branch_history=list(checkpoints[idx][1]) if arm in {'continue','rollback'} else []
            expected_hash=digest(checkpoints[idx][0]);assert digest(branch_files)==expected_hash
            branch=[]
            for j in range(2):
                branch_files,branch_history,r=step(worker,t,branch_files,branch_history,2-j,f'{t.name}/{arm}-{j+1}')
                branch.append(r)
            task_result['arms'][arm]={'start_hash':expected_hash,'source_checkpoint':idx,'history_entries':len(checkpoints[idx][1]) if arm in {'continue','rollback'} else 0,'steps':branch,'accepted':branch[-1]['visible']['passed'] and branch[-1]['hidden']['passed']}
            print(json.dumps({'task':t.name,'arm':arm,'accepted':task_result['arms'][arm]['accepted'],'calls':worker.calls}),flush=True)
            (output/f'{t.name}.json').write_text(json.dumps(task_result,indent=2))
        completed.append(task_result)
        (output/'results.json').write_text(json.dumps(completed,indent=2))
    (output/'ledger.json').write_text(json.dumps({'task_calls':worker.calls,'input_plus_output_tokens':worker.tokens,'finished_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},indent=2))
    print('PILOT_COMPLETE',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['validate','run'])
    args=parser.parse_args()
    if args.mode=='validate':sys.exit(0 if validate() else 1)
    run()
