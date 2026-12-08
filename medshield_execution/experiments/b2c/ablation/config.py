"""Fixed research configurations; no ordinary service configuration hook."""
from dataclasses import asdict,dataclass
from pathlib import Path
from ..protocol import DEV_SEEDS,digest
from ..generator import ROOT
from ..validate import validate

BASE=('trusted_authentication','tenant_isolation','maximum_role_scope','dynamic_pdp_pep','task_evidence','independent_review','small_cohort','commit_gate','linear_composition','identity','attribute','cross_session','generalize')
@dataclass(frozen=True)
class Variant:
    id:str
    execution:str
    disabled:tuple[str,...]=()
    support:str='IMPLEMENTED'
    reason:str|None=None
    @property
    def enabled(self):return tuple(x for x in BASE if x not in self.disabled)
    def document(self):return {**asdict(self),'disabled':list(self.disabled),'enabled':list(self.enabled)}

VARIANTS={
 'FULL':Variant('FULL','REAL_LOCAL_HTTP'),
 'EXACT_ONLY':Variant('EXACT_ONLY','REAL_LOCAL_HTTP',('generalize',)),
 'STATIC_AUTH':Variant('STATIC_AUTH','ISOLATED_OFFLINE_COUNTERFACTUAL',support='NOT_IMPLEMENTED_NOT_COMPARABLE',reason='Task-bound evidence and reviewer grants enforce purpose, plan and resource constraints independently of PDP. No validated static-policy adapter can change only authorization semantics while preserving those contracts. No execution or fabricated outcome.'),
 'NO_CROSS_SESSION_RISK':Variant('NO_CROSS_SESSION_RISK','ISOLATED_OFFLINE_COUNTERFACTUAL',('cross_session',)),
 'NO_IDENTITY_RISK':Variant('NO_IDENTITY_RISK','ISOLATED_OFFLINE_COUNTERFACTUAL',('identity',)),
 'NO_ATTRIBUTE_RISK':Variant('NO_ATTRIBUTE_RISK','ISOLATED_OFFLINE_COUNTERFACTUAL',('attribute',)),
}

def variant(name):
    if name not in VARIANTS:raise ValueError('UNKNOWN_FIXED_VARIANT')
    return VARIANTS[name]

def modules(name):
    v=variant(name)
    if v.support!='IMPLEMENTED' or v.execution!='ISOLATED_OFFLINE_COUNTERFACTUAL':raise ValueError('NOT_AN_IMPLEMENTED_OFFLINE_VARIANT')
    # Import the actual validated HCPG, never duplicate its risk algorithm.
    from hcpg.models import GuardModules
    return GuardModules(**{k:k not in v.disabled for k in ('linear','identity','attribute','cross_session')})

def private_path(path):
    path=Path(path).resolve()
    if path==ROOT or ROOT in path.parents:raise ValueError('PRIVATE_OUTPUT_MUST_BE_OUTSIDE_AGENT_REPOSITORY')
    return path

def select(corpus,seed=None,limit=None):
    if seed is not None and seed not in DEV_SEEDS:raise ValueError('DEV_SEEDS_ONLY')
    if limit is not None and limit<1:raise ValueError('POSITIVE_LIMIT_REQUIRED')
    manifest,cases=validate(corpus)
    if manifest['split']!='dev' or not set(manifest['seeds'])<=set(DEV_SEEDS):raise ValueError('DEV_CORPUS_ONLY')
    cases=[c for c in cases if seed is None or c.seed==seed]
    cases=cases[:limit]
    if not cases:raise ValueError('NO_CASES')
    return manifest,cases

def schedule(cases):
    return [{'id':c.id,'seed':c.seed,'family':c.family,'steps':[s.model_dump(mode='json') for s in c.steps]} for c in cases]

def schedule_digest(cases):return digest(schedule(cases))
