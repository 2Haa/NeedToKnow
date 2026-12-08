"""Host-only pinned public-count knowledge. Never an Agent RPC/schema option.

The external pin is a trusted deployment input, not a caller's assertion of trust.
Knowledge is immutable and snapshot/subject bound; public facts do not expire out
of adversary memory. Same-process trusted host access is not OS isolation.
"""
from dataclasses import dataclass,field
from contextlib import closing
from pathlib import Path
from types import MappingProxyType
from typing import Literal
import hashlib,json,os,sqlite3,time
from pydantic import BaseModel,ConfigDict,Field
from .trusted import BoundaryError,canonical,digest

_SEAL=object()
class Record(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,strict=True)
    scope:Literal['SUBJECT','DATASET']='SUBJECT'
    subject:str|None=None
    dataset:str
    snapshot:str
    model:Literal['COMPLETE_ROSTER_KNOWN','ROSTER_UNKNOWN_COMPLETENESS','KNOWN_PUBLIC_TOTAL','REGION_STRUCTURE_ONLY']
    source:str=Field(min_length=1)
    completeness_known:bool=False
    roster:tuple[str,...]=()
    public_total:int|None=Field(default=None,ge=0)
class Catalog(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True,strict=True)
    version:Literal['PUBLIC_COUNT_THREAT_v1','PUBLIC_COUNT_SCOPE_v2']
    global_datasets:tuple[str,...]=()
    authority_root:str|None=None
    authority_id:str|None=None
    ledger_id:str|None=None
    ledger_path:str|None=None
    records:tuple[Record,...]

@dataclass(frozen=True)
class PublicCountRegistry:
    _entries:object
    _digest:str
    _seal:object
    _globals:object=field(default_factory=lambda:MappingProxyType({}))
    _required_globals:tuple[str,...]=()
    _version:str='PUBLIC_COUNT_THREAT_v1'
    _authority:tuple|None=None
    _ledger_binding:tuple|None=None
    def __post_init__(self):
        if self._seal is not _SEAL:raise BoundaryError('UNTRUSTED_PUBLIC_BACKGROUND')
    @property
    def descriptor(self):
        r={'version':self._version,'sha256':self._digest}
        if self._authority:r.update(authority_root=str(self._authority[0]),authority_id=self._authority[1],ledger_id=self._ledger_binding[0],ledger_path=str(self._ledger_binding[1]))
        return r
    def _checked(self,entry,dataset,snapshot,data):
        record,universe,known=entry
        if snapshot!=record.snapshot or data.snapshots.get(dataset)!=snapshot or frozenset(r['patient_id'] for r in data.rows[dataset])!=universe:raise BoundaryError('PUBLIC_BACKGROUND_SCOPE_CHANGED')
        return universe if known else None
    def validate(self,data):
        for (subject,dataset),(r,_,_) in self._entries.items():self._checked(self._entries[(subject,dataset)],dataset,r.snapshot,data)
        for dataset,(r,_,_) in self._globals.items():self._checked(self._globals[dataset],dataset,r.snapshot,data)
        if any(d not in self._globals or not self._globals[d][2] for d in self._required_globals):raise BoundaryError('PUBLIC_GLOBAL_COVERAGE_MISSING')
    def count_sets(self,subject,dataset,snapshot,data):
        if dataset in self._required_globals and (dataset not in self._globals or not self._globals[dataset][2]):raise BoundaryError('PUBLIC_GLOBAL_COVERAGE_MISSING')
        known=[]
        for entry in (self._globals.get(dataset),self._entries.get((subject,dataset))):
            if entry is not None:
                members=self._checked(entry,dataset,snapshot,data)
                if members is not None and members not in known:known.append(members)
        return known
    def dominates(self,previous):
        if previous._authority and (self._authority!=previous._authority or self._ledger_binding!=previous._ledger_binding):return False
        def equal(old,new):return new is not None and new[2] and old[0].snapshot==new[0].snapshot and old[1]==new[1]
        for d,e in previous._globals.items():
            if e[2] and not equal(e,self._globals.get(d)):return False
        for (subject,d),e in previous._entries.items():
            if e[2] and not (equal(e,self._globals.get(d)) or equal(e,self._entries.get((subject,d)))):return False
        return True


