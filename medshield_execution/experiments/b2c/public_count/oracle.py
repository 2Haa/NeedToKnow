"""Independent public count Oracle. No defense imports or target secret input."""
from fractions import Fraction as F
import hashlib,json
from pathlib import Path
from ..oracle import solve

MODELS=('COMPLETE_ROSTER_KNOWN','ROSTER_UNKNOWN_COMPLETENESS','KNOWN_PUBLIC_TOTAL','REGION_STRUCTURE_ONLY')

def load_prior(path,pin,*,subject,dataset,snapshot,actual_aliases):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('INVALID_BACKGROUND_PIN')
    catalog=json.loads(raw)
    if catalog.get('version')!='PUBLIC_COUNT_THREAT_v1':raise ValueError('INVALID_BACKGROUND_VERSION')
    selected=[r for r in catalog['records'] if r['subject']==subject and r['dataset']==dataset]
    if len(selected)!=1:raise ValueError('INVALID_BACKGROUND_SCOPE')
    r=selected[0]
    if r['snapshot']!=snapshot or not r.get('source'):raise ValueError('INVALID_BACKGROUND_SNAPSHOT_OR_SOURCE')
    mode=r['model']
    if mode not in MODELS:raise ValueError('INVALID_BACKGROUND_MODEL')
    if mode=='COMPLETE_ROSTER_KNOWN':
        roster=r.get('roster',[])
        if not r.get('completeness_known') or len(roster)!=len(set(roster)) or set(roster)!=set(actual_aliases):raise ValueError('INVALID_EXHAUSTIVE_ROSTER')
        return len(roster)
    if mode=='KNOWN_PUBLIC_TOTAL':
        n=r.get('public_total')
        if type(n) is not int or n<0 or n!=len(set(actual_aliases)):raise ValueError('INVALID_PUBLIC_TOTAL')
        return n
    return None


def atom_basis(query_sets,target,universe):
    """Public structural incidence has atom columns, not cardinality-revealing N columns."""
    query_sets=list(map(set,query_sets));universe=set(universe);target=set(target)
    if not target<=universe or any(not s<=universe for s in query_sets):raise ValueError('OUTSIDE_SNAPSHOT')
    signatures=sorted({tuple(int(p in s) for s in query_sets)+(int(p in target),) for p in universe})
    return [[sig[i] for sig in signatures] for i in range(len(query_sets))],[sig[-1] for sig in signatures]


def recover_count(observed_sets,observed_counts,target,universe,*,trusted_total=None):
    if len(observed_sets)!=len(observed_counts):raise ValueError('OBSERVATIONS_MISMATCH')
    vectors,wanted=atom_basis(observed_sets,target,universe);values=list(map(F,observed_counts))
    if trusted_total is not None:
        if type(trusted_total) is not int or trusted_total<0:raise ValueError('INVALID_TRUSTED_COUNT')
        vectors=[[1]*len(wanted)]+vectors;values=[F(trusted_total)]+values
    weights=solve(vectors,wanted)
    if weights is None:return {'recoverable':False,'value':None,'coefficients':None}
    value=sum(a*b for a,b in zip(weights,values))
    return {'recoverable':True,'value':str(value),'coefficients':[str(w) for w in weights]}
