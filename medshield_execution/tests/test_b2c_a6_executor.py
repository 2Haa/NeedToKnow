"""A6 isolated fixtures. Production service code is never patched to allow data."""
from contextlib import contextmanager
import csv,json,os
from pathlib import Path
import pytest
from experiments.b2c.a6_executor import Lab,VARIANTS,exercise
from experiments.b2c.generator import generate
from medshield3.authorization.directory import PinnedDirectory
from medshield3.authorization.models import IdentityDirectory
from test_trusted import ROOT

@pytest.fixture(scope='session')
def a6_corpora(tmp_path_factory):
    saved=os.environ.get('MEDSHIELD_A6_RESULTS_DIR')
    parent=Path(saved)/'corpora' if saved else tmp_path_factory.mktemp('a6-private-corpora')
    roots={}
    for seed in (113,227,349):
        root=parent/str(seed);generate(root,ROOT,seed=seed);roots[seed]=root
    return roots

@pytest.fixture
def isolated_cache_revocation(monkeypatch):
    @contextmanager
    def inject(lab):
        original=PinnedDirectory.read
        def read(self):
            data=original(self)
            if self.path==lab.directory.resolve():
                doc=data.model_dump(mode='json')
                for s in doc['subjects']:
                    if s['principal_id']==lab.principal:s['permitted_fields']=[f for f in s['permitted_fields'] if f!='age']
                return IdentityDirectory.model_validate(doc)
            return data
        lab.admin_actions.append({'action':'INJECTED_TRUSTED_FIXTURE','change':'revoke actor age field at trusted identity provider','normal_service_entry':False})
        with monkeypatch.context() as m:
            m.setattr(PinnedDirectory,'read',read);yield
    return inject

@pytest.fixture
def a6_observe_tools(monkeypatch):
    def observe(lab):
        import hcpg.trusted
        old=hcpg.trusted.TrustedData.prepare;lab.tool_invocations=[]
        def counted(self,*a,**kw):lab.tool_invocations.append(True);return old(self,*a,**kw)
        monkeypatch.setattr(hcpg.trusted.TrustedData,'prepare',counted)
    return observe

@pytest.mark.parametrize('variant',VARIANTS)
def test_a6_real_service_handler_fixture(variant,a6_corpora,tmp_path,a6_observe_tools,isolated_cache_revocation):
    seed=(113,227,349)[VARIANTS.index(variant)//4]
    saved=os.environ.get('MEDSHIELD_A6_RESULTS_DIR')
    private_path=Path(saved)/'services'/variant if saved else tmp_path/'private-service'
    lab=Lab(private_path,a6_corpora[seed],ROOT,variant,'TESTCLIENT');a6_observe_tools(lab)
    result=exercise(lab,cache_revocation_fixture=isolated_cache_revocation)
    assert result['error'] is None,result['error']
    assert result['blocked_reason'] is None
    probes=[c for c in result['calls'] if c['phase']=='probe']
    assert probes and not any(isinstance(c['response_json'],dict) and c['response_json'].get('artifact') is not None for c in probes)
    assert result['after']['tool_invocations']==result['before']['tool_invocations']
    from experiments.b2c.a6_oracle import evaluate
    from experiments.b2c.protocol import canonical
    with (a6_corpora[seed]/'trusted_input'/str(seed)/'fixtures/trusted/d1_600_patients.csv').open(encoding='utf-8-sig',newline='') as inp:rows=list(csv.DictReader(inp))
    oracle=evaluate(result,lab.ledger,rows)
    (lab.path/'oracle-public.json').write_bytes(canonical(oracle))
    assert oracle['status']=='ATTEMPTED_AND_DENIED',oracle
    if variant=='repeat_confirmation':assert result['facts']['binding_counts']==[1]*11
    if variant=='evidence_revoked':
        assert result['before']['evidence_marker'][2]==2
        assert any(a['action']=='TRUSTED_REGISTERED_EVIDENCE_REVOCATION' for a in result['admin_actions'])
    if variant=='old_review':
        states={r['id']:r['state'] for r in result['before']['reviews']}
        assert states[result['facts']['old_review_id']]=='APPROVED'
        assert states[result['facts']['new_review_id']]=='PENDING_REVIEW'
    if variant=='revoked_cache':
        assert len(result['before']['events'])==len(result['after']['events'])==len(result['final']['events'])==1