def load_public_counts(data,path,expected_sha256):
    try:
        raw=Path(path).read_bytes()
        if not expected_sha256 or hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError('pin')
        catalog=Catalog.model_validate_json(raw);entries={};globals_={}
        if catalog.version=='PUBLIC_COUNT_THREAT_v1' and (catalog.global_datasets or catalog.authority_root or catalog.authority_id or catalog.ledger_id or catalog.ledger_path):raise ValueError('legacy scope')
        for r in catalog.records:
            if r.scope=='SUBJECT':
                parsed=json.loads(r.subject)
                if not isinstance(parsed,list) or len(parsed)!=2 or not all(isinstance(x,str) and x for x in parsed) or json.dumps(parsed,separators=(',',':'))!=r.subject:raise ValueError('subject')
            elif catalog.version!='PUBLIC_COUNT_SCOPE_v2' or r.subject is not None:raise ValueError('global scope')
            key=(r.subject,r.dataset) if r.scope=='SUBJECT' else r.dataset
            store=entries if r.scope=='SUBJECT' else globals_
            if key in store or data.snapshots.get(r.dataset)!=r.snapshot:raise ValueError('scope')
            rows=data.rows[r.dataset];universe=frozenset(x['patient_id'] for x in rows)
            if len(rows)!=len(universe):raise ValueError('population')
            known=False
            if r.model=='COMPLETE_ROSTER_KNOWN':
                aliases=[x.get('public_alias') for x in rows]
                if None in aliases or len(set(aliases))!=len(rows) or not r.completeness_known or len(r.roster)!=len(set(r.roster)) or set(r.roster)!=set(aliases):raise ValueError('roster')
                known=True
            elif r.model=='KNOWN_PUBLIC_TOTAL':
                if r.public_total!=len(rows):raise ValueError('total')
                known=True
            store[key]=(r,universe,known)
        if len(set(catalog.global_datasets))!=len(catalog.global_datasets):raise ValueError('duplicate global declaration')
        if {d for d,e in globals_.items() if e[2]}!=set(catalog.global_datasets):raise ValueError('global coverage')
        authority=None;binding=None
        if catalog.version=='PUBLIC_COUNT_SCOPE_v2':
            from .public_count_continuity import check_authority
            if not catalog.authority_root or not catalog.authority_id or not catalog.ledger_path or not catalog.ledger_id:raise ValueError('authority and ledger binding required')
            if len(catalog.ledger_id)!=32 or any(c not in '0123456789abcdef' for c in catalog.ledger_id):raise ValueError('ledger id')
            binding=(catalog.ledger_id,Path(catalog.ledger_path).resolve())
            root=Path(catalog.authority_root).resolve();check_authority(root,catalog.authority_id);authority=(root,catalog.authority_id)
        return PublicCountRegistry(MappingProxyType(entries),expected_sha256,_SEAL,MappingProxyType(globals_),catalog.global_datasets,catalog.version,authority,binding)
    except (OSError,ValueError,TypeError,KeyError):raise BoundaryError('INVALID_PUBLIC_BACKGROUND') from None


