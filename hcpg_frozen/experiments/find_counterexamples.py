"""Compare independent development attacks to the frozen v0.1 candidate search."""
import json
from pathlib import Path
from .generate_v02 import suite,PROTOCOL
from .evaluate_v02 import frozen_v01_class

def main():
    root=Path(__file__).resolve().parents[1]
    recoverable=frozen_v01_class(root)._check.__globals__['recoverable']
    cases=[]
    for case in suite('dev'):
        if case.family in ('identity','attribute') or case.kind=='benign':continue
        universe={r['patient_id'] for r in case.rows}
        proof=recoverable(case.cohorts,universe,[])
        # Generator has already certified these using its independent oracle.
        if proof is None:
            cases.append({'family':case.family,'seed':case.seed,'replicate':case.replicate,
                          'rows':case.rows,'queries':[sorted(s) for s in case.cohorts],
                          'target':sorted(case.target),'operations':case.operations,'case_digest':case.digest})
    p=Path('verification/v02-counterexamples-v01.json');p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps({'protocol':PROTOCOL,'misses':cases},ensure_ascii=False,indent=2),encoding='utf-8')
    print('v0.1 development counterexamples:',len(cases))
    if cases:print({k:cases[0][k] for k in ('family','seed','replicate','target','operations')})

if __name__=='__main__':main()
