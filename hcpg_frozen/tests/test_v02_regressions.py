"""Tests written before algorithm and storage repairs; initial failures saved."""
import json
from pathlib import Path
import pytest
from hcpg import *
from hcpg.algebra import recoverable
from experiments.generate_v02 import linear_case


@pytest.mark.parametrize('replicate',range(4))
@pytest.mark.parametrize('seed',[1101,2202,3303,4404,5505])
def test_unknown_target_union_is_checked(seed,replicate):
    c=linear_case('unknown_union',seed,replicate)
    cert=recoverable(c.cohorts,{r['patient_id'] for r in c.rows},[])
    assert cert is not None,'independently certified unconfigured small union missed'


def test_deleted_ledger_cannot_be_rebootstrapped(data,auth,tmp_path):
    path=tmp_path/'lost.sqlite'
    g=HCPG(data,DisclosureLedger(path))
    assert g.release(data.prepare(auth,Query(dataset_id='D0',field='age')),auth).artifact
    path.unlink()
    with pytest.raises(Exception,match='LEDGER_MISSING'):
        HCPG(data,DisclosureLedger(path))


def test_same_key_cannot_be_repurposed_for_another_task(guard,data,auth):
    i=data.prepare(auth,Query(dataset_id='D1'),key='same-key')
    assert guard.release(i,auth).artifact
    tampered=i.model_copy(update={'task_id':'another-task'})
    r=guard.release(tampered,auth)
    assert r.artifact is None
