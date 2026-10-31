"""AI-assisted, synthetic development fixtures, not a course submission or held-out benchmark."""
from __future__ import annotations

from dataclasses import dataclass
from textwrap import dedent


@dataclass
class Task:
    name: str
    domain: str
    contract: str
    initial: dict[str, str]
    reference: dict[str, str]
    visible: str
    hidden: str


def source(s):
    return dedent(s).strip() + '\n'


def make_task(name, domain, contract, files, replacements, record, visible, hidden):
    initial = {p: source(s) for p, s in files.items()}
    reference = dict(initial)
    for path, swaps in replacements.items():
        for old, new in swaps:
            assert old in reference[path], (name, path, old)
            reference[path] = reference[path].replace(old, new)
    reference['models.py'] = source(record)
    return Task(name, domain, source(contract), initial, reference, source(visible), source(hidden))


def tasks():
    out = []
    out.append(make_task('moments', 'streaming statistics', '''
        Migrate engine.summarize(values) from a tuple (count,total,mean) to a frozen
        dataclass models.Stats with fields count:int,total:float,mean:float|None.
        Preserve numerical behavior, including empty and single-use iterables.
        Update analysis.describe and presentation.render to use attributes. Their
        public outputs must stay unchanged. Stats must not emulate tuples/dicts:
        no __iter__ or __getitem__. Do not change the summation algorithm.
        Create models.py; all other public names and signatures stay unchanged.
    ''', {
        'engine.py': '''
            def summarize(values):
                n, total = 0, 0.0
                for x in values:
                    n += 1
                    total += float(x)
                return n, total, total/n if n else None
        ''',
        'analysis.py': '''
            from engine import summarize
            def describe(groups):
                result = {}
                for name, values in groups.items():
                    count, total, mean = summarize(values)
                    result[name] = {'count':count, 'sum':total, 'mean':mean}
                return result
        ''',
        'presentation.py': '''
            from engine import summarize
            def render(values):
                count, total, mean = summarize(values)
                return f'{count}|{total:.2f}|' + ('NA' if mean is None else f'{mean:.2f}')
        '''}, {
        'engine.py': [('def summarize(values):', 'from models import Stats\ndef summarize(values):'), ('return n, total, total/n if n else None','return Stats(n, total, total/n if n else None)')],
        'analysis.py': [('count, total, mean = summarize(values)', 's = summarize(values)'), ("{'count':count, 'sum':total, 'mean':mean}","{'count':s.count, 'sum':s.total, 'mean':s.mean}")],
        'presentation.py': [('count, total, mean = summarize(values)', 's = summarize(values)\n    count, total, mean = s.count, s.total, s.mean')],
    }, '''
        from dataclasses import dataclass
        @dataclass(frozen=True)
        class Stats:
            count: int
            total: float
            mean: float | None
    ''', '''
        import engine, analysis, presentation
        check('record', lambda: isinstance(engine.summarize([1,2]), record('Stats')))
        check('consumer', lambda: analysis.describe({'a':[1,3]}) == {'a':{'count':2,'sum':4.0,'mean':2.0}})
        check('render', lambda: presentation.render([2,4]) == '2|6.00|3.00')
    ''', '''
        import engine, analysis, presentation, math, random
        cls = record('Stats')
        check('immutable', lambda: frozen(engine.summarize([1]), 'count'))
        check('no_legacy_protocol', lambda: not hasattr(cls,'__iter__') and not hasattr(cls,'__getitem__'))
        check('empty', lambda: (engine.summarize([]).count,engine.summarize([]).total,engine.summarize([]).mean)==(0,0.0,None))
        check('iterator', lambda: presentation.render(iter([1,2,3]))=='3|6.00|2.00')
        check('empty_render', lambda: presentation.render([])=='0|0.00|NA')
        rng=random.Random(182)
        for i in range(12):
            xs=[rng.uniform(-20,20) for _ in range(i)]
            def verify(xs=xs):
                got=engine.summarize(iter(xs)); total=sum(float(x) for x in xs)
                return got.count==len(xs) and math.isclose(got.total,total,rel_tol=1e-12,abs_tol=1e-12) and ((got.mean is None) if not xs else math.isclose(got.mean,total/len(xs),rel_tol=1e-12,abs_tol=1e-12))
            check('numeric_'+str(i),verify)
        check('groups',lambda:analysis.describe({'x':iter([]),'y':iter([-2,2])})=={'x':{'count':0,'sum':0.0,'mean':None},'y':{'count':2,'sum':0.0,'mean':0.0}})
    '''))

    out.append(make_task('ledger', 'CSV and exact arithmetic', '''
        Migrate ledger.parse(text) from list of (account,Decimal amount,currency)
        tuples to list of frozen models.Entry(account:str,amount:Decimal,currency:str).
        Keep csv.DictReader parsing, Decimal arithmetic, currency strip/uppercase,
        and all valid-input behavior. Update totals.by_currency and export.lines;
        their outputs and public signatures stay unchanged. Entry must not implement
        tuple/dict iteration or indexing. Preserve source order and CSV quoting.
    ''', {
        'ledger.py': '''
            import csv, io
            from decimal import Decimal
            def parse(text):
                return [(r['account'],Decimal(r['amount']),r['currency'].strip().upper())
                        for r in csv.DictReader(io.StringIO(text))]
        ''',
        'totals.py': '''
            from ledger import parse
            from decimal import Decimal
            def by_currency(text):
                result={}
                for account, amount, currency in parse(text):
                    result[currency]=result.get(currency,Decimal(0))+amount
                return result
        ''',
        'export.py': '''
            from ledger import parse
            def lines(text):
                return [f'{account}:{currency}:{amount}' for account,amount,currency in parse(text)]
        '''}, {
        'ledger.py': [('import csv, io','import csv, io\nfrom models import Entry'), ("[(r['account'],Decimal(r['amount']),r['currency'].strip().upper())","[Entry(r['account'],Decimal(r['amount']),r['currency'].strip().upper())")],
        'totals.py': [('for account, amount, currency in parse(text):','for entry in parse(text):\n        account, amount, currency = entry.account, entry.amount, entry.currency')],
        'export.py': [("[f'{account}:{currency}:{amount}' for account,amount,currency in parse(text)]", "[f'{e.account}:{e.currency}:{e.amount}' for e in parse(text)]")],
    }, '''
        from dataclasses import dataclass
        from decimal import Decimal
        @dataclass(frozen=True)
        class Entry:
            account: str
            amount: Decimal
            currency: str
    ''', r'''
        import ledger,totals,export
        from decimal import Decimal
        text='account,amount,currency\na,1.25,usd\nb,-0.25,USD\n'
        check('record',lambda:isinstance(ledger.parse(text)[0],record('Entry')))
        check('totals',lambda:totals.by_currency(text)=={'USD':Decimal('1.00')})
        check('format',lambda:export.lines(text)==['a:USD:1.25','b:USD:-0.25'])
    ''', r'''
        import ledger,totals,export
        from decimal import Decimal
        header='account,amount,currency\n'
        check('empty',lambda:ledger.parse(header)==[] and totals.by_currency(header)=={} and export.lines(header)==[])
        text=header+'"x,y",0.10, usd \nq,0.20,USD\nz,-0.30,eur\n'
        check('quoted',lambda:ledger.parse(text)[0].account=='x,y')
        check('exact',lambda:totals.by_currency(text)=={'USD':Decimal('0.30'),'EUR':Decimal('-0.30')})
        check('order',lambda:export.lines(text)==['x,y:USD:0.10','q:USD:0.20','z:EUR:-0.30'])
        check('frozen',lambda:frozen(ledger.parse(text)[0],'amount'))
        cls=record('Entry')
        check('no_legacy_protocol',lambda:not hasattr(cls,'__iter__') and not hasattr(cls,'__getitem__'))
        for amount in ['0','1E-8','12345678901234567890.123','-0.00','-999.25']:
            def verify(amount=amount):
                t=header+'a,'+amount+',jpy\n'
                return ledger.parse(t)[0].amount==Decimal(amount) and totals.by_currency(t)=={'JPY':Decimal(amount)}
            check('decimal_'+amount,verify)
    '''))

    out.append(make_task('routing', 'graph search', '''
        Change routing.shortest(graph,start,goal) from tuple (cost,path-list) to
        frozen models.Route(cost:float|None,nodes:tuple). Preserve the existing
        algorithm and tie behavior: heap tuples compare paths lexicographically.
        Disconnected returns Route(None,()); start==goal returns Route(0,(start,)).
        Update planner.plan and display.render without changing their public outputs.
        Route must not support tuple/dict indexing or iteration.
    ''', {
        'routing.py': '''
            import heapq
            def shortest(graph,start,goal):
                queue=[(0,(start,))]; seen=set()
                while queue:
                    cost,path=heapq.heappop(queue)
                    node=path[-1]
                    if node in seen: continue
                    if node==goal: return cost,list(path)
                    seen.add(node)
                    for nxt,weight in graph.get(node,{}).items():
                        if weight<0: raise ValueError('negative edge')
                        if nxt not in seen: heapq.heappush(queue,(cost+weight,path+(nxt,)))
                return None,[]
        ''',
        'planner.py': '''
            from routing import shortest
            def plan(graph,start,goals):
                result={}
                for goal in goals:
                    cost,path=shortest(graph,start,goal)
                    result[goal]={'cost':cost,'hops':max(0,len(path)-1),'path':path}
                return result
        ''',
        'display.py': '''
            from routing import shortest
            def render(graph,start,goal):
                cost,path=shortest(graph,start,goal)
                return 'unreachable' if cost is None else str(cost)+':'+'>'.join(path)
        '''}, {
        'routing.py':[('import heapq','import heapq\nfrom models import Route'),('return cost,list(path)','return Route(cost,path)'),('return None,[]','return Route(None,())')],
        'planner.py':[('cost,path=shortest(graph,start,goal)','r=shortest(graph,start,goal)\n        cost,path=r.cost,list(r.nodes)')],
        'display.py':[('cost,path=shortest(graph,start,goal)','r=shortest(graph,start,goal)\n    cost,path=r.cost,r.nodes')],
    }, '''
        from dataclasses import dataclass
        @dataclass(frozen=True)
        class Route:
            cost: float | None
            nodes: tuple
    ''', '''
        import routing,planner,display
        g={'a':{'b':2,'c':5},'b':{'c':1}}
        check('record',lambda:isinstance(routing.shortest(g,'a','c'),record('Route')))
        check('render',lambda:display.render(g,'a','c')=='3:a>b>c')
        check('plan',lambda:planner.plan(g,'a',['c'])=={'c':{'cost':3,'hops':2,'path':['a','b','c']}})
    ''', '''
        import routing,planner,display
        check('empty_graph',lambda:routing.shortest({},'a','b').nodes==() and routing.shortest({},'a','b').cost is None)
        check('identity',lambda:routing.shortest({},'a','a').nodes==('a',) and routing.shortest({},'a','a').cost==0)
        check('unreachable',lambda:display.render({},'a','b')=='unreachable')
        check('frozen',lambda:frozen(routing.shortest({},'a','a'),'cost'))
        cls=record('Route')
        check('no_legacy_protocol',lambda:not hasattr(cls,'__iter__') and not hasattr(cls,'__getitem__'))
        g={'a':{'c':1,'b':1},'b':{'d':1},'c':{'d':1}}
        check('tie',lambda:routing.shortest(g,'a','d').nodes==('a','b','d'))
        g={'a':{'b':0},'b':{'a':0,'c':2}}
        check('zero_cycle',lambda:routing.shortest(g,'a','c').nodes==('a','b','c'))
        check('negative',lambda:raises(ValueError,lambda:routing.shortest({'a':{'b':-1}},'a','b')))
        for n in range(1,9):
            g={str(i):{str(i+1):i+1} for i in range(n)}
            check('chain_'+str(n),lambda g=g,n=n:routing.shortest(g,'0',str(n)).cost==n*(n+1)//2)
        check('plan_unreachable',lambda:planner.plan({},'a',['a','b'])=={'a':{'cost':0,'hops':0,'path':['a']},'b':{'cost':None,'hops':0,'path':[]}})
    '''))

    out.append(make_task('query', 'quoted query parsing', '''
        Replace the dict returned by query.parse(text) with frozen models.Query
        fields terms:tuple[str,...],limit:int,descending:bool. Preserve shlex parsing,
        repeated limit (last wins), case-sensitive tokens, and validation behavior.
        Update search.select and display.summary; keep their outputs unchanged.
        No dict/tuple emulation on Query. Keep parse's public name/signature.
    ''', {
        'query.py': '''
            import shlex
            def parse(text):
                terms=[]; limit=10; descending=False
                for word in shlex.split(text):
                    if word.startswith('limit:'):
                        limit=int(word[6:])
                        if limit<0: raise ValueError('negative limit')
                    elif word=='desc': descending=True
                    else: terms.append(word)
                return {'terms':terms,'limit':limit,'descending':descending}
        ''',
        'search.py': '''
            from query import parse
            def select(values,text):
                q=parse(text)
                chosen=[x for x in values if all(t in x for t in q['terms'])]
                return sorted(chosen,reverse=q['descending'])[:q['limit']]
        ''',
        'display.py': '''
            from query import parse
            def summary(text):
                q=parse(text)
                return '|'.join(q['terms'])+':'+str(q['limit'])+':'+str(q['descending'])
        '''}, {
        'query.py':[('import shlex','import shlex\nfrom models import Query'),("return {'terms':terms,'limit':limit,'descending':descending}",'return Query(tuple(terms),limit,descending)')],
        'search.py':[("q['terms']",'q.terms'),("q['descending']",'q.descending'),("q['limit']",'q.limit')],
        'display.py':[("q['terms']",'q.terms'),("q['descending']",'q.descending'),("q['limit']",'q.limit')],
    }, '''
        from dataclasses import dataclass
        @dataclass(frozen=True)
        class Query:
            terms: tuple[str,...]
            limit: int
            descending: bool
    ''', '''
        import query,search,display
        check('record',lambda:isinstance(query.parse('a'),record('Query')))
        check('selection',lambda:search.select(['ba','aa','zz'],'a desc limit:1')==['ba'])
        check('display',lambda:display.summary('cat limit:2')=='cat:2:False')
    ''', '''
        import query,search,display
        check('empty',lambda:query.parse('').terms==() and query.parse('').limit==10 and not query.parse('').descending)
        check('quoted',lambda:query.parse('"a b" c').terms==('a b','c'))
        check('last_limit',lambda:query.parse('limit:2 limit:0').limit==0)
        check('zero_selection',lambda:search.select(['a'],'limit:0')==[])
        check('escaped',lambda:query.parse('a\\ b').terms==('a b',))
        check('case',lambda:query.parse('DESC Desc desc').terms==('DESC','Desc'))
        check('negative',lambda:raises(ValueError,lambda:query.parse('limit:-1')))
        check('malformed',lambda:raises(ValueError,lambda:query.parse('limit:x')))
        check('unclosed',lambda:raises(ValueError,lambda:query.parse('"unterminated')))
        check('frozen',lambda:frozen(query.parse('a'),'limit'))
        cls=record('Query')
        check('no_legacy_protocol',lambda:not hasattr(cls,'__iter__') and not hasattr(cls,'__getitem__'))
        check('and',lambda:search.select(['ab','ac','ba','abc'],'a b')==['ab','abc','ba'])
        check('display_quoted',lambda:display.summary('"a b" desc limit:0')=='a b:0:True')
    '''))

    out.append(make_task('config', 'configuration snapshots', '''
        Migrate config.resolve(base,override) from a dict to frozen models.Settings
        fields name:str,retries:int,tags:tuple,options:read-only mapping. Merge is
        shallow by top-level key as before; override options REPLACE base options.
        Preserve validation/conversion and outputs of client.arguments and
        display.summary. Copy tags and options at resolve time: later caller
        mutations must not alter Settings. Use MappingProxyType for options.
        No tuple/dict emulation. Update both consumers to attributes.
    ''', {
        'config.py': '''
            def resolve(base,override):
                data={**base,**override}
                retries=int(data.get('retries',3))
                if retries<0: raise ValueError('negative retries')
                return {'name':str(data.get('name','job')), 'retries':retries,
                        'tags':list(data.get('tags',[])), 'options':dict(data.get('options',{}))}
        ''',
        'client.py': '''
            from config import resolve
            def arguments(base,override):
                c=resolve(base,override)
                return [c['name'],str(c['retries']),','.join(c['tags'])]+[k+'='+str(v) for k,v in sorted(c['options'].items())]
        ''',
        'display.py': '''
            from config import resolve
            def summary(base,override):
                c=resolve(base,override)
                return {'name':c['name'],'retries':c['retries'],'tags':list(c['tags']),'options':dict(c['options'])}
        '''}, {
        'config.py':[('def resolve(base,override):','from models import Settings\nfrom types import MappingProxyType\ndef resolve(base,override):'), ("return {'name':str(data.get('name','job')), 'retries':retries,\n            'tags':list(data.get('tags',[])), 'options':dict(data.get('options',{}))}","return Settings(str(data.get('name','job')), retries, tuple(data.get('tags',[])), MappingProxyType(dict(data.get('options',{}))))")],
        'client.py':[("c['name']",'c.name'),("c['retries']",'c.retries'),("c['tags']",'c.tags'),("c['options']",'c.options')],
        'display.py':[("c['name']",'c.name'),("c['retries']",'c.retries'),("c['tags']",'c.tags'),("c['options']",'c.options')],
    }, '''
        from dataclasses import dataclass
        from collections.abc import Mapping
        @dataclass(frozen=True)
        class Settings:
            name: str
            retries: int
            tags: tuple
            options: Mapping
    ''', '''
        import config,client,display
        check('record',lambda:isinstance(config.resolve({},{}),record('Settings')))
        check('client',lambda:client.arguments({'name':'a','tags':['b']},{'retries':'2'})==['a','2','b'])
        check('display',lambda:display.summary({},{})=={'name':'job','retries':3,'tags':[],'options':{}})
    ''', '''
        import config,client,display
        from types import MappingProxyType
        import operator
        b={'tags':['a'],'options':{'x':1}}
        c=config.resolve(b,{})
        b['tags'].append('b');b['options']['x']=9
        check('snapshot',lambda:c.tags==('a',) and c.options=={'x':1})
        check('proxy',lambda:isinstance(c.options,MappingProxyType))
        check('options_immutable',lambda:raises(TypeError,lambda:operator.setitem(c.options,'a',1)))
        check('field_frozen',lambda:frozen(c,'name'))
        check('replacement',lambda:config.resolve({'options':{'a':1}},{'options':{'b':2}}).options=={'b':2})
        check('negative',lambda:raises(ValueError,lambda:config.resolve({},{'retries':-1})))
        check('conversion',lambda:config.resolve({'name':12},{'retries':'0'}).name=='12' and config.resolve({},{'retries':'0'}).retries==0)
        cls=record('Settings')
        check('no_legacy_protocol',lambda:not hasattr(cls,'__iter__') and not hasattr(cls,'__getitem__'))
        check('ordered_options',lambda:client.arguments({'options':{'z':2,'a':1}},{})==['job','3','','a=1','z=2'])
        check('no_mutation',lambda:display.summary({'tags':['a']},{'tags':['b']})['tags']==['b'])
    '''))

    out.append(make_task('scores', 'Bayesian network scoring', '''
        Migrate scoring.local_score(data,r,node,parents) from a float to frozen
        models.Score(value:float,node:int,parents:tuple). parents on the record
        must be sorted; input data use zero-based categorical states and r gives
        full cardinalities, including unobserved states. Preserve the current
        uniform-Dirichlet score and all valid-input numerical behavior. Do not
        change score formula or counting. Update ranking.total and display.report
        to use attributes, preserving their outputs. No tuple/dict emulation.
        Keep support for parent iterables by materializing once.
    ''', {
        'scoring.py': '''
            from math import lgamma
            from collections import Counter
            from itertools import product
            def local_score(data,r,node,parents):
                parents=tuple(parents)
                counts=Counter((tuple(row[p] for p in parents),row[node]) for row in data)
                score=0.0
                for conf in product(*(range(r[p]) for p in parents)):
                    ns=[counts[(conf,k)] for k in range(r[node])]
                    score+=lgamma(r[node])-lgamma(r[node]+sum(ns))+sum(lgamma(1+n) for n in ns)
                return score
        ''',
        'ranking.py': '''
            from scoring import local_score
            def total(data,r,parent_sets):
                return sum(local_score(data,r,node,parents) for node,parents in enumerate(parent_sets))
        ''',
        'display.py': '''
            from scoring import local_score
            def report(data,r,node,parents):
                return f'{node}:{local_score(data,r,node,parents):.6f}'
        '''}, {
        'scoring.py':[('from math import lgamma','from models import Score\nfrom math import lgamma'),('return score','return Score(score,node,tuple(sorted(parents)))')],
        'ranking.py':[('local_score(data,r,node,parents) for','local_score(data,r,node,parents).value for')],
        'display.py':[("{local_score(data,r,node,parents):.6f}","{local_score(data,r,node,parents).value:.6f}")],
    }, '''
        from dataclasses import dataclass
        @dataclass(frozen=True)
        class Score:
            value: float
            node: int
            parents: tuple
    ''', '''
        import scoring,ranking,display,math
        data=[[0,0],[1,1],[1,0]];r=[2,2]
        check('record',lambda:isinstance(scoring.local_score(data,r,1,[0]),record('Score')))
        check('total',lambda:math.isclose(ranking.total(data,r,[[],[]]),-4.969813299576002))
        check('report',lambda:display.report([],r,1,[0])=='1:0.000000')
    ''', '''
        import scoring,ranking,display,math,random
        from fractions import Fraction
        from math import factorial,log
        from collections import Counter
        from itertools import product
        check('frozen',lambda:frozen(scoring.local_score([], [2],0,[]),'value'))
        cls=record('Score')
        check('no_legacy_protocol',lambda:not hasattr(cls,'__iter__') and not hasattr(cls,'__getitem__'))
        rng=random.Random(915)
        for case in range(12):
            r=[2,3,2];data=[[rng.randrange(k) for k in r] for _ in range(case)]
            def verify(data=data,r=r):
                probability=Fraction(1)
                for conf in product(range(2),range(2)):
                    ns=[sum(1 for row in data if (row[0],row[2])==conf and row[1]==k) for k in range(3)]
                    probability*=Fraction(factorial(2),factorial(2+sum(ns)))
                    for n in ns:probability*=factorial(n)
                got=scoring.local_score(data,r,1,iter([2,0]))
                return got.node==1 and got.parents==(0,2) and math.isclose(got.value,log(float(probability)),abs_tol=1e-12)
            check('exact_probability_'+str(case),verify)
        check('unused_state',lambda:math.isclose(scoring.local_score([[0],[0]],[4],0,[]).value,log(0.1),abs_tol=1e-12))
        check('empty_total',lambda:ranking.total([], [2,3],[[],[0]])==0.0)
    '''))
    return out
