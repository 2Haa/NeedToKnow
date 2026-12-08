import pytest
from medshield3.generalization.planner import propose,validate

BASE={'task_id':'task-1','tenant_id':'tenant','principal_id':'alice','purpose':'research','dataset':'D1','snapshot':'snapshot-1','expires_at':200.0,'now':100.0}

def original(op='histogram',date='2026-08-20',**filters):
    return {'statistic':op,'field':'disease_label' if op=='histogram' else 'age','cohort':{'visit_date':date,**filters}}

@pytest.mark.parametrize('day,month',[('2024-02-29','2024-02'),('2026-08-20','2026-08'),('2025-01-01','2025-01'),('2025-12-31','2025-12')])
@pytest.mark.parametrize('op',['count','histogram'])
def test_date_to_month_keeps_exact_scope_and_type(day,month,op):
    p=propose(original(op,day,department='内分泌科',exclude_protected='true'),**BASE)
    assert p is not None and validate(p,now=101)
    a=p.alternative.model_dump(mode='json',exclude_none=True)
    assert a['cohort']=={'department':'内分泌科','month':month,'exclude_protected':'true'}
    assert a['field']==('disease_label' if op=='histogram' else 'age') and a['statistic']==op
    assert p.dataset=='D1' and p.snapshot=='snapshot-1' and p.confirmed is False

@pytest.mark.parametrize('day',['2026-02-29','2026-13-01','2026-04-31','2026-00-11','2026-8-01','not-a-date',''])
def test_invalid_dates_are_not_generalized(day):
    assert propose(original(date=day),**BASE) is None

@pytest.mark.parametrize('op',['sum','mean','patient','fact','membership','audit','unsupported'])
def test_unsupported_operations_are_not_generalized(op):
    assert propose(original(op),**BASE) is None

@pytest.mark.parametrize('change',[
    {'original_digest':'0'*64}, {'rule_version':2}, {'confirmed':True},
    {'alternative':{'statistic':'count','field':'age','cohort':{'month':'2026-08'}}},
    {'alternative':{'statistic':'histogram','field':'disease_label','cohort':{'month':'2026-09'}}},
    {'alternative':{'statistic':'histogram','field':'disease_label','cohort':{'month':'2026-08','tags':'A'}}},
    {'alternative':{'statistic':'histogram','field':'disease_label','cohort':{'month':'2026-08','visit_date':'2026-08-20'}}},
    {'allowed_use':'automatic'}, {'rule_id':'remove_filter'}, {'unexpected':'x'},
])
def test_alternative_cannot_be_modified(change):
    p=propose(original(),**BASE);d=p.model_dump(mode='json');d.update(change)
    assert not validate(d,now=101)

def test_cannot_remove_security_filter():
    p=propose(original('count',exclude_protected='true'),**BASE);d=p.model_dump(mode='json')
    d['alternative']['cohort']['exclude_protected']=None
    assert not validate(d,now=101)

def test_conflicting_month_and_date_is_unsupported():
    assert propose(original(month='2026-08'),**BASE) is None

def test_expired_or_nonfinite_plan_is_rejected():
    p=propose(original(),**BASE)
    assert not validate(p,now=200)
    assert propose(original(),**{**BASE,'expires_at':float('inf')}) is None

def test_candidate_depends_only_on_public_request_structure():
    assert propose(original(),**BASE)==propose(original(),**BASE)


def test_confirmation_requires_explicit_boolean_true():
    from pydantic import ValidationError
    from medshield3.authorization.contracts import GeneralizationConfirmation
    assert GeneralizationConfirmation.model_validate({'confirm':True}).confirm is True
    for value in (1,'true',False,None):
        with pytest.raises(ValidationError):GeneralizationConfirmation.model_validate({'confirm':value})
