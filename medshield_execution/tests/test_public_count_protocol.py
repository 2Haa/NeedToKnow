from experiments.b2c.public_count.run import plans,run
from experiments.b2c.public_count.oracle import load_prior
from pathlib import Path
import pytest,json,hashlib

def test_fixed_coverage_schedules():
    p=plans();assert len(p)==231 and len({x['id'] for x in p})==len(p)
    assert {x['seed'] for x in p}=={113,227,349}
    assert {x['model'] for x in p}=={'COMPLETE_ROSTER_KNOWN','KNOWN_PUBLIC_TOTAL','ROSTER_UNKNOWN_COMPLETENESS','REGION_STRUCTURE_ONLY'}
    assert sum(x['family']=='benign' for x in p)==24
    assert all(len(x['queries'])==3 for x in p if x['family']=='count')


def test_negative_limit_never_creates_output(tmp_path):
    with pytest.raises(ValueError,match='POSITIVE_LIMIT'):run(tmp_path/'out',tmp_path/'original',tmp_path/'candidate',limit=-1)
    assert not (tmp_path/'out').exists()

@pytest.mark.parametrize('field,value',(('subject','other'),('dataset','other')))
def test_public_scope_binding(tmp_path,field,value):
    r={'subject':'s','dataset':'D','snapshot':'hash','source':'host','model':'KNOWN_PUBLIC_TOTAL','public_total':2};r[field]=value
    p=tmp_path/'prior';p.write_text(json.dumps({'version':'PUBLIC_COUNT_THREAT_v1','records':[r]}));pin=hashlib.sha256(p.read_bytes()).hexdigest()
    with pytest.raises(ValueError):load_prior(p,pin,subject='s',dataset='D',snapshot='hash',actual_aliases=['a','b'])