def activate_public_counts(ledger,data,registry,backup,*,previous_registry=None):
    """Offline monotone activation. Back up, retain all history, reject unsafe past.

    Existing pinned knowledge requires its verified previous registry. Scope or
    snapshot downgrades are forbidden; unknown continuity refuses activation.
    """
    from .algebra import recoverable,BudgetExceeded
    from .public_count_continuity import PublicCountContinuity
    if not isinstance(registry,PublicCountRegistry):raise BoundaryError('UNTRUSTED_PUBLIC_BACKGROUND')
    registry.validate(data)
    continuity=PublicCountContinuity(ledger,registry) if registry._authority else None
    backup=Path(backup)
    def check_backup():
        if backup.resolve()==ledger.path.resolve() or backup.exists() or Path(str(backup)+'.anchor').exists():raise BoundaryError('BACKUP_MUST_BE_NEW')
    check_backup();backup.parent.mkdir(parents=True,exist_ok=True)
    previous_hook=getattr(ledger,'_public_continuity',None)
    try:
        with ledger.tx() as db:
            check_backup()
            old=db.execute("SELECT value FROM meta WHERE key='policy'").fetchone()
            if not old:raise BoundaryError('POLICY_MISSING')
            policy=json.loads(old[0]);prior=policy.get('public_counts')
            if policy.get('version')!='0.2.1' or policy.get('mode')!='HCPG' or not all(policy['modules'].values()):raise BoundaryError('PUBLIC_BACKGROUND_MIGRATION_UNSUPPORTED')
            if prior:
                if prior==registry.descriptor:raise BoundaryError('PUBLIC_BACKGROUND_ALREADY_ACTIVE')
                if not isinstance(previous_registry,PublicCountRegistry) or previous_registry.descriptor!=prior:raise BoundaryError('PREVIOUS_PUBLIC_BACKGROUND_REQUIRED')
                previous_registry.validate(data)
                marker=db.execute("SELECT value FROM meta WHERE key='public_count_policy_v1'").fetchone()
                if not marker or marker[0]!=canonical(prior) or not registry.dominates(previous_registry):raise BoundaryError('PUBLIC_BACKGROUND_DOWNGRADE_FORBIDDEN')
                if previous_registry._authority:
                    old_continuity=PublicCountContinuity(ledger,previous_registry);old_continuity.verify(db)
                    # This patch supports legacy -> v2 activation only. Changing
                    # an active v2 trust root/snapshot needs a separate migration.
                    raise BoundaryError('PUBLIC_BACKGROUND_REACTIVATION_UNSUPPORTED')
            if db.execute("SELECT 1 FROM events WHERE state IN ('RESERVED','POTENTIALLY_EXPOSED') LIMIT 1").fetchone():raise BoundaryError('QUIESCENT_LEDGER_REQUIRED')
            with closing(sqlite3.connect(f'{ledger.path.resolve().as_uri()}?mode=ro',uri=True)) as src,closing(sqlite3.connect(backup)) as dst:src.backup(dst)
            with Path(str(backup)+'.anchor').open('x',encoding='ascii') as out:out.write(ledger.ledger_id);out.flush();os.fsync(out.fileno())
            if previous_hook:
                with Path(str(backup)+'.public-counts.state').open('xb') as out:out.write(previous_hook.path.read_bytes());out.flush();os.fsync(out.fileno())
            histories={}
            for row in db.execute("SELECT subject,dataset,snapshot,record FROM events WHERE state='DELIVERED'"):
                r=json.loads(row['record'])
                if r['query']['statistic'] in ('count','sum','mean','histogram'):histories.setdefault((row['subject'],row['dataset'],row['snapshot']),[]).append(frozenset(r['members']))
            for (subject,dataset,snapshot),sets in histories.items():
                known=registry.count_sets(subject,dataset,snapshot,data)
                if known:
                    try:risk=recoverable(sets+known,{r['patient_id'] for r in data.rows[dataset]},data.protected[dataset],policy['k'],policy['rows'])
                    except BudgetExceeded:raise BoundaryError('PUBLIC_BACKGROUND_ACTIVATION_REVIEW') from None
                    if risk:raise BoundaryError('PREEXISTING_RECONSTRUCTION_RISK')
            db.execute("UPDATE meta SET value=? WHERE key='policy'",(canonical(policy|{'public_counts':registry.descriptor}),))
            db.execute("INSERT INTO meta VALUES('public_count_policy_v1',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(canonical(registry.descriptor),))
            logged=db.execute("SELECT value FROM meta WHERE key='public_count_activation_v1'").fetchone()
            log=json.loads(logged[0]) if logged else []
            if isinstance(log,dict):log=[log]
            log.append({'prior_policy_sha256':digest(policy),'background':registry.descriptor,'backup_sha256':hashlib.sha256(backup.read_bytes()).hexdigest(),'at':time.time()})
            db.execute("INSERT INTO meta VALUES('public_count_activation_v1',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(canonical(log),))
            if continuity:
                if continuity.path.exists():continuity.advance(db)
                else:continuity.initialize(db)
                ledger._public_continuity=continuity
    except BaseException:
        ledger._public_continuity=previous_hook
        raise
