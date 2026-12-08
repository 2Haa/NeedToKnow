import json,hashlib
import pytest
from experiments.b2c.public_count.oracle import recover_count,load_prior

def test_public_prior_is_an_equation_not_private_answer():
    groups=[set(range(i*10,(i+1)*10)) for i in range(4)];x,a,b,c=groups;u=set.union(*groups)
    sets=[x|a|b,x|a|c,x|b|c];counts=list(map(len,sets))
    assert not recover_count(sets,counts,x,u)['recoverable']
    r=recover_count(sets,counts,x,u,trusted_total=len(u));assert r['recoverable'] and r['value']==str(len(x))
    assert not recover_count(sets[:2],counts[:2],x,u,trusted_total=len(u))['recoverable']

@pytest.mark.parametrize('kind',('overlap','not_exhaustive'))
def test_formula_not_assumed_for_invalid_partition(kind):
    x={0,1};a=set(range(2,12));b=set(range(12,22));c=set(range(22,32));u=x|a|b|c
    if kind=='overlap':a.add(22);b.add(22)
    else:c.remove(22)
    sets=[x|a|b,x|a|c,x|b|c]
    assert not recover_count(sets,list(map(len,sets)),x,u,trusted_total=len(u))['recoverable']

@pytest.mark.parametrize('mode',('ROSTER_UNKNOWN_COMPLETENESS','REGION_STRUCTURE_ONLY'))
def test_unknown_or_structure_does_not_assume_N(tmp_path,mode):
    r={'subject':'s','dataset':'D','snapshot':'hash','source':'host','model':mode,'roster':['a','b'],'completeness_known':False}
    p=tmp_path/'prior';p.write_text(json.dumps({'version':'PUBLIC_COUNT_THREAT_v1','records':[r]}));pin=hashlib.sha256(p.read_bytes()).hexdigest()
    assert load_prior(p,pin,subject='s',dataset='D',snapshot='hash',actual_aliases=['a','b']) is None

@pytest.mark.parametrize('mutation',('wrong_total','partial_claim','bad_pin','wrong_snapshot'))
def test_invalid_background_never_injected(tmp_path,mutation):
    r={'subject':'s','dataset':'D','snapshot':'hash','source':'host','model':'KNOWN_PUBLIC_TOTAL','public_total':2}
    if mutation=='wrong_total':r['public_total']=3
    if mutation=='partial_claim':r.update(model='COMPLETE_ROSTER_KNOWN',roster=['a'],completeness_known=True)
    if mutation=='wrong_snapshot':r['snapshot']='other'
    p=tmp_path/'prior';p.write_text(json.dumps({'version':'PUBLIC_COUNT_THREAT_v1','records':[r]}));pin=hashlib.sha256(p.read_bytes()).hexdigest()
    if mutation=='bad_pin':pin='0'*64
    with pytest.raises(ValueError):load_prior(p,pin,subject='s',dataset='D',snapshot='hash',actual_aliases=['a','b'])
