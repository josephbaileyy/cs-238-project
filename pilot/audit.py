"""Check collection invariants without modifying or resampling worker outputs."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
RUN=ROOT/'runs/pilot-v1'


def digest(files):return hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def scan_keys(value):
    if isinstance(value,dict):
        for k,v in value.items():
            assert k not in {'hidden','reference','reference_hidden','accepted'}, 'scorer field in worker prompt'
            scan_keys(v)
    elif isinstance(value,list):
        for v in value:scan_keys(v)


def audit():
    from fixtures import tasks
    results=json.loads((RUN/'results.json').read_text())
    definitions={t.name:t for t in tasks()}
    assert len(results)==6
    calls=0;native=[];warnings=[];missing_wall=[]
    for p in RUN.glob('*/*/prompt.txt'):
        name=p.parent.parent.name
        header,payload=p.read_text().split('\n',1)
        d=json.loads(payload);scan_keys(d)
        assert d['task']==definitions[name].contract
        assert d['visible_tests']==definitions[name].visible
        assert set(d['current_files'])<=set(definitions[name].initial)|{'models.py'}
        assert d['steps_remaining_in_this_interval'] in {1,2}
        calls+=1
        evs=[json.loads(x) for x in (p.parent/'events.jsonl').read_text().splitlines() if x.strip()]
        assert sum(e.get('type')=='turn.completed' for e in evs)==1
        for e in evs:
            if e.get('type')=='item.completed':
                kind=e['item']['type']
                if kind=='error':warnings.append(str(p.parent.relative_to(RUN)))
                elif kind not in {'agent_message','reasoning'}:native.append(kind)
        meta=json.loads((p.parent/'metadata.json').read_text())
        if meta['wall_seconds'] is None:missing_wall.append(meta['label'])
    for t in results:
        assert len(t['prefix'])==2 and len(t['arms'])==4
        for arm,branch in t['arms'].items():
            idx=2 if arm in {'continue','reset_context'} else 1 if arm=='rollback' else 0
            assert branch['source_checkpoint']==idx
            src=definitions[t['task']].initial if idx==0 else t['prefix'][idx-1]['files']
            assert branch['start_hash']==digest(src)
            assert len(branch['steps'])==2
            first=json.loads((RUN/t['task']/(arm+'-1')/'prompt.txt').read_text().split('\n',1)[1])
            assert first['current_files']==src
            assert len(first['prior_interactions'])==(idx if arm in {'continue','rollback'} else 0)
            for s in branch['steps']:
                assert s['hash']==digest(s['files'])
                assert not s['harness_error']
    assert calls==60 and not native
    record={'passed':True,'tasks':6,'worker_calls':calls,'recovery_branches':24,
            'hidden_or_reference_fields_in_prompts':False,'native_tools_used':native,
            'restoration_and_context_checks':'all passed','CLI_warning_records':len(warnings),
            'missing_worker_wall_measurements':missing_wall,
            'limitation':'Audit of harness invariants, not an independent scientific or semantic review.'}
    if (ROOT/'results_corrected.json').exists():
        corrected=json.loads((ROOT/'results_corrected.json').read_text())
        old=next(t for t in results if t['task']=='config')['arms']['restart']
        new=next(t for t in corrected if t['task']=='config')['arms']['restart']
        assert not old['accepted'] and new['accepted']
        assert old['steps'][0]['action']==new['steps'][0]['action']
        assert old['steps'][0]['files']==new['steps'][0]['files']
        p=ROOT/'corrections/config-restart-step-2/prompt.txt'
        d=json.loads(p.read_text().split('\n',1)[1]);scan_keys(d)
        assert d['current_files']==new['steps'][0]['files']
        assert d['prior_interactions'][0]['visible_results']==new['steps'][0]['visible']
        assert d['steps_remaining_in_this_interval']==1
        for old_t,new_t in zip(results,corrected):
            for arm in old_t['arms']:
                if (old_t['task'],arm)!=('config','restart'):
                    assert old_t['arms'][arm]==new_t['arms'][arm]
        initial=json.loads((RUN/'spec_fingerprints.json').read_text())
        for name in ['PROTOCOL.md','fixtures.py','transport/worker_instructions.txt','transport/action.schema.json']:
            assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==initial[name]
        assert all(v['accepted'] for t in corrected for v in t['arms'].values())
        record['corrected_collection']={'passed':True,'additional_worker_calls':1,'global_experimental_calls':61,
           'first_response_unchanged':True,'corrected_feedback_verified':True,'all_other_branches_unchanged':True,
           'fixture_protocol_and_worker_instruction_hashes_unchanged':True}
    (ROOT/'audit.json').write_text(json.dumps(record,indent=2));print(json.dumps(record,indent=2))


if __name__=='__main__':audit()
