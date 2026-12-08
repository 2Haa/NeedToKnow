import json,random,subprocess,sys,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from experiments.evaluate_v02 import memory
if len(sys.argv)==3 and sys.argv[1].isdigit():
    n=int(sys.argv[1]);version=sys.argv[2]
    if version=='v0.2':
        source=subprocess.check_output(['git','show','v0.2.0-security-baseline:hcpg/algebra.py'],cwd=root).decode('utf-8')
        namespace={};exec(compile(source,'frozen-v02-algebra','exec'),namespace);method=namespace['recoverable']
    else:
        from hcpg.algebra import recoverable as method
    universe=set(range(n));rng=random.Random(n+19)
    sets=[{i for i in universe if rng.random()<.5} for _ in range(12)]
    before=memory();start=time.perf_counter()
    try:outcome='DENY' if method(sets,universe,[]) else 'NO_LINEAR_SMALL_TARGET'
    except Exception as e:
        if type(e).__name__!='BudgetExceeded':raise
        outcome='REVIEW'
    print(json.dumps({'patients':n,'queries':12,'version':version,'outcome':outcome,
        'ms':(time.perf_counter()-start)*1000,'rss_before':before,'rss_after':memory()}))
else:
    results=[]
    for n in (600,2000,10000):
        for version in ('v0.2','v0.2.1'):
            raw=subprocess.check_output([sys.executable,__file__,str(n),version],cwd=root,text=True)
            results.append(json.loads(raw))
    p=Path(sys.argv[1]) if len(sys.argv)>1 else root/'artifacts/v021-fragmented-comparison.json'
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():raise RuntimeError('Refuse overwrite')
    p.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False,indent=2))
